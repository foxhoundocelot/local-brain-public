# wall_paint.py - Local-Brain's painter for ONE building wall face (walls branch auto-paint, Nov 30).
# Work order: Handoff\WORKORDER-code-chat-walls-autopaint-nov30.md, step 1. Called by Tools\relief_run.py walls (auto mode);
# can also be run by hand:
#   python wall_paint.py --guide guide.png --style look1.png [--style look2.png ...] --prompt-file prompt.txt --out out.png
#                        [--extra "words added to the prompt"] [--face-box x0,y0,x1,y1] [--engines gemini,local] [--label name]
# Engines, in this order (the usual order):
#   gemini  Gemini (Antigravity CLI, "agy") with the guide and the style pictures attached by path. Only while the live
#           Local-Brain says Gemini can draw (Hybrid mode, picture allowance left: GET /api/views "engines"). When Gemini
#           answers without a picture the allowance is taken as used up until the time its log names (else 45 min); that is
#           remembered in Queue\State\_wallpaint_gemini.json so the next faces skip it at once.
#   local   Qwen-Image-Edit 2511 + its 4-step Lightning LoRA in the Dell's ComfyUI (port 8188, the P40) - the edit model that
#           paints OVER a picture: picture 1 = the guide (also the starting latent, so the layout stays put), picture 2 = the
#           first style picture (Qwen-Image-Edit takes two). Waits (does not fail) while ComfyUI is down, Queue\PAUSED pauses
#           the queue, or another chat holds dell:p40 / dell:comfyui on the Callosum board; unloads its model when done.
# The result is always the guide's exact pixel size, and everything outside the face box is put back to the guide's magenta
# (relief_redo.py cuts the face out by that margin, so a painter that wandered into it cannot change the wall's shape).
# The last line printed is one JSON object: {"ok", "by", "out", "seconds", "tried": [...], "wait", "why"}.
import argparse, glob, json, os, re, shutil, subprocess, sys, time, urllib.request, uuid

