# ---- v44: the Studio. One registry of what the cluster can make (CAPS) and one router: a job (from the Studio page, a chat or
# an agent) goes to a PC that has the model and is free, as a ComfyUI workflow through that PC's Neuron ("draw_picture" with
# want=file, Neuron 2.5+), and the finished file comes back to Assets\Made\<kind>\. Workflows tested on the AM5 / MSI 11-15.
MADE_DIR = J(ASSETS, 'Made'); MAKE_FILE = J(PANEL_DIR, 'make-jobs.json')
MAKE = {'lock': threading.Lock(), 'wait': {}, 'running': {}}
def _seed(txt): return sum(ord(c) * (i + 7) for i, c in enumerate(str(txt))) % 2147483000 + int(time.time()) % 1000
CFG.setdefault('i2v_14b', True)
def wf_i2v14(j):
    """v47b: video from a start picture, best quality: Wan 2.2 14B (GGUF high/low halves, 4-step lightning LoRAs). Needs the AM5's
    32 GB page file: the two 9 GB halves plus the 6 GB text encoder ran it out of memory with the old 2 GB one."""
    o = j.get('opts') or {}; st = o.get('start_wh') or [832, 480]
    w, h = (832, 480) if st[0] > st[1] * 1.15 else (480, 832) if st[1] > st[0] * 1.15 else (640, 640)
    secs = max(1.0, min(5.0, float(o.get('seconds') or 3)))
    length = int(round(secs * 16 / 4)) * 4 + 1
    neg = 'blurry, low quality, static, still frame, watermark, text, subtitles, deformed'
    return {
     "1": {"class_type": "UnetLoaderGGUF", "inputs": {"unet_name": "Wan2.2-I2V-A14B-HighNoise-Q4_K_M.gguf"}},
     "2": {"class_type": "UnetLoaderGGUF", "inputs": {"unet_name": "Wan2.2-I2V-A14B-LowNoise-Q4_K_M.gguf"}},
     "3": {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["1", 0], "lora_name": "wan2.2_i2v_A14B_lightning_4step_high.safetensors", "strength_model": 1.0}},
     "4": {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["2", 0], "lora_name": "wan2.2_i2v_A14B_lightning_4step_low.safetensors", "strength_model": 1.0}},
     "5": {"class_type": "ModelSamplingSD3", "inputs": {"model": ["3", 0], "shift": 5.0}},
     "6": {"class_type": "ModelSamplingSD3", "inputs": {"model": ["4", 0], "shift": 5.0}},
     "7": {"class_type": "CLIPLoader", "inputs": {"clip_name": "umt5_xxl_fp8_e4m3fn_scaled.safetensors", "type": "wan", "device": "default"}},
     "8": {"class_type": "VAELoader", "inputs": {"vae_name": "wan_2.1_vae.safetensors"}},
     "9": {"class_type": "LoadImage", "inputs": {"image": 'lb_start_%s.png' % j['id']}},
     "10": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["7", 0], "text": j['prompt']}},
     "11": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["7", 0], "text": neg}},
     "12": {"class_type": "WanImageToVideo", "inputs": {"positive": ["10", 0], "negative": ["11", 0], "vae": ["8", 0], "width": w, "height": h, "length": length, "batch_size": 1, "start_image": ["9", 0]}},
     "13": {"class_type": "KSamplerAdvanced", "inputs": {"model": ["5", 0], "add_noise": "enable", "noise_seed": j['seed'], "steps": 4, "cfg": 1.0, "sampler_name": "euler", "scheduler": "simple",
            "positive": ["12", 0], "negative": ["12", 1], "latent_image": ["12", 2], "start_at_step": 0, "end_at_step": 2, "return_with_leftover_noise": "enable"}},
     "14": {"class_type": "KSamplerAdvanced", "inputs": {"model": ["6", 0], "add_noise": "disable", "noise_seed": j['seed'], "steps": 4, "cfg": 1.0, "sampler_name": "euler", "scheduler": "simple",
            "positive": ["12", 0], "negative": ["12", 1], "latent_image": ["13", 0], "start_at_step": 2, "end_at_step": 4, "return_with_leftover_noise": "disable"}},
     "15": {"class_type": "VAEDecode", "inputs": {"samples": ["14", 0], "vae": ["8", 0]}},
     "16": {"class_type": "CreateVideo", "inputs": {"images": ["15", 0], "fps": 16.0}},
     "17": {"class_type": "SaveVideo", "inputs": {"video": ["16", 0], "filename_prefix": 'localbrain/' + j['id'], "format": "mp4", "codec": "h264"}}}
def wf_video(j):
    o = j.get('opts') or {}; best = o.get('quality') == 'best'
    if best and o.get('start_wh') and CFG.get('i2v_14b', True) and not o.get('no14'): return wf_i2v14(j)
    w, h = (1280, 704) if best else (832, 480)
    st = o.get('start_wh')                                     # v46c: video from a start picture keeps its shape
    if st and st[1] > st[0] * 1.15: w, h = h, w
    elif st and st[0] <= st[1] * 1.15: w = h = 960 if best else 640
    secs = max(1.0, min(5.0, float(o.get('seconds') or (5 if best else 3))))
    length = int(round(secs * 24 / 4)) * 4 + 1
    neg = 'blurry, low quality, static, still frame, watermark, text, subtitles, deformed'
    return {
     "1": {"class_type": "UNETLoader", "inputs": {"unet_name": "wan2.2_ti2v_5B_fp16.safetensors", "weight_dtype": "default"}},
     "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": "umt5_xxl_fp8_e4m3fn_scaled.safetensors", "type": "wan", "device": "default"}},
     "3": {"class_type": "VAELoader", "inputs": {"vae_name": "wan2.2_vae.safetensors"}},
     "4": {"class_type": "ModelSamplingSD3", "inputs": {"model": ["1", 0], "shift": 8.0}},
     "5": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["2", 0], "text": j['prompt']}},
     "6": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["2", 0], "text": neg}},
     "7": {"class_type": "Wan22ImageToVideoLatent", "inputs": dict({"vae": ["3", 0], "width": w, "height": h, "length": length, "batch_size": 1},
                                                                  **({"start_image": ["12", 0]} if st else {}))},
     **({"12": {"class_type": "LoadImage", "inputs": {"image": 'lb_start_%s.png' % j['id']}}} if st else {}),
     "8": {"class_type": "KSampler", "inputs": {"model": ["4", 0], "positive": ["5", 0], "negative": ["6", 0], "latent_image": ["7", 0], "seed": j['seed'],
                                                "steps": 30 if best else 20, "cfg": 5.0, "sampler_name": "uni_pc", "scheduler": "simple", "denoise": 1.0}},
     "9": {"class_type": "VAEDecode", "inputs": {"samples": ["8", 0], "vae": ["3", 0]}},
     "10": {"class_type": "CreateVideo", "inputs": {"images": ["9", 0], "fps": 24.0}},
     "11": {"class_type": "SaveVideo", "inputs": {"video": ["10", 0], "filename_prefix": 'localbrain/' + j['id'], "format": "mp4", "codec": "h264"}}}
