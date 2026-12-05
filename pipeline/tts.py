"""Text to speech with Piper (free, runs on CPU). Falls back to a test tone when FAKE_TTS=1."""
import os, wave, numpy as np

SR_FAKE = 22050

def synth_lines(lines, model_path, out_dir, length_scale=1.0):
    """Returns (sample_rate, list of float32 arrays), one per line."""
    os.makedirs(out_dir, exist_ok=True)
    if os.environ.get("FAKE_TTS") == "1":
        clips = []
        for t in lines:
            n = int(SR_FAKE * max(1.0, 0.065 * len(t)) * length_scale)
            x = np.linspace(0, n / SR_FAKE, n)
            env = (np.sin(x * 2 * np.pi * 3) > 0).astype(np.float32) * 0.8 + 0.2
            clips.append((0.2 * np.sin(2 * np.pi * 180 * x) * env).astype(np.float32))
        return SR_FAKE, clips
    try:
        from piper_tts import PiperVoice, SynthesisConfig
    except ImportError:
        from piper import PiperVoice, SynthesisConfig
    voice = PiperVoice.load(model_path)
    cfg = SynthesisConfig(length_scale=length_scale, normalize_audio=True)
    clips, sr = [], None
    for i, t in enumerate(lines):
        p = os.path.join(out_dir, f"line{i:02d}.wav")
        with wave.open(p, "wb") as w:
            voice.synthesize_wav(t, w, syn_config=cfg)
        with wave.open(p, "rb") as r:
            sr = r.getframerate()
            a = np.frombuffer(r.readframes(r.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
        clips.append(trim(a, sr))
    return sr, clips

def trim(a, sr, thr=0.01):
    idx = np.where(np.abs(a) > thr)[0]
    if len(idx) == 0:
        return a
    s = max(0, idx[0] - int(0.03 * sr)); e = min(len(a), idx[-1] + int(0.06 * sr))
    return a[s:e]

def write_wav(path, sr, a):
    a = np.clip(a, -1, 1)
    with wave.open(path, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes((a * 32767).astype(np.int16).tobytes())
