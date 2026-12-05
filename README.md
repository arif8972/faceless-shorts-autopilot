# faceless-shorts-autopilot

Free, cloud-only pipeline for the WonderToon AI Shorts.

1. **Plan** (Claude scheduled task, daily): researches trends, writes a spec to `queue/<date>-<slug>.json`, checks `state/topic-history.md` so topics never repeat.
2. **Render** (GitHub Actions, `render.yml`): Piper voice, 2D animated character, word-timed captions, FFmpeg encode, then `pipeline/qa.py`. A video that passes QA becomes a GitHub Release named by its id.
3. **Publish** (Claude scheduled task through Zapier): uploads the release to YouTube, Instagram and Facebook and records each platform in `state/published.json` before moving on, so nothing is posted twice.

Run locally: `FAKE_TTS=1 python pipeline/render.py queue/<spec>.json --out out/x && python pipeline/qa.py out/x`

Spec format: see `queue/2026-12-06-stay-awake.json`.
