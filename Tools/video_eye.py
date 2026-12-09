# video_eye.py - Local-Brain's "video eye": a local AI that watches a video and answers questions about it.
# Nothing leaves this PC. It runs a video-capable model (Qwen3.8-27B by default) in its own llama.cpp server,
# on the card with enough free memory (on the owner's hub that is the Tesla P40), books that card on the
# Callosum board while it runs, and lets go of it again when done.
#
#   python video_eye.py status                       what model, which card, is it running
#   python video_eye.py ask <video> "question"       [--start 30 --length 30 --fps 1 --keep]
#   python video_eye.py start | stop                 keep the model loaded between questions / unload it
#   python video_eye.py setup [--model qwen3.8-27b]  download what is missing (the model's "eyes" file, the model)
#
# Used by: localbrain_mcp.py (watch_video tool), Tools\video_bench.py (benchmark vs Gemini), Watch-Video.bat.
# Plain Python 3, no extra packages. Needs ffmpeg (Tools\ffmpeg\, on PATH, or LB_FFMPEG).
# Dec 8 2026, video-eye branch.
import argparse, base64, glob, json, os, re, shutil, subprocess, sys, tempfile, time, urllib.request, urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get('LOCALAI_ROOT') or os.path.dirname(HERE)
MODELS = os.path.join(ROOT, 'models')
LOGS = os.path.join(ROOT, 'Logs')
STATE = os.path.join(LOGS, 'video-eye.json')          # pid, port, model, card of the running server
SERVER_LOG = os.path.join(LOGS, 'video-eye-server.txt')
PORT = int(os.environ.get('LB_VIDEO_PORT', '8087'))
CHAT = 'video-eye'                                     # name on the Callosum board
HUD_CROP = (0.85, 0.0, 0.15, 0.26)                     # KC minimap corner (top right) as x,y,w,h fractions; LB_HUD_CROP overrides
HUD_QUESTION = ('This is the minimap corner of a video game screen, cut out on its own. A working minimap shows streets, '
                'blocks and markers. Does it ever turn solid black or one flat colour with no map drawn? Answer one line per time '
                'it happens: SECOND | minimap goes solid black or flat colour | how sure (medium or high). If it never does, answer exactly: NONE.')
IDLE_MIN = 20                                          # --keep: the server unloads itself after this many idle minutes
WIN = os.name == 'nt'

# The models it knows, best first. 'need' = free card memory in MiB (model + eyes + room for ~30 frames).
# Files are looked for anywhere under models\ (first hit wins); 'get' = where setup downloads a missing one.
MODELS_KNOWN = [
    {'id': 'qwen3.8-27b', 'name': 'Qwen3.8 27B (best, needs a 24 GB card)', 'need': 21000, 'ctx': 32768,
     'model': ['*Qwen3.8-27B*Q4_K_M*.gguf', '*Qwen3.8-27B*.gguf'], 'mmproj': ['mmproj*Qwen3.8-27B*.gguf'],
     'get_model': 'https://huggingface.co/bartowski/Qwen3.8-27B-GGUF/resolve/main/Qwen3.8-27B-Q4_K_M.gguf',
     'get_mmproj': 'https://huggingface.co/bartowski/Qwen3.8-27B-GGUF/resolve/main/mmproj-Qwen3.8-27B-f16.gguf',
     'video': True},
    {'id': 'gemma-4-31b', 'name': 'Gemma 4 31B (second opinion, needs a 24 GB card)', 'need': 22000, 'ctx': 32768,   # 30 s at 1 fps is ~25.7K tokens on Gemma: 24576 was too small, video fell back to pictures
     'model': ['*gemma-4-31B*.gguf'], 'mmproj': ['mmproj*gemma-4-31B*.gguf'],
     'get_model': 'https://huggingface.co/ggml-org/gemma-4-31B-it-GGUF/resolve/main/gemma-4-31B-it-Q4_0.gguf',
     'get_mmproj': 'https://huggingface.co/ggml-org/gemma-4-31B-it-GGUF/resolve/main/mmproj-gemma-4-31B-it-Q8_0.gguf',
     'video': True},
    {'id': 'qwen3.6-35b-a3b', 'name': 'Qwen3.6 35B-A3B (quick, 8 GB card + 32 GB system memory)', 'need': 7000, 'ctx': 24576,
     'model': ['*Qwen3.6-35B-A3B*.gguf'], 'mmproj': ['mmproj*Qwen3.6-35B-A3B*.gguf'],
     'get_model': 'https://huggingface.co/unsloth/Qwen3.6-35B-A3B-GGUF/resolve/main/Qwen3.6-35B-A3B-UD-Q4_K_M.gguf',
     'get_mmproj': 'https://huggingface.co/unsloth/Qwen3.6-35B-A3B-GGUF/resolve/main/mmproj-F16.gguf',
     'mmproj_save_as': 'mmproj-Qwen3.6-35B-A3B-F16.gguf', 'video': True,
     'moe_ram': 99, 'ram_gb': 24},      # mixture model: the experts sit in system memory, the rest + the eyes on the card
    {'id': 'qwen3.5-9b', 'name': 'Qwen3.5 9B (small, fits an 8 GB card)', 'need': 7600, 'ctx': 24576,
     'model': ['*Qwen3.5-9B*Q4_K_M*.gguf', '*Qwen3.5-9B*.gguf'], 'mmproj': ['mmproj*Qwen3.5-9B*.gguf'],
     'get_model': 'https://huggingface.co/unsloth/Qwen3.5-9B-GGUF/resolve/main/Qwen3.5-9B-Q4_K_M.gguf',
     'get_mmproj': 'https://huggingface.co/unsloth/Qwen3.5-9B-GGUF/resolve/main/mmproj-F16.gguf',
     'mmproj_save_as': 'mmproj-Qwen3.5-9B-F16.gguf', 'video': True},
]
BY_ID = {m['id']: m for m in MODELS_KNOWN}


