"""End-of-day summary email (IST day). Deterministic; prints JSON {subject, body, already_sent}.

  python pipeline/daily_summary.py          -> summary of today (IST)
  python pipeline/daily_summary.py sent     -> mark today's summary as sent (prevents a second email)
"""
import datetime as dt, json, os, subprocess, sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
PUB = os.path.join(ROOT, "state", "published.json")
LOG = os.path.join(ROOT, "state", "activity-log.md")
SUM = os.path.join(ROOT, "state", "summary.json")
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
NAMES = {"youtube": "YouTube", "instagram": "Instagram", "facebook": "Facebook"}


def ist(ts):
    return dt.datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc).astimezone(IST)


def main():
    today = dt.datetime.now(IST).date()
    sent = json.load(open(SUM)) if os.path.exists(SUM) else {}
    if sys.argv[1:] == ["sent"]:
        sent["last"] = today.isoformat(); json.dump(sent, open(SUM, "w")); print("summary marked sent"); return
    s = json.load(open(PUB)); vids = s.get("videos", {})
    pub, fails, waiting = [], [], []
    for vid, v in sorted(vids.items()):
        for p, d in v.get("done", {}).items():
            if ist(d["at"]).date() == today:
                pub.append(f"- {vid} | {NAMES.get(p, p)} | {ist(d['at']):%I:%M %p} | {d.get('url') or d.get('post_id')} | verified: post id {d.get('post_id')}")
        for e in v.get("errors", []):
            if ist(e["at"]).date() == today:
                left = "gave up" if v.get("fails", {}).get(e["platform"], 0) >= 3 else "will retry next run"
                fails.append(f"- {vid} | {NAMES.get(e['platform'], e['platform'])} | {ist(e['at']):%I:%M %p} | {e['reason'][:160]} | {left}")
        todo = [p for p in s.get("platforms", []) if p not in v.get("done", {}) and p not in v.get("skipped", [])]
        if todo and v.get("done"):
            waiting.append(f"- {vid}: still to publish on {', '.join(NAMES.get(p, p) for p in todo)}")
    try:
        rel = {r["tag_name"] for r in json.loads(subprocess.run(["gh", "api", "repos/arif8972/faceless-shorts-autopilot/releases?per_page=30"],
                                                               capture_output=True, text=True, check=True).stdout)}
    except Exception:
        rel = set()
    queued = sorted(f[:-5] for f in os.listdir(os.path.join(ROOT, "queue")) if f.endswith(".json"))
    upcoming = [f"- {q}: " + ("rendered, QA passed, waiting to publish" if q in rel else "queued, render pending")
                for q in queued if q not in vids or not vids[q].get("done")]
    log = []
    if os.path.exists(LOG):
        log = [l for l in open(LOG).read().splitlines() if l.startswith(today.isoformat())][-15:]
    body = [f"WonderToon AI daily summary for {today:%A %d %b %Y} (IST)", "",
            f"Published today ({len(pub)}):"] + (pub or ["- none"]) + ["", f"Failures today ({len(fails)}):"] + (fails or ["- none"])
    body += ["", "Still waiting:"] + (waiting or ["- nothing"]) + ["", "Next videos:"] + (upcoming or ["- none queued (next run will research one)"])
    body += ["", "Schedule (IST): publish + research runs at 7:47 AM and 6:47 PM daily; this summary at 11:41 PM.",
             "", "Activity log today:"] + (log or ["- no entries"]) + ["", "Sent automatically by the WonderToon AI autopilot."]
    print(json.dumps({"subject": f"Daily summary | WonderToon AI | {today:%d %b %Y} | {len(pub)} published, {len(fails)} failed",
                      "body": "\n".join(body), "already_sent": sent.get("last") == today.isoformat()}, ensure_ascii=False))


if __name__ == "__main__":
    main()
