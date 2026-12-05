"""Deterministic helpers for the publishing agent, so it never has to read big JSON.

  python pipeline/publish_state.py next            -> compact JSON of the next video to publish and which platforms are left
  python pipeline/publish_state.py record ID PLATFORM POST_ID [URL]  -> marks one platform done (idempotent)
  python pipeline/publish_state.py fail ID PLATFORM "reason"        -> logs a failed attempt (3 strikes = skip platform)
  python pipeline/publish_state.py ids             -> YouTube video ids we published (for the stats call)
  python pipeline/publish_state.py notices         -> JSON list of emails still to send (success + failure), ready to pass to Gmail
  python pipeline/publish_state.py notified ID PLATFORM KIND        -> marks that email sent (KIND = ok|fail); never sent twice

Source of truth: GitHub Releases (rendered + QA passed) and state/published.json (what went out).
"""
import json, os, subprocess, sys, datetime

REPO = os.environ.get("REPO", "arif8972/faceless-shorts-autopilot")
STATE = os.path.join(os.path.dirname(__file__), "..", "state", "published.json")
PLATFORMS = ["youtube", "instagram", "facebook"]
MAX_FAILS = 3


def load():
    return json.load(open(STATE))


def save(s):
    tmp = STATE + ".tmp"
    json.dump(s, open(tmp, "w"), indent=2, ensure_ascii=False)
    os.replace(tmp, STATE)


def gh(path):
    r = subprocess.run(["gh", "api", path], capture_output=True, text=True, check=True)
    return json.loads(r.stdout)


def releases():
    rel = gh(f"repos/{REPO}/releases?per_page=30")
    return sorted([r for r in rel if not r.get("draft")], key=lambda r: r["tag_name"])


def platforms_enabled(s):
    """Facebook posts cost a Zapier task each; it is dropped after facebook_until to stay inside Zapier Free."""
    ps = list(s.get("platforms", PLATFORMS))
    until = s.get("facebook_until")
    if until and datetime.date.today().isoformat() >= until and "facebook" in ps:
        ps.remove("facebook")
    cap = s.get("instagram_daily_cap_from")
    if cap and datetime.date.today().isoformat() >= cap and "instagram" in ps:
        ist = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
        today = datetime.datetime.now(ist).date().isoformat()
        posted_today = sum(1 for v in s.get("videos", {}).values() for p, d in v.get("done", {}).items()
                           if p == "instagram" and _ist_date(d.get("at", "")) == today)
        if posted_today >= 1:
            ps.remove("instagram")
    return ps


def _ist_date(ts):
    try:
        t = datetime.datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)
        return t.astimezone(datetime.timezone(datetime.timedelta(hours=5, minutes=30))).date().isoformat()
    except ValueError:
        return ""


def cmd_next():
    s = load(); vids = s.setdefault("videos", {})
    for r in releases():
        vid = r["tag_name"]; v = vids.get(vid, {})
        enabled = platforms_enabled(s)
        if "instagram" in s.get("platforms", PLATFORMS) and "instagram" not in enabled \
                and "instagram" not in v.get("done", {}) and s.get("instagram_daily_cap_from"):
            # daily Instagram cap reached: this video stays YouTube(-only); never back-fill it later
            vids.setdefault(vid, v).setdefault("skipped", []).append("instagram") if "instagram" not in v.get("skipped", []) else None
            save(s)
        todo = [p for p in enabled if p not in v.get("done", {}) and p not in v.get("skipped", [])
                and v.get("fails", {}).get(p, 0) < MAX_FAILS]
        if not todo:
            continue
        assets = {a["name"]: a["browser_download_url"] for a in r["assets"]}
        if "video.mp4" not in assets or "meta.json" not in assets:
            continue
        meta = json.loads(subprocess.run(["gh", "api", "-H", "Accept: application/octet-stream",
                                          f"repos/{REPO}/releases/assets/{next(a['id'] for a in r['assets'] if a['name']=='meta.json')}"],
                                         capture_output=True, text=True, check=True).stdout)
        tags = meta.get("hashtags") or []
        print(json.dumps({
            "id": vid, "todo": todo, "done": list(v.get("done", {})),
            "video_url": assets["video.mp4"], "cover_url": assets.get("cover.jpg"),
            "title": meta["title"][:100],
            "youtube_description": (meta.get("youtube_description") or "") + "\n\n" + " ".join(tags),
            "youtube_tags": [t.lstrip("#") for t in tags][:15],
            "caption": (meta.get("caption") or "") + "\n\n" + " ".join(tags),
        }, ensure_ascii=False))
        return
    print(json.dumps({"id": None, "note": "nothing to publish"}))


def cmd_record(vid, platform, post_id, url=""):
    s = load(); v = s.setdefault("videos", {}).setdefault(vid, {})
    done = v.setdefault("done", {})
    if platform in done:
        print(f"already recorded {vid} {platform}"); return
    done[platform] = {"post_id": post_id, "url": url, "at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    save(s); print(f"recorded {vid} {platform} {post_id}")


def cmd_fail(vid, platform, reason):
    s = load(); v = s.setdefault("videos", {}).setdefault(vid, {})
    f = v.setdefault("fails", {}); f[platform] = f.get(platform, 0) + 1
    v.setdefault("errors", []).append({"platform": platform, "reason": reason[:300],
                                       "at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")})
    save(s); print(f"{vid} {platform} fail #{f[platform]}" + (" -> giving up on this platform" if f[platform] >= MAX_FAILS else ""))