def wf_music(j):
    o = j.get('opts') or {}; secs = max(10.0, min(240.0, float(o.get('seconds') or 60)))
    lyrics = str(o.get('lyrics') or '').strip() or '[instrumental]'
    return {
     "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": "ace_step_1.5_turbo_aio.safetensors"}},
     "2": {"class_type": "TextEncodeAceStepAudio1.5", "inputs": {"clip": ["1", 1], "tags": j['prompt'], "lyrics": lyrics, "seed": j['seed'], "bpm": int(o.get('bpm') or 90),
            "duration": secs, "timesignature": "4", "language": "en", "keyscale": str(o.get('key') or 'A minor'), "generate_audio_codes": True,
            "cfg_scale": 2.0, "temperature": 0.85, "top_p": 0.9, "top_k": 0, "min_p": 0.0}},
     "3": {"class_type": "ConditioningZeroOut", "inputs": {"conditioning": ["2", 0]}},
     "4": {"class_type": "EmptyAceStep1.5LatentAudio", "inputs": {"seconds": secs, "batch_size": 1}},
     "5": {"class_type": "KSampler", "inputs": {"model": ["1", 0], "positive": ["2", 0], "negative": ["3", 0], "latent_image": ["4", 0], "seed": j['seed'],
                                                "steps": 8, "cfg": 1.0, "sampler_name": "euler", "scheduler": "simple", "denoise": 1.0}},
     "6": {"class_type": "VAEDecodeAudio", "inputs": {"samples": ["5", 0], "vae": ["1", 2]}},
     "7": {"class_type": "SaveAudioMP3", "inputs": {"audio": ["6", 0], "filename_prefix": 'localbrain/' + j['id'], "quality": "V0"}}}
def wf_sfx(j):
    o = j.get('opts') or {}; secs = max(1.0, min(45.0, float(o.get('seconds') or 5)))
    return {
     "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": "stable-audio-open-1.0.safetensors"}},
     "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": "t5_base.safetensors", "type": "stable_audio", "device": "default"}},
     "3": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["2", 0], "text": j['prompt']}},
     "4": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["2", 0], "text": "low quality, noise, music, speech"}},
     "5": {"class_type": "ConditioningStableAudio", "inputs": {"positive": ["3", 0], "negative": ["4", 0], "seconds_start": 0.0, "seconds_total": secs}},
     "6": {"class_type": "EmptyLatentAudio", "inputs": {"seconds": secs, "batch_size": 1}},
     "7": {"class_type": "KSampler", "inputs": {"model": ["1", 0], "positive": ["5", 0], "negative": ["5", 1], "latent_image": ["6", 0], "seed": j['seed'],
                                                "steps": 50, "cfg": 7.0, "sampler_name": "dpmpp_3m_sde_gpu", "scheduler": "exponential", "denoise": 1.0}},
     "8": {"class_type": "VAEDecodeAudio", "inputs": {"samples": ["7", 0], "vae": ["1", 2]}},
     "9": {"class_type": "SaveAudioMP3", "inputs": {"audio": ["8", 0], "filename_prefix": 'localbrain/' + j['id'], "quality": "V0"}}}
CAPS = {
    'video': {'title': 'Video', 'good': 'a short clip (1 to 5 s) from a description (Wan 2.2 5B)', 'pcs': [], 'ext': ['.mp4', '.webm'],
              'needs': {'engine': 'comfyui', 'files': ['wan2.2_ti2v_5B_fp16.safetensors', 'wan2.2_vae.safetensors', 'umt5_xxl_fp8_e4m3fn_scaled.safetensors'], 'vram_gb': 8},
              'build': wf_video, 'limit_min': 45, 'about_min': {'quick': 4, 'best': 15}, 'words': ('video', 'clip', 'animation', 'animate', 'footage', 'movie')},
    'music': {'title': 'Music', 'good': 'a song or instrumental from style tags, with or without lyrics (ACE-Step 1.5)', 'pcs': [],
              'needs': {'engine': 'comfyui', 'files': ['ace_step_1.5_turbo_aio.safetensors'], 'vram_gb': 6},
              'ext': ['.mp3', '.flac'], 'build': wf_music, 'limit_min': 25, 'about_min': {'quick': 2}, 'words': ('song', 'music', 'beat', 'instrumental', 'track', 'tune', 'loop')},
    'sfx': {'title': 'Sound effect', 'good': 'a sound effect up to 45 s (Stable Audio Open)', 'pcs': [],
            'needs': {'engine': 'comfyui', 'files': ['stable-audio-open-1.0.safetensors', 't5_base.safetensors'], 'vram_gb': 4}, 'ext': ['.mp3', '.flac', '.wav'],
            'build': wf_sfx, 'limit_min': 15, 'about_min': {'quick': 2}, 'words': ('sound', 'sfx', 'noise', 'effect', 'foley')},
}
# E2: a 14B start-picture video needs these too, and a page file of at least 24 GB (it does not fit in RAM otherwise)
I2V14_NEEDS = {'files': ['Wan2.2-I2V-A14B-HighNoise-Q4_K_M.gguf', 'Wan2.2-I2V-A14B-LowNoise-Q4_K_M.gguf'], 'pagefile_gb': 24, 'vram_gb': 8}
def node_has(nid, needs, files_by_pc=None):
    """(True, '') when a Neuron has what a job needs: the model files (from the Models inventory), card memory, page file"""
    live = NODES.get(nid) or {}; b = live.get('beat') or {}; hw = b.get('hw') or {}
    if needs.get('engine') and not any(r.get('engine') == needs['engine'] for r in b.get('roles') or []): return False, 'no %s role' % needs['engine']
    mem = max([(g.get('mem_total') or 0) / 1024 for g in hw.get('gpus') or []] + [0])
    if needs.get('vram_gb') and mem + 0.05 < needs['vram_gb']: return False, '%.0f GB card, needs %d' % (mem, needs['vram_gb'])
    if needs.get('pagefile_gb') and hw.get('pagefile_gb') is not None and hw['pagefile_gb'] < needs['pagefile_gb']: return False, 'page file %.0f GB, needs %d' % (hw['pagefile_gb'], needs['pagefile_gb'])
    if needs.get('files'):
        if files_by_pc is None: files_by_pc = inv_files_by_pc()
        have = files_by_pc.get(node_label(nid) or b.get('name', ''), set()) | files_by_pc.get(b.get('name', ''), set())
        miss = [f for f in needs['files'] if f.lower() not in have]
        if miss: return False, 'missing ' + ', '.join(miss[:3])
    return True, ''
def inv_files_by_pc():
    out = {}
    for r in load_json(INV_FILE, {}).get('rows', []): out.setdefault(r.get('pc'), set()).add(str(r.get('name') or '').lower())
    return out
def cap_by_needs(kind):
    """E2: every accepted Neuron that has what this kind needs - idle first, then the most free card memory"""
    needs = CAPS[kind].get('needs')
    if not needs or not load_json(INV_FILE, {}).get('rows'): return []
    fb = inv_files_by_pc(); saved = nodes_saved(); out = []
    for nid, live in list(NODES.items()):
        if not (saved.get(nid) or {}).get('approved'): continue
        ok, _ = node_has(nid, needs, fb)
        if not ok: continue
        b = live.get('beat') or {}; gp = (b.get('hw') or {}).get('gpus') or []
        free = max([((g.get('mem_total') or 0) - (g.get('mem') or 0)) for g in gp] + [0])
        out.append((0 if not (b.get('pic') or {}).get('job') else 1, -free, str(b.get('name', '')).upper()))
    return [p for _, _, p in sorted(out)]
