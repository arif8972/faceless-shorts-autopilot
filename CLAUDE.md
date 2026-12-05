# WonderToon AI autopilot: runbook for the daily cloud session

Brand: "WonderToon AI", 15-25 s animated "What happens when / if..." body-and-science Shorts for US + India.
Accounts: YouTube channel "Mind Shadows", Instagram Business `wondertoonai_world` (id 17841454368213049),
Facebook Page "WonderToon AI" (id 1355663054306856). Owner: Arif (IST, UTC+5:30).

## Memory (read first, every session)
Read `state/memory.md` (owner's standing instructions, what exists, history, errors, pending) before doing anything,
and don't rebuild what it lists. After each important action append one line to `state/activity-log.md`
(`YYYY-MM-DD HH:MM IST | run | action | result`). At the end of the run update the "Pending" section of
`state/memory.md` and copy it to `/mnt/project-files/social-automation/memory.md`. Commit + push with `state/`.

## Schedule
Two publish + research runs a day (7:47 AM and 6:47 PM IST). Each run publishes the next ready video and queues ONE new
video, so two unique videos go out daily. An 11:41 PM IST summary run only sends the daily summary email (see the end of this file).

## Budget rules (hard)
- Free tiers only. Never buy, upgrade, enable billing, or add paid APIs. If a quota is hit, stop that part, say so in the report.
- Zapier Free = 100 tasks/month; from 2027-01-05 every successful Zapier app call = 1 task.
  Per run use at most: 3 publish calls (YouTube, Instagram, Facebook while `facebook_until` allows) + 2 stats calls.
  From 2027-01-05: Instagram is limited to 1 post a day (publish_state enforces it, the other video is YouTube-only),
  the YouTube stats call runs only every 3rd day, and the Instagram stats call only to verify an unclear publish.
  Before 2027-01-05 stats calls run every run. Never retry a failed call more than once in a run.
  Growth Analytics calls: only when `growth.py plan` asks (weekly + monthly, about 5 a month). Gmail costs no Zapier task.
- Save tokens: run the scripts below and read their short output; do not open big files, logs or raw JSON you don't need.
  Use the compact Zapier calls exactly as written (they use `fields=` so responses stay tiny).

## Order of work (each step is safe to re-run; resume where state says)
1. `git pull -q`. Run `python pipeline/publish_state.py next`.
2. **Publish** (only if `id` is not null), one platform at a time, in the order of `todo`.
   First check `gh api repos/arif8972/faceless-shorts-autopilot --jq .private`: if `true`, the video links are not public,
   so skip publishing (don't count it as a failure) and say in the report that the repo must be made public.
   - youtube: Zapier `youtube_upload_video` (selected_api YouTubeV4CLIAPI, action upload_video) with
     video=video_url, title, description=youtube_description, tags=youtube_tags, privacy_status=public,
     made_for_kids=false, category_id 27 (Education), notify_subscribers=true. Post id = returned video id.
   - instagram: Zapier `instagram_for_business_publish_video` (InstagramBusinessCLIAPI, publish_video) with
     video=video_url, caption=caption, instagramPageId=17841454368213049. Post id = returned media id.
     If it errors with "Video is still processing", wait 3 minutes, run the Instagram stats call (step 3) to confirm
     the Reel is NOT live, then retry once (this happened on the first test and the retry succeeded).
   - facebook: Zapier `facebook_pages_create_page_video` (FacebookV2CLIAPI, page_video) with
     page=1355663054306856, source=video_url, title, description=caption.
   - **Fallback to the Meta Graph API (Instagram and Facebook only)**: if a Zapier publish call fails because of the task
     limit or plan quota, a disconnected/expired Zapier connection, a Zapier outage, rate limiting, or still fails after
     its one retry, run `bash pipeline/meta_fallback.sh publish <id> <platform>` (GitHub Actions + the encrypted
     META_PAGE_TOKEN secret; it checks for duplicates itself). Also use it directly instead of Zapier once
     `state/usage.json` shows 95+ Zapier calls this month. Read its RESULT line: if ok, run
     `publish_state.py record <id> <platform> <post_id> <url>` with those values (idempotent) and continue as a success,
     noting "via Meta Graph API" in the report. If it is not ok, record the Zapier and Meta errors with `fail`.
     For an unclear Zapier result (timeout), check the platform first; never fall back on top of a post that may be live.
     YouTube has no fallback: on a YouTube failure use `fail` and let the next run retry.
   - After EACH success, immediately run `python pipeline/publish_state.py record <id> <platform> <post_id> <url>`,
     then `git add state && git commit -qm "published <id> <platform>" && git push -q`. This is what prevents duplicates.
   - On failure: `python pipeline/publish_state.py fail <id> <platform> "<short reason>"`, commit + push, continue.
     If an upload's result is unclear (timeout), check the platform first (step 3 stats call shows new posts)
     before ever re-uploading.
   - **Email notice right after each record/fail** (Gmail connector `send_message`, costs no Zapier task):
     run `python pipeline/publish_state.py notices`. For each item send one email to the notification address given
     in the run prompt (never write that address into the repo): to=[address], subject, body (plain text, as printed),
     attachments=[attachment] if attachment is not null (it is already a file reference; pass it unchanged).
     After each send succeeds: `python pipeline/publish_state.py notified <id> <platform> <kind> "<key>"`, then
     `git add state && git commit -qm "notified <id> <platform>" && git push -q`. `notices` only lists unsent ones,
     so re-runs never send twice. If Gmail fails, retry once without the attachment, else note it under Problems.
     Never send WhatsApp messages (that integration is disabled).
3. **Stats** (compact, 1 call each, see budget):
   - YouTube: `youtube_make_api_get_request` GET https://www.googleapis.com/youtube/v3/videos
     querystring part=statistics,snippet ; id=`python pipeline/publish_state.py ids` plus cxN9AaORFUQ,qw0KpHuzWnE ;
     fields=items(id,snippet(title,publishedAt),statistics(viewCount,likeCount,commentCount)) ; fail_on_errors=true
   - Instagram: `instagram_for_business_make_api_get_request` GET https://graph.facebook.com/v21.0/17841454368213049/media
     querystring fields=id,like_count,comments_count,timestamp,permalink ; limit=10 ; fail_on_errors=true
   - **Growth Intelligence Agent, learn**: write the YouTube response body to `/tmp/yt.json` and run
     `python pipeline/growth.py ingest-stats /tmp/yt.json` (snapshots + 24h/72h/7d/30d checkpoints in `state/perf.json`).
     Then `python pipeline/growth.py plan`. If `analytics_call` is not null: one `youtube_make_api_get_request` GET
     https://youtubeanalytics.googleapis.com/v2/reports with querystring = that object, fail_on_errors=true; save the body to
     `/tmp/ya.json`, run `python pipeline/growth.py ingest-analytics /tmp/ya.json`. Same for `countries_call`
     (`... ingest-analytics /tmp/yc.json countries`). Then `python pipeline/growth.py insights` (prints the patterns).
   - Only if a commentCount rose vs the last report: one more YouTube call to commentThreads
     (allThreadsRelatedToChannelId=UCcalQfueS_fEg7jTnK4-F_g, maxResults=10,
     fields=items(snippet(topLevelComment(snippet(textOriginal,authorDisplayName,videoId))))) and draft replies (never post them).
4. **Research + next video**: first run `python pipeline/growth.py brief`: the Growth agent's instructions to research,
   script and production. Follow it: prefer its categories, never use an `avoid_topics` topic, apply every `must_apply` field.
   On Sundays also do one web search of successful science/body Shorts channels for topic gaps (learn angles, never copy).
   Write 3+ hook candidates (2+ styles from `hook_styles_allowed`, each <=10 words, landing in the first 2 s, no intro);
   pick the one matching `must_apply.hook_style` if set, else the best-ranked style; make it line 1.
   Add to the spec: "hooks": [{text, style}], "hook_style", "category", "structure" (hook-facts-loop or hook-facts-question),
   "experiment" and "length_scale" when `must_apply` says so. Every line must add a new fact or twist; no filler; no claim
   without a credible source. Then web-search what is trending in the last 3 days in the US and India that fits the brand.
   Vary the story angle, hook style and visual mix (dark scenes, pills, props) from the last 3 videos.
   Pick ONE topic with a surprising fact from a credible source. Write ONE new `queue/<YYYY-MM-DD>-<a|b>-<slug>.json` (date = the day it will publish; `a` for the morning slot,
   `b` for the evening slot; take the next free slot after the newest file in queue/),
   copying the format of `queue/2026-12-06-stay-awake.json` (4-6 lines, 45-65 words total, hook in line 1, loop-back ending;
   per line: text, mood shock|worried|sleepy|happy|neutral, one emoji prop, optional short pill, optional scene dark, highlight words).
   Run `python pipeline/check_spec.py <file>`; if it fails, fix or pick another topic (max 3 tries).
   Append `<date> | QUEUED | WonderToon AI | <topic> | <title>` to `state/topic-history.md`, commit + push.
   The push starts GitHub Actions, which renders, runs QA and creates the release that the next run publishes.
5. **Render health**: `gh api repos/arif8972/faceless-shorts-autopilot/actions/runs?per_page=3 --jq '.workflow_runs[]|[.name,.conclusion,.created_at]|@tsv'`.
   If the last "Render Shorts" run failed, re-run failed jobs once:
   `gh api -X POST repos/arif8972/faceless-shorts-autopilot/actions/runs/<id>/rerun-failed-jobs`, and report it.
6. **Growth reports** (Gmail, to the notification address in the run prompt): if `growth.py plan` showed
   `weekly_report` true, run `python pipeline/growth.py report weekly`, send its subject/body, then
   `python pipeline/growth.py sent weekly`. Same with `monthly` when `monthly_review` is true (1st of the month).
   Commit + push `state/` after.
7. **Report**: write `/mnt/project-files/social-automation/reports/<IST date>.md` with: Summary (3 lines), Published today
   (links), Analytics (table, change vs last report), Comments to answer (draft replies), Next video queued,
   Problems (failed calls, QA failures, quotas, email notices not sent), Growth (the insights lines printed above, active experiment), Usage (Zapier calls this run, month-to-date estimate from
   `state/usage.json`, which you update: {"YYYY-MM": calls}). Also copy `state/topic-history.md` to
   `/mnt/project-files/social-automation/topic-history.md`. End with a 2-line summary.

## Branches
This session may push to its own `claude/...` branch instead of main. That's fine: the "Sync state to main"
workflow copies `queue/` and `state/` onto main after each push. Never push code changes; only `queue/` and `state/`.
If `git push` to your branch fails, retry once, then report it.

## Never
- Never post the same id twice to a platform: `publish_state.py` is the source of truth; never edit `done` by hand.
- Never reply, like, delete or edit posts or comments. Never change account settings.
- Never put secrets or tokens in the repo.

## Summary run (11:41 PM IST task)
`git pull -q`; `python pipeline/daily_summary.py`. If `already_sent` is false, send subject/body with Gmail to the
notification address in the run prompt, then `python pipeline/daily_summary.py sent`, append to the activity log, commit + push
`state/`. Nothing else: no Zapier calls, no research.
