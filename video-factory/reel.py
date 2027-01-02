"""30-second Telugu business Reel: Gemini script -> voice -> captions -> Instagram."""
import asyncio, json, os, subprocess, tempfile, time
from pathlib import Path

import requests

from content_moderation import moderate_content

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "output" / "reels"
HISTORY = ROOT / "state" / "reels.json"
COLORS = ["0x1B1035", "0x06302B", "0x2A0F12", "0x0B1F3A", "0x2B1E05"]

PROMPT = """You write Instagram Reel scripts for Telugu speakers aged 18-35 in India.
Topic area: small business, entrepreneurship, money management, earning skills.
Language: natural spoken Telangana Telugu in Telugu script. Common English words are fine.
Rules: no guaranteed or invented income figures, no investment tips, no government scheme
claims, original content, practical advice a beginner can try.
Structure: exactly 5 scenes. Scene 1 is a strong hook question. Scenes 2-4 give one concrete
step each. Scene 5 asks viewers to follow. Each "say" is 10-18 words. Each "screen" is 2-5 words.
Do not repeat these earlier topics: {done}
Return only JSON: {{"topic": "...", "caption": "... with 5 hashtags",
"scenes": [{{"screen": "...", "say": "..."}}]}}"""


def run(*args):
    subprocess.run([str(a) for a in args], check=True)


def write_script(done):
    model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    body = {"contents": [{"parts": [{"text": PROMPT.format(done=done[-60:])}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.9}}
    for attempt in range(4):
        try:
            r = requests.post(url, json=body, timeout=120,
                              headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]})
            r.raise_for_status()
            data = json.loads(r.json()["candidates"][0]["content"]["parts"][0]["text"])
            assert len(data["scenes"]) == 5 and data["topic"] and data["caption"]
            assert all(s["screen"] and s["say"] for s in data["scenes"])
            return data
        except Exception as exc:
            print("Script attempt failed:", exc)
            time.sleep(10 * (attempt + 1))
    raise RuntimeError("Gemini did not return a valid script.")


async def speak(text, path):
    import edge_tts
    await edge_tts.Communicate(text, "te-IN-MohanNeural", rate="+5%").save(str(path))


def seconds(path):
    return float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries",
                 "format=duration", "-of", "csv=p=0", str(path)]))


def ass_file(path, screen, say, length):
    clean = lambda t: t.replace("{", "").replace("}", "").replace("\n", " ")
    end = f"0:00:{length:05.2f}"
    path.write_text(f"""[Script Info]
ScriptType: v4.00+
PlayResX: 720
PlayResY: 1280
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, BackColour, Bold, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Big,Noto Sans Telugu,86,&H0000E5FF,&H00000000,&H00000000,1,1,4,2,8,50,50,280,1
Style: Sub,Noto Sans Telugu,46,&H00FFFFFF,&H00000000,&H00000000,0,1,3,1,2,60,60,300,1

[Events]
Format: Layer, Start, End, Style, Text
Dialogue: 0,0:00:00.00,{end},Big,{{\\fad(150,0)\\fscx80\\fscy80\\t(0,200,\\fscx100\\fscy100)}}{clean(screen)}
Dialogue: 0,0:00:00.00,{end},Sub,{clean(say)}
""", encoding="utf-8")


def render(scenes, voices, output):
    with tempfile.TemporaryDirectory() as tmp:
        tmp, clips = Path(tmp), []
        for i, (scene, voice) in enumerate(zip(scenes, voices)):
            length = seconds(voice) + 0.25
            subs, clip = tmp / f"{i}.ass", tmp / f"{i}.mp4"
            ass_file(subs, scene["screen"], scene["say"], length)
            run("ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                f"color=c={COLORS[i]}:s=720x1280:r=30", "-i", voice,
                "-vf", f"ass={subs}", "-af", "apad", "-t", f"{length:.2f}",
                "-c:v", "libx264", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-ar", "44100", "-ac", "2", clip)
            clips.append(clip)
        listing = tmp / "list.txt"
        listing.write_text("".join(f"file '{c}'\n" for c in clips))
        run("ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", listing,
            "-c", "copy", "-movflags", "+faststart", output)


def post_instagram(video, caption):
    import cloudinary.uploader
    url = cloudinary.uploader.upload(str(video), resource_type="video", folder="reels")["secure_url"]
    base = f"https://graph.facebook.com/{os.getenv('META_GRAPH_VERSION') or 'v27.0'}"
    user, token = os.environ["INSTAGRAM_USER_ID"], os.environ["META_ACCESS_TOKEN"]

    def call(method, path, **params):
        r = requests.request(method, f"{base}/{path}",
                             params={**params, "access_token": token} if method == "GET" else None,
                             data={**params, "access_token": token} if method == "POST" else None,
                             timeout=60)
        if not r.ok:
            raise RuntimeError(f"Instagram error {r.status_code}: {r.text}")
        return r.json()

    box = call("POST", f"{user}/media", media_type="REELS", video_url=url, caption=caption[:2200])["id"]
    for _ in range(40):
        status = call("GET", box, fields="status_code").get("status_code")
        if status == "FINISHED":
            return call("POST", f"{user}/media_publish", creation_id=box)["id"]
        if status in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram processing failed: {status}")
        time.sleep(10)
    raise RuntimeError("Instagram processing timed out.")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    HISTORY.parent.mkdir(parents=True, exist_ok=True)
    done = json.loads(HISTORY.read_text(encoding="utf-8")) if HISTORY.exists() else []
    data = write_script(done)
    moderation = moderate_content(data.get("topic"), data.get("caption"), *[scene.get("say", "") for scene in data.get("scenes", [])], *[scene.get("screen", "") for scene in data.get("scenes", [])])
    print("Content moderation:", moderation["status"])
    data["content_moderation"] = moderation
    (OUT / "script.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    voices = []
    for i, scene in enumerate(data["scenes"]):
        voices.append(OUT / f"voice{i}.mp3")
        asyncio.run(speak(scene["say"], voices[-1]))
    video = OUT / "reel.mp4"
    render(data["scenes"], voices, video)
    print(f"Video ready: {seconds(video):.1f}s")
    if os.getenv("AUTO_PUBLISH_REELS", "").lower() == "true":
        print("Posted to Instagram:", post_instagram(video, data["caption"]))
    else:
        print("Reel saved as draft; AUTO_PUBLISH_REELS is not true.")
    HISTORY.write_text(json.dumps(done + [data["topic"]], ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
