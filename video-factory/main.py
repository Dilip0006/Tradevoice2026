from __future__ import annotations

import base64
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

import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
OUTPUT_DIR = ROOT / "output"
STATE_DIR = ROOT / "state"
HISTORY_FILE = STATE_DIR / "topics.json"

load_dotenv(ROOT / ".env")
logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(message)s",
)
log = logging.getLogger("telugu-video-factory")

SARVAM_CHAT_URL = "https://api.sarvam.ai/v2/chat/completions"
SARVAM_TTS_URL = "https://api.sarvam.ai/text-to-speech"
FAL_MODEL = os.getenv("FAL_VIDEO_MODEL", "minimax/h3-max-turbo/text-to-video")
GRAPH_VERSION = os.getenv("META_GRAPH_VERSION", "v27.0")


def truthy(value: str | None) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "yes", "on"}


def required_env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


def slugify(value: str) -> str:
    value = re.sub(r"[^\w\s-]", "", value, flags=re.UNICODE).strip().lower()
    value = re.sub(r"[\s_-]+", "-", value)
    return value[:70] or "telugu-fact"


def load_history() -> list[str]:
    if not HISTORY_FILE.exists():
        return []
    try:
        data = json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
        return data.get("topics", []) if isinstance(data, dict) else []
    except (OSError, json.JSONDecodeError):
        log.warning("Could not read topic history; starting with an empty history.")
        return []


