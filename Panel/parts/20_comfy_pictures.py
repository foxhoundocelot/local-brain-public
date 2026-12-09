# ----------------------------------------------------------------------------- ComfyUI: progress over its websocket, jobs, models
COMFY_PROG = {'value': 0, 'max': 0, 'node': None, 'prompt_id': None, 'connected': False}
CLIENT_ID = 'localai-panel-%d' % random.randint(1000, 9999)

def ws_frames(sock):
    """yields text messages from a websocket server (unmasked server frames, pings answered, fragments joined)"""
    buf = b''
    def need(n):
        nonlocal buf
        while len(buf) < n:
            chunk = sock.recv(65536)
            if not chunk: raise ConnectionError('closed')
            buf += chunk
        out, buf = buf[:n], buf[n:]
        return out
    partial = b''
    while True:
        b1, b2 = need(2)
        fin, op, ln = b1 & 0x80, b1 & 0x0F, b2 & 0x7F
        if ln == 126: ln = struct.unpack('>H', need(2))[0]
        elif ln == 127: ln = struct.unpack('>Q', need(8))[0]
        mask = need(4) if b2 & 0x80 else None
        data = need(ln)
        if mask: data = bytes(c ^ mask[i % 4] for i, c in enumerate(data))
        if op == 0x8: raise ConnectionError('server closed')
        if op == 0x9:                                              # ping -> pong (client frames must be masked)
            m = os.urandom(4); sock.sendall(bytes([0x8A, 0x80 | len(data)]) + m + bytes(c ^ m[i % 4] for i, c in enumerate(data))); continue
        if op in (0x1, 0x0):
            partial += data
            if fin: yield partial.decode('utf-8', 'replace'); partial = b''
        elif op == 0x2:
            partial = b''                                          # binary previews: ignored

def comfy_ws_loop(host='127.0.0.1', port=8188):
    while True:
        try:
            sock = socket.create_connection((host, port), timeout=5)
            key = base64.b64encode(os.urandom(16)).decode()
            sock.sendall(('GET /ws?clientId=%s HTTP/1.1\r\nHost: %s:%d\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n'
                          'Sec-WebSocket-Key: %s\r\nSec-WebSocket-Version: 13\r\n\r\n' % (CLIENT_ID, host, port, key)).encode())
            head = b''
            while b'\r\n\r\n' not in head:
                c = sock.recv(1)
                if not c: raise ConnectionError('closed during handshake')
                head += c
            if b' 101 ' not in head.split(b'\r\n')[0]: raise ConnectionError('not a websocket: %r' % head[:60])
            sock.settimeout(90); COMFY_PROG['connected'] = True
            for msg in ws_frames(sock):
                try: m = json.loads(msg)
                except ValueError: continue
                d = m.get('data') or {}
                if m.get('type') == 'progress':
                    COMFY_PROG.update(value=d.get('value', 0), max=d.get('max', 0), prompt_id=d.get('prompt_id') or COMFY_PROG['prompt_id'])
                    try: steps_note('progress', COMFY_PROG['prompt_id'], int(d.get('value') or 0))
                    except Exception: pass
                elif m.get('type') == 'executing':
                    COMFY_PROG.update(node=d.get('node'), prompt_id=d.get('prompt_id'))
                    if d.get('node') is None:
                        COMFY_PROG.update(value=0, max=0)
                        try: steps_note('done')
                        except Exception: pass
                elif m.get('type') == 'execution_start':
                    COMFY_PROG.update(value=0, max=0, prompt_id=d.get('prompt_id'))
        except (OSError, ConnectionError):
            pass
        COMFY_PROG.update(connected=False, value=0, max=0)
        time.sleep(5)

def comfy_queue():
    if DEMO: return {'running': 1, 'pending': 2, 'running_ids': ['demo'], 'pending_ids': []}
    try:
        q = http_json(COMFY + '/queue', timeout=4)
        return {'running': len(q.get('queue_running', [])), 'pending': len(q.get('queue_pending', [])),
                'running_ids': [x[1] for x in q.get('queue_running', [])], 'pending_ids': [x[1] for x in q.get('queue_pending', [])]}
    except Exception: return None