def cap_pcs(kind):
    """the PCs for a Studio kind: the owner's own list (cap_pcs in panel-config.json), else every Neuron that has what it needs
    (E2), else the PCs tagged with the kind in site.json"""
    return [p.upper() for p in ((CFG.get('cap_pcs') or {}).get(kind) or cap_by_needs(kind) or site_pcs(kind) or CAPS[kind]['pcs'])]
def make_jobs(): return load_json(MAKE_FILE, [])
def make_save(js):
    with MAKE['lock']: save_json(MAKE_FILE, js[-300:])
def make_update(jid, **kw):
    with MAKE['lock']:
        js = load_json(MAKE_FILE, [])
        for j in js:
            if j['id'] == jid: j.update(kw)
        save_json(MAKE_FILE, js[-300:])
def _nid_for(pc):
    with NODE_LOCK: return next((k for k, x in NODES.items() if (x.get('beat') or {}).get('name', '').upper() == pc), '')
def make_nodes(kind):
    """[(nid, pc name)] that can make this kind right now, in the registry's order"""
    ready = {nm.upper(): nid for nid, nm in pic_nodes_ready() if 'make_file' in ((NODES.get(nid) or {}).get('beat') or {}).get('actions', [])}
    return [(ready[p], p) for p in cap_pcs(kind) if p in ready]
def make_where(kind):
    """for the page: each PC in the registry for this kind and whether it can take a job now"""
    ready = {p for _, p in make_nodes(kind)}; out = []
    for p in cap_pcs(kind):
        nid = _nid_for(p); v = NODES.get(nid) if nid else None; b = (v or {}).get('beat') or {}
        why = 'ready' if p in ready else 'offline' if not v or not node_online(v) else 'needs Neuron 2.5 (it updates itself when idle)' \
            if 'make_file' not in b.get('actions', []) else 'busy' if (b.get('pic') or {}).get('job') or nid in PIC_NODE else 'not free right now'
        out.append({'pc': p, 'label': (node_label(nid) if nid else '') or p, 'state': why})
    return out
def make_add(kind, prompt, opts=None, by='you'):
    kind = str(kind or '').lower().strip()
    if kind not in CAPS: raise RuntimeError('Can make: %s.' % ', '.join(CAPS))
    prompt = ' '.join(str(prompt or '').split())[:1200]
    if len(prompt) < 3: raise RuntimeError('Say what to make.')
    opts = {k: v for k, v in (opts or {}).items() if k in ('quality', 'seconds', 'lyrics', 'bpm', 'key', 'start') and v not in (None, '')}
    if opts.get('start'):
        if kind != 'video': raise RuntimeError('A start picture only works for video.')
        opts['start'], opts['start_wh'] = studio_start_picture(opts['start'])
    jid = 'make-%s-%s-%03d' % (kind, time.strftime('%m%d-%H%M%S'), random.randint(0, 999))
    name = re.sub(r'[^a-z0-9]+', '_', prompt.lower())[:40].strip('_') or kind
    j = {'id': jid, 'kind': kind, 'prompt': prompt, 'opts': opts, 'by': by, 'name': name, 'status': 'waiting', 'added': time.strftime('%Y-%m-%d %H:%M:%S'),
         'seed': _seed(prompt), 'user': cur_user()}
    with MAKE['lock']:
        js = load_json(MAKE_FILE, []); js.append(j); save_json(MAKE_FILE, js[-300:])
    where = make_where(kind); free = [w for w in where if w['state'] == 'ready']
    about = CAPS[kind]['about_min'].get(opts.get('quality') or 'quick') or 3
    msg = '%s queued. %s' % (CAPS[kind]['title'], ('It goes to %s now, about %d min.' % (free[0]['label'], about)) if free else
                             'Waiting for %s (%s).' % (where[0]['label'], where[0]['state']) if where else 'No PC is set up for it.')
    plog('studio: %s by %s: %s' % (jid, by, prompt[:100]))
    return {'message': msg, 'id': jid, 'about_min': about}
def studio_start_picture(src):          # was a second make_start, which replaced the asset planner in 30_ (audit A6)
    """v46c: a start picture for video: a file path (Assets / Made / Library) or {'name','b64'} from the Studio page. Saved as a PNG under Made/Starts."""
    os.makedirs(J(MADE_DIR, 'Starts'), exist_ok=True)
    if isinstance(src, dict):
        try: data = base64.b64decode(str(src.get('b64') or '').split(',')[-1], validate=True)
        except (ValueError, TypeError): raise RuntimeError('That picture did not come through.')
        if len(data) > 25 * 2**20: raise RuntimeError('That picture is over 25 MB.')
        from PIL import Image; import io
        im = Image.open(io.BytesIO(data))
    else:
        p = os.path.abspath(str(src))
        if not (os.path.isfile(p) and inside(p, ROOT) and p.lower().endswith(('.png', '.jpg', '.jpeg', '.webp', '.bmp'))):
            raise RuntimeError('Start picture not found under C:\\LocalAI: %s' % src)
        from PIL import Image
        im = Image.open(p)
    im = im.convert('RGB'); im.thumbnail((1280, 1280))
    out = J(MADE_DIR, 'Starts', time.strftime('%Y%m%d-%H%M%S') + '_start.png'); im.save(out)
    return out, list(im.size)
def make_receive(nid, b):
    w = MAKE['wait'].get(str(b.get('job') or ''))
    if not w or w['nid'] != nid: raise ValueError('that job was not asked of this node')
    if b.get('error'): w['err'] = _s(b.get('error'), 300); w['ev'].set(); return {'ok': True}
    fn = os.path.basename(str(b.get('filename') or '')); ext = os.path.splitext(fn)[1].lower()
    if ext not in w['ext']: w['err'] = 'came back as %s, not %s' % (ext or 'no file', '/'.join(w['ext'])); w['ev'].set(); return {'ok': True}
    try: data = base64.b64decode(str(b.get('file') or ''), validate=True)
    except (ValueError, TypeError): raise ValueError('bad file data')
    if len(data) < 1000: w['err'] = 'the file is empty'; w['ev'].set(); return {'ok': True}
    os.makedirs(os.path.dirname(w['out']), exist_ok=True)
    out = w['out'] + ext
    with open(out + '.part', 'wb') as f: f.write(data)
    os.replace(out + '.part', out); w['file'] = out; w['secs'] = _num(b.get('seconds')); w['ev'].set()
    return {'ok': True}
