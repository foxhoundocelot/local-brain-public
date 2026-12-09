# 94e_voice.py - Dec 6: Local-Brain's own voice for spoken warnings (status panels). Op 'voice' {text} -> {type: audio/wav, data: base64}.
# Made on the hub's CPU by Tools\lb_voice.py in its own venv (Tools\Setup-Voice.bat), a few seconds the first time, then cached by text
# in Panel\voice-cache\ (newest 200 kept). No venv or no models: {error}, and the panel speaks with its own Android voice instead.
import base64, hashlib, subprocess
PANEL_OPS = tuple(PANEL_OPS) + ('voice',)
VOICE_PY = os.environ.get('LB_VOICE_PY', r'D:\LocalAI-Tools\venv-voicefx\Scripts\python.exe')
VOICE_DIR = J(HERE, 'voice-cache')
VOICE_LOCK = threading.Lock()


def phone_voice(a):
    text = ' '.join(str(a.get('text') or '').split())[:300]
    if not text: raise RuntimeError('Nothing to say.')
    script = J(ROOT, 'Tools', 'lb_voice.py')
    if not (os.path.isfile(VOICE_PY) and os.path.isfile(script)): return {'error': 'no voice on this hub (Tools\\Setup-Voice.bat)'}
    os.makedirs(VOICE_DIR, exist_ok=True)
    f = J(VOICE_DIR, hashlib.sha1(text.encode('utf-8')).hexdigest()[:20] + '.wav')
    with VOICE_LOCK:
        if not os.path.isfile(f):
            try:
                r = subprocess.run([VOICE_PY, script, '--text', text, '--out', f + '.tmp.wav'], capture_output=True, text=True, timeout=60,
                                   creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
                if r.returncode != 0 or not os.path.isfile(f + '.tmp.wav'):
                    plog('voice: could not make a clip (%s)' % (r.stderr or r.stdout or '').strip()[-200:]); return {'error': 'voice failed'}
                os.replace(f + '.tmp.wav', f)
            except Exception as e:
                plog('voice: %r' % e); return {'error': 'voice failed'}
            try:
                old = sorted((J(VOICE_DIR, n) for n in os.listdir(VOICE_DIR) if n.endswith('.wav')), key=os.path.getmtime)
                for o in old[:-200]: os.remove(o)
            except OSError: pass
    with open(f, 'rb') as fh: return {'type': 'audio/wav', 'data': base64.b64encode(fh.read()).decode()}


_phone_op_before_voice = phone_op
def phone_op(did, op, a):
    if op == 'voice': return phone_voice(a)
    return _phone_op_before_voice(did, op, a)