ROOT = os.environ.get('LOCALAI_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PANEL = os.environ.get('LOCALAI_PANEL_URL', 'http://127.0.0.1:8190')
COMFY = os.environ.get('LOCALAI_COMFY_URL', 'http://127.0.0.1:8188')
COMFY_DIR = os.path.join(ROOT, 'ComfyUI')
GEM_FILE = os.path.join(ROOT, 'Queue', 'State', '_wallpaint_gemini.json')
HOME = os.environ.get('USERPROFILE', os.path.expanduser('~'))
AGY_BRAIN = os.path.join(HOME, '.gemini', 'antigravity-cli', 'brain')
AGY_LOGS = os.path.join(HOME, '.gemini', 'antigravity-cli', 'log')
EDIT_MODEL = 'qwen_image_edit_2511_fp8mixed.safetensors'
EDIT_LORA = 'Qwen-Image-Edit-2511-Lightning-4steps-V1.0-bf16.safetensors'
MAGENTA = (255, 0, 255)
ME = os.environ.get('LOCALAI_WALLPAINT_AS') or 'lb-walls'   # the queue: not on the board (runs inside its own pass); a chat testing it: its board name
NOWIN = 0x08000000 if os.name == 'nt' else 0


def say(m): print(time.strftime('%H:%M:%S ') + m, flush=True)


def http_json(url, body=None, timeout=20):
    data = json.dumps(body).encode('utf-8') if body is not None else None
    req = urllib.request.Request(url, data=data, headers={'Content-Type': 'application/json'} if data else {})
    with urllib.request.urlopen(req, timeout=timeout) as r: return json.loads(r.read().decode('utf-8') or 'null')


def clean_prompt(text):
    """the prompt file is written for a person (ATTACH IN THIS ORDER / SAVE THE RESULT AS): keep only the painting words"""
    out = [l for l in text.splitlines() if not re.match(r'\s*(ATTACH IN THIS ORDER|SAVE THE RESULT AS)\b', l)]
    return '\n'.join(out).strip()


def pictures_words(n_styles, has_front):
    if n_styles <= 0: return ''
    last = 1 + n_styles
    w = ('Picture 2 shows the look to copy' if n_styles == 1 else 'Pictures 2 to %d show the look to copy' % last)
    w += (': materials, colours, line work and drawing style. Never copy their outline, roof shape or layout; '
          'the layout and the outline come ONLY from picture 1.')
    if has_front:
        w += (' Picture %d is the finished FRONT of this same building: this wall must belong to it, with the same boards, '
              'trim colours, stone base, outlines and shading.' % last)
    return w


# ----------------------------------------------------------------------------- engine: Gemini (Antigravity CLI)
def agy_path():
    for c in (shutil.which('agy'), os.path.join(os.environ.get('LOCALAPPDATA', ''), 'agy', 'bin', 'agy.exe'),
              os.path.join(os.environ.get('LOCALAPPDATA', ''), 'Programs', 'Antigravity', 'bin', 'agy.cmd'),
              os.path.join(HOME, '.antigravity', 'bin', 'agy.exe')):
        if c and os.path.isfile(c): return c
    return shutil.which('agy.exe') or shutil.which('agy.cmd')


def gem_out_until():
    try: return float(json.load(open(GEM_FILE)).get('pics_out_until') or 0)
    except (OSError, ValueError): return 0.0


def gemini_can_draw():
    """(yes/no, why). Local-Brain knows the mode (Hybrid) and the allowance; without it Gemini is not used."""
    if time.time() < gem_out_until():
        return False, 'Gemini is out of pictures until %s' % time.strftime('%H:%M', time.localtime(gem_out_until()))
    if not agy_path(): return False, 'the Antigravity tool (agy) is not installed'
    try: v = http_json(PANEL + '/api/views', timeout=15)
    except Exception as e: return False, 'Local-Brain did not answer (%s), so Gemini is not used' % str(e)[:80]
    if 'gemini' not in (v.get('engines') or []):
        back = v.get('gemini_back_at') or ''
        return False, 'Local-Brain says Gemini cannot draw now%s' % (' (back about %s)' % back if back else ' (not in Hybrid mode, or out of pictures)')
    return True, ''


def agy_quota_reset(since):
    try:
        import calendar
        for f in reversed(sorted((f for f in glob.glob(os.path.join(AGY_LOGS, 'cli-*.log')) if os.path.getmtime(f) >= since - 5), key=os.path.getmtime)):
            t = open(f, encoding='utf-8', errors='replace').read()
            m = re.findall(r'"quotaResetTimeStamp":\s*"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)', t)
            if m:
                ts = calendar.timegm(time.strptime(m[-1], '%Y-%m-%dT%H:%M:%S'))
                if ts > time.time(): return ts
    except Exception: pass
    return None


def paint_gemini(guide, styles, words, raw_out, timeout_min=15):
    lines = ['Generate ONE image with your image tool.', 'Picture 1 (the layout guide): %s' % guide]
    lines += ['Picture %d (look reference): %s' % (i + 2, s) for i, s in enumerate(styles)]
    lines += ['', words, '',
              'The result must be one wide picture with the same width-to-height shape as picture 1. '
              'Do not run shell commands and do not change any files. Answer with the file name only.']
    ask = '\n'.join(lines)
    args = [agy_path(), '--print', ask.replace('"', "'"), '--print-timeout', '%dm' % timeout_min, '--output-format', 'text']
    settings = os.path.join(ROOT, 'Ask-Gemini', 'mailbox-settings.json')
    if os.path.isfile(settings): args += ['--settings', settings]
    t0 = time.time()
    r = subprocess.run(args, cwd=ROOT, capture_output=True, text=True, encoding='utf-8', errors='replace',
                       timeout=timeout_min * 60 + 60, creationflags=NOWIN, stdin=subprocess.DEVNULL)
    pics = []
    for base, _, files in os.walk(AGY_BRAIN) if os.path.isdir(AGY_BRAIN) else []:
        for fn in files:
            p = os.path.join(base, fn)
            if fn.lower().endswith(('.jpg', '.jpeg', '.png', '.webp')) and os.path.getmtime(p) > t0 and not fn.startswith('step_'): pics.append(p)
    if not pics:
        text = ((r.stdout or '') + (r.stderr or '')).strip()
        reset = agy_quota_reset(t0) or time.time() + 45 * 60
        os.makedirs(os.path.dirname(GEM_FILE), exist_ok=True)
        json.dump({'pics_out_until': reset + 60, 'why': text[:200], 'at': time.strftime('%Y-%m-%d %H:%M')}, open(GEM_FILE, 'w'))
        raise RuntimeError('Gemini made no picture (taken as out of pictures until %s): %s'
                           % (time.strftime('%H:%M', time.localtime(reset + 60)), text[:200]))
    pics.sort(key=os.path.getmtime)
    shutil.copyfile(pics[-1], raw_out)
    return raw_out


# ----------------------------------------------------------------------------- engine: Qwen-Image-Edit in the Dell's ComfyUI
def board_blockers():
    """live holds on the P40 / ComfyUI by anyone but Local-Brain's own jobs (lb-*): a chat testing, Big Brain on the P40 ..."""
    out = []
    for f in glob.glob(os.path.join(ROOT, 'Callosum', 'chats', '*.json')):
        try: c = json.load(open(f, encoding='utf-8-sig'))
        except (OSError, ValueError): continue
        name = str(c.get('chat') or os.path.basename(f)[:-5])
        if name.startswith('lb-') or name == ME: continue
        holds = [h for h in (c.get('holds') or []) if h in ('dell:p40', 'dell:comfyui')]
        if not holds: continue
        try:
            import datetime
            end = datetime.datetime.fromisoformat(str(c.get('done_by'))).timestamp()
        except Exception: end = 0
        if time.time() < end + 15 * 60: out.append('%s holds %s (%s) until %s' % (name, ', '.join(holds), c.get('doing', ''), str(c.get('done_by'))[11:16]))
    return out


def queue_paused():
    p = os.path.join(ROOT, 'Queue', 'PAUSED')
    if not os.path.isfile(p): return False
    try: first = open(p, encoding='utf-8', errors='replace').readline()
    except OSError: return True
    return not re.match(r'\s*off', first)


def local_busy():
    """why the P40 may not be used now, or '' """
    b = board_blockers()
    if b: return '; '.join(b)
    if queue_paused(): return 'Queue\\PAUSED says the queue is paused'
    try: http_json(COMFY + '/system_stats', timeout=8)
    except Exception: return 'ComfyUI on the Dell is not answering (the chat AI may have the P40)'
    return ''


def edit_size(w, h, mp=1.05e6):
    s = (mp / float(w * h)) ** 0.5
    return max(256, int(round(w * s / 16)) * 16), max(256, int(round(h * s / 16)) * 16)


def wf_wall(img1, img2, prompt, w, h, seed, prefix, denoise=1.0):
    wf = {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": EDIT_MODEL, "weight_dtype": "default"}},
        "2": {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["1", 0], "lora_name": EDIT_LORA, "strength_model": 1.0}},
        "3": {"class_type": "ModelSamplingAuraFlow", "inputs": {"model": ["2", 0], "shift": 3.1}},
        "15": {"class_type": "CFGNorm", "inputs": {"model": ["3", 0], "strength": 1.0}},
        "4": {"class_type": "CLIPLoader", "inputs": {"clip_name": "qwen_2.5_vl_7b_fp8_scaled.safetensors", "type": "qwen_image", "device": "default"}},
        "5": {"class_type": "VAELoader", "inputs": {"vae_name": "qwen_image_vae.safetensors"}},
        "6": {"class_type": "LoadImage", "inputs": {"image": img1}},
        "16": {"class_type": "ImageScale", "inputs": {"image": ["6", 0], "upscale_method": "lanczos", "width": w, "height": h, "crop": "disabled"}},
        "7": {"class_type": "TextEncodeQwenImageEditPlus", "inputs": {"clip": ["4", 0], "prompt": prompt, "vae": ["5", 0], "image1": ["16", 0]}},
        "8": {"class_type": "TextEncodeQwenImageEditPlus", "inputs": {"clip": ["4", 0], "prompt": "", "vae": ["5", 0], "image1": ["16", 0]}},
        "17": {"class_type": "FluxKontextMultiReferenceLatentMethod", "inputs": {"conditioning": ["7", 0], "reference_latents_method": "index_timestep_zero"}},
        "18": {"class_type": "FluxKontextMultiReferenceLatentMethod", "inputs": {"conditioning": ["8", 0], "reference_latents_method": "index_timestep_zero"}},
        "9": {"class_type": "VAEEncode", "inputs": {"pixels": ["16", 0], "vae": ["5", 0]}},
        "10": {"class_type": "KSampler", "inputs": {"model": ["15", 0], "positive": ["17", 0], "negative": ["18", 0], "latent_image": ["9", 0],
                                                    "seed": int(seed), "steps": 4, "cfg": 1.0, "sampler_name": "euler", "scheduler": "simple", "denoise": float(denoise)}},
        "11": {"class_type": "VAEDecode", "inputs": {"samples": ["10", 0], "vae": ["5", 0]}},
        "12": {"class_type": "SaveImage", "inputs": {"images": ["11", 0], "filename_prefix": prefix}}}
    if img2:
        wf["13"] = {"class_type": "LoadImage", "inputs": {"image": img2}}
        wf["7"]["inputs"]["image2"] = ["13", 0]; wf["8"]["inputs"]["image2"] = ["13", 0]
    return wf