def make_run(j, nid, pc):
    cap = CAPS[j['kind']]; ev = threading.Event(); t0 = time.time()
    out = J(MADE_DIR, j['kind'].capitalize(), '%s_%s' % (time.strftime('%Y%m%d-%H%M%S'), j['name']))
    MAKE['wait'][j['id']] = {'nid': nid, 'ev': ev, 'err': '', 'out': out, 'ext': cap['ext'], 'file': None, 'secs': None}
    with PIC_LOCK: PIC_NODE[nid] = {'job': j['id'], 'name': j['name'], 'node': pc, 'at': time.time(), 'make': j['kind']}
    label = node_label(nid) or pc
    make_update(j['id'], status='working', node=label, started=time.strftime('%H:%M:%S'))
    try:
        if j['kind'] == 'video' and (j.get('opts') or {}).get('start_wh') and load_json(INV_FILE, {}).get('rows'):
            ok14, why14 = node_has(nid, I2V14_NEEDS)              # E2: the 14B start-picture model only where its files and page file are
            if not ok14: j = dict(j, opts=dict(j.get('opts') or {}, no14=why14)); plog('studio: %s on %s uses the 5B model (%s)' % (j['id'], label, why14))
        msg = {'job': j['id'], 'name': j['name'][:60], 'workflow': cap['build'](j), 'want': 'file', 'ext': cap['ext'], 'step': 'making the %s' % cap['title'].lower()}
        st = (j.get('opts') or {}).get('start')
        if st:
            with open(st, 'rb') as f: msg['images'] = {'lb_start_%s.png' % j['id']: base64.b64encode(f.read()).decode('ascii')}
        node_cmd(nid, 'draw_picture', msg)
        while not ev.wait(5):
            live = NODES.get(nid)
            if time.time() - t0 > cap['limit_min'] * 60: raise RuntimeError('nothing after %d min' % cap['limit_min'])
            if not node_online(live) and time.time() - (live or {}).get('t', 0) > 120: raise RuntimeError('%s went offline' % label)
        w = MAKE['wait'].get(j['id']) or {}
        if w.get('err'): raise RuntimeError(w['err'])
        make_update(j['id'], status='done', file=w['file'], secs=round(time.time() - t0), node_secs=w.get('secs'))
        plog('studio: %s made on %s in %d s -> %s' % (j['id'], label, time.time() - t0, w['file']))
    except Exception as e:
        make_update(j['id'], status='failed', note=str(e)[:300], secs=round(time.time() - t0)); plog('studio: %s failed on %s: %s' % (j['id'], label, e))
    finally:
        MAKE['wait'].pop(j['id'], None); MAKE['running'].pop(j['id'], None)
        with PIC_LOCK:
            if (PIC_NODE.get(nid) or {}).get('job') == j['id']: PIC_NODE.pop(nid, None)
def make_loop():
    time.sleep(20)
    for j in make_jobs():                         # a restart loses the wait: those jobs go back in the queue
        if j['status'] == 'working': make_update(j['id'], status='waiting', note='Local-Brain restarted; sent again')
    while True:
        try:
            if CFG.get('nodes_on'):
                for j in make_jobs():
                    if j['status'] != 'waiting' or j['id'] in MAKE['running']: continue
                    nodes = make_nodes(j['kind'])
                    if not nodes: continue
                    nid, pc = nodes[0]; MAKE['running'][j['id']] = nid
                    threading.Thread(target=make_run, args=(j, nid, pc), daemon=True).start()
                    time.sleep(2)
        except Exception as e: plog('studio loop: %r' % e)
        time.sleep(8)
def made_rel(p): return os.path.relpath(p, MADE_DIR).replace('\\', '/') if p and inside(p, MADE_DIR) else ''
def make_state():
    js = make_jobs()[::-1][:40]
    for j in js: j['url'] = ('/api/made?f=' + urllib.parse.quote(made_rel(j.get('file')))) if j.get('file') and os.path.isfile(j['file']) else ''
    return {'caps': {k: {'title': c['title'], 'good': c['good'], 'where': make_where(k)} for k, c in CAPS.items()}, 'jobs': js, 'folder': MADE_DIR}
def make_action(b):
    a = b.get('action')
    if a == 'add':
        o = dict(b.get('opts') or {})
        if b.get('start_b64'): o['start'] = {'b64': b['start_b64']}
        return make_add(b.get('kind'), b.get('prompt'), o, by='you')
    if a == 'cancel':
        js = make_jobs(); n = 0
        for j in js:
            if j['id'] == b.get('id') and j['status'] == 'waiting': j['status'] = 'cancelled'; n += 1
        make_save(js); return {'message': 'Cancelled.' if n else 'Only a waiting job can be cancelled.'}
    if a == 'retry':
        make_update(str(b.get('id')), status='waiting', note=''); return {'message': 'Queued again.'}
    raise RuntimeError('unknown action')
def make_wait(jid, secs):
    t0 = time.time()
    while time.time() - t0 < secs:
        j = next((x for x in make_jobs() if x['id'] == jid), None)
        if not j or j['status'] in ('done', 'failed', 'cancelled'): return j
        time.sleep(3)
    return next((x for x in make_jobs() if x['id'] == jid), None)
def make_tool(a, ctx=None, by='chat'):
    """the chat AI's / agents' way in: queue it, wait a little for quick ones, give back a link"""
    kind = str(a.get('kind') or '').lower()
    if kind not in CAPS:                                          # a plain description picks the kind
        txt = (kind + ' ' + str(a.get('prompt') or '')).lower()
        kind = next((k for k, c in CAPS.items() if any(w in txt for w in c['words'])), '')
    if kind not in CAPS: return {'error': 'Say which: %s.' % ', '.join(CAPS)}
    opts = {k: a.get(k) for k in ('seconds', 'lyrics', 'bpm', 'key', 'start') if a.get(k) not in (None, '')}
    try: r = make_add(kind, a.get('prompt'), opts, by=by)
    except Exception as e: return {'error': str(e)}
    j = make_wait(r['id'], 150 if kind != 'video' else 15)
    used = {'kind': kind, 'length_s': opts.get('seconds') or {'video': 3, 'music': 60, 'sfx': 5}[kind]}
    if kind == 'music': used.update(bpm=opts.get('bpm') or 90, key=opts.get('key') or 'A minor', lyrics='yes' if opts.get('lyrics') else 'instrumental')
    if j and j['status'] == 'done':
        return {'done': True, 'link': '/api/made?f=' + urllib.parse.quote(made_rel(j['file'])), 'made_by': j.get('node'), 'took_s': j.get('secs'), 'settings_used': used,
                'saved_at': j['file'] + _sn(' (on ⟨THEHUB⟩; the Studio page plays it)'), 'say': 'Give the link as it is (the chat shows a player for it). Describe only the settings above, do not invent others.'}
    if j and j['status'] == 'failed': return {'error': j.get('note') or 'failed', 'id': r['id']}
    return {'queued': True, 'id': r['id'], 'settings_used': used, 'note': r['message'] + ' When it is done it is on the Studio page and in Assets\\Made on the Dell.'}
