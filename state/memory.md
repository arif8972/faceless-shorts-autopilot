# Project memory (read at the start of every session; keep it current)

Public repo: never put the owner's email address, phone number, tokens or secrets here.
Times are IST (Asia/Kolkata).

## Owner's standing instructions
- Use only free tiers plus the owner's existing Claude Pro. Never buy, upgrade, enable billing or add paid APIs or credits without explicit approval. Pause safely when a free quota runs out. Stay inside Zapier Free (100 tasks a month; MCP calls count as tasks from 2027-01-05).
- Everything must run in the cloud with the owner's PC off. No local dependency.
- Never post the same video twice. Never report a failed upload as successful. Verify before claiming anything is done.
- Never reply to, like, delete or edit posts or comments. Never change account or channel settings without the owner's approval.
- Keep token use low: use deterministic scripts and compact API calls.
- Report in IST. Email the owner after every publish or unrecoverable failure, send an end-of-day summary, and send weekly and monthly growth reports. The address is in the scheduled-task prompt, not here.
- WhatsApp notifications are disabled (Meta rejected sends from the connected number; the owner switched to Gmail on 6 Dec 2026).
- Two videos a day: owner request, 6 Dec 2026, 4:56 AM.

## Channel and accounts
- Brand "WonderToon AI": 15-25 s animated "What happens when / if..." body-science Shorts for US and India.
- YouTube "Mind Shadows" (UCcalQfueS_fEg7jTnK4-F_g). Its description and keywords are still true-crime and horror, a mismatch; the owner was asked on 6 Dec whether to rebrand.
- Instagram Business wondertoonai_world (17841454368213049). Facebook Page WonderToon AI (1355663054306856).
- Connectors: Zapier MCP (YouTube, Instagram for Business, Facebook Pages), Gmail (Claude connector), GitHub.

## System (what exists, so nothing is rebuilt)
- Render: `.github/workflows/render.yml`. A push to queue/*.json triggers Piper TTS, a Pillow cartoon, FFmpeg, then 14 QA checks, then a GitHub Release (public video URL).
- Publish: daily scheduled Claude runs follow CLAUDE.md. `pipeline/publish_state.py` is the duplicate guard (state/published.json).
- Email: `publish_state.py notices` and `notified` handle per-platform emails; `pipeline/daily_summary.py` handles the end-of-day email.
- Growth Intelligence Agent: `pipeline/growth.py`. Data in state/perf.json, state/experiments.json and state/growth-insights.md; enforced by check_spec.py.
- Sync: `.github/workflows/sync-state.yml` copies queue/ and state/ from claude/* branches to main.
- Schedule (IST): publish + research runs at 7:47 AM and 6:47 PM; daily summary at 11:41 PM.
- Facebook is dropped on 2027-01-05. From then Instagram is capped at 1 post a day, the other daily video goes to YouTube only, and stats calls are reduced (Zapier budget).

## Completed (verified)
- 4 Dec, 12:13 AM (5 Dec IST): "Crack Your Knuckles" on YouTube (qw0KpHuzWnE) and Instagram. Made before the pipeline.
- 5 Dec, 10:39 PM: "Hold In A Sneeze" on YouTube (cxN9AaORFUQ) and Instagram. Made before the pipeline.
- 6 Dec, early: cloud render verified twice (stay-awake 14 s, delhi-smog 17.3 s, all QA passed). Repo made public by the owner.
- 6 Dec, 3:57-4:00 AM: stay-awake published on YouTube 8_PhSlbJiiY, Instagram 17930765085440313 (reel DglWeIEIUbm) and Facebook 1177713871419778.
- 6 Dec, 4:12 AM: delhi-smog published on YouTube ryGZ93pUuJ8.
- 6 Dec, 4:47 AM: Gmail notification test email delivered (with attachment).
- 6 Dec, 4:54 AM: Growth agent built and tested; test weekly report email delivered.

## Errors and fixes (do not repeat)
- Instagram "Video is still processing": wait 3 min, check the media list, retry once.
- delhi-smog Instagram hit "still processing" twice (6 Dec 4:5x and 7:48 AM); both times the 3-min wait + one retry worked. Expect it on every Reel.
- A YouTube "Deleted video" SpE2gkWFVoc appeared around 4:06 AM on 6 Dec. Unexplained; the owner was told.
- WhatsApp Business send failed ("Object ... does not exist or missing permissions"); integration disabled.
- Gmail attachments must be files under /home/claude (not /tmp); notices put them in .notify/.
- `gh release download` is blocked (GraphQL), so use the REST assets API. Hugging Face downloads are blocked in the sandbox but fine in Actions.

## Pending
- 11 Dec evening run: sugar-hyper-myth on all 3 (YT hDQN-8yBDRA, IG 18140383993668923 after still-processing wait + 1 retry, FB 1861702004873737). Next run 12 Dec morning: 2026-12-11-b-winter-rem-sleep (rendered, release ready) YouTube, Instagram, Facebook.
- Queued 2026-12-12-a-shiver-workout (question hook, body-habit, experiment pace-1 0.88, PMID 24506871 verified); rendered OK 11 Dec 6:55 PM, release ready. Queue still one slot behind.
- Zapier usage.json at 86 for Dec after this run (~6 calls per run). Switch Instagram/Facebook to meta_fallback.sh at 95+ (likely from the 12 Dec evening run).
- Newest YouTube videos start slower (blink 552 at 24 h, cold-nose 250 at 11 h vs ~1,000 before). Watch it.
- On a YouTube upload timeout, check playlistItems (uploads playlist UUcalQfueS_fEg7jTnK4-F_g, maxResults 4) before retrying.
- Zapier raw GET action key is `_zap_raw_request` (tool_name *_make_api_get_request), not make_api_get_request.
- Outside uploads (not this pipeline) on YouTube: true-crime Shorts TaXZVtwNrB4, aWTqgvAuMIs and a deleted rvvLx2jXQNk (7-8 Dec); Instagram Reels 18094531076260637, 18027732755717767, 17968776780237375, 18133134400857655 (8 Dec 7:36 PM), 18080777093749354 and 17930416770442774 (9 Dec 6:32 AM), 17973331332248091 (10 Dec 12:51 AM), 17918086239478067 and 18022069490746953 (10 Dec 7:31 and 8:08 PM). Exclude these from stats.
- Gmail connector works again (10 Dec 7 PM): all 22 backlog notices sent; queue empty.
- Verify PubMed IDs with the PubMed connector before putting them in a spec (guessed IDs were wrong on 10 Dec).
- Owner decisions: channel rebrand; the 2-per-day plan after 2027-01-05; who is posting the outside Reels.
