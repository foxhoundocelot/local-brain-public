# bb_voice.py - one spoken line for Thoth, with the KC voice station's Kokoro (D:\KCVoice\Kokoro, read only: its models).
# Run with that station's own Python:  D:\KCVoice\Kokoro\venv\Scripts\python.exe bb_voice.py --text "..." --voice af_heart --out <dir>
# Writes <out>\<time>_<words>.wav and prints its path. Runs on the hub's CPU (Kokoro is small: about real time). Nov 29 2026.
import argparse, os, re, sys, time
from pathlib import Path
KOK = Path(os.environ.get('BB_KOKORO', r'D:\KCVoice\Kokoro'))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--text', required=True); ap.add_argument('--voice', default='af_heart')
    ap.add_argument('--speed', type=float, default=1.0); ap.add_argument('--out', required=True)
    ap.add_argument('--list', action='store_true')
    a = ap.parse_args()
    from kokoro_onnx import Kokoro
    import soundfile as sf
    k = Kokoro(str(KOK / 'models' / 'kokoro-v1.0.onnx'), str(KOK / 'models' / 'voices-v1.0.bin'))
    names = [v for v in k.get_voices() if v[:2] in ('af', 'am', 'bf', 'bm')]
    if a.list: print(' '.join(names)); return
    if a.voice not in names: sys.exit('Unknown voice %s. English voices: %s' % (a.voice, ' '.join(names)))
    text = ' '.join(a.text.split())[:4000]
    s, sr = k.create(text, voice=a.voice, speed=max(0.5, min(2.0, a.speed)), lang='en-gb' if a.voice[0] == 'b' else 'en-us')
    name = re.sub(r'[^a-z0-9]+', '_', text.lower())[:40].strip('_') or 'line'
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    p = out / ('%s_%s.wav' % (time.strftime('%Y%m%d-%H%M%S'), name))
    sf.write(str(p), s, sr, subtype='PCM_16')
    print(p)


if __name__ == '__main__':
    main()
