from __future__ import annotations

import asyncio
import html
import json
import logging
import os
import re
import subprocess
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

import edge_tts
import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / "output"
HISTORY = ROOT / "state" / "topics.json"
load_dotenv(ROOT / ".env")

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("telugu-facts-free")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
GEMINI_URL = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"
COMMONS_API = "https://commons.wikimedia.org/w/api.php"
UA = "TeluguFactsVideoFactory/1.0 (https://github.com/Dilip0006/Tradevoice2026; educational project)"
VOICE = os.getenv("TELUGU_VOICE", "te-IN-ShrutiNeural")
TRUSTED = ("nasa.gov", "noaa.gov", "usgs.gov", "si.edu", "nps.gov", "britannica.com", "nationalgeographic.com", "worldwildlife.org", "science.org", "edu", "gov", "int")

# Curated official source pages and facts used to constrain AI-generated scripts.
# URLs were checked against the publishers' current pages.
SOURCE_CATALOG = {
    "solar_system": {
        "name": "NASA — Solar System Facts",
        "url": "https://science.nasa.gov/solar-system/solar-system-facts/",
        "facts": "The solar system has one star, eight planets, five officially named dwarf planets, hundreds of moons, and thousands of asteroids and comets. It formed about 4.6 billion years ago."
    },
    "moon": {
        "name": "NASA — Moon Facts",
        "url": "https://science.nasa.gov/moon/facts/",
        "facts": "The Moon rotates in about the same time it takes to orbit Earth, roughly 27 days; because Earth also moves around the Sun, the cycle from our perspective is about 29 days. The Moon likely formed after a Mars-sized body collided with early Earth."
    },
    "sun": {
        "name": "NASA — Sun Facts",
        "url": "https://science.nasa.gov/sun/facts/",
        "facts": "Above the Sun's visible surface are the chromosphere and the huge corona. Solar prominences, flares, and coronal mass ejections are features of the Sun; some eruptions can send energy and particles toward Earth."
    },
    "coral": {
        "name": "NOAA — Are Corals Animals or Plants?",
        "url": "https://oceanservice.noaa.gov/facts/coral.html",
        "facts": "Corals are animals, not plants. Many live in partnership with plant-like algae. Under stress, corals can expel these algae and turn white in a process called bleaching; bleaching does not automatically mean the coral is dead."
    },
    "earthquake": {
        "name": "U.S. Geological Survey — What Is an Earthquake?",
        "url": "https://www.usgs.gov/faqs/what-earthquake-and-what-causes-them-happen",
        "facts": "An earthquake is caused by a sudden slip on a fault. Tectonic plates move slowly; when built-up stress overcomes friction along a fault, energy travels through Earth's crust as seismic waves."
    },
    "sloth": {
        "name": "Smithsonian — Six Fascinating Animals",
        "url": "https://www.si.edu/stories/peek-six-animals-smithsonian",
        "facts": "Smithsonian researchers study sloths and their unusual relationships with algae and moths. A documented study describes three-toed sloths making a risky trip to the forest floor about once a week to defecate; moths and algae are part of the ecological relationship described."
    },
    "animals": {
        "name": "Smithsonian National Museum of Natural History — Animals",
        "url": "https://naturalhistory.si.edu/explore/animals",
        "facts": "Animals have many adaptations that help them live in different environments. The Smithsonian page explores animal diversity and research stories, including giant squid and whales."
    },
    "nature": {
        "name": "U.S. National Park Service — Explore Nature in Parks",
        "url": "https://www.nps.gov/articles/000/explore-nature-in-parks.htm",
        "facts": "National parks protect and showcase geological features, wetlands, glaciers, wildlife, and dark night skies. Use broad, non-numeric observations about these subjects; do not invent measurements."
    }
}



def required(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f"Missing GitHub secret/environment variable: {name}")
    return value


def slug(value: str) -> str:
    import unicodedata

    value = unicodedata.normalize("NFC", value).strip().lower()
    result = []
    separator = False

    for char in value:
        category = unicodedata.category(char)

        if category[0] in ("L", "M", "N"):
            if separator and result:
                result.append("-")
            result.append(char)
            separator = False
        else:
            separator = True

    return "".join(result).strip("-")[:70] or "telugu-fact"