# ---- v46: model inventory (Models page). Every model file on every PC: name, PC, size, what it is good at, last used.
# The Dell lists its own folders; each Neuron is asked with a signed, read-only PowerShell listing (once a night, or the button).
INV_FILE = J(PANEL_DIR, 'inventory.json')
INV = {'busy': False, 'at': ''}
INV_PS = r"""$roots = @()
foreach ($d in (Get-PSDrive -PSProvider FileSystem | Where-Object { $_.Free -ne $null -and $_.Root -match '^[A-Z]:\\$' })) {
  $roots += @(Get-ChildItem $d.Root -Directory -ErrorAction SilentlyContinue | Where-Object { $_.Name -match '^(ComfyUI|LocalAI|Cortex|models|LMStudio|AI|llama)' } | Select-Object -ExpandProperty FullName) }
$roots += @("$env:USERPROFILE\.lmstudio\models", "$env:USERPROFILE\.cache\lm-studio\models", "$env:USERPROFILE\.ollama\models") | Where-Object { Test-Path $_ }
$seen = @{}
foreach ($r in $roots) { Get-ChildItem $r -Recurse -Depth 7 -File -Include *.gguf,*.safetensors,*.bin,*.ckpt,*.pt,*.pth,*.onnx -ErrorAction SilentlyContinue |
  Where-Object { $_.Length -gt 150MB -and $_.FullName -notmatch '\\(\.git|node_modules|__pycache__|venv|\.venv|python_embeded)\\' } |
  ForEach-Object { if (-not $seen[$_.FullName]) { $seen[$_.FullName] = 1; '{0}|{1}|{2}' -f $_.FullName, $_.Length, $_.LastAccessTime.ToString('yyyy-MM-dd') } } }"""
INV_DELL_DIRS = lambda: [LLM_DIR, J(COMFY_DIR, 'models')]
def inv_kind(path):
    p = path.lower().replace('\\', '/')
    for k, w in (('video', ('wan', 'ltx', 'hunyuan_video', 'mochi')), ('music', ('ace_step', 'ace-step')), ('sound', ('stable-audio', 'mmaudio', 'audio')),
                 ('speech to text', ('whisper', 'parakeet')), ('meaning search', ('embed',)), ('3D', ('hunyuan_3d', 'hunyuan3d', 'trellis', 'pixal3d')),
                 ('pictures', ('qwen_image', 'qwen-image', 'flux', 'sdxl', 'sd_xl', 'birefnet', 'vae', 'lora')), ('text encoder', ('umt5', 't5_base', 'clip', 'text_encoders'))):
        if any(x in p for x in w): return k
    return 'chat' if p.endswith('.gguf') else 'other'
def inv_good(path):
    n = os.path.basename(path.replace('\\', '/'))
    try:
        g = good_at(n)
        if g: return g
    except Exception: pass
    k = inv_kind(path)
    return {'video': 'video clips (Studio)', 'music': 'songs and instrumentals (Studio)', 'sound': 'sound effects / sound for video',
            'speech to text': 'transcripts', 'meaning search': 'library search by meaning', '3D': '3D shapes from a picture',
            'pictures': 'pictures (asset queue)', 'text encoder': 'part of a picture / video model'}.get(k, '')
def inv_dell():
    out = []
    for root in INV_DELL_DIRS():
        for base, dirs, files in os.walk(root):
            dirs[:] = [d for d in dirs if d.lower() not in ('.git', '__pycache__', 'venv', '.venv')]
            for fn in files:
                if not fn.lower().endswith(('.gguf', '.safetensors', '.bin', '.ckpt', '.pt', '.pth', '.onnx')): continue
                fp = J(base, fn)
                try: sz = os.path.getsize(fp)
                except OSError: continue
                if sz > 150 * 2**20: out.append((fp, sz))
    return out
def inv_last_used():
    """model name -> last time the swap log or the Studio shows it in use"""
    last = {}
    try:
        with open(J(PLOGS, 'swaps.log'), encoding='utf-8', errors='replace') as f:
            for line in f.readlines()[-4000:]:
                for w in re.findall(r'[\w.+-]{6,}\.(?:gguf|safetensors)|[\w.-]*(?:qwen|gemma|wan|ace|whisper)[\w.-]*', line, re.I):
                    last[w.lower()] = line[:14].strip()
    except OSError: pass
    return last
def inv_scan():
    if INV['busy']: return {'message': 'Already looking.'}
    INV['busy'] = True
    def go():
        rows = []
        try:
            me = (socket.gethostname() or 'DELL').upper()
            for fp, sz in inv_dell(): rows.append({'pc': _sn('⟨HUB⟩ (this PC)'), 'path': fp, 'gb': round(sz / 2**30, 1)})
            res = {}
            def ask(nid, label):
                try:
                    r = node_run(nid, INV_PS, timeout=240, wait=260)
                    res[label] = r.get('out') if r.get('ok') else 'error: ' + str(r.get('error') or r.get('note') or r.get('out') or '')[:200]
                except Exception as e: res[label] = 'error: %s' % str(e)[:200]
            ths = []
            for nid, live in list(NODES.items()):
                if not node_online(live): continue
                th = threading.Thread(target=ask, args=(nid, node_label(nid) or live['beat'].get('name', nid)), daemon=True); th.start(); ths.append(th)
            for th in ths: th.join(300)
            errors = {}
            for label, out in res.items():
                if not out or str(out).startswith('error'): errors[label] = out or 'no answer'; continue
                for line in str(out).splitlines():
                    p = line.strip().split('|')
                    if len(p) >= 2 and p[1].isdigit(): rows.append({'pc': label, 'path': p[0], 'gb': round(int(p[1]) / 2**30, 1), 'touched': p[2] if len(p) > 2 else ''})
            lu = inv_last_used()
            for r in rows:
                n = os.path.basename(r['path'].replace('\\', '/')); r['name'] = n; r['kind'] = inv_kind(r['path']); r['good'] = inv_good(r['path'])
                r['last_used'] = lu.get(n.lower()) or next((v for k, v in lu.items() if len(k) > 8 and k in n.lower()), '') or r.get('touched', '')
            rows.sort(key=lambda r: (r['kind'], r['name'].lower(), r['pc']))
            save_json(INV_FILE, {'at': time.strftime('%Y-%m-%d %H:%M'), 'rows': rows, 'errors': errors})
            plog('inventory: %d model files on %d PCs%s' % (len(rows), len({r['pc'] for r in rows}), (', no answer from ' + ', '.join(errors)) if errors else ''))
        except Exception as e: plog('inventory failed: %r' % e)
        finally: INV['busy'] = False
    threading.Thread(target=go, daemon=True).start()
    return {'message': 'Looking on every PC (a minute or two).'}
def inv_loop():
    """once a night (after 04:00) the inventory looks again"""
    time.sleep(300)
    while True:
        try:
            if time.localtime().tm_hour >= 4 and load_json(INV_FILE, {}).get('at', '')[:10] != time.strftime('%Y-%m-%d') and CFG.get('nodes_on'): inv_scan()
        except Exception as e: plog('inventory loop: %r' % e)
        time.sleep(1800)
def inv_state():
    d = load_json(INV_FILE, {'at': '', 'rows': [], 'errors': {}})
    rows = d.get('rows', [])
    names = {}
    for r in rows: names.setdefault(r['name'].lower(), set()).add(r['pc'])
    for r in rows: r['copies'] = len(names.get(r['name'].lower(), ()))
    by_pc = {}
    for r in rows: by_pc[r['pc']] = round(by_pc.get(r['pc'], 0) + r['gb'], 1)
    return {'at': d.get('at'), 'busy': INV['busy'], 'rows': rows, 'errors': d.get('errors', {}), 'gb_by_pc': by_pc}