def comfy_choices(node, field):
    try:
        info = http_json(COMFY + '/object_info/' + node, timeout=6)[node]['input']
        spec = info.get('required', {}).get(field) or info.get('optional', {}).get(field)
        if isinstance(spec[0], list): return spec[0]
        return (spec[1] or {}).get('options', [])
    except Exception: return []

def wf_qwen(pos, neg, w, h, steps, cfg, seed, prefix, cut):
    wf = {
     "1": {"class_type": "UNETLoader", "inputs": {"unet_name": "qwen_image_2512_fp8_e4m3fn.safetensors", "weight_dtype": "default"}},
     "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": "qwen_2.5_vl_7b_fp8_scaled.safetensors", "type": "qwen_image", "device": "default"}},
     "3": {"class_type": "VAELoader", "inputs": {"vae_name": "qwen_image_vae.safetensors"}},
     "4": {"class_type": "ModelSamplingAuraFlow", "inputs": {"model": ["1", 0], "shift": 3.1}},
     "5": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["2", 0], "text": pos}},
     "6": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["2", 0], "text": neg}},
     "7": {"class_type": "EmptySD3LatentImage", "inputs": {"width": w, "height": h, "batch_size": 1}},
     "8": {"class_type": "KSampler", "inputs": {"model": ["4", 0], "positive": ["5", 0], "negative": ["6", 0], "latent_image": ["7", 0],
                                               "seed": seed, "steps": steps, "cfg": cfg, "sampler_name": "euler", "scheduler": "simple", "denoise": 1}},
     "9": {"class_type": "VAEDecode", "inputs": {"samples": ["8", 0], "vae": ["3", 0]}},
     "10": {"class_type": "SaveImage", "inputs": {"images": ["9", 0], "filename_prefix": prefix}}}
    if cut: add_cut(wf, "9", w, h, prefix)
    return wf

def wf_sdxl(ckpt, pos, neg, w, h, steps, cfg, seed, prefix, cut):
    wf = {
     "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": ckpt}},
     "5": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["1", 1], "text": pos}},
     "6": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["1", 1], "text": neg}},
     "7": {"class_type": "EmptyLatentImage", "inputs": {"width": w, "height": h, "batch_size": 1}},
     "8": {"class_type": "KSampler", "inputs": {"model": ["1", 0], "positive": ["5", 0], "negative": ["6", 0], "latent_image": ["7", 0],
                                               "seed": seed, "steps": steps, "cfg": cfg, "sampler_name": "euler", "scheduler": "normal", "denoise": 1}},
     "9": {"class_type": "VAEDecode", "inputs": {"samples": ["8", 0], "vae": ["1", 2]}},
     "10": {"class_type": "SaveImage", "inputs": {"images": ["9", 0], "filename_prefix": prefix}}}
    if cut: add_cut(wf, "9", w, h, prefix)
    return wf

CUT_MASK_TAG = '-lbmask'
def add_cut(wf, image_node, w, h, prefix, mask=False):
    """background removal pasted onto white - the cut-out the 3D step uses.
    mask=True (Nov 22, audit K9): also saves BiRefNet's own mask (white = object), so later steps stop guessing the
    background from white (white panels were eaten). Its file name never contains "_cut", which the pickers look for."""
    if mask:
        base = prefix.replace('_cut', '-cut')
        wf.update({"25": {"class_type": "MaskToImage", "inputs": {"mask": ["21", 0]}},
                   "26": {"class_type": "SaveImage", "inputs": {"images": ["25", 0], "filename_prefix": base + CUT_MASK_TAG}}})
    wf.update({
     "20": {"class_type": "LoadBackgroundRemovalModel", "inputs": {"bg_removal_name": "birefnet.safetensors"}},
     "21": {"class_type": "RemoveBackground", "inputs": {"bg_removal_model": ["20", 0], "image": [image_node, 0]}},
     "22": {"class_type": "EmptyImage", "inputs": {"width": w, "height": h, "batch_size": 1, "color": 16777215}},
     "23": {"class_type": "ImageCompositeMasked", "inputs": {"destination": ["22", 0], "source": [image_node, 0], "x": 0, "y": 0, "resize_source": False, "mask": ["21", 0]}},
     "24": {"class_type": "SaveImage", "inputs": {"images": ["23", 0], "filename_prefix": prefix + "_cut"}}})