def paint_local(guide, styles, words, raw_out, label, seed, timeout_min=40):
    from PIL import Image
    gw, gh = Image.open(guide).size
    w, h = edit_size(gw, gh)
    ind = os.path.join(COMFY_DIR, 'input'); os.makedirs(ind, exist_ok=True)
    tag = re.sub(r'[^\w-]', '', label)[:40] or 'wall'
    n1 = 'lb_wall_%s_guide.png' % tag; Image.open(guide).convert('RGB').save(os.path.join(ind, n1))
    n2 = None
    if styles:
        # Qwen-Image-Edit takes one look picture beside the guide: the finished front when there is one (the four walls must match)
        front = [s for s in styles if os.path.basename(s).lower().startswith('kc_w_') and '_front' in os.path.basename(s).lower()]
        n2 = 'lb_wall_%s_style.png' % tag; Image.open((front or styles)[0]).convert('RGB').save(os.path.join(ind, n2))
    prompt = words + ' Picture 1 is the layout: keep every window, door and block exactly where it is. Picture 2 is the look to copy.'
    prefix = 'walls/%s_%s' % (tag, uuid.uuid4().hex[:6])
    r = http_json(COMFY + '/prompt', {'prompt': wf_wall(n1, n2, prompt, w, h, seed, prefix), 'client_id': ME}, timeout=30)
    pid = r.get('prompt_id')
    if not pid: raise RuntimeError('ComfyUI refused the job: %s' % str(r)[:200])
    say('local: ComfyUI job %s (%dx%d, Qwen-Image-Edit 2511, 4 steps)' % (pid, w, h))
    t0 = time.time()
    try:
        while time.time() - t0 < timeout_min * 60:
            time.sleep(10)
            try: hist = http_json('%s/history/%s' % (COMFY, pid), timeout=20)
            except Exception: continue
            e = (hist or {}).get(pid)
            if not e: continue
            st = (e.get('status') or {})
            if st.get('status_str') == 'error':
                msgs = [m for m in st.get('messages') or [] if m and m[0] == 'execution_error']
                raise RuntimeError('ComfyUI error: %s' % (str(msgs[-1][1].get('exception_message'))[:300] if msgs else 'unknown'))
            for node in (e.get('outputs') or {}).values():
                for im in node.get('images') or []:
                    src = os.path.join(COMFY_DIR, 'output', im.get('subfolder') or '', im['filename'])
                    if os.path.isfile(src): shutil.copyfile(src, raw_out); return raw_out
            if st.get('completed'): raise RuntimeError('ComfyUI finished but saved no picture')
        raise RuntimeError('no picture after %d min' % timeout_min)
    finally:
        try: http_json(COMFY + '/free', {'unload_models': True, 'free_memory': True}, timeout=20)    # never leave the edit model on the P40
        except Exception: pass


