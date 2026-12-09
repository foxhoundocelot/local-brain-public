# lb_voice.py - Local-Brain's own voice (Dec 6 2026, Owner picked sample 7): a calm, flat, slightly robotic male "ship computer".
# Kokoro voices am_michael 30% + am_onyx 70% (stock voices, blended), pitch pulled 70% toward its average (monotone), then a light
# metallic speaker effect and a short lead-in so speakers that are waking up do not swallow the first word.
# Run with the voice venv (Tools\Setup-Voice.bat makes it):  D:\LocalAI-Tools\venv-voicefx\Scripts\python.exe lb_voice.py --text "..." --out x.wav
# Needs the Kokoro models (read only): LB_KOKORO_MODELS or D:\KCVoice\Kokoro\models (kokoro-v1.0.onnx + voices-v1.0.bin).
import argparse, os, re, sys
import numpy as np, soundfile as sf

MODELS = os.environ.get('LB_KOKORO_MODELS', r'D:\KCVoice\Kokoro\models')
MIX = (('am_michael', .3), ('am_onyx', .7)); SPEED = .9; KEEP = .3          # KEEP = how much of the natural rise and fall stays


def spoken(t):
    """make cluster names and units sound right"""
    t = ' '.join(str(t).split())[:300]
    t = re.sub(r'(\d+)\s*\u00b0\s*C\b', r'\1 degrees', t)
    t = re.sub(r'\bMSI\b', 'M S I', t); t = re.sub(r'\bGE(\d+)', r'G E \1', t); t = re.sub(r'\bAM5\b', 'A M 5', t)
    t = re.sub(r'\bZ440\b', 'Z 4 40', t); t = re.sub(r'\bRTX\b', 'R T X', t); t = re.sub(r'\bGPU\b', 'G P U', t); t = re.sub(r'\bCPU\b', 'C P U', t)
    return t


def robot(s, sr):
    s = s.astype(np.float32); d = int(sr * 0.007); c = s.copy(); c[d:] += 0.45 * s[:-d]           # short comb: metallic ring
    t = np.arange(len(c)) / sr; c = c * (0.82 + 0.18 * np.sin(2 * np.pi * 55 * t))           # light ring-mod buzz
    a = np.exp(-2 * np.pi * 150 / sr); y = np.zeros_like(c); p = 0.0; px = 0.0                 # high-pass ~150 Hz
    for i, x in enumerate(c): p = a * (p + x - px); px = x; y[i] = p
    b = np.exp(-2 * np.pi * 5000 / sr); z = np.zeros_like(y); q = 0.0                          # low-pass ~5 kHz
    for i, x in enumerate(y): q = (1 - b) * x + b * q; z[i] = q
    return (z / (np.abs(z).max() + 1e-6) * 0.9).astype(np.float32)


def make(text, out):
    from kokoro_onnx import Kokoro
    k = Kokoro(os.path.join(MODELS, 'kokoro-v1.0.onnx'), os.path.join(MODELS, 'voices-v1.0.bin'))
    v = sum(k.get_voice_style(n) * w for n, w in MIX)
    s, sr = k.create(spoken(text), voice=v, speed=SPEED, lang='en-us')
    try:
        import pyworld as pw
        x = s.astype(np.float64); f0, t = pw.harvest(x, sr, f0_floor=60, f0_ceil=300)
        sp = pw.cheaptrick(x, f0, t, sr); ap = pw.d4c(x, f0, t, sr); on = f0 > 0
        if on.any():
            m = np.log(f0[on]).mean(); f0[on] = np.exp(m + KEEP * (np.log(f0[on]) - m)); s = pw.synthesize(f0, sp, ap, sr)
    except ImportError:
        pass                                                                                     # no pyworld: natural pitch
    y = robot(s, sr)
    y = np.concatenate([np.zeros(int(sr * .7), np.float32), y, np.zeros(int(sr * .3), np.float32)])
    sf.write(out, y, sr, subtype='PCM_16')


if __name__ == '__main__':
    ap = argparse.ArgumentParser(); ap.add_argument('--text', required=True); ap.add_argument('--out', required=True)
    a = ap.parse_args(); make(a.text, a.out); print(a.out)