def clean(value: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", value or ""))).strip()


def licence_ok(value: str) -> bool:
    name = (value or "").strip().lower()
    if not name:
        return False
    # Reject non-commercial and no-derivatives variants, including long-form labels.
    if re.search(r"non[- ]?commercial|no[- ]?derivatives|noderivs|\\b(?:nc|nd)\\b", name):
        return False
    # Commons uses both short labels (CC BY-SA 4.0) and long labels
    # (Attribution-ShareAlike 4.0 International).
    return (
        name.startswith(("cc0", "cc by", "public domain", "pd", "attribution"))
        or "creative commons attribution" in name
    )


def get_history() -> list[str]:
    try:
        return json.loads(HISTORY.read_text(encoding="utf-8")).get("topics", []) if HISTORY.exists() else []
    except (OSError, json.JSONDecodeError):
        return []


def save_history(topics: list[str]) -> None:
    HISTORY.parent.mkdir(parents=True, exist_ok=True)
    HISTORY.write_text(json.dumps({"topics": topics[-100:]}, ensure_ascii=False, indent=2), encoding="utf-8")


def verify_sources(sources: list[dict]) -> list[dict]:
    verified = []
    for item in sources:
        url = str(item.get("url", "")).strip()
        host = (urlparse(url).hostname or "").lower()
        if not url.startswith("https://") or not any(host == x or host.endswith("." + x) for x in TRUSTED):
            continue
        try:
            r = requests.get(url, headers={"User-Agent": UA}, timeout=15, allow_redirects=True)
            if 200 <= r.status_code < 400:
                verified.append({"name": str(item.get("name", "Source"))[:100], "url": r.url})
        except requests.RequestException:
            pass
    return verified


def gemini(prompt: str) -> dict:
    r = requests.post(
        GEMINI_URL,
        params={"key": required("GEMINI_API_KEY")},
        headers={"Content-Type": "application/json"},
        json={
            "systemInstruction": {"parts": [{"text": "You are a careful Telugu science editor. Return valid JSON only. Never invent facts, links, numbers or citations. Avoid medical, financial, political, breaking-news and dangerous how-to topics."}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.4, "maxOutputTokens": 1600, "responseMimeType": "application/json"},
        },
        timeout=120,
    )
    r.raise_for_status()
    body = r.json()
    text = "".join(p.get("text", "") for p in body["candidates"][0]["content"]["parts"])
    return json.loads(text)


def make_idea(history: list[str]) -> dict:
    avoid = "\n".join("- " + x for x in history[-40:]) or "- none"
    source_options = "\n".join(
        f"- source_id: {source_id}\n  publisher: {item['name']}\n  URL: {item['url']}\n  allowed facts: {item['facts']}"
        for source_id, item in SOURCE_CATALOG.items()
    )
    prompt = f"""
Create ONE original short-video idea in Telugu for viewers in India.
Choose exactly ONE source from this vetted catalogue and base the entire factual claim on that source.
Do not use any factual claim, date, number, comparison, or explanation that is not supported by the selected source.
Do not invent sources or URLs. The Python program attaches the selected official source link.
Vetted source catalogue:
{source_options}

Do not repeat these recent topics:
{avoid}

Return valid JSON with these exact fields:
source_id (exactly one ID from the catalogue),
topic (short unique English label),
title (Telugu, max 70 characters),
narration (spoken Telugu script, 18-45 whitespace-separated words),
description (2 concise Telugu sentences),
hashtags (array of up to 8 short hashtags),
visual_keywords (exactly 3 short English Wikimedia Commons photo-search phrases).
Make the narration engaging but accurate. Explain one surprising fact clearly.
Avoid medical, financial, political, breaking-news, dangerous how-to, and sensational claims.
"""
    last = None
    for attempt in range(5):
        try:
            idea = gemini(prompt + f"\nAttempt {attempt + 1}. Return JSON only.")
            for key in ("source_id", "topic", "title", "narration", "description"):
                if not isinstance(idea.get(key), str) or not idea[key].strip():
                    raise ValueError(f"Missing {key}")
            source_id = idea["source_id"].strip()
            if source_id not in SOURCE_CATALOG:
                raise ValueError(f"Unknown source_id: {source_id}")
            if not 18 <= len(idea["narration"].split()) <= 45:
                raise ValueError("Narration should be 18–45 words")
            if idea["topic"].lower() in {x.lower() for x in history[-40:]}:
                raise ValueError("Repeated topic")
            if not isinstance(idea.get("visual_keywords"), list) or len(idea["visual_keywords"]) != 3:
                raise ValueError("Need 3 visual keywords")
            idea["sources"] = [{
                "name": SOURCE_CATALOG[source_id]["name"],
                "url": SOURCE_CATALOG[source_id]["url"],
            }]
            idea["hashtags"] = idea.get("hashtags", []) if isinstance(idea.get("hashtags", []), list) else []
            return idea
        except (ValueError, KeyError, IndexError, TypeError, requests.RequestException, json.JSONDecodeError) as exc:
            last = exc
            if attempt < 4:
                delay = min(2 ** (attempt + 1), 16)
                log.warning("Script validation retry %s/5 in %ss: %s", attempt + 1, delay, exc)
                time.sleep(delay)
    raise RuntimeError(f"Could not generate a validated script after 5 attempts: {last}")


def find_commons_image(query: str, path: Path) -> dict:
    words = [x for x in re.findall(r"[A-Za-z0-9]+", query) if len(x) > 2]
    search_terms = [query]
    if len(words) >= 2:
        search_terms.append(" ".join(words[:2]))
    if words:
        search_terms.append(words[0])
    tried = set()

    for search_term in search_terms:
        if search_term.lower() in tried:
            continue
        tried.add(search_term.lower())
        params = {
            "action": "query", "generator": "search", "gsrsearch": search_term,
            "gsrnamespace": 6, "gsrlimit": 50, "prop": "imageinfo",
            "iiprop": "url|extmetadata", "iiurlwidth": 1400,
            "iiextmetadatalanguage": "en", "format": "json",
        }
        try:
            r = requests.get(COMMONS_API, params=params, headers={"User-Agent": UA}, timeout=40)
            r.raise_for_status()
            pages = list(r.json().get("query", {}).get("pages", {}).values())
        except (requests.RequestException, ValueError) as exc:
            log.warning("Wikimedia search failed for %r: %s", search_term, exc)
            continue

        pages.sort(key=lambda p: p.get("index", 999))
        for page in pages:
            infos = page.get("imageinfo") or []
            if not infos:
                continue
            info = infos[0]
            url = info.get("thumburl") or info.get("url")
            ext = Path(urlparse(url or "").path).suffix.lower()
            if not url or ext not in {".jpg", ".jpeg", ".png", ".webp"}:
                continue
            meta = info.get("extmetadata") or {}
            licence = clean(meta.get("LicenseShortName", {}).get("value", ""))
            if not licence:
                licence = clean(meta.get("UsageTerms", {}).get("value", ""))
            if not licence_ok(licence):
                continue
            try:
                with requests.get(url, stream=True, headers={"User-Agent": UA}, timeout=90) as download:
                    download.raise_for_status()
                    with path.open("wb") as out:
                        for chunk in download.iter_content(1024 * 1024):
                            if chunk:
                                out.write(chunk)
            except (requests.RequestException, OSError) as exc:
                log.warning("Could not download Commons image %s: %s", page.get("title", ""), exc)
                continue
            if not path.exists() or path.stat().st_size < 1024:
                continue
            artist = clean(meta.get("Artist", {}).get("value", "")) or clean(meta.get("Credit", {}).get("value", "")) or "Author not stated"
            return {
                "file": page.get("title", "Wikimedia Commons image"),
                "author": artist[:250],
                "license": licence,
                "license_url": clean(meta.get("LicenseUrl", {}).get("value", "")),
                "page_url": info.get("descriptionurl", ""),
            }

    raise RuntimeError(f"No suitable openly licensed Wikimedia Commons image found for: {query} (searched {', '.join(search_terms)})")


async def make_voice(text: str, path: Path) -> None:
    tts = edge_tts.Communicate(text, VOICE, rate=os.getenv("TELUGU_VOICE_RATE", "+0%"))
    await tts.save(str(path))


def ffmpeg(args: list[str]) -> None:
    result = subprocess.run(args, capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError("FFmpeg failed: " + (result.stderr or result.stdout)[-4000:])


def duration(path: Path) -> float:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        capture_output=True, text=True, check=True,
    )
    return max(float(result.stdout.strip()), 1.0)


def stamp(seconds: float) -> str:
    ms = int(max(seconds, 0) * 1000)
    h, rem = divmod(ms, 3600000)
    m, rem = divmod(rem, 60000)
    s, ms = divmod(rem, 1000)
    return f"{h:02}:{m:02}:{s:02},{ms:03}"


def write_srt(text: str, total: float, path: Path) -> None:
    words = text.split()
    chunks = [" ".join(words[i:i + 5]) for i in range(0, len(words), 5)] or [text]
    weights = [max(1, len(c)) for c in chunks]
    cursor, entries = 0.0, []
    for idx, (chunk, weight) in enumerate(zip(chunks, weights), 1):
        end = total if idx == len(chunks) else cursor + total * weight / sum(weights)
        entries.append(f"{idx}\n{stamp(cursor)} --> {stamp(end)}\n{chunk}\n")
        cursor = end
    path.write_text("\n".join(entries), encoding="utf-8")


def render(images: list[Path], voice: Path, narration: str, output: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="telugu-facts-") as tmp:
        tmpdir = Path(tmp)
        clips = []
        for idx, img in enumerate(images, 1):
            clip = tmpdir / f"scene-{idx}.mp4"
            ffmpeg([
                "ffmpeg", "-y", "-loop", "1", "-i", str(img), "-t", "8",
                "-vf",
                "scale=720:1280:force_original_aspect_ratio=increase,crop=720:1280,"
                "zoompan=z='min(zoom+0.0015,1.08)':x='iw/2-(iw/zoom/2)':"
                "y='ih/2-(ih/zoom/2)':d=240:s=540x960:fps=30,format=yuv420p",
                "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "24",
                "-r", "30", str(clip),
            ])
            clips.append(clip)
        concat = tmpdir / "concat.txt"
        concat.write_text("".join(f"file '{x.as_posix()}'\n" for x in clips), encoding="utf-8")
        scenes = tmpdir / "scenes.mp4"
        ffmpeg(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat), "-c", "copy", str(scenes)])
        sub = tmpdir / "captions.srt"
        write_srt(narration, duration(voice), sub)
        vf = f"subtitles={sub.as_posix()}:force_style='FontName=Noto Sans Telugu,FontSize=24,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,BorderStyle=1,Outline=2,Alignment=2,MarginV=70'"
        output.parent.mkdir(parents=True, exist_ok=True)
        ffmpeg([
            "ffmpeg", "-y", "-i", str(scenes), "-i", str(voice),
            "-filter_complex", f"[0:v]tpad=stop_mode=clone:stop_duration=40,{vf}[v]",
            "-map", "[v]", "-map", "1:a", "-c:v", "libx264", "-preset", "veryfast",
            "-crf", "22", "-r", "30", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "128k", "-shortest", "-movflags", "+faststart", str(output),
        ])


