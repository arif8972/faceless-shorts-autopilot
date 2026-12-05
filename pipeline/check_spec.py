"""Validate a new spec before it is committed: schema, length, and no repeat of a past topic.
Usage: python pipeline/check_spec.py queue/<id>.json   (exit 0 = ok)"""
import json, re, sys, os

STOP = set("what happens when if you your the a an to of in on is it and why does do for with".split())


def words(s):
    return {w for w in re.findall(r"[a-z]+", s.lower()) if w not in STOP and len(w) > 2}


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
