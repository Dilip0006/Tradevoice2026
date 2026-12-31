# Tradevoice2026

## 3D video visuals

Business videos use a headless Blender renderer to create eight original procedural 3D scenes. Scenes use Principled BSDF PBR materials, metallic and glossy surfaces for Cycles reflections, cinematic area/spot lighting, subtle volumetric haze, and depth of field. Telugu information overlays are composed on top of the 3D renders. The GitHub Actions workflow installs Blender automatically.


## Story-led Telugu narration

Business scripts now require a stronger story arc: an opening hook, the backstory behind the problem, how the money/process works, practical loopholes and hidden costs, a believable failure scenario, and a low-cost test. The script must explain when an idea may not work instead of promising success.

### Optional ElevenLabs voice

Add these GitHub Actions repository secrets to use ElevenLabs:
- `ELEVENLABS_API_KEY`
- `ELEVENLABS_VOICE_ID`

The generator uses the ElevenLabs multilingual model when both are present. If they are missing or the service fails, it falls back to the free Telugu neural voice. The channel's voice provider is recorded in the video metadata.

See [EDITORIAL_PLAYBOOK.md](video-factory/EDITORIAL_PLAYBOOK.md) for the intended Business, Jobs, Personal Finance, Stock Market, and Gold/Economy editorial standards. The current automated generator is still business-idea focused; the other pillars need dedicated live-source collectors and validation before current jobs or market updates can be published automatically.