# ---- v47b: model watcher. Once a day (Online mode) it asks Hugging Face what the makers of the models we use have
# released in the last 45 days, keeps the ones that are new to this cluster, and says what each is for, how big the
# usual 4-bit file is and which PCs it fits on. It never downloads by itself: "Get it" on the Models page does.
WATCH_FILE = J(PANEL_DIR, 'model-watch.json')
WATCH = {'busy': False}
WATCH_SOURCES = [   # (kind, Hugging Face author, repo name must match)
    ('chat', 'unsloth', r'(qwen|gemma|glm|mistral|devstral|llama|phi|deepseek|gpt-oss|granite|olmo|seed).*gguf'),
    ('chat', 'lmstudio-community', r'(qwen|gemma|glm|mistral|devstral|phi|gpt-oss).*gguf'),
    ('chat', 'Qwen', r'gguf'),
    ('chat', 'ggml-org', r'gguf'),
    ('video', 'Wan-AI', r'.'), ('video', 'Lightricks', r'ltx'), ('video', 'Comfy-Org', r'wan|ltx|hunyuan.*video'),
    ('music', 'ACE-Step', r'.'), ('sound', 'stabilityai', r'audio'), ('sound', 'hkchengrex', r'mmaudio'),
    ('pictures', 'Qwen', r'image'), ('pictures', 'black-forest-labs', r'flux'), ('pictures', 'Comfy-Org', r'qwen.?image|flux'),
    ('3D', 'tencent', r'hunyuan.?3d'), ('3D', 'microsoft', r'trellis'),
    ('speech to text', 'ggerganov', r'whisper'), ('meaning search', 'Qwen', r'embedding'),
]
def watch_pcs():
    """name -> GPU memory in GB, from the hub's own cards and each Neuron's heartbeat"""
    out = {}
    for g in HW.get('gpus') or []:
        if g.get('mem_total'): out[_sn('⟨HUB⟩ ') + str(g.get('name', '')).replace('Tesla ', '')] = round(g['mem_total'] / 1024, 1)
    for nid, live in list(NODES.items()):
        for g in ((live.get('beat') or {}).get('hw') or {}).get('gpus') or []:
            if g.get('mem_total'): out[node_label(nid) or nid] = max(out.get(node_label(nid) or nid, 0), round(g['mem_total'] / 1024, 1))
    return out
def watch_have():
    stems = set()
    for r in load_json(INV_FILE, {}).get('rows', []):
        n = r['name'].lower()
        stems.add(re.sub(r'[-_.](q\d.*|ud-.*|f16|bf16|fp8.*|fp16)?\.(gguf|safetensors|bin)$', '', n))
    return stems
def watch_pick_file(rid):
    """the usual 4-bit .gguf (Q4_K_M) in a repo, else the smallest over 1 GB: (first file, total bytes of all its parts, parts)"""
    try: tree = http_json('https://huggingface.co/api/models/%s/tree/main?recursive=true' % rid, timeout=20) or []
    except Exception: return None, 0, 0
    files = [(x.get('path'), x.get('size') or (x.get('lfs') or {}).get('size') or 0) for x in tree if str(x.get('path', '')).lower().endswith('.gguf')]
    groups = {}                                       # a big model is split into parts (-00001-of-00004): count all of them
    for p, sz in files:
        if 'mmproj' in p.lower(): continue
        key = re.sub(r'-\d{5}-of-\d{5}(?=\.gguf$)', '', p)
        g = groups.setdefault(key, {'first': p, 'size': 0, 'parts': 0}); g['size'] += sz; g['parts'] += 1
        if re.search(r'-00001-of-', p): g['first'] = p
    stem = re.sub(r'-gguf$', '', rid.split('/')[-1], flags=re.I).lower()
    g = [(v['first'], v['size'], v['parts']) for v in groups.values() if v['size'] > 2**30
         and os.path.basename(v['first']).lower().startswith(stem[:12])]     # the model itself, not mtp-/draft-/lilicorr- helpers
    for want in ('q4_k_m', 'q4_k_xl', 'q4_0', 'iq4', 'nvfp4', 'mxfp4', 'q5_k_m', 'q6_k', 'q8_0'):
        hit = [x for x in g if want in x[0].lower()]
        if hit: return min(hit, key=lambda x: x[1])
    return min(g, key=lambda x: x[1]) if g else (None, 0, 0)
def watch_scan():
    if WATCH['busy']: return {'message': 'Already looking.'}
    if not CFG.get('online'): raise RuntimeError('Online mode is off: the watcher needs the internet.')
    WATCH['busy'] = True
    def go():
        found, errors, seen = [], [], set()
        cutoff = time.time() - 45 * 86400; have = watch_have(); pcs = watch_pcs()
        try:
            for kind, author, rx in WATCH_SOURCES:
                try: lst = http_json('https://huggingface.co/api/models?author=%s&sort=createdAt&direction=-1&limit=40' % author, timeout=20) or []
                except Exception as e: errors.append('%s: %s' % (author, str(e)[:80])); continue
                for m in lst:
                    rid = m.get('id') or m.get('modelId') or ''
                    if not rid or rid in seen or not re.search(rx, rid, re.I) or re.search(r'test|dummy|tiny-random|marking|debug', rid, re.I): continue
                    try: made = time.mktime(time.strptime(str(m.get('createdAt', ''))[:19], '%Y-%m-%dT%H:%M:%S'))
                    except ValueError: continue
                    if made < cutoff: continue
                    seen.add(rid); base = re.sub(r'[-_](gguf|instruct-gguf)$', '', rid.split('/')[-1].lower())
                    if any(base in h or h.startswith(base) for h in have): continue
                    row = {'id': rid, 'kind': kind, 'made': time.strftime('%Y-%m-%d', time.localtime(made)), 'downloads': m.get('downloads') or 0,
                           'likes': m.get('likes') or 0, 'url': 'https://huggingface.co/' + rid, 'file': '', 'gb': None, 'fits': [], 'get': ''}
                    if kind == 'chat':
                        f, size, parts = watch_pick_file(rid)
                        if f:
                            row.update(file=f, gb=round(size / 2**30, 1), parts=parts, get='https://huggingface.co/%s/resolve/main/%s' % (rid, f) if parts == 1 else '')
                            row['fits'] = sorted(pc for pc, gb in pcs.items() if size / 2**30 + 1.5 <= gb and not (pc.startswith(hub_name() + ' ') and card_is(pc, 'small') and not roles_shared()))   # E2: the hub's small card is the screen + vision card
                    found.append(row)
            found.sort(key=lambda r: r['made'], reverse=True)
            old = {r['id'] for r in load_json(WATCH_FILE, {}).get('rows', [])}
            for r in found: r['new'] = r['id'] not in old
            save_json(WATCH_FILE, {'at': time.strftime('%Y-%m-%d %H:%M'), 'rows': found[:80], 'errors': errors})
            plog('model watcher: %d release(s) new to this cluster in the last 45 days (%d not seen before)%s'
                 % (len(found), sum(r['new'] for r in found), ', problems: ' + '; '.join(errors) if errors else ''))
        except Exception as e: plog('model watcher failed: %r' % e)
        finally: WATCH['busy'] = False
    threading.Thread(target=go, daemon=True).start()
    return {'message': 'Asking Hugging Face what is new (a minute).'}
