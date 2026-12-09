# ----------------------------------------------------------------------------- expression faces on the Neurons (Nov 15, asset-review chat)
# Task runner: {"tool": "faces", "name": "hero_cyber"}  (optional: "src": a front picture, "only": ["surprised"], "examples": false)
# Crops the character's head and shoulders from Queue\State\<name>\cut.png and has the Neurons' Qwen-Image-Edit redraw it once per
# expression. Each job gets two pictures: image 1 = this character, image 2 = the same expression on citizen_01 from the owner's
# Gemini sheet (Handoff\gemini\humans\faces\examples\expr_<k>.png), so the look of the faces matches. "bored" is the character's
# own face (no redraw). Jobs run in parallel on every free editing Neuron. Output: Handoff\gemini\humans\faces\local\<name>\
#   <name>_<expr>.png (1024 square) and <name>_faces_local.png (the 3x2 sheet, same order as the Gemini sheets), plus status.json.
# Uses only the E3 extension hooks; nothing else in Local-Brain is changed.
FACES_DIR = J(ROOT, 'Handoff', 'gemini', 'humans', 'faces')
FACES_EX = J(FACES_DIR, 'examples')
FACES_ORDER = ['bored', 'annoyed', 'surprised', 'smile', 'talk', 'blink', 'half_blink', 'look_left', 'look_right', 'look_up', 'look_down']
FACES_DESC = {
    'annoyed': 'annoyed: eyebrows pulled down and together, upper eyelids half closed, mouth a tight flat line',
    'surprised': 'surprised: eyes wide open with small pupils, eyebrows raised high, a small round open mouth',
    'smile': 'smiling: a small happy closed-mouth smile with BOTH corners of the mouth curving UPWARD (a smile, not a frown), relaxed half-closed eyelids, eyebrows relaxed and slightly raised',
    'talk': 'calmly talking: the mouth only a little open in a small soft rounded opening about as wide as the nose, no teeth, relaxed face, the same bored half-closed eyes and eyebrows (not yawning, not in pain, not shouting)',
    'blink': 'eyes fully closed (blinking), relaxed eyebrows, flat mouth',
    'half_blink': 'in the middle of a blink: the upper eyelids lowered so the eyes are only a narrow slit open, flat mouth',
    'look_left': 'bored, ONLY the pupils moved to the left corners of the eyes (looking toward the left edge of the picture); the head, nose, ears and hair do not move or turn at all; mouth the same flat straight line',
    'look_right': 'bored, ONLY the pupils moved to the right corners of the eyes (looking toward the right edge of the picture); the head, nose, ears and hair do not move or turn at all; mouth the same flat straight line',
    'look_up': 'bored, ONLY the pupils moved up to the top of the eyes; the head does not move or tilt; mouth the same flat straight line',
    'look_down': 'bored, ONLY the pupils moved down to the bottom of the eyes; the head does not move or tilt; same nose, no blush; mouth the same flat straight line'}
FACES_DENOISE = {'look_left': 0.62, 'look_right': 0.62, 'look_up': 0.62, 'look_down': 0.62, 'half_blink': 0.75, 'talk': 0.8}   # <1 = start from the face itself so the head cannot move
FACES_PUPILS = ('look_left', 'look_right', 'look_up', 'look_down')   # made by Tools\h3d_pupils.py (no AI): the pupils slide, nothing else moves
FACES_PY = J(ROOT, 'ComfyUI', '.venv', 'Scripts', 'python.exe')          # has numpy + PIL
FACES_JOBS = {}          # name -> {'state', 'done': [...], 'failed': {...}, 'started'}


def faces_crop(src, out):
    """head and shoulders, square, on white, 1024 px (the figure is about six heads tall)"""
    from PIL import Image
    im = Image.open(src).convert('RGB'); w, h = im.size
    mask = im.convert('L').point(lambda v: 255 if v < 240 else 0)
    bb = mask.getbbox()
    if not bb: raise RuntimeError('the front picture is empty')
    x0, y0, x1, y1 = bb; H = y1 - y0
    band = mask.crop((0, y0, w, y0 + int(H * 0.12))).getbbox() or (x0, 0, x1, 0)
    cx = (band[0] + band[2]) / 2.0; S = int(H * 0.38); top = int(y0 - H * 0.03)
    left = int(cx - S / 2)
    canvas = Image.new('RGB', (S, S), (255, 255, 255))
    canvas.paste(im.crop((max(0, left), max(0, top), min(w, left + S), min(h, top + S))), (max(0, -left), max(0, -top)))
    canvas.resize((1024, 1024), Image.LANCZOS).save(out)