def save_cut_mask(cid, cut_path):
    """Nov 22: after a cut made with add_cut(mask=True), copy the mask next to the cut as <stem>_mask.png. Without one,
    an older mask is removed so it can never be paired with a new cut."""
    dst = os.path.splitext(cut_path)[0] + '_mask.png'
    try:
        hist = http_json(COMFY + '/history/' + cid, timeout=10).get(cid) or {}
        ims = [im for node in (hist.get('outputs') or {}).values() for im in node.get('images', []) if CUT_MASK_TAG in im['filename']]
        if ims:
            src = J(COMFY_DIR, ims[0].get('type', 'output'), ims[0].get('subfolder', ''), ims[0]['filename'])
            shutil.copyfile(src, dst + '.part'); os.replace(dst + '.part', dst); return dst
    except Exception as e: plog('cut mask for %s not saved: %s' % (os.path.basename(cut_path), e))
    try: os.remove(dst)
    except OSError: pass
    return ''

def drop_mask(cut_path):
    """Nov 27 (step 13): a picture that was NOT cut by BiRefNet (cut-out failed, Gemini drew it) has no mask: remove an older
    <stem>_mask.png so it can never be paired with this picture."""
    try: os.remove(os.path.splitext(cut_path)[0] + '_mask.png')
    except OSError: pass

# ----------------------------------------------------------------------------- Gemini (Antigravity CLI), online mode only
def agy_path():
    for c in (shutil.which('agy'), J(os.environ.get('LOCALAPPDATA', ''), 'Programs', 'Antigravity', 'bin', 'agy.cmd'),
              J(os.environ.get('USERPROFILE', ''), '.antigravity', 'bin', 'agy.exe')):
        if c and os.path.isfile(c): return c
    return shutil.which('agy.exe') or shutil.which('agy.cmd')
AGY_BRAIN = J(os.environ.get('USERPROFILE', os.path.expanduser('~')), '.gemini', 'antigravity-cli', 'brain')