def caption_for(idea: dict, credits: list[dict]) -> str:
    sources = "\n".join(f"- {x['name']}: {x['url']}" for x in idea["sources"])
    visuals = "\n".join(
        f"- {x['file']} — {x['author']} — {x['license']} — {x['page_url']}" for x in credits
    )
    return (
        f"{idea['description']}\n\n"
        "ఈ వీడియోలో AI రూపొందించిన స్క్రిప్ట్/వాయిస్ మరియు ఓపెన్ లైసెన్స్ చిత్రాలు ఉన్నాయి.\n\n"
        f"Fact sources:\n{sources}\n\nVisual credits:\n{visuals}\n\n"
        "Visuals from Wikimedia Commons.\n" + " ".join(idea.get("hashtags", []))
    )


def publish_youtube(video: Path, idea: dict, caption: str) -> str:
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload

    creds = Credentials(
        token=None, refresh_token=required("GOOGLE_REFRESH_TOKEN"),
        token_uri="https://oauth2.googleapis.com/token",
        client_id=required("GOOGLE_CLIENT_ID"),
        client_secret=required("GOOGLE_CLIENT_SECRET"),
        scopes=["https://www.googleapis.com/auth/youtube.upload"],
    )
    creds.refresh(Request())
    yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
    privacy = os.getenv("YOUTUBE_PRIVACY_STATUS", "private").lower()
    if privacy not in {"private", "unlisted", "public"}:
        privacy = "private"
    media = MediaFileUpload(str(video), mimetype="video/mp4", chunksize=8 * 1024 * 1024, resumable=True)
    result = yt.videos().insert(
        part="snippet,status",
        body={
            "snippet": {
                "title": idea["title"][:100], "description": caption[:4900],
                "tags": ["Telugu Facts", "తెలుగు", "Science"], "categoryId": "27",
                "defaultLanguage": "te",
            },
            "status": {"privacyStatus": privacy},
        },
        media_body=media,
    ).execute()
    return f"https://www.youtube.com/watch?v={result['id']} ({privacy})"


