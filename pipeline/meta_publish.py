"""Direct Meta Graph API publisher: the fallback when Zapier can't publish to Instagram or Facebook.

Runs inside GitHub Actions (.github/workflows/meta-publish.yml) so the token stays in the repo's encrypted
secrets and is never seen by Claude or written anywhere. Never prints the token.

  python pipeline/meta_publish.py check                    -> verify token type, scopes, expiry, Page and IG account access
  python pipeline/meta_publish.py publish ID instagram     -> publish a released video as an Instagram Reel
  python pipeline/meta_publish.py publish ID facebook      -> publish it as a Facebook Page video

Duplicate guards, in order: (1) state/published.json already has it -> skip; (2) a recent post on the platform already
has the same caption start -> record that post instead of publishing; (3) record right after success.
Env: META_PAGE_TOKEN (secret), META_PAGE_ID, META_IG_ID, GRAPH_VERSION.
"""
import json, os, subprocess, sys, time, urllib.error, urllib.parse, urllib.request

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
V = os.environ.get("GRAPH_VERSION", "v25.0")
G = f"https://graph.facebook.com/{V}"
TOKEN = os.environ.get("META_PAGE_TOKEN", "")
PAGE = os.environ.get("META_PAGE_ID", "1355663054306856")
IG = os.environ.get("META_IG_ID", "17841454368213049")
REPO = os.environ.get("REPO", "arif8972/faceless-shorts-autopilot")
NEEDED = {"instagram_basic", "instagram_content_publish", "pages_show_list", "pages_read_engagement", "pages_manage_posts"}


def call(method, path, **params):
    params["access_token"] = TOKEN
    data = urllib.parse.urlencode(params).encode()
    url = f"{G}/{path}"
    req = urllib.request.Request(url + ("?" + data.decode() if method == "GET" else ""),
                                 data=None if method == "GET" else data, method=method)
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        err = json.loads(e.read() or b"{}").get("error", {})
        raise SystemExit(f"META_ERROR {e.code} code={err.get('code')} sub={err.get('error_subcode')}: {err.get('message', '')[:300]}")


def out(**kw):
    print("RESULT " + json.dumps(kw, ensure_ascii=False))


def cmd_check():
    if not TOKEN:
        out(ok=False, problem="META_PAGE_TOKEN secret is not set"); sys.exit(1)
    dbg = call("GET", "debug_token", input_token=TOKEN).get("data", {})
    scopes = set(dbg.get("scopes", []))
    me = call("GET", "me", fields="id,name")
    problems = []
    if dbg.get("type") != "PAGE": problems.append(f"token type is {dbg.get('type')}, need a PAGE token")
    if me.get("id") != PAGE: problems.append(f"token is for {me.get('name')} ({me.get('id')}), not Page {PAGE}")
    if NEEDED - scopes: problems.append("missing permissions: " + ", ".join(sorted(NEEDED - scopes)))
    if not dbg.get("is_valid"): problems.append("token is not valid")
    ig = {}
    try:
        page = call("GET", PAGE, fields="instagram_business_account{id,username}")
        ig = page.get("instagram_business_account", {})
        if ig.get("id") != IG: problems.append(f"Page's Instagram account is {ig.get('id')}, expected {IG}")
    except SystemExit as e:
        problems.append(str(e))
    exp = dbg.get("expires_at", 0)
    out(ok=not problems, app=dbg.get("application"), type=dbg.get("type"), page=me.get("name"),
        instagram=ig.get("username"), expires="never" if exp == 0 else time.strftime("%Y-%m-%d", time.gmtime(exp)),
        scopes=sorted(scopes), problems=problems)
    sys.exit(0 if not problems else 1)


def release_info(vid):
    r = json.loads(subprocess.run(["gh", "api", f"repos/{REPO}/releases/tags/{vid}"], capture_output=True, text=True, check=True).stdout)
    assets = {a["name"]: a for a in r["assets"]}
    meta = json.loads(subprocess.run(["gh", "api", "-H", "Accept: application/octet-stream",
                                      f"repos/{REPO}/releases/assets/{assets['meta.json']['id']}"],
                                     capture_output=True, text=True, check=True).stdout)
    tags = " ".join(meta.get("hashtags") or [])
    return assets["video.mp4"]["browser_download_url"], meta["title"][:100], (meta.get("caption") or "") + "\n\n" + tags


def already_done(vid, platform):
    s = json.load(open(os.path.join(ROOT, "state", "published.json")))
    return platform in s.get("videos", {}).get(vid, {}).get("done", {})


def record(vid, platform, post_id, url):
    subprocess.run([sys.executable, os.path.join(ROOT, "pipeline", "publish_state.py"), "record", vid, platform, post_id, url], check=True)
    out(ok=True, id=vid, platform=platform, post_id=post_id, url=url, via="meta-graph-api")


def publish_instagram(vid, video_url, caption):
    head = caption[:60]
    for m in call("GET", f"{IG}/media", fields="id,caption,permalink,timestamp", limit=10).get("data", []):
        if (m.get("caption") or "").startswith(head):
            return record(vid, "instagram", m["id"], m.get("permalink", ""))
    c = call("POST", f"{IG}/media", media_type="REELS", video_url=video_url, caption=caption, share_to_feed="true")["id"]
    for _ in range(40):  # up to ~10 min for Instagram to fetch and process the video
        st = call("GET", c, fields="status_code,status").get("status_code")
        if st == "FINISHED": break
        if st in ("ERROR", "EXPIRED"): raise SystemExit(f"META_ERROR container {st}")
        time.sleep(15)
    else:
        raise SystemExit("META_ERROR container still processing after 10 min (nothing published)")
    mid = call("POST", f"{IG}/media_publish", creation_id=c)["id"]
    link = call("GET", mid, fields="permalink").get("permalink", "")
    record(vid, "instagram", mid, link)


def publish_facebook(vid, video_url, title, caption):
    head = caption[:60]
    for v in call("GET", f"{PAGE}/videos", fields="id,description,permalink_url", limit=10).get("data", []):
        if (v.get("description") or "").startswith(head):
            return record(vid, "facebook", v["id"], "https://www.facebook.com" + v.get("permalink_url", ""))
    r = call("POST", f"{PAGE}/videos", file_url=video_url, title=title, description=caption)
    record(vid, "facebook", r["id"], f"https://www.facebook.com/{PAGE}/videos/{r['id']}")


def cmd_publish(vid, platform):
    if not TOKEN:
        raise SystemExit("META_ERROR META_PAGE_TOKEN secret is not set")
    if already_done(vid, platform):
        out(ok=True, id=vid, platform=platform, skipped="already published"); return
    video_url, title, caption = release_info(vid)
    if platform == "instagram": publish_instagram(vid, video_url, caption)
    elif platform == "facebook": publish_facebook(vid, video_url, title, caption)
    else: raise SystemExit("platform must be instagram or facebook")


if __name__ == "__main__":
    a = sys.argv[1:]
    try:
        cmd_check() if a[0] == "check" else cmd_publish(a[1], a[2])
    except SystemExit as e:
        if e.code not in (0, 1, None):
            print(str(e).replace(TOKEN, "***") if TOKEN else e); out(ok=False, error=str(e).replace(TOKEN, "***")[:400])
            sys.exit(1)
        raise