IST = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
ATTACH_MAX = 20 * 1024 * 1024  # Gmail limit is 25 MB including encoding overhead


def _ist(ts):
    t = datetime.datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)
    return t.astimezone(IST).strftime("%d %b %Y, %I:%M %p IST")


def _release(vid):
    try:
        return gh(f"repos/{REPO}/releases/tags/{vid}")
    except subprocess.CalledProcessError:
        return None


def _asset(rel, name, dest=None):
    a = next((a for a in rel["assets"] if a["name"] == name), None)
    if not a:
        return None
    r = subprocess.run(["gh", "api", "-H", "Accept: application/octet-stream", f"repos/{REPO}/releases/assets/{a['id']}"],
                       capture_output=True, check=True)
    if dest:
        open(dest, "wb").write(r.stdout); return dest
    return r.stdout


def cmd_notices():
    """Emails owed: one per platform success or final failure, recorded in state so a re-run never re-sends."""
    import hashlib
    s = load(); out = []
    for vid, v in sorted(s.get("videos", {}).items()):
        sent = v.get("notified", {})
        events = [(p, "ok", d) for p, d in v.get("done", {}).items()]
        last_err = {}
        for e in v.get("errors", []):
            last_err[e["platform"]] = e
        events += [(p, "fail", e) for p, e in last_err.items() if p not in v.get("done", {})]
        for p, kind, d in events:
            key = f"{p}:{kind}" if kind == "ok" else f"{p}:fail:{d['at']}"
            if key in sent or (kind == "ok" and d.get("at", "") < s.get("notify_since", "")) \
               or (kind == "fail" and d.get("at", "") < s.get("notify_since", "")):
                continue
            out.append((vid, p, kind, d, key))
    res = []
    for vid, p, kind, d, key in out:
        rel = _release(vid); meta = {}
        if rel:
            try:
                meta = json.loads(_asset(rel, "meta.json") or b"{}")
            except Exception:
                meta = {}
        title = (meta.get("title") or vid)[:100]
        tags = " ".join(meta.get("hashtags") or [])
        video_url = next((a["browser_download_url"] for a in (rel or {}).get("assets", []) if a["name"] == "video.mp4"), "")
        url = d.get("url") or ""
        if kind == "ok" and not url and p == "instagram":
            url = "https://www.instagram.com/wondertoonai_world/reels/ (media id " + d.get("post_id", "") + ")"
        name = {"youtube": "YouTube", "instagram": "Instagram", "facebook": "Facebook"}.get(p, p)
        attach = None
        if kind == "ok" and rel:
            path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".notify", f"{vid}.mp4")); os.makedirs(os.path.dirname(path), exist_ok=True)
            if not os.path.exists(path):
                _asset(rel, "video.mp4", path)
            if os.path.getsize(path) <= ATTACH_MAX:
                h = hashlib.sha256(open(path, "rb").read()).hexdigest()
                attach = {"content": f"sha256:{h}:{path}", "filename": f"{vid}.mp4", "mimeType": "video/mp4"}
        status = "Successfully Published" if kind == "ok" else "FAILED: " + d.get("reason", "")
        subject = (f"Video Published Successfully | {name} | {title}" if kind == "ok"
                   else f"Video Publishing FAILED | {name} | {title}")
        body = "\n".join([
            f"Upload status: {status}",
            f"Platform: {name}",
            f"Video title: {title}",
            f"Published URL: {url}" if kind == "ok" else "Published URL: (not published)",
            f"Date and time: {_ist(d['at'])}",
            f"Video file: {video_url}" + (" (also attached)" if attach else ""),
            "",
            "Caption and hashtags:",
            (meta.get("caption") or "") + ("\n\n" + tags if tags else ""),
            "",
            f"Video id: {vid}" + (f" | Post id: {d.get('post_id')}" if kind == "ok" else ""),
            "Sent automatically by the WonderToon AI autopilot.",
        ])
        res.append({"id": vid, "platform": p, "kind": kind, "key": key, "subject": subject, "body": body,
                    "attachment": attach})
    print(json.dumps(res, ensure_ascii=False))


def cmd_notified(vid, platform, kind, key=None):
    s = load(); v = s.setdefault("videos", {}).setdefault(vid, {})
    sent = v.setdefault("notified", {})
    if key is None:
        if kind == "ok":
            key = f"{platform}:ok"
        else:
            last = [e for e in v.get("errors", []) if e["platform"] == platform]
            key = f"{platform}:fail:{last[-1]['at']}" if last else f"{platform}:fail"
    if key in sent:
        print(f"already notified {key}"); return
    sent[key] = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    save(s); print(f"notified {vid} {key}")


def cmd_ids():
    s = load()
    print(",".join(v["done"]["youtube"]["post_id"] for v in s.get("videos", {}).values() if "youtube" in v.get("done", {})))


if __name__ == "__main__":
    a = sys.argv[1:]
    {"next": lambda: cmd_next(), "record": lambda: cmd_record(*a[1:5]), "fail": lambda: cmd_fail(*a[1:4]),
     "ids": lambda: cmd_ids(), "notices": lambda: cmd_notices(), "notified": lambda: cmd_notified(*a[1:5])}[a[0]]()