def save_history(topics: list[str]) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    HISTORY_FILE.write_text(
        json.dumps({"topics": topics[-100:]}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def sarvam_chat(prompt: str) -> dict:
    key = required_env("SARVAM_API_KEY")
    payload = {
        "model": os.getenv("SARVAM_CHAT_MODEL", "sarvam-105b"),
        "messages": [
            {
                "role": "system",
                "content": (
                    "You are a careful Telugu science and general-knowledge editor. "
                    "Return valid JSON only. Do not invent sources, URLs, statistics, "
                    "quotes, or citations. Prefer stable evergreen facts. Avoid medical, "
                    "financial, political, breaking-news, dangerous-instruction, and "
                    "sensational claims. If uncertain, choose a different fact."
                ),
            },
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.55,
        "max_tokens": 1800,
        "response_format": {"type": "json_object"},
    }
    response = requests.post(
        SARVAM_CHAT_URL,
        headers={
            "api-subscription-key": key,
            "Content-Type": "application/json",
        },
        json=payload,
        timeout=120,
    )
    response.raise_for_status()
    body = response.json()
    try:
        content = body["choices"][0]["message"]["content"]
        if isinstance(content, dict):
            return content
        return json.loads(content)
    except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Sarvam returned an unexpected JSON response: {exc}") from exc


ALLOWED_SOURCE_DOMAINS = (
    "nasa.gov",
    "noaa.gov",
    "usgs.gov",
    "si.edu",
    "nps.gov",
    "britannica.com",
    "nationalgeographic.com",
    "worldwildlife.org",
    "science.org",
    "edu",
    "gov",
    "int",
)


def source_is_trusted(url: str) -> bool:
    try:
        host = (urlparse(url).hostname or "").lower()
        return any(host == item or host.endswith("." + item) for item in ALLOWED_SOURCE_DOMAINS)
    except ValueError:
        return False


def verify_sources(sources: list[dict]) -> list[dict]:
    verified = []
    for source in sources:
        url = str(source.get("url", "")).strip()
        name = str(source.get("name", "Source")).strip()[:100]
        if not url.startswith("https://") or not source_is_trusted(url):
            continue
        try:
            response = requests.get(
                url,
                headers={"User-Agent": "TeluguFactsVideoBot/1.0 (source-link-check)"},
                timeout=18,
                allow_redirects=True,
            )
            if 200 <= response.status_code < 400:
                verified.append({"name": name, "url": response.url})
        except requests.RequestException:
            log.warning("Could not verify source URL: %s", url)
    return verified


def validate_idea(idea: dict) -> dict:
    required_fields = ("topic", "title", "narration", "description")
    for field in required_fields:
        if not isinstance(idea.get(field), str) or not idea[field].strip():
            raise ValueError(f"Generated idea is missing: {field}")

    narration_words = idea["narration"].split()
    if not 18 <= len(narration_words) <= 80:
        raise ValueError("Narration must contain between 18 and 80 Telugu words.")

    scenes = idea.get("scenes")
    if not isinstance(scenes, list) or len(scenes) != 3:
        raise ValueError("The script must contain exactly 3 visual scene prompts.")

    clean_scenes = []
    for scene in scenes:
        prompt = str(scene.get("visual_prompt", "")).strip()
        if len(prompt) < 20:
            raise ValueError("A visual scene prompt is too short.")
        clean_scenes.append({"visual_prompt": prompt[:1500]})

    sources = idea.get("sources", [])
    if not isinstance(sources, list):
        raise ValueError("Sources must be a list.")
    verified_sources = verify_sources(sources)
    if not verified_sources:
        raise ValueError("No source URL passed the trusted-domain and reachability check.")

    idea["scenes"] = clean_scenes
    idea["sources"] = verified_sources
    idea["title"] = idea["title"].strip()[:95]
    idea["description"] = idea["description"].strip()[:1200]
    idea["hashtags"] = [
        str(tag).strip().replace(" ", "")
        for tag in idea.get("hashtags", ["#TeluguFacts", "#తెలుగువాస్తవాలు"])
        if str(tag).strip()
    ][:12]
    return idea


def generate_idea(history: list[str]) -> dict:
    recent = history[-45:]
    recent_text = "\n".join(f"- {topic}" for topic in recent) or "- No previous topics."
    prompt = f"""
Create ONE original short-video concept for a Telugu channel about interesting facts.

Audience: Telugu-speaking viewers in India.
Topic area: evergreen science, animals, space, geography, nature, or everyday science.
Make the fact genuinely interesting, but never sensational or misleading.
Do not repeat these recent topics:
{recent_text}

Return a JSON object with exactly these fields:
{{
  "topic": "short English topic label",
  "title": "catchy Telugu title, maximum 70 characters",
  "hook": "one short Telugu opening line",
  "narration": "natural spoken Telugu script, 18 to 80 words, easy to pronounce",
  "description": "2 short Telugu sentences explaining the fact",
  "hashtags": ["#TeluguFacts", "#Science"],
  "sources": [{{"name": "credible source name", "url": "exact HTTPS source page URL"}}],
  "scenes": [
    {{"visual_prompt": "Detailed English prompt for scene 1"}},
    {{"visual_prompt": "Detailed English prompt for scene 2"}},
    {{"visual_prompt": "Detailed English prompt for scene 3"}}
  ]
}}

Important:
- Include at least one real, relevant source page on an official or reputable domain such as NASA,
  NOAA, USGS, Smithsonian, National Park Service, Britannica, National Geographic, or a university.
- Do not fabricate links. The source links will be checked automatically.
- The narration must explain the fact accurately in conversational Telugu script, not transliteration.
- No medical advice, investment advice, political claims, breaking news, dangerous how-to content,
  copyrighted characters, brand logos, or claims about real people.
- Each scene prompt must describe a different cinematic visual beat that illustrates the narration.
- Each scene is a vertical 9:16 video shot, photorealistic documentary style, natural motion,
  clear subject, no text, no subtitles, no logos, no watermark.
- Avoid visible writing in generated scenes because video models often render text incorrectly.
- Add an engaging first 2 seconds, but do not use false clickbait.
"""
    last_error = None
    for attempt in range(3):
        idea = sarvam_chat(prompt + f"\nThis is generation attempt {attempt + 1}.")
        try:
            idea = validate_idea(idea)
            if idea["topic"].strip().lower() in {x.lower() for x in recent}:
                raise ValueError("The generated topic duplicates recent content.")
            return idea
        except (ValueError, requests.RequestException) as exc:
            last_error = exc
            log.warning("Idea validation failed on attempt %s: %s", attempt + 1, exc)
    raise RuntimeError(f"Could not create a verifiable video idea: {last_error}")


def generate_voice(text: str, output_path: Path) -> None:
    key = required_env("SARVAM_API_KEY")
    payload = {
        "text": text,
        "language_code": "te-IN",
        "model": os.getenv("SARVAM_TTS_MODEL", "bulbul:v3"),
        "speaker": os.getenv("SARVAM_TTS_SPEAKER", "shubh"),
        "pace": float(os.getenv("SARVAM_TTS_PACE", "1.03")),
        "pitch": 0.0,
        "loudness": 1.0,
        "temperature": 0.6,
        "speech_sample_rate": 44100,
        "output_audio_codec": "wav",
    }
    response = requests.post(
        SARVAM_TTS_URL,
        headers={
            "api-subscription-key": key,
            "Content-Type": "application/json",
        },
        json=payload,
        timeout=120,
    )
    response.raise_for_status()
    body = response.json()
    audios = body.get("audios") or []
    if not audios:
        raise RuntimeError("Sarvam TTS did not return audio.")
    output_path.write_bytes(base64.b64decode(audios[0]))


def generate_scene(prompt: str, output_path: Path) -> None:
    try:
        import fal_client
    except ImportError as exc:
        raise RuntimeError("fal-client is not installed. Install requirements.txt.") from exc

    required_env("FAL_KEY")
    full_prompt = (
        prompt
        + " Vertical 9:16 composition. Documentary-quality photorealism. "
          "One continuous stable camera shot. No letters, no captions, no logos, no watermark. "
          "No soundtrack or speech; the final narration is added separately."
    )
    result = fal_client.subscribe(
        FAL_MODEL,
        arguments={
            "prompt": full_prompt,
            "duration": float(os.getenv("SCENE_DURATION_SECONDS", "5")),
            "resolution": os.getenv("VIDEO_RESOLUTION", "480P"),
            "aspect_ratio": "9:16",
            "generate_audio": False,
            "enable_safety_checker": True,
            "prompt_expansion_mode": "balanced",
        },
    )
    video_url = (result.get("video") or {}).get("url")
    if not video_url:
        raise RuntimeError("fal.ai did not return a video URL.")
    with requests.get(video_url, stream=True, timeout=180) as response:
        response.raise_for_status()
        with output_path.open("wb") as target:
            for chunk in response.iter_content(chunk_size=1024 * 1024):
                if chunk:
                    target.write(chunk)


def run_ffmpeg(args: list[str]) -> None:
    result = subprocess.run(args, capture_output=True, text=True)
    if result.returncode != 0:
        details = (result.stderr or result.stdout)[-5000:]
        raise RuntimeError(f"FFmpeg failed:\n{details}")


def ffprobe_duration(path: Path) -> float:
    result = subprocess.run(
        [
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", str(path),
        ],
        capture_output=True, text=True, check=True,
    )
    return max(float(result.stdout.strip()), 1.0)


def srt_timestamp(seconds: float) -> str:
    milliseconds = int(max(seconds, 0) * 1000)
    hours, remainder = divmod(milliseconds, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    secs, millis = divmod(remainder, 1000)
    return f"{hours:02}:{minutes:02}:{secs:02},{millis:03}"


def subtitle_chunks(text: str, words_per_line: int = 5) -> list[str]:
    words = text.split()
    return [
        " ".join(words[index:index + words_per_line])
        for index in range(0, len(words), words_per_line)
    ] or [text]


def write_subtitles(text: str, audio_duration: float, path: Path) -> None:
    chunks = subtitle_chunks(text)
    weights = [max(len(chunk), 1) for chunk in chunks]
    total_weight = sum(weights)
    cursor = 0.0
    entries = []
    for index, (chunk, weight) in enumerate(zip(chunks, weights), start=1):
        start = cursor
        end = audio_duration if index == len(chunks) else cursor + audio_duration * weight / total_weight
        entries.append(
            f"{index}\n{srt_timestamp(start)} --> {srt_timestamp(end)}\n{chunk}\n"
        )
        cursor = end
    path.write_text("\n".join(entries), encoding="utf-8")


def render_video(scene_paths: list[Path], voice_path: Path, narration: str, output_path: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="telugu-facts-render-") as temp:
        temp_dir = Path(temp)
        normalized = []
        for index, scene_path in enumerate(scene_paths, start=1):
            normalized_path = temp_dir / f"normalized-{index}.mp4"
            run_ffmpeg([
                "ffmpeg", "-y", "-i", str(scene_path),
                "-vf",
                "scale=540:960:force_original_aspect_ratio=increase,"
                "crop=540:960,fps=30,setsar=1",
                "-an", "-c:v", "libx264", "-preset", "veryfast",
                "-crf", "24", "-pix_fmt", "yuv420p", str(normalized_path),
            ])
            normalized.append(normalized_path)

        concat_file = temp_dir / "concat.txt"
        concat_file.write_text(
            "".join(f"file '{path.as_posix()}'\n" for path in normalized),
            encoding="utf-8",
        )
        scenes_video = temp_dir / "scenes.mp4"
        run_ffmpeg([
            "ffmpeg", "-y", "-f", "concat", "-safe", "0",
            "-i", str(concat_file), "-c", "copy", str(scenes_video),
        ])

        duration = ffprobe_duration(voice_path)
        subtitles = temp_dir / "captions.srt"
        write_subtitles(narration, duration, subtitles)
        subtitle_filter = (
            f"subtitles={subtitles.as_posix()}:"
            "force_style='FontName=Noto Sans Telugu,FontSize=24,"
            "PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,"
            "BorderStyle=1,Outline=2,Shadow=1,Alignment=2,MarginV=70'"
        )
        output_path.parent.mkdir(parents=True, exist_ok=True)
        run_ffmpeg([
            "ffmpeg", "-y", "-i", str(scenes_video), "-i", str(voice_path),
            "-filter_complex",
            f"[0:v]tpad=stop_mode=clone:stop_duration=45,{subtitle_filter}[v]",
            "-map", "[v]", "-map", "1:a",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
            "-r", "30", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "128k",
            "-shortest", "-movflags", "+faststart", str(output_path),
        ])


def make_caption(idea: dict) -> str:
    hashtags = " ".join(idea.get("hashtags", []))
    source_lines = "\n".join(
        f"- {source['name']}: {source['url']}" for source in idea["sources"]
    )
    return (
        f"{idea['description']}\n\n"
        "ఈ వీడియోలో AI రూపొందించిన వాయిస్ మరియు విజువల్స్ ఉన్నాయి.\n\n"
        f"మూలాలు / Sources:\n{source_lines}\n\n"
        f"{hashtags} #AIgenerated"
    )


def youtube_publish(video_path: Path, idea: dict, caption: str) -> str:
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload

    client_id = required_env("GOOGLE_CLIENT_ID")
    client_secret = required_env("GOOGLE_CLIENT_SECRET")
    refresh_token = required_env("GOOGLE_REFRESH_TOKEN")
    scopes = ["https://www.googleapis.com/auth/youtube.upload"]
    credentials = Credentials(
        token=None,
        refresh_token=refresh_token,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=client_id,
        client_secret=client_secret,
        scopes=scopes,
    )
    credentials.refresh(Request())
    youtube = build("youtube", "v3", credentials=credentials, cache_discovery=False)

    privacy = os.getenv("YOUTUBE_PRIVACY_STATUS", "private").strip().lower()
    if privacy not in {"private", "unlisted", "public"}:
        privacy = "private"

    body = {
        "snippet": {
            "title": idea["title"][:100],
            "description": caption[:4900],
            "tags": ["Telugu Facts", "తెలుగు", "Science", "Interesting Facts", "AI"],
            "categoryId": "27",
            "defaultLanguage": "te",
        },
        "status": {
            "privacyStatus": privacy,
            "selfDeclaredMadeForKids": False,
        },
    }
    media = MediaFileUpload(
        str(video_path),
        mimetype="video/mp4",
        chunksize=8 * 1024 * 1024,
        resumable=True,
    )
    result = youtube.videos().insert(
        part="snippet,status",
        body=body,
        media_body=media,
    ).execute()
    video_id = result.get("id")
    if not video_id:
        raise RuntimeError("YouTube did not return a video ID.")
    return f"https://www.youtube.com/watch?v={video_id} ({privacy})"


def instagram_publish(video_path: Path, caption: str) -> str:
    import cloudinary
    import cloudinary.uploader

    cloudinary.config(secure=True)
    upload = cloudinary.uploader.upload(
        str(video_path),
        resource_type="video",
        folder="telugu-facts",
        use_filename=True,
        unique_filename=True,
    )
    video_url = upload.get("secure_url")
    if not video_url:
        raise RuntimeError("Cloudinary did not return a public video URL.")

    ig_user_id = required_env("INSTAGRAM_USER_ID")
    token = required_env("META_ACCESS_TOKEN")
    base = f"https://graph.facebook.com/{GRAPH_VERSION}"
    create = requests.post(
        f"{base}/{ig_user_id}/media",
        data={
            "media_type": "REELS",
            "video_url": video_url,
            "caption": caption[:2200],
            "share_to_feed": "true",
            "access_token": token,
        },
        timeout=60,
    )
    create.raise_for_status()
    container_id = create.json().get("id")
    if not container_id:
        raise RuntimeError("Instagram did not return a media container ID.")

    status_url = f"{base}/{container_id}"
    status = "IN_PROGRESS"
    for _ in range(36):
        check = requests.get(
            status_url,
            params={"fields": "status_code", "access_token": token},
            timeout=30,
        )
        check.raise_for_status()
        status = check.json().get("status_code", "IN_PROGRESS")
        if status == "FINISHED":
            break
        if status in {"ERROR", "EXPIRED"}:
            raise RuntimeError(f"Instagram media processing failed: {status}")
        time.sleep(10)
    else:
        raise RuntimeError("Instagram media processing timed out.")

    publish = requests.post(
        f"{base}/{ig_user_id}/media_publish",
        data={"creation_id": container_id, "access_token": token},
        timeout=60,
    )
    publish.raise_for_status()
    media_id = publish.json().get("id")
    if not media_id:
        raise RuntimeError("Instagram did not return a published media ID.")
    return f"Instagram media ID: {media_id}"


def publish_if_enabled(video_path: Path, idea: dict) -> list[str]:
    if not truthy(os.getenv("AUTO_PUBLISH", "false")):
        log.info("AUTO_PUBLISH is false. Video generated but not posted.")
        return ["Not posted: AUTO_PUBLISH is false (draft/test mode)."]

    caption = make_caption(idea)
    results = []

    youtube_ready = all(os.getenv(k) for k in (
        "GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "GOOGLE_REFRESH_TOKEN"
    ))
    if youtube_ready:
        try:
            result = youtube_publish(video_path, idea, caption)
            log.info("YouTube publish completed: %s", result)
            results.append(f"YouTube: {result}")
        except Exception as exc:
            log.exception("YouTube publishing failed.")
            results.append(f"YouTube failed: {exc}")
    else:
        results.append("YouTube skipped: OAuth secrets are not configured.")

    instagram_ready = all(os.getenv(k) for k in (
        "CLOUDINARY_URL", "META_ACCESS_TOKEN", "INSTAGRAM_USER_ID"
    ))
    if instagram_ready:
        try:
            result = instagram_publish(video_path, caption)
            log.info("Instagram publish completed: %s", result)
            results.append(f"Instagram: {result}")
        except Exception as exc:
            log.exception("Instagram publishing failed.")
            results.append(f"Instagram failed: {exc}")
    else:
        results.append("Instagram skipped: Cloudinary or Meta secrets are not configured.")

    return results


def create_video(history: list[str]) -> tuple[str, dict]:
    idea = generate_idea(history)
    day = datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d")
    filename = f"{day}-{slugify(idea['topic'])}-{int(time.time())}.mp4"
    output_path = OUTPUT_DIR / day / filename

    with tempfile.TemporaryDirectory(prefix="telugu-facts-") as temp:
        temp_dir = Path(temp)
        scene_paths = []
        for index, scene in enumerate(idea["scenes"], start=1):
            scene_path = temp_dir / f"scene-{index}.mp4"
            log.info("Generating scene %s/3 for topic: %s", index, idea["topic"])
            generate_scene(scene["visual_prompt"], scene_path)
            scene_paths.append(scene_path)

        voice_path = temp_dir / "telugu-voice.wav"
        log.info("Generating Telugu narration.")
        generate_voice(idea["narration"], voice_path)
        log.info("Rendering final vertical video.")
        render_video(scene_paths, voice_path, idea["narration"], output_path)

    publication = publish_if_enabled(output_path, idea)
    metadata = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "topic": idea["topic"],
        "title": idea["title"],
        "narration": idea["narration"],
        "sources": idea["sources"],
        "video_file": str(output_path.relative_to(ROOT)),
        "publication": publication,
    }
    meta_path = output_path.with_suffix(".json")
    meta_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
    log.info("Video ready: %s", output_path)
    for item in publication:
        log.info("%s", item)
    return idea["topic"], metadata


def main() -> None:
    required_env("SARVAM_API_KEY")
    required_env("FAL_KEY")
    count = int(os.getenv("VIDEO_COUNT", "1"))
    count = max(1, min(count, 3))
    history = load_history()
    made = []

    for number in range(1, count + 1):
        log.info("Starting video %s of %s.", number, count)
        topic, metadata = create_video(history)
        history.append(topic)
        save_history(history)
        made.append(metadata)

    summary = OUTPUT_DIR / "latest-run.json"
    summary.parent.mkdir(parents=True, exist_ok=True)
    summary.write_text(json.dumps(made, ensure_ascii=False, indent=2), encoding="utf-8")
    log.info("Finished. Generated %s video(s).", len(made))


if __name__ == "__main__":
    main()
