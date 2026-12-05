"""Render one Short from a JSON spec: voice (Piper) + 2D animated character + captions -> 1080x1920 MP4.

Usage: python pipeline/render.py queue/<id>.json --out out/<id> [--voice models/voice.onnx]
Deterministic: no AI calls. Everything creative comes from the spec file.
"""
import argparse, json, math, os, random, subprocess, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(__file__))
import tts

W, H, FPS = 1080, 1920, 30
SAFE = dict(top=260, bottom=1480, left=70, right=950)  # keep text out of app UI (IG/YT buttons, captions bar)
YELLOW, WHITE, BLACK = (255, 210, 63), (255, 255, 255), (20, 20, 24)
SKIN, HAIR, SHIRT, PANTS = (241, 194, 160), (92, 58, 40), (50, 118, 214), (30, 40, 70)
PILL_COLORS = {"dark": ((25, 25, 30), WHITE), "red": ((222, 45, 55), WHITE), "yellow": (YELLOW, BLACK)}


def font_path(names):
    here = os.path.join(os.path.dirname(__file__), "..", "assets")
    cands = [os.path.join(here, n) for n in names] + [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ]
    for c in cands:
        if os.path.exists(c):
            return c
    raise SystemExit("No bold font found")


CAP_FONT = font_path(["Anton-Regular.ttf", "Inter-Black.otf"])
PILL_FONT = font_path(["Anton-Regular.ttf", "Inter-Black.otf"])
EMOJI_FONT = next((p for p in ["/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf",
                               "/usr/share/fonts/noto/NotoColorEmoji.ttf"] if os.path.exists(p)), None)
_font_cache, _emoji_cache = {}, {}


def F(path, size):
    k = (path, size)
    if k not in _font_cache:
        _font_cache[k] = ImageFont.truetype(path, size)
    return _font_cache[k]


def emoji_img(ch, size):
    k = (ch, size)
    if k in _emoji_cache:
        return _emoji_cache[k]
    img = None
    if EMOJI_FONT:
        try:
            f = ImageFont.truetype(EMOJI_FONT, 109)
            tmp = Image.new("RGBA", (160, 160), (0, 0, 0, 0))
            ImageDraw.Draw(tmp).text((80, 80), ch, font=f, embedded_color=True, anchor="mm")
            bb = tmp.getbbox()
            if bb:
                img = tmp.crop(bb).resize((size, size), Image.LANCZOS)
        except Exception:
            img = None
    if img is None:  # fallback: coloured disc with the first letter
        img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.ellipse((0, 0, size - 1, size - 1), fill=(255, 140, 60, 255), outline=BLACK, width=8)
    _emoji_cache[k] = img
    return img


def ease_out_back(t):
    t = min(max(t, 0), 1); c1 = 1.70158; c3 = c1 + 1
    return 1 + c3 * (t - 1) ** 3 + c1 * (t - 1) ** 2


# ---------- backgrounds ----------
def bg_room():
    im = Image.new("RGB", (W, H), (244, 240, 232)); d = ImageDraw.Draw(im)
    d.rectangle((0, 1450, W, H), fill=(228, 220, 203))
    d.rectangle((0, 1440, W, 1452), fill=(214, 204, 186))
    d.rounded_rectangle((690, 330, 960, 640), 14, fill=(255, 255, 255))
    d.rectangle((710, 350, 940, 620), fill=(186, 224, 245))
    d.rectangle((820, 350, 830, 620), fill=(255, 255, 255)); d.rectangle((710, 480, 940, 490), fill=(255, 255, 255))
    d.ellipse((740, 380, 820, 420), fill=(255, 255, 255)); d.ellipse((780, 370, 860, 415), fill=(255, 255, 255))
    d.rounded_rectangle((110, 380, 250, 480), 10, fill=(250, 210, 120), outline=(160, 110, 60), width=8)
    d.polygon([(125, 470), (170, 420), (200, 450), (225, 430), (240, 470)], fill=(230, 150, 80))
    d.rounded_rectangle((95, 1290, 205, 1440), 12, fill=(196, 104, 64))  # pot
    for a in range(-60, 61, 30):
        x = 150 + 80 * math.sin(math.radians(a)); y = 1290 - 120 * math.cos(math.radians(a))
        d.ellipse((x - 28, y - 55, x + 28, y + 55), fill=(88, 158, 82))
    return im