def publish_instagram(video: Path, caption: str) -> str:
    import cloudinary
    import cloudinary.uploader

    cloudinary.config(secure=True)
    hosted = cloudinary.uploader.upload(str(video), resource_type="video", folder="telugu-facts")
    video_url = hosted.get("secure_url")
    if not video_url:
        raise RuntimeError("Cloudinary did not return a public video URL.")
    user_id, token = required("INSTAGRAM_USER_ID"), required("META_ACCESS_TOKEN")
    base = f"https://graph.facebook.com/{os.getenv('META_GRAPH_VERSION', 'v27.0')}"
    created = requests.post(
        f"{base}/{user_id}/media",
        data={"media_type": "REELS", "video_url": video_url, "caption": caption[:2200], "share_to_feed": "true", "access_token": token},
        timeout=60,
    )
    created.raise_for_status()
    container = created.json()["id"]
    for _ in range(36):
        status = requests.get(
            f"{base}/{container}", params={"fields": "status_code", "access_token": token}, timeout=30
        )
        status.raise_for_status()
        code = status.json().get("status_code", "IN_PROGRESS")
        if code == "FINISHED":
            break
        if code in {"ERROR", "EXPIRED"}:
            raise RuntimeError(f"Instagram processing failed: {code}")
        time.sleep(10)
    else:
        raise RuntimeError("Instagram processing timed out.")
    posted = requests.post(
        f"{base}/{user_id}/media_publish",
        data={"creation_id": container, "access_token": token},
        timeout=60,
    )
    posted.raise_for_status()
    return "Instagram media ID: " + posted.json()["id"]