class EyeError(Exception):
    """a problem said in plain words, shown to the user as it is"""


# ----------------------------------------------------------------------------- finding things
def find_ffmpeg():
    for c in (os.environ.get('LB_FFMPEG'), os.path.join(HERE, 'ffmpeg', 'bin', 'ffmpeg.exe'), os.path.join(HERE, 'ffmpeg', 'ffmpeg.exe'),
              shutil.which('ffmpeg')):
        if c and os.path.isfile(c): return c
    for base in (HERE, os.path.join(ROOT, 'Tools')):   # ffmpeg is not in git: a worktree copy finds the live Toolsfmpeg
        for c in glob.glob(os.path.join(base, 'ffmpeg', '**', 'ffmpeg.exe'), recursive=True):
            return c
    return None


def find_server():
    """llama.cpp-video\\ (a newer llama.cpp just for this, so the chat model's copy is never touched) before llama.cpp\\"""
    exe = 'llama-server.exe' if WIN else 'llama-server'
    for d in (os.environ.get('LB_VIDEO_LLAMA'), os.path.join(ROOT, 'llama.cpp-video'), os.path.join(ROOT, 'llama.cpp')):
        if d and os.path.isfile(os.path.join(d, exe)): return os.path.join(d, exe)
    return shutil.which(exe)


def find_file(patterns):
    for pat in patterns:
        hits = sorted(glob.glob(os.path.join(MODELS, '**', pat), recursive=True))
        hits = [h for h in hits if not h.endswith('.part') and ('mmproj' in pat.lower() or 'mmproj' not in os.path.basename(h).lower())]
        if hits: return hits[0]
    return None


def model_files(m):
    return find_file(m['model']), find_file(m['mmproj'])


def installed():
    out = []
    for m in MODELS_KNOWN:
        g, p = model_files(m)
        out.append(dict(m, model_path=g, mmproj_path=p, ready=bool(g and p)))
    return out


def cards(server=None):
    """llama.cpp's own list: [{'id': 'CUDA0', 'name': 'Tesla P40', 'total': 24438, 'free': 23000}]"""
    server = server or find_server()
    if not server: return []
    try:
        p = subprocess.run([server, '--list-devices'], capture_output=True, text=True, timeout=60, **_hidden())
    except Exception:
        return []
    out = []
    for line in (p.stdout + '\n' + p.stderr).splitlines():
        mm = re.match(r'^\s*(CUDA\d+|Vulkan\d+|ROCm\d+)\s*:\s*(.+?)\s*\((\d+)\s*MiB,\s*(\d+)\s*MiB free\)', line)
        if mm: out.append({'id': mm.group(1), 'name': mm.group(2), 'total': int(mm.group(3)), 'free': int(mm.group(4))})
    return out