def faces_wf(prompt, img1, img2, seed, prefix, denoise=1.0):
    wf = wf_edit(prompt, img1, seed, prefix, denoise)
    if img2:
        wf['13'] = {"class_type": "LoadImage", "inputs": {"image": img2}}
        wf['7']['inputs']['image2'] = ['13', 0]
    return wf


def faces_edit(prompt, img1_path, img2_path, out, label, timeout=30 * 60, denoise=1.0):
    """like node_edit, but two pictures and it waits for a free editing Neuron instead of giving up"""
    t_start = time.time()
    while time.time() - t_start < timeout:
        nodes = [(nid, nm) for nid, nm in edit_nodes() if nid not in PIC_NODE]
        if not nodes: time.sleep(10); continue
        nid, nname = nodes[0]
        jid = 'edit-%s-%d' % (re.sub(r'[^\w-]', '', label)[:40], int(time.time() * 1000) % 10 ** 9)
        ev = threading.Event(); imgs = {}
        n1 = 'lb_%s_a.png' % re.sub(r'[^\w-]', '', label)[:40]
        with open(img1_path, 'rb') as f: imgs[n1] = base64.b64encode(f.read()).decode('ascii')
        n2 = None
        if img2_path:
            n2 = 'lb_%s_b.png' % re.sub(r'[^\w-]', '', label)[:40]
            with open(img2_path, 'rb') as f: imgs[n2] = base64.b64encode(f.read()).decode('ascii')
        seed = sum(ord(c) * (i + 3) for i, c in enumerate(label)) % 1000003 + 11
        with PIC_LOCK:
            if nid in PIC_NODE: continue
            EDIT_WAIT[jid] = {'nid': nid, 'out': out, 'ev': ev, 'err': '', 'secs': None}
            PIC_NODE[nid] = {'job': jid, 'name': label, 'node': nname, 'at': time.time(), 'edit': True}
        try:
            node_cmd(nid, 'draw_picture', {'job': jid, 'name': re.sub(r'[^\w-]', '', label)[:60],
                                           'workflow': faces_wf(prompt, n1, n2, seed, 'neuron/%s' % label, denoise), 'images': imgs})
            t0 = time.time()
            while not ev.wait(5):
                live = NODES.get(nid)
                if time.time() - t0 > 20 * 60: raise RuntimeError('no picture after 20 min')
                if not node_online(live) and time.time() - (live or {}).get('t', 0) > 120: raise RuntimeError('went offline')
            w = EDIT_WAIT.get(jid) or {}
            if w.get('err'): raise RuntimeError(w['err'])
            return nname
        finally:
            with PIC_LOCK:
                EDIT_WAIT.pop(jid, None)
                if (PIC_NODE.get(nid) or {}).get('job') == jid: PIC_NODE.pop(nid, None)
    raise RuntimeError('no editing Neuron was free for %d min' % (timeout // 60))


def faces_sheet(name, d):
    from PIL import Image
    keys = [k for k in FACES_ORDER if k in ('bored', 'annoyed', 'surprised', 'smile', 'talk', 'blink') or os.path.isfile(J(d, '%s_%s.png' % (name, k)))]
    cells = []
    for k in keys:
        p = J(d, '%s_%s.png' % (name, k))
        cells.append(Image.open(p).convert('RGB').resize((512, 512)) if os.path.isfile(p) else Image.new('RGB', (512, 512), (220, 60, 60)))
    rows = (len(cells) + 2) // 3
    s = Image.new('RGB', (3 * 512 + 2 * 8, rows * 512 + (rows - 1) * 8), (255, 255, 255))
    for i, c in enumerate(cells): s.paste(c, ((i % 3) * 520, (i // 3) * 520))
    s.save(J(d, '%s_faces_local.png' % name))


def faces_run(name, src, only, examples, desc=None):
    d = J(FACES_DIR, 'local', name); os.makedirs(d, exist_ok=True)
    job = FACES_JOBS[name]
    def status(): save_json(J(d, 'status.json'), dict(job, updated=time.strftime('%Y-%m-%d %H:%M:%S')))
    try:
        crop = J(d, '%s_bored.png' % name)
        if not (only and os.path.isfile(crop)): faces_crop(src, crop)
        job['done'].append('bored'); status()
        def one(k):
            ex = J(FACES_EX, 'expr_%s.png' % k) if examples else None
            if ex and not os.path.isfile(ex): ex = None
            if ex:
                p = ('Image 1 is the character. Image 2 shows the target facial expression on a different character. Change ONLY the face of '
                     'the character in image 1 so it is %s, the same expression as image 2. Keep the character from image 1 exactly: same head '
                     'shape, same hair, same skin colour, same clothes, same matte clay-like 3D style, same head size and position in the frame, '
                     'plain white background. Do not copy the hair, face shape or clothes of image 2.' % (desc or {}).get(k, FACES_DESC[k]))
            else:
                p = ('Change ONLY the face of this character so it is %s. Keep everything else exactly the same: same head shape, hair, skin '
                     'colour, clothes, matte clay-like 3D style, same head size and position in the frame, plain white background.' % (desc or {}).get(k, FACES_DESC[k]))
            out = J(d, '%s_%s.png' % (name, k))
            try:
                who = faces_edit(p, crop, ex, out, '%s_face_%s' % (name, k), denoise=FACES_DENOISE.get(k, 1.0))
                job['done'].append(k); job.setdefault('by', {})[k] = who
            except Exception as e:
                job['failed'][k] = str(e)[:200]
            status()
        if any((not only or k in only) for k in FACES_PUPILS):            # eye directions: exact, seconds, on the Dell
            try:
                r = subprocess.run([FACES_PY, '-I', J(ROOT, 'Tools', 'h3d_pupils.py'), crop, J(d, name)], capture_output=True, text=True,
                                   timeout=600, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
                if r.returncode: raise RuntimeError((r.stderr or r.stdout).strip().splitlines()[-1][:200] if (r.stderr or r.stdout).strip() else 'exit %d' % r.returncode)
                for k in FACES_PUPILS:
                    if os.path.isfile(J(d, '%s_%s.png' % (name, k))): job['done'].append(k); job.setdefault('by', {})[k] = 'pupil shift (Dell)'
            except Exception as e:
                for k in FACES_PUPILS: job['failed'][k] = 'pupil shift: %s' % str(e)[:180]
            status()
        ts = [threading.Thread(target=one, args=(k,), daemon=True) for k in FACES_ORDER[1:] if (not only or k in only) and k not in FACES_PUPILS]
        for t in ts: t.start(); time.sleep(2)
        for t in ts: t.join()
        faces_sheet(name, d)
        job['state'] = 'done' if not job['failed'] else 'done with failures'
    except Exception as e:
        job['state'] = 'failed'; job['error'] = str(e)[:300]
    status(); plog('faces: %s %s (%d made, %d failed)' % (name, job['state'], len(job['done']), len(job['failed'])))


def faces_tool(req):
    name = re.sub(r'[^A-Za-z0-9_-]', '_', str(req.get('name') or ''))
    if not name: raise RuntimeError('Say which character (name).')
    if (FACES_JOBS.get(name) or {}).get('state') == 'running': return {'message': '%s faces are already being made.' % name, 'job': FACES_JOBS[name]}
    src = str(req.get('src') or J(QUEUE, 'State', name, 'cut.png'))
    if not os.path.isfile(src): raise RuntimeError('No front picture: %s' % src)
    # no 'is a Neuron free right now' check: busy Neurons are fine, faces_edit waits for one (up to 30 min per face)
    only = [k for k in (req.get('only') or []) if k in FACES_DESC]
    FACES_JOBS[name] = {'state': 'running', 'done': [], 'failed': {}, 'started': time.strftime('%H:%M:%S'), 'src': src}
    threading.Thread(target=faces_run, args=(name, src, only, req.get('examples', True) is not False, {k: str(v)[:400] for k, v in (req.get('desc') or {}).items() if k in FACES_DESC}), daemon=True).start()
    return {'message': 'Making %s faces on the Neurons; results in %s' % (name, J(FACES_DIR, 'local', name)), 'nodes': [n for _, n in edit_nodes()]}


ext_runner_tool('faces', faces_tool)
ext_busy_check(lambda: ['making %s faces' % n for n, j in FACES_JOBS.items() if j.get('state') == 'running'])
