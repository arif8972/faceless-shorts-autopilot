"""Deterministic helpers for the publishing agent, so it never has to read big JSON.

  python pipeline/publish_state.py next            -> compact JSON of the next video to publish and which platforms are left
  python pipeline/publish_state.py record ID PLATFORM POST_ID [URL]  -> marks one platform done (idempotent)
  python pipeline/publish_state.py fail ID PLATFORM "reason"        -> logs a failed attempt (3 strikes = skip platform)
  python pipeline/publish_state.py ids             -> YouTube video ids we published (for the stats call)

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
    return ps


def cmd_next():
    s = load(); vids = s.setdefault("videos", {})
    for r in releases():
        vid = r["tag_name"]; v = vids.get(vid, {})
        todo = [p for p in platforms_enabled(s) if p not in v.get("done", {}) and v.get("fails", {}).get(p, 0) < MAX_FAILS]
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


def cmd_ids():
    s = load()
    print(",".join(v["done"]["youtube"]["post_id"] for v in s.get("videos", {}).values() if "youtube" in v.get("done", {})))


if __name__ == "__main__":
    a = sys.argv[1:]
    {"next": lambda: cmd_next(), "record": lambda: cmd_record(*a[1:5]), "fail": lambda: cmd_fail(*a[1:4]),
     "ids": lambda: cmd_ids()}[a[0]]()