def board_name(card):
    """Callosum part name for a card on this PC, e.g. 'Tesla P40' -> 'dell:p40' on the hub"""
    pc = os.environ.get('LB_BOARD_PC') or ('dell' if os.environ.get('COMPUTERNAME', '').upper() == 'HUB-PC' else
                                          os.environ.get('COMPUTERNAME', 'this-pc').lower())
    n = card['name'].lower()
    for key in ('p40', 'm40', '1660', '5060', '2060', '3060', '1650', 'p100'):
        if key in n: return '%s:%s' % (pc, '2060s' if key == '2060' else key)
    return '%s:%s' % (pc, re.sub(r'[^a-z0-9]+', '', n)[-8:] or 'gpu')


def choose(model_id=None, server=None):
    """(model, card): the best installed model that fits a card with enough free memory right now"""
    have = [m for m in installed() if m['ready']]
    if model_id:
        have = [m for m in have if m['id'] == model_id]
        if not have:
            raise EyeError('The %s video model is not downloaded yet. Double-click Video-Eye-Setup.bat (or run: python video_eye.py setup --model %s).'
                           % (model_id, model_id))
    if not have:
        raise EyeError('No video model is downloaded yet. Double-click Video-Eye-Setup.bat first.')
    cs = cards(server)
    if not cs:
        raise EyeError('llama.cpp does not see a graphics card on this PC, so the video eye cannot run here.')
    pref = os.environ.get('LB_VIDEO_CARD', '').lower()           # e.g. "p40" to force a card
    for m in have:
        fit = [c for c in cs if c['free'] >= m['need'] and (not pref or pref in c['name'].lower())]
        fit.sort(key=lambda c: -c['free'])
        if fit: return m, fit[0]
    best = max(cs, key=lambda c: c['free'])
    raise EyeError('No card has enough free memory right now. The best one, %s, has %.1f GB free; the smallest video model you have needs %.1f GB. '
                   'Something else is probably using it (pictures / 3D in ComfyUI?). Try again when it is idle.'
                   % (best['name'], best['free'] / 1024.0, min(m['need'] for m in have) / 1024.0))


# ----------------------------------------------------------------------------- the Callosum board
def board(*args):
    tool = os.path.join(HERE, 'callosum.py')
    if not os.path.isfile(tool): return 0, ''                  # no board on this install (public build without it): just go
    try:
        p = subprocess.run([sys.executable, tool] + list(args), capture_output=True, text=True, timeout=30, **_hidden())
        return p.returncode, (p.stdout + p.stderr).strip()
    except Exception as e:
        return 0, str(e)


# ----------------------------------------------------------------------------- the server
def _hidden():
    return {'creationflags': 0x08000000} if WIN else {}       # CREATE_NO_WINDOW: no black window pops up on the hub


def read_state():
    try:
        with open(STATE, encoding='utf-8') as f: return json.load(f)
    except Exception:
        return None


def write_state(st):
    os.makedirs(LOGS, exist_ok=True)
    tmp = STATE + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f: json.dump(st, f, indent=1)
    os.replace(tmp, STATE)


def http(path, body=None, timeout=10, port=None):
    url = 'http://127.0.0.1:%d%s' % (port or PORT, path)
    req = urllib.request.Request(url, data=None if body is None else json.dumps(body).encode('utf-8'),
                                 headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode('utf-8', 'replace') or 'null')


def alive(port=None):
    try: return (http('/health', timeout=3, port=port) or {}).get('status') == 'ok'
    except Exception: return False


def pid_running(pid):
    if not pid: return False
    if WIN:
        p = subprocess.run(['tasklist', '/FI', 'PID eq %d' % pid, '/NH'], capture_output=True, text=True, **_hidden())
        return str(pid) in p.stdout
    try: os.kill(pid, 0); return True
    except OSError: return False


