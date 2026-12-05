"""Validate a new spec before it is committed: schema, length, and no repeat of a past topic.
Usage: python pipeline/check_spec.py queue/<id>.json   (exit 0 = ok)"""
import json, re, sys, os

STOP = set("what happens when if you your the a an to of in on is it and why does do for with".split())


def words(s):
    return {w for w in re.findall(r"[a-z]+", s.lower()) if w not in STOP and len(w) > 2}


BANNED_OPENERS = ("hey", "hi ", "hello", "welcome", "in this video", "today we", "did you know that in this", "let's talk")


def growth_checks(s, lines):
    sys.path.insert(0, os.path.dirname(__file__))
    import growth
    e = []
    hooks = s.get("hooks") or []
    if len(hooks) < 3: e.append("add hooks: 3+ candidates [{text, style}]")
    if len({h.get("style") for h in hooks}) < 2: e.append("hooks need 2+ different styles")
    first = lines[0].get("text", "") if lines else ""
    chosen = [h for h in hooks if h.get("text", "").strip() == first.strip()]
    if not chosen: e.append("line 1 must be the chosen hook (copy one hooks[].text exactly)")
    elif chosen[0].get("style") != s.get("hook_style"): e.append("hook_style must match the chosen hook's style")
    if s.get("hook_style") not in growth.HOOK_STYLES: e.append(f"hook_style must be one of {growth.HOOK_STYLES}")
    if s.get("category") not in growth.CATEGORIES: e.append(f"category must be one of {growth.CATEGORIES}")
    if len(first.split()) > 10: e.append("hook (line 1) must be 10 words or fewer")
    if first.lower().startswith(BANNED_OPENERS): e.append("no greeting/intro: open on the hook")
    if not s.get("sources"): e.append("a credible source is required for the main fact")
    ex = growth.experiments().get("active")
    if ex:
        used = sum(1 for r in growth.db()["videos"].values() if r.get("features", {}).get("experiment") == ex["name"])
        if s.get("experiment") != ex["name"]: e.append(f'set "experiment": "{ex["name"]}"')
        want = ex["arms"][used % 2]
        if str(s.get(ex["variable"], 0.95 if ex["variable"] == "length_scale" else "")) != want:
            e.append(f'experiment arm: set "{ex["variable"]}": {json.dumps(want if ex["variable"] != "length_scale" else float(want))}')
    titles = {t.lower() for t in growth.published_titles()}
    if s.get("title", "").lower() in titles: e.append("title already used")
    return e


def main(p):
    s = json.load(open(p)); errs = []
    for k in ("id", "title", "topic", "lines", "caption", "youtube_description", "hashtags", "sources"):
        if not s.get(k):
            errs.append(f"missing {k}")
    lines = s.get("lines", [])
    n = sum(len(l.get("text", "").split()) for l in lines)
    if not (40 <= n <= 75): errs.append(f"script is {n} words, want 40-75")
    if not (4 <= len(lines) <= 7): errs.append(f"{len(lines)} lines, want 4-7")
    if "#shorts" not in [h.lower() for h in s.get("hashtags", [])]: errs.append("add #shorts")
    if s.get("id", "") >= "2026-12-07-a":  # Growth agent rules for every new video
        errs += growth_checks(s, lines)
    hist = open(os.path.join(os.path.dirname(__file__), "..", "state", "topic-history.md")).read().splitlines()
    mine = words(s.get("topic", "") + " " + s.get("title", ""))
    for h in hist:
        if "|" not in h or s.get("id", "~") in h: continue
        other = words(" ".join(h.split("|")[3:]))
        if mine and other and len(mine & other) / len(mine | other) >= 0.4:
            errs.append(f"too close to past topic: {h.strip()}")
    print("OK" if not errs else "\n".join(errs)); return 0 if not errs else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
