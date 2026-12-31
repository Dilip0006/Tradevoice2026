# Telugu AI Video Factory — Free-first edition

This is the free-first version of the Telugu facts video generator.

## What changes to keep it free

- Gemini API Free Tier: Telugu scripts, titles and descriptions. Use a Google AI Studio key on the Free Tier. Do not link billing. The free quota is limited and may differ by account/model.
- Edge TTS: online Telugu neural voice through the community Python package edge-tts. It needs no API key, but it is not a guaranteed unlimited production API; service availability and terms can change.
- Wikimedia Commons: finds images and accepts only public-domain, CC0, CC BY and CC BY-SA licences. Each image's author, licence and file-page URL are retained for attribution.
- FFmpeg: applies slow zoom/pan animation, Telugu subtitles and voice, then creates a vertical MP4.
- GitHub Actions: scheduled runs use standard runners in this public repository, which GitHub currently lists as free.

**Important trade-off:** a fully AI-generated moving-scene service is not dependably free for three videos every day. This free-first version uses open-licensed photographs animated with camera motion instead of text-to-video AI scenes. It removes the paid fal.ai and Sarvam API dependencies.

## Output

Three daily runs at 9:15 AM, 2:15 PM and 7:15 PM Asia/Kolkata. Each run generates one Telugu short video, then uploads the MP4 and metadata as a GitHub Actions artifact.

Each video contains:
1. An AI-generated Telugu fact script and title.
2. Three open-licensed documentary images.
3. Telugu AI narration.
4. Animated zoom/pan, Telugu subtitles, source links and image credits.
5. A 9:16 vertical MP4.

The source checker verifies trusted domains and link availability; it does not fully fact-check whether the cited page proves the generated claim. Review before posting.

## 1. Get a free Gemini key

1. Open https://aistudio.google.com/apikey
2. Sign in and create an API key.
3. Use the Free Tier project/model option.
4. Do not attach a billing account or upgrade the project if you want no API charges.
5. Check that the model is available under your account's free quota.

The configured model is gemini-3.5-flash-lite. Google documents a Free Tier with no-cost input/output tokens for eligible models. Limits depend on model and project. Google may use Free Tier prompts and responses to improve its products, so do not send personal or confidential information.

## 2. Add one GitHub secret

Open:
https://github.com/Dilip0006/Tradevoice2026/settings/secrets/actions

Add:

| Secret name | Value |
|---|---|
| GEMINI_API_KEY | Your Google AI Studio API key |

That is the only required key for video creation. Do not add Sarvam or fal.ai keys.

## 3. Run your first test video

Open:
https://github.com/Dilip0006/Tradevoice2026/actions/workflows/telugu-ai-video-factory.yml

Then:
1. Click Run workflow.
2. Select one video.
3. Click Run workflow to start.
4. Wait for the run to finish.
5. Open the completed run and download the MP4 in Artifacts.

Keep AUTO_PUBLISH=false for the first test. It creates a draft and does not upload it to social media.

## 4. Optional social publishing

After reviewing the first output, social publishing can be connected.

YouTube secrets:
- GOOGLE_CLIENT_ID
- GOOGLE_CLIENT_SECRET
- GOOGLE_REFRESH_TOKEN

Instagram secrets:
- META_ACCESS_TOKEN
- INSTAGRAM_USER_ID
- CLOUDINARY_URL

YouTube and Meta access have API quotas, account eligibility, token and app-review requirements. Cloudinary has its own free-plan limits. This code does not itself charge for publishing, but these external free allowances are not unlimited.

To turn publishing on, create the required account credentials and set repository variable AUTO_PUBLISH=true. Keep YOUTUBE_PRIVACY_STATUS=private until you deliberately change it to public.

## Local Windows test

Install Python 3.11 and FFmpeg, copy .env.example to .env, add GEMINI_API_KEY, then run from PowerShell:

    cd video-factory
    python -m venv .venv
    .venv\Scripts\Activate.ps1
    pip install -r requirements.txt
    python free_main.py

## Limits and licensing

- Free does not mean unlimited. Gemini has account/project/model quotas.
- Edge TTS is an online community integration without a guaranteed service level. Confirm current terms and suitability before using outputs commercially or monetizing a channel.
- Wikimedia licences vary by file. The script filters common CC0, CC BY, CC BY-SA and public-domain labels and saves attribution fields. Verify the file page/licence before commercial use.
- Public GitHub repositories expose source code. API keys must go in Actions Secrets, never in source files.
- YouTube and Meta publishing follow their own API limits and platform policies.
- Avoid repetitive mass-produced low-value videos; add original commentary and review every factual claim.