def start(model_id=None, keep=False, wait=600):
    """loads the model; returns the state dict. Already running (any model, unless a different one is asked for) = reuse."""
    st = read_state()
    if st and alive(st.get('port')) and (not model_id or st.get('model') == model_id):
        st['last_used'] = time.time(); write_state(st); return st
    if st: stop(quiet=True)
    server = find_server()
    if not server: raise EyeError('llama.cpp is not installed (no llama-server). Run Video-Eye-Setup.bat.')
    ff = find_ffmpeg()
    m, card = choose(model_id, server)
    part = board_name(card)
    code, text = board('check', part)
    if code != 0:
        raise EyeError('The %s is booked on the Callosum board, so the video eye waits: %s' % (card['name'], text.splitlines()[-1] if text else ''))
    board('claim', CHAT, part, '--doing', 'video eye: %s' % m['id'], '--mins', str(IDLE_MIN + 10))
    args = [server, '-m', m['model_path'], '--mmproj', m['mmproj_path'], '--device', card['id'], '-ngl', '99'] + \
           (['--n-cpu-moe', str(m['moe_ram'])] if m.get('moe_ram') else []) + [
            '-c', str(m['ctx']), '--host', '127.0.0.1', '--port', str(PORT), '--jinja', '--no-webui',
            '-fa', 'auto', '--parallel', '1', '--threads', str(max(4, (os.cpu_count() or 8) // 2))]
    env = dict(os.environ)
    env.pop('CUDA_VISIBLE_DEVICES', None); env.pop('CUDA_DEVICE_ORDER', None)
    if ff: env['PATH'] = os.path.dirname(ff) + os.pathsep + env.get('PATH', '')       # llama.cpp calls ffmpeg to read videos
    os.makedirs(LOGS, exist_ok=True)
    log = open(SERVER_LOG, 'w', encoding='utf-8', errors='replace')
    p = subprocess.Popen(args, stdout=log, stderr=subprocess.STDOUT, env=env, cwd=os.path.dirname(server), **_hidden())
    st = {'pid': p.pid, 'port': PORT, 'model': m['id'], 'model_name': m['name'], 'card': card['name'], 'card_id': card['id'],
          'board': part, 'started': time.time(), 'last_used': time.time(), 'keep': bool(keep)}
    write_state(st)
    if keep: spawn_watchdog()
    t0 = time.time()
    while time.time() - t0 < wait:
        if p.poll() is not None:
            board('release', CHAT)
            raise EyeError('The video model stopped while loading (exit %s). Last lines of %s:\n%s' % (p.returncode, SERVER_LOG, tail(SERVER_LOG)))
        if alive(): return st
        time.sleep(2)
    stop(quiet=True)
    raise EyeError('The video model did not finish loading in %d minutes. See %s.' % (wait // 60, SERVER_LOG))


def stop(quiet=False):
    st = read_state()
    if st and st.get('pid') and pid_running(st['pid']):
        if WIN: subprocess.run(['taskkill', '/PID', str(st['pid']), '/T', '/F'], capture_output=True, **_hidden())
        else:
            try: os.kill(st['pid'], 15)
            except OSError: pass
    board('release', CHAT)
    try: os.remove(STATE)
    except OSError: pass
    return 'Video eye unloaded; the card is free again.' if st else ('Video eye was not running.' if not quiet else '')


def spawn_watchdog():
    """a small background helper: keeps the board booking fresh while the model is loaded, unloads it after IDLE_MIN idle minutes"""
    try:
        subprocess.Popen([sys.executable, os.path.abspath(__file__), '_watch'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         stdin=subprocess.DEVNULL, cwd=HERE, close_fds=True,
                         **({'creationflags': 0x08000000 | 0x00000008 | 0x00000200} if WIN else {'start_new_session': True}))
    except Exception:
        pass


def watch():
    while True:
        time.sleep(60)
        st = read_state()
        if not st or not pid_running(st.get('pid')):
            if st: stop(quiet=True)
            return
        if not st.get('keep'): continue                       # a one-question run stops itself
        if time.time() - st.get('last_used', 0) > IDLE_MIN * 60:
            stop(quiet=True); return
        board('extend', CHAT, '--mins', str(IDLE_MIN + 10))


def idle_check():
    """called on every use: a kept server that sat unused for IDLE_MIN minutes is unloaded"""
    st = read_state()
    if st and st.get('keep') and time.time() - st.get('last_used', 0) > IDLE_MIN * 60: stop(quiet=True)


def tail(path, n=12):
    try:
        with open(path, encoding='utf-8', errors='replace') as f: return ''.join(f.readlines()[-n:])
    except OSError: return ''


# ----------------------------------------------------------------------------- video in
def probe_length(ff, path):
    p = subprocess.run([ff, '-hide_banner', '-i', path], capture_output=True, text=True, **_hidden())
    mm = re.search(r'Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)', p.stderr)
    return int(mm.group(1)) * 3600 + int(mm.group(2)) * 60 + float(mm.group(3)) if mm else None


def parse_crop(v):
    """'x,y,w,h' fractions (or a tuple) -> tuple of 4 floats inside 0..1; None/'' -> the KC minimap corner (or LB_HUD_CROP)"""
    if v in (None, '', True): v = os.environ.get('LB_HUD_CROP') or HUD_CROP
    if isinstance(v, str): v = [x for x in v.replace(' ', '').split(',') if x]
    try: x, y, w, h = [float(t) for t in v]
    except (TypeError, ValueError): raise EyeError('A crop is four fractions x,y,w,h, for example 0.85,0,0.15,0.26')
    if not (0 <= x < 1 and 0 <= y < 1 and 0 < w <= 1 - x + 1e-9 and 0 < h <= 1 - y + 1e-9):
        raise EyeError('The crop %s is outside the picture: x,y,w,h are fractions of the width / height.' % ','.join('%g' % t for t in (x, y, w, h)))
    return (x, y, w, h)


def video_filter(fps, width, crop=None):
    vf = "fps=%g,scale='min(%d,iw)':-2" % (fps, width)
    if crop:
        x, y, w, h = crop                                     # even sizes for libx264
        vf = "crop=trunc(iw*%g/2)*2:trunc(ih*%g/2)*2:trunc(iw*%g):trunc(ih*%g),%s" % (w, h, x, y, vf)
    return vf


def cut(ff, src, start, length, fps, width, out, crop=None):
    """the part to look at, at `fps` pictures a second and at most `width` wide (fewer pictures = faster, fits the model);
    crop = (x, y, w, h) fractions: only that part of the picture (e.g. the minimap corner)"""
    a = [ff, '-v', 'error', '-y']
    if start: a += ['-ss', '%.2f' % start]
    a += ['-i', src]
    if length: a += ['-t', '%.2f' % length]
    a += ['-an', '-vf', video_filter(fps, width, crop), '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '23',
          '-pix_fmt', 'yuv420p', out]
    p = subprocess.run(a, capture_output=True, text=True, **_hidden())
    if p.returncode != 0 or not os.path.isfile(out): raise EyeError('ffmpeg could not read the video: %s' % (p.stderr or '')[-300:])


def frames(ff, clip, outdir):
    p = subprocess.run([ff, '-v', 'error', '-y', '-i', clip, '-q:v', '4', os.path.join(outdir, 'f_%04d.jpg')], capture_output=True, text=True, **_hidden())
    return sorted(glob.glob(os.path.join(outdir, 'f_*.jpg')))


def b64(path):
    with open(path, 'rb') as f: return base64.b64encode(f.read()).decode('ascii')


SYSTEM = ('You watch videos for the owner of this PC and answer in plain, short sentences. Say only what you can really see. '
          'When you name a moment, give the time in seconds from the start of the video you were shown.')


def ask(video, question, start_s=0.0, length=None, fps=1.0, width=896, max_frames=60, model_id=None, keep=False, max_tokens=900, crop=None):
    """watch (part of) a video and answer. Returns dict(answer, seconds, model, card, frames, mode).
    crop = (x, y, w, h) fractions: look only at that part of the picture (see parse_crop / HUD_CROP)."""
    idle_check()
    if not os.path.isfile(video): raise EyeError('Video not found: %s' % video)
    ff = find_ffmpeg()
    if not ff: raise EyeError('ffmpeg is missing. Put it in %s or on the PATH.' % os.path.join(HERE, 'ffmpeg'))
    total = probe_length(ff, video)
    if length is None and total: length = max(0.5, total - (start_s or 0))
    if length and length * fps > max_frames:                      # long video: fewer pictures a second so it still fits
        fps = max(0.1, max_frames / float(length))
    t0 = time.time()
    st = start(model_id, keep=keep)
    work = tempfile.mkdtemp(prefix='video-eye-')
    try:
        clip = os.path.join(work, 'clip.mp4')
        cut(ff, video, start_s, length, fps, width, clip, crop)
        mode, ans = 'video', None
        try:                                                      # 1st: llama.cpp's own video input (keeps the time order)
            ans = chat([{'type': 'input_video', 'input_video': {'data': b64(clip)}},
                        {'type': 'text', 'text': question}], max_tokens)
        except EyeError as e:
            if 'refused the request' not in str(e): raise          # no answer at all = a real problem, not an old llama.cpp
            ans = None
        if ans is None:                                           # older llama.cpp: the same pictures, one by one, each with its time
            mode = 'pictures'
            pics = frames(ff, clip, work)
            parts = []
            for i, pth in enumerate(pics):
                parts.append({'type': 'text', 'text': 'Picture at %.1f s:' % (i / fps)})
                parts.append({'type': 'image_url', 'image_url': {'url': 'data:image/jpeg;base64,' + b64(pth)}})
            parts.append({'type': 'text', 'text': question})
            ans = chat(parts, max_tokens)
        n = int(round((length or 0) * fps))
        return {'answer': ans.strip(), 'seconds': round(time.time() - t0, 1), 'model': st['model'], 'card': st['card'],
                'frames': n, 'fps': round(fps, 2), 'mode': mode}
    finally:
        shutil.rmtree(work, ignore_errors=True)
        s2 = read_state()
        if s2 and (keep or s2.get('keep')):                      # loaded on purpose (start / --keep / benchmark): stays loaded
            s2['last_used'] = time.time()
            if keep and not s2.get('keep'): s2['keep'] = True; write_state(s2); spawn_watchdog()
            else: write_state(s2)
        else:
            stop(quiet=True)


def chat(content, max_tokens):
    body = {'messages': [{'role': 'system', 'content': SYSTEM}, {'role': 'user', 'content': content}],
            'max_tokens': max_tokens, 'temperature': 0.2, 'stream': False,
            'chat_template_kwargs': {'enable_thinking': False}}
    try:
        r = http('/v1/chat/completions', body, timeout=900)
    except urllib.error.HTTPError as e:
        msg = e.read().decode('utf-8', 'replace')[:400]
        raise EyeError('The video model refused the request (%s): %s' % (e.code, msg))
    except Exception as e:
        raise EyeError('No answer from the video model: %s (log: %s)' % (e, SERVER_LOG))
    try: return r['choices'][0]['message'].get('content') or ''
    except Exception: raise EyeError('Odd answer from the video model: %s' % str(r)[:300])


# ----------------------------------------------------------------------------- setup (downloads)
def download(url, dest):
    """resumable download with a .part file; prints progress once every ~5%"""
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    part = dest + '.part'
    have = os.path.getsize(part) if os.path.isfile(part) else 0
    req = urllib.request.Request(url, headers={'User-Agent': 'local-brain-video-eye', **({'Range': 'bytes=%d-' % have} if have else {})})
    with urllib.request.urlopen(req, timeout=60) as r:
        if have and r.status != 206: have = 0
        size = int(r.headers.get('Content-Length') or 0) + have
        mode, got, shown = ('ab' if have else 'wb'), have, -1
        with open(part, mode) as f:
            while True:
                b = r.read(1 << 20)
                if not b: break
                f.write(b); got += len(b)
                if size:
                    pct = int(got * 100 / size)
                    if pct // 5 != shown: shown = pct // 5; print('  %s: %d%% of %.1f GB' % (os.path.basename(dest), pct, size / 1e9), flush=True)
    os.replace(part, dest)


def setup(model_id):
    m = BY_ID.get(model_id)
    if not m: raise EyeError('Unknown model %s. Known: %s' % (model_id, ', '.join(BY_ID)))
    g, p = model_files(m)
    vision = os.path.join(MODELS, 'vision')
    if not p:
        name = m.get('mmproj_save_as') or m['get_mmproj'].rsplit('/', 1)[-1]
        print('Downloading the eyes file for %s (about 1 GB)...' % m['id'], flush=True)
        download(m['get_mmproj'], os.path.join(vision, name))
    else:
        print('Eyes file already here: %s' % p)
    if not g:
        name = m['get_model'].rsplit('/', 1)[-1]
        print('Downloading the %s model itself (big: 5 to 18 GB, can take a while)...' % m['id'], flush=True)
        download(m['get_model'], os.path.join(MODELS, name))
    else:
        print('Model already here: %s' % g)
    if not find_ffmpeg(): print('NOTE: ffmpeg was not found. Put ffmpeg.exe in %s.' % os.path.join(HERE, 'ffmpeg'))
    print('Done. %s is ready.' % m['name'])


# ----------------------------------------------------------------------------- status
def status_text():
    lines = []
    st = read_state()
    if st and alive(st.get('port')):
        lines.append('Running: %s on the %s (idle %d min).' % (st.get('model_name') or st.get('model'), st.get('card'),
                                                                 (time.time() - st.get('last_used', time.time())) // 60))
    else:
        lines.append('Not running (it loads by itself when you ask about a video, about 1 minute).')
    for m in installed():
        lines.append('  %s %s' % ('[ready]  ' if m['ready'] else '[missing]', m['name']) +
                     ('' if m['ready'] else ' - missing: %s' % ', '.join(x for x, y in (('model', m['model_path']), ('eyes file', m['mmproj_path'])) if not y)))
    cs = cards()
    if cs: lines.append('Cards: ' + '; '.join('%s %.1f of %.1f GB free' % (c['name'], c['free'] / 1024.0, c['total'] / 1024.0) for c in cs))
    lines.append('ffmpeg: %s' % (find_ffmpeg() or 'MISSING'))
    lines.append('llama.cpp: %s' % (find_server() or 'MISSING'))
    return '\n'.join(lines)


DEFAULT_Q = 'What happens in this video? List anything that looks wrong or broken, with the second it happens.'


def main(argv=None):
    ap = argparse.ArgumentParser(description='Local video eye: a local AI watches a video and answers.')
    sp = ap.add_subparsers(dest='cmd')
    sp.add_parser('status')
    a = sp.add_parser('ask'); a.add_argument('video'); a.add_argument('question', nargs='?', default=DEFAULT_Q)
    a.add_argument('--start', type=float, default=0.0); a.add_argument('--length', type=float); a.add_argument('--fps', type=float, default=1.0)
    a.add_argument('--model'); a.add_argument('--keep', action='store_true'); a.add_argument('--json', action='store_true')
    a.add_argument('--hud-crop', nargs='?', const='', default=None, metavar='X,Y,W,H',
                   help='look only at the minimap corner (default %s as fractions); with no question it asks if the minimap goes black'
                        % ','.join('%g' % t for t in HUD_CROP))
    a = sp.add_parser('start'); a.add_argument('--model')
    sp.add_parser('stop')
    sp.add_parser('_watch')
    a = sp.add_parser('setup'); a.add_argument('--model', default='qwen3.8-27b')
    a = ap.parse_args(argv)
    try:
        if a.cmd == 'ask':
            crop = parse_crop(a.hud_crop) if a.hud_crop is not None else None
            q = HUD_QUESTION if crop and a.question == DEFAULT_Q else a.question
            r = ask(a.video, q, a.start, a.length, a.fps, model_id=a.model, keep=a.keep, crop=crop)
            if a.json: print(json.dumps(r, indent=1))
            else: print('%s\n\n(%s on the %s, %d pictures, %s s)' % (r['answer'], r['model'], r['card'], r['frames'], r['seconds']))
        elif a.cmd == 'start':
            st = start(a.model, keep=True); print('Loaded %s on the %s. It unloads itself after %d idle minutes, or: python video_eye.py stop'
                                                   % (st['model'], st['card'], IDLE_MIN))
        elif a.cmd == 'stop': print(stop())
        elif a.cmd == '_watch': watch()
        elif a.cmd == 'setup': setup(a.model)
        else: print(status_text())
        return 0
    except EyeError as e:
        print(str(e)); return 2


if __name__ == '__main__':
    sys.exit(main())