def gemini_run(prompt, timeout_min=15):
    """runs one headless Gemini request; returns (answer text, [new picture files])"""
    if not hybrid(): raise RuntimeError('Gemini runs on your Google subscription. ' + NEED_HYBRID)
    if DEMO:
        time.sleep(2); return 'Demo answer from Gemini to: ' + prompt[:80], []
    agy = agy_path()
    if not agy: raise RuntimeError('The Antigravity tool (agy) was not found. Run Setup-Gemini first.')
    t0 = time.time()
    args = [agy, '--print', prompt.replace('"', "'"), '--print-timeout', '%dm' % timeout_min, '--output-format', 'text']
    settings = J(ROOT, 'Ask-Gemini', 'mailbox-settings.json')
    if os.path.isfile(settings): args += ['--settings', settings]
    r = subprocess.run(args, cwd=ROOT, capture_output=True, text=True, encoding='utf-8', errors='replace',
                       timeout=timeout_min * 60 + 60, creationflags=NOWIN, stdin=subprocess.DEVNULL)
    pics = []
    if os.path.isdir(AGY_BRAIN):
        for base, _, files in os.walk(AGY_BRAIN):
            for fn in files:
                p = J(base, fn)
                if fn.lower().endswith(('.jpg', '.jpeg', '.png', '.webp')) and os.path.getmtime(p) > t0 and not fn.startswith('step_'):
                    pics.append(p)
    pics.sort(key=os.path.getmtime)
    usage_add('gemini', 'pictures' if pics else 'requests', time.time() - t0)
    text = (r.stdout or '').strip() or (r.stderr or '').strip()
    model_use_add('gemini', 'Gemini Pro (pictures)' if pics else 'Gemini Pro', len(prompt) // 4, guess_tokens(text), True, time.time() - t0)
    if r.returncode != 0 and not text: text = 'Gemini stopped with exit code %d and no message.' % r.returncode
    return text, pics

GEM = {'pics_out_until': 0.0, 'last_problem': ''}
def gemini_ready(): return hybrid() and (DEMO or bool(agy_path()))
def gemini_pics_ready():
    """Gemini can draw right now: Hybrid mode, the tool is installed, and it has not just run out of pictures"""
    return gemini_ready() and time.time() > GEM['pics_out_until']
AGY_LOGS = J(os.environ.get('USERPROFILE', os.path.expanduser('~')), '.gemini', 'antigravity-cli', 'log')
def agy_quota_reset(since):
    """when Antigravity refuses a picture it logs the exact time the allowance comes back (quotaResetTimeStamp); read it"""
    try:
        logs = sorted((f for f in glob.glob(J(AGY_LOGS, 'cli-*.log')) if os.path.getmtime(f) >= since - 5), key=os.path.getmtime)
        for f in reversed(logs):
            with open(f, encoding='utf-8', errors='replace') as fh: t = fh.read()
            m = re.findall(r'"quotaResetTimeStamp":\s*"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)', t)
            if m:
                import calendar
                ts = calendar.timegm(time.strptime(m[-1], '%Y-%m-%dT%H:%M:%S'))
                if ts > time.time(): return ts
    except Exception as e: plog('could not read the Antigravity log: %s' % e)
    return None
def gemini_picture(ask, dst, timeout_min=15):
    """one picture from Gemini saved as dst (png). When Gemini answers without a picture (usually its picture allowance
    has run out) it is left alone for 45 minutes, so the queue falls back at once instead of asking again and again."""
    if DEMO:
        time.sleep(1); raise RuntimeError('demo: no Gemini pictures')
    t_ask = time.time()
    text, pics = gemini_run(ask, timeout_min)
    if not pics:
        reset = agy_quota_reset(t_ask)
        if reset:
            GEM.update(pics_out_until=reset + 60, last_problem='picture allowance used up until %s' % time.strftime('%H:%M', time.localtime(reset)))
            raise RuntimeError('Gemini\'s picture allowance is used up; Google says it comes back at %s' % time.strftime('%H:%M', time.localtime(reset)))
        GEM.update(pics_out_until=time.time() + 45 * 60, last_problem=text[:200])
        raise RuntimeError('Gemini made no picture (its picture allowance has probably run out; trying it again after %s): %s'
                           % (time.strftime('%H:%M', time.localtime(GEM['pics_out_until'])), text[:200]))
    return to_png(pics[-1], dst)
def gemini_json(ask, opener='{', timeout_min=5):
    """a text answer from Gemini Pro read as JSON. Text requests have a large allowance on the Pro plan."""
    text, _ = gemini_run(ask + '\nDo not run shell commands, do not create or change any files, do not generate images. '
                         'Reply with ONLY the JSON, no other words.', timeout_min)
    return find_json(text, opener)

def to_png(src, dst):
    try:
        from PIL import Image
        Image.open(src).convert('RGB').save(dst); return dst
    except Exception:
        shutil.copyfile(src, dst); return dst      # no Pillow: keep the bytes as they are (Blender and browsers go by content, not the name)

# ----------------------------------------------------------------------------- picture jobs started from the panel
IMG_JOBS = {}        # id -> {status, kind, prompt, files, error, comfy_id, started}
def img_start(body, redo_of=None):
    pres = {p['id']: p for p in presets()['image']}
    p = pres.get(body.get('preset')) or {}
    kind = p.get('kind')
    if not kind: raise RuntimeError('Pick a setup first.')
    user_prompt = (body.get('prompt') or '').strip()
    if not user_prompt: raise RuntimeError('Write a prompt first.')
    pos = p['prefix'].replace('{prompt}', user_prompt) if p.get('prefix') and body.get('use_prefix', True) else user_prompt
    neg = (body.get('negative') or '').strip()
    if redo_of is not None:                   # v34b: a redraw after a failed picture check keeps the same job (the page keeps polling it)
        job = redo_of; jid = job['id']; job.update(status='waiting', error='', sent=pos)
    else:
        jid = time.strftime('%m%d-%H%M%S') + '-%03d' % random.randint(0, 999)
        job = {'id': jid, 'status': 'waiting', 'kind': kind, 'preset': p['name'], 'prompt': user_prompt, 'files': [], 'error': '', 'started': time.time(), 'sent': pos,
               'body': dict(body), 'tries': 0}
        IMG_JOBS[jid] = job
    if kind == 'gemini':
        def work():
            try:
                job['status'] = 'drawing'
                ref = (body.get('reference') or '').strip()
                ask = 'Generate ONE image with your image tool.\nPicture: %s\n' % pos
                if neg: ask += 'Leave out: %s\n' % neg
                if ref: ask += 'Use this picture as the reference for the subject and style: %s\n' % ref
                ask += 'Do not run shell commands. When it is made, answer with the file name only.'
                text, pics = gemini_run(ask)
                if not pics: raise RuntimeError('Gemini answered but made no picture: ' + text[:300])
                dst = to_png(pics[-1], J(POUT, 'gemini-%s.png' % jid))
                job.update(status='done', files=['/api/file?path=' + urllib.parse.quote(dst)])
            except Exception as e: job.update(status='failed', error=str(e))
        threading.Thread(target=work, daemon=True).start(); return job
    if DEMO:
        job.update(status='drawing', comfy_id='demo'); return job
    need_p40('a picture from the Pictures page')
    w, h = int(body.get('width') or p.get('width', 1024)), int(body.get('height') or p.get('height', 1024))
    steps, cfg = int(body.get('steps') or p.get('steps', 25)), float(body.get('cfg') or p.get('cfg', 7))
    seed = int(body.get('seed') or 0) or random.randint(1, 2**31)
    prefix, cut = 'panel/' + jid, bool(body.get('cut', p.get('cut', False)))
    wf = wf_qwen(pos, neg, w, h, steps, cfg, seed, prefix, cut) if kind == 'qwen' else \
         wf_sdxl(body.get('checkpoint') or p.get('checkpoint'), pos, neg, w, h, steps, cfg, seed, prefix, cut)
    try:
        r = http_json(COMFY + '/prompt', {'prompt': wf, 'client_id': CLIENT_ID}, timeout=20)
    except urllib.error.HTTPError as e:
        raise RuntimeError('ComfyUI refused the job: ' + e.read().decode('utf-8', 'replace')[:400])
    except OSError:
        raise RuntimeError('ComfyUI is not running. Start it on the Services page.')
    job.update(comfy_id=r['prompt_id'], seed=seed, steps=steps)
    usage_add('local', 'pictures')
    return job

def img_maybe_check(job):
    """v34b: a finished picture goes to the self-check once (another model compares it with the prompt)"""
    if (job['status'] == 'done' and job.get('files') and not DEMO and CFG.get('picture_selfcheck', True)
            and job.get('checked_files') != job['files'] and job.get('prompt')):
        job['checked_files'] = list(job['files']); job['status'] = 'checking'
        threading.Thread(target=img_selfcheck, args=(job,), daemon=True).start()
def img_status(jid):
    job = IMG_JOBS.get(jid)
    if not job: return {'status': 'unknown'}
    img_maybe_check(job)
    out = dict({k: v for k, v in job.items() if k != 'body'}, elapsed=int(time.time() - job['started']))
    if job['kind'] == 'gemini' or job['status'] in ('done', 'failed', 'checking'): return out
    if DEMO:
        el = time.time() - job['started']
        if el > 12: job.update(status='done', files=['/demo.png']); return dict(job, elapsed=int(el))
        return dict(out, status='drawing', step=int(el / 12 * 30), steps=30)
    cid = job.get('comfy_id')
    try: hist = http_json(COMFY + '/history/' + cid, timeout=6).get(cid)
    except Exception: hist = None
    if hist:
        files = []
        for node in (hist.get('outputs') or {}).values():
            for im in node.get('images', []):
                files.append('/api/comfyview?' + urllib.parse.urlencode({'filename': im['filename'], 'subfolder': im.get('subfolder', ''), 'type': im.get('type', 'output')}))
        st = (hist.get('status') or {}).get('status_str')
        if files: job.update(status='done', files=sorted(files, key=lambda f: '_cut' in f)); img_maybe_check(job)
        elif st == 'error':
            msgs = [m[1].get('exception_message', '') for m in (hist.get('status') or {}).get('messages', []) if m and m[0] == 'execution_error']
            job.update(status='failed', error=(msgs[0] if msgs else 'ComfyUI reported an error - see its output on the Services page.')[:400])
        return dict({k: v for k, v in job.items() if k != 'body'}, elapsed=out['elapsed'])
    q = comfy_queue() or {}
    if cid in q.get('running_ids', []):
        out['status'] = 'drawing'
        if COMFY_PROG['max']: out.update(step=COMFY_PROG['value'], steps=COMFY_PROG['max'])
    elif cid in q.get('pending_ids', []):
        out['status'] = 'waiting'; out['ahead'] = q['pending_ids'].index(cid) + q.get('running', 0)
    return out

