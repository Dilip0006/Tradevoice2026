# Telugu AI Video Factory

An automated pipeline that creates three Telugu fact videos per day and can publish them to YouTube Shorts and Instagram Reels.

The project lives in the video-factory folder of the Dilip0006/Tradevoice2026 repository. It does not modify the repository's other projects.

## What it does

1. Sarvam-105B creates a short Telugu script, title, description, three scene prompts, and source links.
2. The pipeline checks that at least one source URL is reachable and belongs to a reputable or institutional domain.
3. fal.ai H3 Max Turbo creates three 5-second vertical AI scenes.
4. Sarvam Bulbul v3 creates Telugu narration.
5. FFmpeg joins the scenes, adds Telugu subtitles, and exports a vertical MP4.
6. YouTube and Instagram publishing run only when publishing is explicitly enabled and the matching account credentials are configured.
7. The run uploads the MP4 and JSON metadata as a GitHub Actions artifact. Topic history is committed to avoid repeating recent subjects.

The source-link check is a basic reachability/domain check, not a full editorial fact-check. Review facts and source pages before enabling public posting.

## Schedule

GitHub Actions is scheduled for 9:15 AM, 2:15 PM, and 7:15 PM Asia/Kolkata time. Each scheduled run creates one video, for three videos per day.

You can also open Actions → Telugu AI Video Factory → Run workflow and select 1, 2, or 3 videos.

## 1. Create API keys

### Sarvam (Telugu script + voice)

- Create an API key from the Sarvam dashboard: https://dashboard.sarvam.ai/
- One Sarvam key is used for both text generation and Telugu speech.
- Default voice is shubh (Bulbul v3). You can change it later to ratan or another supported Telugu speaker.

### fal.ai (AI video scenes)

- Create an API key: https://fal.ai/dashboard/keys
- The configured model is minimax/h3-max-turbo/text-to-video.
- Each video uses three 5-second scenes at 480p. Video generation is metered by generated seconds.

## 2. Add GitHub Actions secrets

Open the repository on GitHub:

**Settings → Secrets and variables → Actions → New repository secret**

Required secrets:

| Secret name | Purpose |
|---|---|
| SARVAM_API_KEY | Telugu LLM and voice |
| FAL_KEY | AI video scenes |

Optional YouTube secrets:

| Secret name | Purpose |
|---|---|
| GOOGLE_CLIENT_ID | Google OAuth client ID |
| GOOGLE_CLIENT_SECRET | Google OAuth client secret |
| GOOGLE_REFRESH_TOKEN | OAuth refresh token with YouTube upload permission |

Optional Instagram secrets:

| Secret name | Purpose |
|---|---|
| META_ACCESS_TOKEN | Meta access token with Instagram publishing permission |
| INSTAGRAM_USER_ID | Instagram professional account ID |
| CLOUDINARY_URL | Cloudinary credentials; hosts the video at a public HTTPS URL while Instagram imports it |

Never put API keys, access tokens, OAuth secrets, or .env files in source code or commit them to Git.

## 3. Add repository variables

Open **Settings → Secrets and variables → Actions → Variables** and add:

| Variable | Initial value | Meaning |
|---|---|---|
| AUTO_PUBLISH | false | Creates videos without posting |
| YOUTUBE_PRIVACY_STATUS | private | YouTube visibility: private, unlisted, or public |
| META_GRAPH_VERSION | v27.0 | Meta Graph API version |

**First test:** keep AUTO_PUBLISH=false. Run the workflow manually, download the artifact, and listen/watch to verify the Telugu pronunciation, visuals, subtitles, and facts.

**Enable publishing only after testing:** set AUTO_PUBLISH=true. Set YOUTUBE_PRIVACY_STATUS=public only when you are ready for videos to appear publicly. Instagram publishing will happen when its three optional secrets are configured.

## YouTube setup

1. Open https://console.cloud.google.com/ and create or select a Google Cloud project.
2. Enable YouTube Data API v3.
3. Configure the OAuth consent screen and create an OAuth client.
4. Authorize the channel with the https://www.googleapis.com/auth/youtube.upload scope and obtain a refresh token.
5. Store the client ID, client secret, and refresh token as the three YouTube repository secrets above.

Some new or unverified API projects may be subject to YouTube upload restrictions or audit requirements. Start with private uploads.

## Instagram setup

1. Convert the Instagram account to a Professional (Creator or Business) account.
2. Link it to a Facebook Page.
3. Create a Meta developer app and enable Instagram Graph API / content publishing.
4. Obtain a token with the permissions needed to publish content, including instagram_content_publish and the required Page/Instagram account access.
5. Add the token and Instagram professional account ID as repository secrets.
6. Create a Cloudinary account and set its CLOUDINARY_URL as a repository secret. Instagram must be able to fetch the video from a public HTTPS URL.

Meta permissions, app review, account eligibility, token expiry, and publishing limits still apply. A consumer/personal Instagram account cannot use this publishing integration.

## Local test on Windows

1. Install Python 3.11 and FFmpeg.
2. Copy .env.example to .env and fill only the two required API keys.
3. In PowerShell, run:

    cd video-factory
    python -m venv .venv
    .venv\Scripts\Activate.ps1
    pip install -r requirements.txt
    python main.py

Local runs also default to no publishing.

## Estimated variable cost

The configured video model currently lists US$0.025 per generated second at 480p. One finished video uses 3 × 5-second scenes:

- One video: about US$0.375 in video generation.
- Three videos per day: about US$1.125 per day.
- 30 days: about US$33.75 per month (video generation only).

Sarvam speech is separately billed per 1,000 characters; the current public pay-as-you-go rate for Bulbul v3 is ₹3 per 1,000 characters before GST. LLM usage, retries, storage, and any platform charges are additional. Rates can change; check provider dashboards before production.

GitHub Actions standard runners are free for public repositories, subject to GitHub's usage and policy limits.

## Notes

- Videos are 9:16, 540 × 960 output, with original AI voice and subtitles.
- AI scenes are generated without their own soundtrack; the generated Telugu voice is added separately.
- No unlicensed background music is included.
- An AI-content disclosure is added to captions/descriptions.
- Topic URLs are checked for reachability and trusted domains. This does not replace human review.
- Never rely on automated output as the sole source for medical, financial, legal, or safety advice.