def bg_dark():
    im = Image.new("RGB", (W, H), (14, 24, 42)); d = ImageDraw.Draw(im)
    for x in range(0, W, 90):
        d.line((x, 0, x, H), fill=(24, 40, 66), width=2)
    for y in range(0, H, 90):
        d.line((0, y, W, y), fill=(24, 40, 66), width=2)
    return im


BGS = {}


def background(scene):
    if scene not in BGS:
        BGS[scene] = bg_dark() if scene == "dark" else bg_room()
    return BGS[scene]


# ---------- character ----------
def draw_character(d, t, mood, mouth, scale=1.0, cx=540, top=600, xray=False):
    s = scale
    bob = math.sin(t * 2.2) * 6 * s
    hx, hy, hr = cx, top + 150 * s + bob, 118 * s
    # body
    sx0, sx1, sy0 = cx - 190 * s, cx + 190 * s, hy + hr * 0.95
    shirt = (40, 200, 230) if xray else SHIRT
    d.rectangle((cx - 150 * s, sy0 + 520 * s, cx + 150 * s, H + 50), fill=PANTS)
    d.rounded_rectangle((sx0, sy0, sx1, sy0 + 560 * s), int(70 * s), fill=shirt)
    if xray:  # glowing ribs
        for i in range(5):
            y = sy0 + (110 + i * 70) * s
            d.arc((cx - 140 * s, y - 40 * s, cx + 140 * s, y + 60 * s), 200, 340, fill=(140, 240, 255), width=int(12 * s))
        d.line((cx, sy0 + 60 * s, cx, sy0 + 520 * s), fill=(140, 240, 255), width=int(14 * s))
    # arms
    arm = (sx0 - 40 * s, sy0 + 40 * s, sx0 + 50 * s, sy0 + 480 * s)
    d.rounded_rectangle(arm, int(45 * s), fill=shirt)
    d.rounded_rectangle((sx1 - 50 * s, sy0 + 40 * s, sx1 + 40 * s, sy0 + 480 * s), int(45 * s), fill=shirt)
    d.ellipse((sx0 - 35 * s, sy0 + 450 * s, sx0 + 45 * s, sy0 + 530 * s), fill=SKIN)
    d.ellipse((sx1 - 45 * s, sy0 + 450 * s, sx1 + 35 * s, sy0 + 530 * s), fill=SKIN)
    # neck + head
    d.rectangle((cx - 45 * s, hy + hr * 0.7, cx + 45 * s, sy0 + 20 * s), fill=SKIN)
    d.ellipse((hx - hr * 1.08, hy - 10 * s, hx - hr * 0.82, hy + 45 * s), fill=SKIN)
    d.ellipse((hx + hr * 0.82, hy - 10 * s, hx + hr * 1.08, hy + 45 * s), fill=SKIN)
    d.ellipse((hx - hr, hy - hr, hx + hr, hy + hr * 1.05), fill=SKIN)
    d.chord((hx - hr * 1.02, hy - hr * 1.15, hx + hr * 1.02, hy + hr * 0.45), 180, 360, fill=HAIR)
    d.pieslice((hx - hr * 1.02, hy - hr * 0.95, hx - hr * 0.2, hy + hr * 0.1), 180, 270, fill=HAIR)
    # face
    ey, ex = hy + 5 * s, 42 * s
    blink = (t % 3.3) < 0.12 and mood not in ("shock",)
    for sgn in (-1, 1):
        x = hx + sgn * ex
        if blink or mood == "sleepy":
            d.line((x - 18 * s, ey, x + 18 * s, ey), fill=BLACK, width=int(7 * s))
        elif mood == "happy":
            d.arc((x - 20 * s, ey - 14 * s, x + 20 * s, ey + 14 * s), 200, 340, fill=BLACK, width=int(7 * s))
        elif mood == "shock":
            d.ellipse((x - 22 * s, ey - 22 * s, x + 22 * s, ey + 22 * s), fill=WHITE, outline=BLACK, width=int(5 * s))
            d.ellipse((x - 7 * s, ey - 7 * s, x + 7 * s, ey + 7 * s), fill=BLACK)
        else:
            d.ellipse((x - 11 * s, ey - 13 * s, x + 11 * s, ey + 13 * s), fill=BLACK)
            d.ellipse((x - 3 * s, ey - 9 * s, x + 4 * s, ey - 2 * s), fill=WHITE)
        if mood == "worried":
            d.line((x - 22 * s, ey - 38 * s - sgn * 8 * s, x + 22 * s, ey - 38 * s + sgn * 8 * s), fill=HAIR, width=int(7 * s))
        else:
            d.line((x - 20 * s, ey - 38 * s, x + 20 * s, ey - 40 * s), fill=HAIR, width=int(7 * s))
    for sgn in (-1, 1):
        d.ellipse((hx + sgn * 70 * s - 18 * s, hy + 40 * s, hx + sgn * 70 * s + 18 * s, hy + 62 * s), fill=(240, 160, 150))
    my = hy + 62 * s
    o = max(0.0, min(1.0, mouth))
    if mood == "happy" and o < 0.15:
        d.arc((hx - 34 * s, my - 26 * s, hx + 34 * s, my + 18 * s), 20, 160, fill=BLACK, width=int(7 * s))
    elif mood == "shock":
        r = (14 + 14 * o) * s
        d.ellipse((hx - r * 0.8, my - r * 0.6, hx + r * 0.8, my + r * 1.2), fill=(120, 40, 40), outline=BLACK, width=int(4 * s))
    else:
        h = (4 + 34 * o) * s; wdt = (26 + 6 * o) * s
        d.rounded_rectangle((hx - wdt, my - 4 * s, hx + wdt, my + h), int(min(h, wdt) / 2), fill=(120, 40, 40), outline=BLACK, width=int(4 * s))


