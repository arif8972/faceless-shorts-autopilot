"""Automatic quality checks for a rendered Short. Exit code 0 = pass, 1 = fail. Writes qa.json + contact.jpg.

Checks: container/codec/size, duration 12-60 s, audio present and loudness in range, no long black or frozen
stretches, captions cover the script, all text inside the safe area, title/caption/hashtags present and sane.
"""
import json, os, re, subprocess, sys


def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True)


def main(out_dir):
    mp4 = os.path.join(out_dir, "video.mp4")
    meta = json.load(open(os.path.join(out_dir, "meta.json")))
    layout = json.load(open(os.path.join(out_dir, "layout.json")))
    checks = []

    def check(name, ok, detail=""):
        checks.append({"check": name, "pass": bool(ok), "detail": detail})

    if not os.path.exists(mp4) or os.path.getsize(mp4) < 100_000:
        check("file exists", False, "missing or tiny")
        return finish(out_dir, checks)
    probe = json.loads(run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", mp4]).stdout)
    v = next((s for s in probe["streams"] if s["codec_type"] == "video"), {})
    au = next((s for s in probe["streams"] if s["codec_type"] == "audio"), None)
    dur = float(probe["format"]["duration"])
    check("video 1080x1920 h264", v.get("width") == 1080 and v.get("height") == 1920 and v.get("codec_name") == "h264",
          f"{v.get('width')}x{v.get('height')} {v.get('codec_name')}")
    check("audio track aac", au is not None and au.get("codec_name") == "aac")
    check("duration 12-60s", 12 <= dur <= 60, f"{dur:.2f}s")
    check("file size < 100MB", os.path.getsize(mp4) < 100e6, f"{os.path.getsize(mp4) / 1e6:.1f}MB")

    lo = run(["ffmpeg", "-nostats", "-i", mp4, "-af", "ebur128", "-f", "null", "-"]).stderr
    m = re.findall(r"I:\s+(-?[\d.]+) LUFS", lo)
    lufs = float(m[-1]) if m else -99
    check("loudness -18..-10 LUFS", -18 <= lufs <= -10, f"{lufs} LUFS")

    sil = run(["ffmpeg", "-nostats", "-i", mp4, "-af", "silencedetect=n=-40dB:d=1.2", "-f", "null", "-"]).stderr
    check("no silence gaps > 1.2s", "silence_start" not in sil.split("silence_end")[-1] or sil.count("silence_start") <= 1,
          f"{sil.count('silence_start')} silent stretches")

    bl = run(["ffmpeg", "-nostats", "-i", mp4, "-vf", "blackdetect=d=0.4:pix_th=0.1", "-an", "-f", "null", "-"]).stderr
    check("no black frames", "black_start" not in bl)
    fr = run(["ffmpeg", "-nostats", "-i", mp4, "-vf", "freezedetect=n=0.001:d=2.5", "-an", "-f", "null", "-"]).stderr
    check("no frozen video > 2.5s", "freeze_start" not in fr)

    script_words = re.findall(r"[A-Z0-9']+", " ".join(meta["lines"]).upper())
    cap_words = re.findall(r"[A-Z0-9']+", " ".join(meta["captions"]).upper())
    check("captions cover script", script_words == cap_words, f"{len(cap_words)}/{len(script_words)} words")

    safe = layout["safe"]
    bad = [b for b in layout["text_boxes"] if b[0] < safe["left"] or b[2] > safe["right"] or b[1] < safe["top"] or b[3] > safe["bottom"]]
    check("text inside safe area", not bad, f"{len(bad)} boxes outside")

    title = meta.get("title") or ""
    check("title 10-100 chars", 10 <= len(title) <= 100, title)
    check("caption present", len(meta.get("caption") or "") >= 20)
    tags = meta.get("hashtags") or []
    check("3-15 hashtags incl #shorts", 3 <= len(tags) <= 15 and "#shorts" in [t.lower() for t in tags], " ".join(tags))
    check("has source", bool(meta.get("sources")))

    run(["ffmpeg", "-y", "-loglevel", "error", "-i", mp4, "-vf", "fps=1,scale=270:-1,tile=6x4", "-frames:v", "1",
         os.path.join(out_dir, "contact.jpg")])
    return finish(out_dir, checks)


def finish(out_dir, checks):
    ok = all(c["pass"] for c in checks)
    json.dump({"pass": ok, "checks": checks}, open(os.path.join(out_dir, "qa.json"), "w"), indent=2)
    for c in checks:
        print(("PASS " if c["pass"] else "FAIL ") + c["check"] + (f"  ({c['detail']})" if c["detail"] else ""))
    print("QA RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