def watch_loop():
    time.sleep(600)
    while True:
        try:
            if CFG.get('online') and CFG.get('model_watch', True) and load_json(WATCH_FILE, {}).get('at', '')[:10] != time.strftime('%Y-%m-%d') \
               and time.localtime().tm_hour >= 5: watch_scan()
        except Exception as e: plog('model watcher loop: %r' % e)
        time.sleep(3600)
def watch_state():
    d = load_json(WATCH_FILE, {'at': '', 'rows': [], 'errors': []})
    return dict(d, busy=WATCH['busy'], online=bool(CFG.get('online')), on=bool(CFG.get('model_watch', True)))
# ---- v48: AI file access on the Neurons. Per PC, the owner ticks the drives / folders the AI may READ and picks one WORK
# folder it may change (Neurons page). The choice goes to that PC as a SIGNED "files" command (Neuron 2.7), which keeps a
# catalog there; searches and reads also go as signed commands, so nothing on the network can read or widen it without
# this PC's key. Changes are only inside the work folder, logged in its _ai_changes.log; "delete" moves into its _trash.
def node_files(who, op, args=None, wait=60):
    nid, live = node_find(who)
    if not node_online(live): raise RuntimeError('%s is offline.' % node_label(nid))
    b = live['beat']
    if ver_tuple(b.get('neuron')) < (2, 7): raise RuntimeError('%s runs Neuron %s; file access needs 2.7 (it updates itself when idle).' % (node_label(nid), b.get('neuron')))
    with NODE_LOCK:
        if not nodes_saved().get(nid, {}).get('approved'): raise RuntimeError('%s is not accepted on the Neurons page.' % node_label(nid))
    cid = _cid('r')
    cmd = signed({'k': 'files', 'cid': cid, 'node': str(b.get('id') or nid), 'exp': int(time.time()) + 600, 'op': op, 'args': args or {}})
    with NODE_LOCK: NODE_CMDS.setdefault(nid, []).append({'cmd': cid, 'action': 'files', 'args': {'signed': cmd}})
    if op != 'search': plog('files %s -> %s: %s' % (op, node_label(nid), json.dumps(args or {})[:200]))
    t0 = time.time()
    while time.time() - t0 < wait:
        r = NODE_RUN_RESULTS.pop(cid, None)
        if r:
            try: res = json.loads(r.get('out') or '{}')
            except ValueError: res = {'error': r.get('note') or 'unreadable answer'}
            if not r.get('ok') and isinstance(res, dict) and 'error' not in res: res['error'] = r.get('note')
            return res
        time.sleep(0.5)
    return {'error': 'no answer from %s after %d s' % (node_label(nid), wait)}
def file_nodes():
    """(id, label) of the online PCs that have readable places set"""
    out = []
    with NODE_LOCK:
        for nid, live in NODES.items():
            acc = (live.get('beat') or {}).get('access') or {}
            if node_online(live) and (acc.get('read') or acc.get('work')): out.append((nid, node_label(nid) or nid))
    return out
def files_search_all(q, kind='', pc='', limit=25):
    nodes = [x for x in file_nodes() if not pc or pc.lower() in x[1].lower() or pc.lower() == x[0].lower()]
    if not nodes: return {'error': 'no PC has AI file access set%s (Neurons page: tick the drives)' % (' called ' + pc if pc else '')}
    res = {}
    def one(nid, label):
        try: res[label] = node_files(nid, 'search', {'q': q, 'kind': kind, 'limit': limit}, wait=45)
        except Exception as e: res[label] = {'error': str(e)[:200]}
    ths = [threading.Thread(target=one, args=x, daemon=True) for x in nodes]
    for t in ths: t.start()
    for t in ths: t.join(50)
    return {'query': q, 'kind': kind or 'any', 'by_pc': res}
def _ft_search(a, ctx):
    if not is_owner(): return {'error': _sn('only ⟨ACCOUNT⟩\'s workspace can look at the cluster\'s files')}
    return files_search_all(str(a.get('query') or ''), str(a.get('kind') or ''), str(a.get('pc') or ''))
def _ft_read(a, ctx):
    if not is_owner(): return {'error': _sn('only ⟨ACCOUNT⟩\'s workspace can look at the cluster\'s files')}
    r = node_files(a.get('pc'), 'read', {'path': a.get('path')}, wait=45)
    if isinstance(r, dict) and r.get('text') and len(r['text']) > 6000: r['text'] = r['text'][:6000] + '\n...(cut: ask for a smaller part)'
    return r
def _ft_list(a, ctx):
    if not is_owner(): return {'error': _sn('only ⟨ACCOUNT⟩\'s workspace can look at the cluster\'s files')}
    return node_files(a.get('pc'), 'list', {'path': a.get('path')}, wait=45)
FILE_KINDS = 'pictures, 3d, text, audio, video or docs'
CHAT_TOOLS['search_files'] = {'fn': _ft_search, 'desc': _sn('Search the files ⟨OWNER⟩ lets the AI see on the cluster\'s PCs (asset folders, projects, references) by words in the file or folder name. '
                              'Use it to find his own assets, references and project files, e.g. his voxel assets when he asks for something in his voxel style.'),
                              'params': {'query': {'type': 'string', 'description': 'words in the name or folder, e.g. "voxel robot"'}, 'kind': {'type': 'string', 'description': FILE_KINDS + ', or leave out'},
                                         'pc': {'type': 'string', 'description': 'optional: only this PC (Cortex, AM5 media PC, MSI GE76 ...)'}}, 'required': ['query']}
CHAT_TOOLS['read_file'] = {'fn': _ft_read, 'desc': 'Read a text file found by search_files (give its pc and full path).',
                           'params': {'pc': {'type': 'string'}, 'path': {'type': 'string'}}, 'required': ['pc', 'path']}
CHAT_TOOLS['list_folder'] = {'fn': _ft_list, 'desc': 'List one folder found by search_files (give its pc and full path).',
                             'params': {'pc': {'type': 'string'}, 'path': {'type': 'string'}}, 'required': ['pc', 'path']}
CHAT_TOOL_SAY.update({'search_files': 'the cluster\'s files', 'read_file': 'a file on the cluster', 'list_folder': 'a folder on the cluster'})
AGENT_TOOLS['search_files'] = {'fn': lambda a, t: files_search_all(str(a.get('query') or ''), str(a.get('kind') or ''), str(a.get('pc') or '')),
                               'desc': _sn('Search the files ⟨OWNER⟩ lets the AI see on the cluster\'s PCs, by words in the name or folder.'), 'args': _P(query='words', kind=FILE_KINDS + ', optional', pc='optional PC name')}