def publish(video: Path, idea: dict, credits: list[dict]) -> list[str]:
    if os.getenv("AUTO_PUBLISH", "false").lower() != "true":
        return ["Draft only: AUTO_PUBLISH is false."]
    caption = caption_for(idea, credits)
    results = []
    if all(os.getenv(x) for x in ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "GOOGLE_REFRESH_TOKEN")):
        try:
            results.append("YouTube: " + publish_youtube(video, idea, caption))
        except Exception as exc:
            log.exception("YouTube upload failed.")
            results.append(f"YouTube failed: {exc}")
    else:
        results.append("YouTube skipped: OAuth secrets missing.")
    if all(os.getenv(x) for x in ("CLOUDINARY_URL", "META_ACCESS_TOKEN", "INSTAGRAM_USER_ID")):
        try:
            results.append("Instagram: " + publish_instagram(video, caption))
        except Exception as exc:
            log.exception("Instagram upload failed.")
            results.append(f"Instagram failed: {exc}")
    else:
        results.append("Instagram skipped: Meta/Cloudinary secrets missing.")
    return results


def make_video(history: list[str]) -> tuple[str, dict]:
    idea = make_idea(history)
    date = datetime.now(ZoneInfo("Asia/Kolkata")).strftime("%Y-%m-%d")
    path = OUTPUT / date / f"{date}-{slug(idea['topic'])}-{int(time.time())}.mp4"
    with tempfile.TemporaryDirectory(prefix="telugu-facts-assets-") as tmp:
        tmpdir = Path(tmp)
        images, credits = [], []
        for i, keyword in enumerate(idea["visual_keywords"], 1):
            image = tmpdir / f"visual-{i}.jpg"
            log.info("Finding open-licensed visual %s/3: %s", i, keyword)
            credits.append(find_commons_image(keyword, image))
            images.append(image)
        voice = tmpdir / "telugu-voice.mp3"
        asyncio.run(make_voice(idea["narration"], voice))
        render(images, voice, idea["narration"], path)
    publication = publish(path, idea, credits)
    metadata = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "topic": idea["topic"], "title": idea["title"], "narration": idea["narration"],
        "fact_sources": idea["sources"], "visual_credits": credits,
        "video_file": str(path.relative_to(ROOT)), "publication": publication,
    }
    path.with_suffix(".json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
    return idea["topic"], metadata


def main() -> None:
    required("GEMINI_API_KEY")
    count = max(1, min(int(os.getenv("VIDEO_COUNT", "1")), 3))
    history, videos = get_history(), []
    for n in range(1, count + 1):
        log.info("Creating video %s of %s", n, count)
        topic, metadata = make_video(history)
        history.append(topic)
        save_history(history)
        videos.append(metadata)
    OUTPUT.mkdir(parents=True, exist_ok=True)
    (OUTPUT / "latest-run.json").write_text(json.dumps(videos, ensure_ascii=False, indent=2), encoding="utf-8")
    log.info("Finished creating %s video(s)", len(videos))


if __name__ == "__main__":
    main()