# ---------- text ----------
def draw_outlined(d, xy, text, font, fill, stroke=10, anchor="mm"):
    d.text(xy, text, font=font, fill=fill, stroke_width=stroke, stroke_fill=BLACK, anchor=anchor)


def caption_layout(words, highlight, max_w=820):
    """Two-line max caption for 1-4 words, auto-sized. Returns list of lines [(word, color)] and font size."""
    hl = {w.upper().strip(".,!?'\"") for w in highlight}
    for size in (118, 108, 98, 88, 78, 70):
        f = F(CAP_FONT, size)
        lines, cur = [], []
        for w in words:
            test = " ".join(x for x, _ in cur + [(w, None)])
            if cur and f.getlength(test) > max_w:
                lines.append(cur); cur = []
            cur.append((w, YELLOW if w.upper().strip(".,!?'\"") in hl else WHITE))
        if cur:
            lines.append(cur)
        if len(lines) <= 2 and all(f.getlength(" ".join(x for x, _ in ln)) <= max_w for ln in lines):
            return lines, size
    return lines, 70


def draw_caption(d, words, highlight, t_in, y=1270, boxes=None):
    lines, size = caption_layout(words, highlight)
    pop = 0.85 + 0.15 * ease_out_back(t_in / 0.18)
    size = int(size * pop)
    f = F(CAP_FONT, size)
    lh = int(size * 1.02)
    y0 = y - (len(lines) - 1) * lh / 2
    for i, ln in enumerate(lines):
        total = f.getlength(" ".join(w for w, _ in ln))
        x = 540 - total / 2
        for w, col in ln:
            draw_outlined(d, (x, y0 + i * lh), w, f, col, stroke=max(6, size // 11), anchor="lm")
            x += f.getlength(w + " ")
        if boxes is not None:
            boxes.append([540 - total / 2, y0 + i * lh - lh / 2, 540 + total / 2, y0 + i * lh + lh / 2])


def draw_pill(d, text, color, t_in, y=330, boxes=None):
    bgc, fg = PILL_COLORS.get(color, PILL_COLORS["dark"])
    f = F(PILL_FONT, 62)
    tw = f.getlength(text)
    k = ease_out_back(t_in / 0.25)
    x0 = 540 - tw / 2 - 40; x1 = 540 + tw / 2 + 40
    dy = (1 - k) * -60
    d.rounded_rectangle((x0, y - 50 + dy, x1, y + 50 + dy), 50, fill=bgc, outline=BLACK, width=6)
    d.text((540, y + dy), text, font=f, fill=fg, anchor="mm")
    if boxes is not None:
        boxes.append([x0, y - 50, x1, y + 50])


# ---------- audio helpers ----------
def blip(sr, f0=880, dur=0.07, vol=0.12):
    n = int(sr * dur); x = np.arange(n) / sr
    return (vol * np.sin(2 * np.pi * (f0 + 600 * x / dur) * x) * np.exp(-x * 40)).astype(np.float32)


def build_audio(sr, clips, lead=0.15, gap=0.14, tail=0.6):
    segs, times, pos = [], [], int(lead * sr)
    out_len = pos + sum(len(c) for c in clips) + int(gap * sr) * (len(clips) - 1) + int(tail * sr)
    out = np.zeros(out_len, dtype=np.float32)
    for c in clips:
        out[pos:pos + len(c)] += c
        b = blip(sr); out[max(0, pos - len(b)):pos][:len(b)] += b[:min(len(b), pos)]
        times.append((pos / sr, (pos + len(c)) / sr))
        pos += len(c) + int(gap * sr)
    return out, times


def envelope(audio, sr, n_frames):
    hop = sr / FPS; env = np.zeros(n_frames)
    for i in range(n_frames):
        a = audio[int(i * hop):int((i + 1) * hop)]
        env[i] = np.sqrt(np.mean(a ** 2)) if len(a) else 0
    m = np.percentile(env[env > 0], 95) if np.any(env > 0) else 1
    return np.clip(env / (m + 1e-6), 0, 1)


def word_timings(text, start, end):
    words = text.split()
    weights = [len(w.strip(".,!?")) + 2 for w in words]
    tot = sum(weights); t = start; out = []
    for w, wt in zip(words, weights):
        d = (end - start) * wt / tot
        out.append((w, t, t + d)); t += d
    return out


def chunk_words(wt, max_words=3, max_chars=16):
    chunks, cur = [], []
    for w in wt:
        txt = " ".join(x[0] for x in cur + [w])
        if cur and (len(cur) >= max_words or len(txt) > max_chars or cur[-1][0][-1] in ".,!?"):
            chunks.append(cur); cur = []
        cur.append(w)
    if cur:
        chunks.append(cur)
    return [(" ".join(x[0] for x in c), c[0][1], c[-1][2]) for c in chunks]


def srt_time(t):
    ms = int(round(t * 1000)); h, ms = divmod(ms, 3600000); m, ms = divmod(ms, 60000); s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


# ---------- main ----------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("spec"); ap.add_argument("--out", required=True)
    ap.add_argument("--voice", default="models/voice.onnx")
    ap.add_argument("--max-seconds", type=float, default=29.0)
    a = ap.parse_args()
    spec = json.load(open(a.spec))
    os.makedirs(a.out, exist_ok=True)
    lines = spec["lines"]
    texts = [ln["text"] for ln in lines]

    ls = float(spec.get("length_scale", 0.95))
    sr, clips = tts.synth_lines(texts, a.voice, os.path.join(a.out, "tts"), ls)
    audio, times = build_audio(sr, clips)
    dur = len(audio) / sr
    if dur > a.max_seconds:  # speed up once to fit, never below 0.8
        ls2 = max(0.8, ls * a.max_seconds / dur)
        print(f"[render] {dur:.1f}s too long, re-synth at length_scale {ls2:.2f}")
        sr, clips = tts.synth_lines(texts, a.voice, os.path.join(a.out, "tts"), ls2)
        audio, times = build_audio(sr, clips); dur = len(audio) / sr
    wav = os.path.join(a.out, "voice.wav"); tts.write_wav(wav, sr, audio)
    n_frames = int(math.ceil(dur * FPS))
    env = envelope(audio, sr, n_frames)

    # captions
    cap_chunks = []
    for ln, (s0, e0) in zip(lines, times):
        for txt, cs, ce in chunk_words(word_timings(ln["text"], s0, e0)):
            cap_chunks.append(dict(text=txt, start=cs, end=ce, hl=ln.get("highlight", [])))
    for i in range(len(cap_chunks) - 1):  # hold caption until the next one
        cap_chunks[i]["end"] = max(cap_chunks[i]["end"], cap_chunks[i + 1]["start"])
    with open(os.path.join(a.out, "video.srt"), "w") as f:
        for i, c in enumerate(cap_chunks, 1):
            f.write(f"{i}\n{srt_time(c['start'])} --> {srt_time(c['end'])}\n{c['text']}\n\n")

    out_mp4 = os.path.join(a.out, "video.mp4")
    ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                           "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-i", wav,
                           "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-c:v", "libx264", "-preset", "medium",
                           "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-ar", "48000",
                           "-movflags", "+faststart", "-shortest", out_mp4], stdin=subprocess.PIPE)
    layout = {"text_boxes": [], "safe": SAFE}
    for fi in range(n_frames):
        t = fi / FPS
        li = 0
        for k, (s0, e0) in enumerate(times):
            if t >= s0 - 0.02:
                li = k
        ln = lines[li]; s0 = times[li][0]
        scene = ln.get("scene", "room")
        frame = background("dark" if scene == "dark" else "room").copy()
        d = ImageDraw.Draw(frame)
        close = scene == "closeup"
        draw_character(d, t, ln.get("mood", "neutral"), env[fi] if s0 <= t <= times[li][1] else 0,
                       scale=1.35 if close else 1.0, top=520 if close else 600, xray=(scene == "dark"))
        lt = t - s0
        if ln.get("prop"):
            k = ease_out_back(lt / 0.3)
            size = max(1, int(230 * k))
            em = emoji_img(ln["prop"], 230).resize((size, size), Image.LANCZOS)
            wob = math.sin(t * 3) * 8
            frame.paste(em, (int(800 - size / 2), int(760 - size / 2 + wob)), em)
        boxes = layout["text_boxes"] if fi % 15 == 0 else None
        if ln.get("pill"):
            draw_pill(d, ln["pill"].upper(), ln.get("pill_color", "dark"), lt, boxes=boxes)
        cur = next((c for c in cap_chunks if c["start"] - 0.05 <= t < c["end"] + (0.4 if c is cap_chunks[-1] else 0)), None)
        if cur:
            draw_caption(d, cur["text"].upper().split(), [h.upper() for h in cur["hl"]], t - cur["start"], boxes=boxes)
        # gentle punch-in per line
        z = 1.0 + 0.04 * min(1, max(0, lt) / 3)
        if z > 1.001:
            cw, ch = int(W / z), int(H / z)
            frame = frame.crop(((W - cw) // 2, (H - ch) // 2, (W - cw) // 2 + cw, (H - ch) // 2 + ch)).resize((W, H), Image.BILINEAR)
        ff.stdin.write(frame.tobytes())
    ff.stdin.close()
    if ff.wait() != 0:
        raise SystemExit("ffmpeg failed")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", "1.2", "-i", out_mp4, "-frames:v", "1",
                    os.path.join(a.out, "cover.jpg")], check=True)
    meta = {k: spec.get(k) for k in ("id", "title", "caption", "youtube_description", "hashtags", "sources", "topic")}
    meta.update(duration=round(dur, 2), lines=texts, captions=[c["text"] for c in cap_chunks])
    json.dump(meta, open(os.path.join(a.out, "meta.json"), "w"), indent=2)
    json.dump(layout, open(os.path.join(a.out, "layout.json"), "w"))
    print(f"[render] wrote {out_mp4} ({dur:.1f}s, {n_frames} frames)")


if __name__ == "__main__":
    main()