# ----------------------------------------------------------------------------- finishing
def finish(raw, guide, out, face_box=None):
    """the guide's exact pixel size; outside the face box = the guide's magenta again"""
    from PIL import Image
    g = Image.open(guide).convert('RGB'); im = Image.open(raw).convert('RGB')
    src_ratio = im.size[0] / float(im.size[1]); g_ratio = g.size[0] / float(g.size[1])
    if im.size != g.size: im = im.resize(g.size, Image.LANCZOS)
    if face_box:
        x0, y0, x1, y1 = [int(round(v)) for v in face_box]
        keep = im.crop((x0, y0, x1, y1)); bg = Image.new('RGB', g.size, MAGENTA); bg.paste(keep, (x0, y0)); im = bg
    tmp = out + '.tmp.png'; im.save(tmp); os.replace(tmp, out)
    return {'raw_size': list(Image.open(raw).size), 'shape_off': round(abs(src_ratio / g_ratio - 1), 3)}


def paint(guide, styles, prompt_text, out, extra='', face_box=None, engines=('gemini', 'local'), label='wall', seed=11):
    t0 = time.time(); tried = []; waits = []
    styles = [s for s in styles if s and os.path.isfile(s)]
    has_front = any('_front' in os.path.basename(s).lower() and os.path.basename(s).lower().startswith('kc_w_') for s in styles)
    words = clean_prompt(prompt_text)
    pw = pictures_words(len(styles), has_front)
    if pw: words += '\n' + pw
    if extra: words += '\n' + extra
    raw = out + '.raw.png'
    for eng in engines:
        try:
            if eng == 'gemini':
                ok, why = gemini_can_draw()
                if not ok: tried.append({'engine': 'gemini', 'skipped': why}); continue
                say('gemini: painting %s' % label); paint_gemini(guide, styles, words, raw); by = 'Gemini'
            elif eng == 'local':
                busy = local_busy()
                if busy: tried.append({'engine': 'local', 'skipped': busy}); waits.append(busy); continue
                say('local: painting %s on the P40' % label); paint_local(guide, styles, words, raw, label, seed)
                by = 'Qwen-Image-Edit 2511 (Dell P40)'
            else:
                tried.append({'engine': eng, 'skipped': 'unknown engine'}); continue
            info = finish(raw, guide, out, face_box)
            tried.append(dict(engine=eng, ok=True, **info))
            try: os.remove(raw)
            except OSError: pass
            return {'ok': True, 'by': by, 'out': out, 'seconds': round(time.time() - t0), 'tried': tried, 'words': words}
        except Exception as e:
            tried.append({'engine': eng, 'error': str(e)[:300]}); say('%s failed: %s' % (eng, str(e)[:200]))
    return {'ok': False, 'wait': bool(waits) and not any('error' in t for t in tried), 'out': out, 'seconds': round(time.time() - t0),
            'tried': tried, 'why': '; '.join('%s: %s' % (t['engine'], t.get('error') or t.get('skipped')) for t in tried)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--guide', required=True); ap.add_argument('--style', action='append', default=[])
    ap.add_argument('--prompt-file', required=True); ap.add_argument('--out', required=True)
    ap.add_argument('--extra', default=''); ap.add_argument('--face-box', default='')
    ap.add_argument('--engines', default=os.environ.get('LOCALAI_WALLPAINT_ENGINES') or 'gemini,local')   # env: a test that may not use the P40
    ap.add_argument('--label', default='wall'); ap.add_argument('--seed', type=int, default=11)
    a = ap.parse_args()
    fb = [float(v) for v in a.face_box.split(',')] if a.face_box else None
    return paint(a.guide, a.style, open(a.prompt_file, encoding='utf-8').read(), a.out, a.extra, fb,
                 [e.strip() for e in a.engines.split(',') if e.strip()], a.label, a.seed)


if __name__ == '__main__':
    try: res = main()
    except Exception as e: res = {'ok': False, 'why': str(e)[:400], 'tried': []}
    print(json.dumps(res))
    sys.exit(0 if res.get('ok') else 1)