AGENT_TOOLS['read_file'] = {'fn': lambda a, t: node_files(a.get('pc'), 'read', {'path': a.get('path')}, wait=45), 'desc': 'Read a text file found by search_files.', 'args': _P(pc='PC name', path='full path')}
AGENT_TOOLS['list_folder'] = {'fn': lambda a, t: node_files(a.get('pc'), 'list', {'path': a.get('path')}, wait=45), 'desc': 'List a folder found by search_files.', 'args': _P(pc='PC name', path='full path')}
AGENT_TOOLS['work_files'] = {'fn': lambda a, t: node_files(a.get('pc'), 'work', {k: a.get(k) for k in ('op', 'path', 'src', 'dst', 'text', 'overwrite')}, wait=60),
                             'desc': 'Change files, but only inside that PC\'s work folder: op = list, mkdir, move, rename, write, trash (moves into _trash, never really deletes) or copy_in (copy a readable file into the work folder). Paths can be relative to the work folder.',
                             'args': _P(pc='PC name', op='list, mkdir, move, rename, write, trash or copy_in', path='for list, mkdir, write, trash', src='for move, rename, copy_in', dst='for move, rename, copy_in', text='for write', overwrite='for write: true to replace (old copy goes to _trash)'), 'changes': True}
def nodefiles_post(b):
    a = b.get('action')
    if a == 'set':
        read = [str(x).strip() for x in (b.get('read') or []) if str(x).strip()]
        r = node_files(b.get('node'), 'set_access', {'read': read, 'work': str(b.get('work') or '').strip()}, wait=60)
        if r.get('error'): raise RuntimeError(r['error'])
        return {'message': 'Saved. The AI may read %s%s. It builds its file list now (a few minutes for a big drive).'
                % (', '.join(read) or 'nothing', ('; it may change files only in ' + r.get('work')) if r.get('work') else '; no work folder')}
    if a == 'search': return files_search_all(str(b.get('q') or ''), str(b.get('kind') or ''), str(b.get('pc') or ''))
    raise RuntimeError('unknown action')
def node_edit(prompt, ref, out, label, say=None, timeout=20 * 60, denoise=1.0):
    """redraws ref on a Neuron with Qwen-Image-Edit; returns the node's name, or None when no node could do it (the caller
    then uses Gemini / the views model). The result is saved to out (not cut out yet)."""
    for nid, nname in edit_nodes():
        jid = 'edit-%s-%d' % (re.sub(r'[^\w-]', '', label)[:40], int(time.time() * 1000) % 10 ** 9)
        ev = threading.Event()
        with open(ref, 'rb') as f: data = f.read()
        img = 'lb_%s%s' % (re.sub(r'[^\w-]', '', label)[:40], os.path.splitext(ref)[1].lower() or '.png')
        seed = sum(ord(c) * (i + 3) for i, c in enumerate(label)) % 1000003 + 7
        with PIC_LOCK:
            if nid in PIC_NODE: continue                         # the picture loop took it a moment ago
            EDIT_WAIT[jid] = {'nid': nid, 'out': out, 'ev': ev, 'err': '', 'secs': None}
            PIC_NODE[nid] = {'job': jid, 'name': label, 'node': nname, 'at': time.time(), 'edit': True}
        try:
            node_cmd(nid, 'draw_picture', {'job': jid, 'name': re.sub(r'[^\w-]', '', label)[:60], 'workflow': wf_edit(prompt, img, seed, 'neuron/%s' % label, denoise),
                                          'images': {img: base64.b64encode(data).decode('ascii')}})
            if say: say('%s is redrawing it (Qwen-Image-Edit)' % nname)
            t0 = time.time()
            while not ev.wait(5):
                live = NODES.get(nid)
                if time.time() - t0 > timeout: raise RuntimeError('no picture after %d min' % (timeout // 60))
                if not node_online(live) and time.time() - (live or {}).get('t', 0) > 120: raise RuntimeError('went offline')
            w = EDIT_WAIT.get(jid) or {}
            if w.get('err'): raise RuntimeError(w['err'])
            PIC_STATS['done'] += 1; PIC_STATS['last'] = '%s by %s (edit)' % (label, nname)
            return nname
        except Exception as e:
            PIC_STATS['failed'] += 1; PIC_STATS['error'] = '%s: %s' % (label, str(e)[:200])
            if say: say('%s could not: %s' % (nname, str(e)[:200]))
        finally:
            with PIC_LOCK:
                EDIT_WAIT.pop(jid, None)
                if (PIC_NODE.get(nid) or {}).get('job') == jid: PIC_NODE.pop(nid, None)
    return None
def cut_to(src_file, out, prefix, mask=False):
    """background removal on the Dell (BiRefNet nodes) -> out, pasted on white like every other picture.
    mask=True (Nov 27, step 13): BiRefNet's own mask is saved next to it as <stem>_mask.png (back.png -> back_mask.png)."""
    os.makedirs(J(COMFY_DIR, 'input'), exist_ok=True); src = 'lb_cut_%s.png' % re.sub(r'[^\w-]', '_', prefix)[-60:]
    shutil.copyfile(src_file, J(COMFY_DIR, 'input', src))
    wf = {"11": {"class_type": "LoadImage", "inputs": {"image": src}}}
    w, h = png_size(J(COMFY_DIR, 'input', src))
    add_cut(wf, "11", w, h, prefix, mask=mask)
    cid = comfy_submit(wf); shutil.copyfile(comfy_wait(cid, 10), out)
    if mask: save_cut_mask(cid, out)
def node_fw_ok():
    """is there a firewall rule for the node door? (checked at most once a minute)"""
    if not WIN or DEMO: return True
    if time.time() - NODE_DOOR['fw_at'] > 60:
        NODE_DOOR['fw_at'] = time.time()
        try:
            r = subprocess.run(['netsh', 'advfirewall', 'firewall', 'show', 'rule', 'name=Local-Brain node door'], capture_output=True, text=True, timeout=10, creationflags=NOWIN)
            NODE_DOOR['fw'] = r.returncode == 0 and 'Local-Brain node door' in (r.stdout or '')
        except (OSError, subprocess.SubprocessError): NODE_DOOR['fw'] = None
    return NODE_DOOR['fw']
def hub_addresses():
    ips = set()
    try:
        for x in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET): ips.add(x[4][0])
    except OSError: pass
    # audit A58: home addresses first (192.168, then 10.x), Docker/Hyper-V 172.x after, Tailscale 100.x last - the phone uses the first
    def rank(ip):
        if ip.startswith('192.168.'): return 0
        if ip.startswith('10.'): return 1
        if ip.startswith('100.') and 64 <= int(ip.split('.')[1]) <= 127: return 3
        return 2
    return sorted((ip for ip in ips if not ip.startswith(('127.', '169.254.'))), key=lambda ip: (rank(ip), ip))
def nodes_state():
    return {'nodes': node_list(), 'door': {'tcp': NODE_DOOR['tcp'], 'udp': NODE_DOOR['udp'], 'error': NODE_DOOR['error'], 'port': NODE_PORT, 'firewall': node_fw_ok()},
            'settings': {k: bool(CFG.get(k)) for k in ('nodes_on', 'nodes_ask', 'node_judge', 'node_spare', 'node_busy', 'node_busy_medium', 'neuron_auto_update')},
            'pair_code': pair_code(),                                     # E4: shown next to each new PC's own code
            'package': {k: neuron_bundle()[k] for k in ('version', 'sha', 'error')}, 'scoring': {k: dict(v) for k, v in NODE_SCORE.items()},
            'hub': {'name': (socket.gethostname() or '').upper(), 'addresses': hub_addresses()}}

