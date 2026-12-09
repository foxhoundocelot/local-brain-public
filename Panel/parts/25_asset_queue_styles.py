# ----------------------------------------------------------------------------- asset queue (Run-Queue.ps1)
# ----------------------------------------------------------------------------- Unity buttons on finished assets
UNITY_JOBS = {}                 # asset name -> {'tag', 'action', 'status': running | ok | failed, 'text', 'picture'}
def unity_file(folder, name):
    """the file Unity should get for this asset: the textured rigged character, else the textured prop, else the plain rig"""
    has = lambda suffix: os.path.isfile(J(folder, name + suffix))
    # a creature has _textured AND _rigged (its rig is made from the textured mesh); a character's _rigged is the plain one
    order = ('_organic_rigged.fbx', '_rigged.fbx', '_textured.fbx') if has('_textured.fbx') and has('_rigged.fbx') and not has('_organic.glb') else ('_organic_rigged.fbx', '_textured.fbx', '_rigged.fbx')
    for suffix in order:
        if has(suffix): return J(folder, name + suffix)
    return ''
def unity_status(name):
    j = UNITY_JOBS.get(name)
    if not j:
        j = load_json(J(QUEUE, 'State', name, 'unity.json'), None)          # the last result, kept with the asset
        if j: UNITY_JOBS[name] = j
        return j
    if j.get('status') == 'running':
        res = load_json(J(TASK_OUT, j['tag'] + '.json'), None)
        if res is not None:
            pic = ''
            for end in ('-unity-character.png', '-unity.png', '-unity-door.png', '-unity-above.png'):
                if os.path.isfile(J(TASK_OUT, j['tag'] + end)): pic = '/api/file?path=' + urllib.parse.quote(J(TASK_OUT, j['tag'] + end)); break
            if not res.get('ok'): text = 'Unity: ' + str(res.get('error') or 'failed')[:220]
            elif j['action'] == 'room': text = 'In the test room%s (%s). To drive it around: Open the test room in Unity, then press Play.' % (' with its Idle bounce' if res.get('idle_clip') else '', res.get('room') or 'plain floor')
            elif j.get('character'):
                good = res.get('avatar_valid') and res.get('avatar_humanoid')
                text = 'Unity: %s, %s bones, %.2f m tall, texture %s' % ('valid Humanoid' if good else 'NOT a valid Humanoid', res.get('bones', '?'), float(res.get('height_m') or 0),
                                                                        'attached' if res.get('materials_with_texture') else 'MISSING')
            else: text = 'Unity: imports, %.2f m tall, texture %s' % (float(res.get('height_m') or 0), 'attached' if res.get('materials_with_texture') else 'MISSING')
            j.update(status='ok' if res.get('ok') else 'failed', text=text, picture=pic, when=time.strftime('%m-%d %H:%M'))
            try: save_json(J(QUEUE, 'State', name, 'unity.json'), j)
            except OSError: pass
    return j
def unity_ask(body):
    """Check in Unity / Put in the test room: hands the job to the task runner, so it queues behind anything already running"""
    action = body.get('action')
    if action == 'open':
        unity = find_unity(); proj = J(ROOT, 'UnityTest')
        if not unity: raise RuntimeError('Unity was not found under Program Files\\Unity\\Hub\\Editor.')
        if not os.path.isfile(J(proj, 'Assets', 'CharacterTest.unity')): raise RuntimeError('The test room has not been built yet. Use "Put in the test room" on a character first.')
        if os.path.isfile(J(proj, 'Temp', 'UnityLockfile')):
            try: os.remove(J(proj, 'Temp', 'UnityLockfile'))
            except OSError: return {'message': 'The test room is already open in Unity.'}
        if not DEMO: subprocess.Popen([unity, '-projectPath', proj], cwd=ROOT)
        return {'message': 'Opening the test room in Unity. It takes a minute; then press Play.'}
    name = re.sub(r'[^A-Za-z0-9_-]', '_', str(body.get('name') or '')).lower()
    job = next((x for x in queue_jobs() if x['name'] == name), None)
    if not job or not job.get('fbx'): raise RuntimeError('That asset has no Unity file yet.')
    if action not in ('check', 'room'): raise RuntimeError('Unknown Unity action.')
    if action == 'room' and not job['character']: raise RuntimeError('Only characters can be put in the test room this way. Props are placed by the room layout.')
    if UNITY_JOBS.get(name, {}).get('status') == 'running': return {'message': 'Unity is already working on %s.' % name}
    tag = 'panel-%s-%s-%s' % (action, name, time.strftime('%H%M%S'))
    UNITY_JOBS[name] = {'tag': tag, 'action': action, 'status': 'running', 'character': job['character'], 'text': 'Waiting for Unity…', 'picture': ''}
    if DEMO: UNITY_JOBS[name].update(status='ok', text='Unity: valid Humanoid, 21 bones, 1.75 m tall, texture attached (demo)')
    else: save_json(J(TASK_IN, tag + '.json'), {'tool': 'unity_testscene' if action == 'room' else 'unity_check', 'fbx': job['fbx']})
    return {'message': ('Building the test room with %s. About a minute.' if action == 'room' else 'Checking %s in Unity. About half a minute.') % name}

def queue_now():
    """what the queue is doing this moment, from the end of Queue-Log.txt: {'name', 'step', 'since'} or None"""
    try: lines = tail(J(QUEUE, 'Queue-Log.txt'), 60, 20000).splitlines()
    except Exception: return None
    for ln in reversed(lines):
        m = re.match(r'^(\d\d-\d\d \d\d:\d\d:\d\d)  (.*)$', ln)
        if not m: continue
        t, msg = m.groups()
        if msg.startswith(('=== Finished', 'Waiting for new jobs', 'Paused', 'Watching for jobs')): return None
        m2 = re.match(r'^([a-z0-9_-]+): (picture from|picture \(|front picture|drawing the picture|back|3D shape|cleanup|build waits)', msg)
        if m2:
            name, what = m2.groups()
            step = 'cut' if what == 'picture from' else 'picture' if what in ('picture (', 'front picture', 'drawing the picture') else 'views' if what == 'back' \
                else 'shape' if what == '3D shape' else 'build' if what == 'cleanup' else None
            if not step: return None
            try: since = time.mktime(time.strptime('%s-%s' % (time.strftime('%Y'), t), '%Y-%m-%d %H:%M:%S'))
            except ValueError: since = time.time()
            return {'name': name, 'step': step, 'since': since}
    return None
def node_label(nid):
    """a short name for a Neuron PC: the start of its profile title (\"MSI GE76\"), else its computer name"""
    b = (NODES.get(nid) or {}).get('beat') or {}
    t = (b.get('profile_title') or '').split(' (')[0].split(' - ')[0].strip()
    return t[:24] or b.get('name') or nid[:8]
def job_where(name, stage, d, now_q):
    """(which machine, % of the current step) for one queue job; ('', None) when nothing is working on it"""
    act = now_q if now_q and now_q['name'] == name else None
    for nid, h in list(PIC_NODE.items()):                        # a Neuron redrawing this job's concept art or a view (Qwen-Image-Edit)
        if h.get('edit') and str(h.get('name', '')).startswith(name + '_'):
            return '%s (%s)' % (node_label(nid), h['name'][len(name) + 1:]), min(95, round((time.time() - h.get('at', time.time())) / 120 * 100))
    el = time.time() - act['since'] if act else 0
    comfy = COMFY_PROG['value'] / COMFY_PROG['max'] * 100 if COMFY_PROG.get('max') else None
    if stage == 'waiting':
        c = pic_claim_read(d) if os.path.exists(J(d, 'picture.claim')) else None
        if os.path.isfile(J(d, 'remote.png')): return (_sn('⟨HUB⟩ (cut-out)') if act and act['step'] == 'cut' else _sn('⟨HUB⟩ (cut-out next)')), (90 if act else 85)
        if c and c.get('by') == 'node':
            nid = c.get('nid'); pk = ((NODES.get(nid) or {}).get('beat') or {}).get('pic') or {}
            secs = pk.get('secs') if pk.get('name') == name else (time.time() - float(c.get('t') or time.time()))
            return node_label(nid), min(95, round((secs or 0) / 270 * 100))
        if act and act['step'] == 'picture': return _sn('⟨HUB⟩ ⟨PIC⟩'), round(comfy) if comfy is not None else min(95, round(el / 1620 * 100))
        return 'waiting', 0
    if stage == 'shape':
        if act and act['step'] == 'views': return 'Gemini / views', min(95, round(el / 300 * 100))
        sc = shape_claim_read(d) if os.path.exists(J(d, 'shape.claim')) else None
        if sc and sc.get('by') == 'node' and not os.path.isfile(J(d, 'shape.failed')):          # v32: a Neuron is making the shape
            return '%s (3D shape)' % node_label(sc.get('nid')), min(95, round((time.time() - float(sc.get('t') or time.time())) / 120 * 100))
        if act and act['step'] == 'shape' and act['name'] == name: return _sn('⟨HUB⟩ ⟨PIC⟩'), round(comfy) if comfy is not None else min(95, round(el / 900 * 100))
        return 'waiting for the 3D step', 0
    if stage == 'build':
        if act and act['step'] == 'build': return _sn('⟨HUB⟩ CPU (Blender)'), min(95, round(el / 360 * 100))
        return 'waiting for the build', 0
    return '', None
# ----------------------------------------------------------------------------- v33f: reskin free (CC0) asset packs in the KC look
# Copies a pack from S:\Source\CC0 to S:\Restyled\KC (the original is never touched), then repaints its textures:
#  - painted textures (bark, leaves, rock, grass...) go to every free Qwen-Image-Edit node, one worker per node
#  - palette atlases (Kenney colormap, KayKit texture strips) are recoloured on the CPU, so the UVs still land on the right colour
# Normal / roughness / metal / AO / height maps and preview pictures are copied unchanged. Status: Claude-Tasks\out\<tag>.json
RESKIN = {}
RESKIN_PROMPT = ('Repaint this game texture in the Khaos Continuum style: a 2D anime cartoon background painting, clean flat '
                 'colours with simple hard-edged two-tone cel shading, bright clean saturated colours, soft hand-painted look, '
                 'slightly warm. Keep exactly the same layout, shapes, positions, edges and scale, so it still lines up on the 3D '
                 'model and still tiles seamlessly. No text, no faces, no characters, no new objects.')
SKIP_MAP = re.compile(r'(?i)(normal|_nrm|_n\.|rough|metal|_ao|occlusion|height|displace|bump|mask|opacity|alpha|spec)')
SKIP_PIC = re.compile(r'(?i)(\\(previews?|isometric|side|top|front|sprites?|screenshots?|renders?)\\|sample|contents|preview|thumb|screenshot|cover|banner|logo)')   # pack pictures, 2D sprites: not textures
PALETTE = re.compile(r'(?i)(colormap|variation-[a-z]|palette|_texture\.png$|citybits|gradient|atlas)')
def is_atlas(p):
    """a colour-strip / swatch atlas (UVs point at flat colours): most neighbouring pixels are the same colour.
    Painting one scrambles the model, so it gets the CPU recolour instead. (Grass strips 0.88; bark 0.4; flowers 0.6)"""
    try:
        from PIL import Image
        im = Image.open(p).convert('RGB')
        if min(im.size) < 64: return True                         # a tiny swatch sheet (sjolle's 8x4 matsimple)
        im.thumbnail((96, 96)); px = im.load(); w, h = im.size; n = e = 0
        for y in range(h):
            for x in range(w - 1):
                a, b = px[x, y], px[x + 1, y]; n += 1
                if max(abs(a[0] - b[0]), abs(a[1] - b[1]), abs(a[2] - b[2])) <= 3: e += 1
        return n > 0 and e / n >= 0.8
    except Exception: return False
def reskin_palette(src, dst):
    """warmer, cleaner, more saturated: the KC card look, per pixel (keeps every swatch where it was)"""
    from PIL import Image, ImageEnhance
    im = Image.open(src); mode = im.mode; a = im.getchannel('A') if 'A' in mode else None
    rgb = im.convert('RGB'); rgb = ImageEnhance.Color(rgb).enhance(1.3); rgb = ImageEnhance.Contrast(rgb).enhance(1.08)
    r, g, b = rgb.split(); r = r.point(lambda v: min(255, int(v * 1.05 + 4))); b = b.point(lambda v: int(v * 0.95))
    out = Image.merge('RGB', (r, g, b))
    if a is not None: out.putalpha(a)
    out.save(dst)
def reskin_paint(job, src, dst):
    from PIL import Image
    w, h = Image.open(src).size; tmp = dst + '.edit.png'
    who = node_edit(RESKIN_PROMPT, src, tmp, 'reskin_' + re.sub(r'[^\w-]', '_', os.path.basename(src))[:40], denoise=job['strength'])
    if not who or not os.path.isfile(tmp): return None
    im = Image.open(tmp).convert('RGBA' if Image.open(src).mode in ('RGBA', 'LA', 'P') else 'RGB').resize((w, h), Image.LANCZOS)
    sa = Image.open(src)
    if 'A' in sa.mode: im.putalpha(sa.getchannel('A'))            # leaf cut-outs keep their exact alpha
    im.save(dst); os.remove(tmp)
    try:                                                          # before | after, for checking without opening the asset library
        orig = job['src'] + dst[len(job['out']):] if dst.lower().startswith(job['out'].lower()) else ''
        if orig and os.path.isfile(orig):
            a0 = Image.open(orig).convert('RGB'); a1 = im.convert('RGB'); a0.thumbnail((512, 512)); a1 = a1.resize(a0.size)
            pv = Image.new('RGB', (a0.width * 2 + 8, a0.height), (20, 20, 20)); pv.paste(a0, (0, 0)); pv.paste(a1, (a0.width + 8, 0))
            pd = J(TASK_OUT, 'reskin-previews', job['request']); os.makedirs(pd, exist_ok=True)
            pv.save(J(pd, re.sub(r'[^\w.-]', '_', os.path.splitext(os.path.basename(dst))[0]) + '.jpg'), quality=85)
    except Exception: pass
    return who
def reskin_run(tag, src, dst, strength, limit):
    job = RESKIN[tag]; job['strength'] = strength
    def save(): save_json(J(TASK_OUT, tag + '.json'), {k: v for k, v in job.items() if k != 'todo'})
    try:
        if os.path.isdir(dst): job['note'] = 'output folder existed: textures already done are kept'
        for root, _, files in os.walk(src):
            rel = os.path.relpath(root, src); od = J(dst, rel) if rel != '.' else dst; os.makedirs(od, exist_ok=True)
            for f in files:
                s, d = J(root, f), J(od, f)
                if not os.path.exists(d): shutil.copy2(s, d)
                low = f.lower()
                if not low.endswith(('.png', '.jpg', '.jpeg', '.tga')) or SKIP_MAP.search(low) or SKIP_PIC.search(s): continue
                (job['palette'] if PALETTE.search(low) or is_atlas(s) else job['paint']).append(d)
        job['copied'] = True; job['total'] = len(job['palette']) + min(len(job['paint']), limit); save()
        for d in job['palette']:
            try: reskin_palette(src + d[len(dst):], d); job['done'] += 1          # always from the untouched original
            except Exception as e: job['errors'].append('%s: %s' % (os.path.basename(d), str(e)[:80]))
        save()
        todo = list(job['paint'][:limit]); lock = threading.Lock(); mark = J(dst, '_kc_reskin_done_s%d.txt' % int(round(strength * 100)))
        try: done_set = set(open(mark, encoding='utf-8').read().splitlines())
        except OSError: done_set = set()
        def worker():
            while True:
                with lock:
                    if not todo or job.get('stop'): return
                    d = todo.pop(0)
                if d in done_set: job['done'] += 1; continue                      # done on an earlier run
                who = None
                for _ in range(3):
                    try: who = reskin_paint(job, src + d[len(dst):], d)
                    except Exception as e: job['errors'].append('%s: %s' % (os.path.basename(d), str(e)[:80])); break
                    if who: break
                    time.sleep(30)
                with lock:
                    job['done'] += 1
                    if who:
                        job['by'][who] = job['by'].get(who, 0) + 1
                        with open(mark, 'a', encoding='utf-8') as fh: fh.write(d + '\n')
                    else: job['failed'].append(os.path.basename(d))
                save()
        n = max(1, len(edit_nodes())); ts = [threading.Thread(target=worker, daemon=True) for _ in range(n)]
        job['workers'] = n; save()
        for t in ts: t.start()
        for t in ts: t.join()
        job['state'] = 'done'
    except Exception as e:
        job['state'] = 'failed'; job['errors'].append(str(e)[:300])
    job['finished'] = time.strftime('%Y-%m-%d %H:%M'); save(); plog('Reskin %s: %s (%d/%d)' % (tag, job['state'], job['done'], job.get('total', 0)))
def reskin_start(tag, src, dst, strength=1.0, limit=400):
    src = os.path.abspath(src); dst = os.path.abspath(dst)
    rs, ro = site('storage.reskin_source'), site('storage.reskin_out')        # E1: from site.json
    if not rs or not ro: raise RuntimeError('Reskin is not set up: no source / output folders in site.json (storage.reskin_source, storage.reskin_out).')
    if not inside(src, J(rs, 'CC0')) or not os.path.isdir(src): raise RuntimeError('Give a pack folder under %s.' % J(rs, 'CC0'))
    if not inside(dst, ro): raise RuntimeError('The output must go under %s.' % ro)
    if (RESKIN.get(tag) or {}).get('state') == 'running': raise RuntimeError('That reskin is already running.')
    RESKIN[tag] = {'request': tag, 'state': 'running', 'src': src, 'out': dst, 'started': time.strftime('%Y-%m-%d %H:%M'), 'done': 0,
                   'paint': [], 'palette': [], 'failed': [], 'errors': [], 'by': {}}
    threading.Thread(target=reskin_run, args=(tag, src, dst, float(strength), int(limit)), daemon=True).start()
    return {'ok': True, 'started': True, 'status_file': J(TASK_OUT, tag + '.json')}
def queue_pics(*dirs):
    """v33e: every picture a queue job has (its drawing, cut-out, views, renders, review shots), for the full-screen viewer"""
    out, seen = [], set()
    for d in dirs:
        try: names = sorted(os.listdir(d), key=lambda n: (0 if n.startswith(('picture', 'cut')) else 1, n))
        except OSError: continue
        for n in names:
            p = J(d, n)
            if n.lower().endswith(('.png', '.jpg', '.jpeg', '.webp')) and os.path.isfile(p) and n.lower() not in seen:
                seen.add(n.lower()); out.append({'name': n, 'url': '/api/file?path=' + urllib.parse.quote(p) + '&t=%d' % int(os.path.getmtime(p))})
            if len(out) >= 40: return out
    return out
def queue_jobs():
    jobs, cur = [], 'Misc'
    now_q = None if DEMO else queue_now()
    try:
        with open(J(QUEUE, 'Jobs.txt'), encoding='utf-8-sig', errors='replace') as f: lines = f.read().splitlines()
    except OSError: lines = []
    if DEMO:
        lines = ['set = Cyberpunk', 'ramen_cart_v2 | 2.4 | ramen cart | front | 32', 'motorbike | 1.2 | motorbike | side | 32',
                 'set = BodegaCharacters', 'bodega_clerk_tpose | 1.75 | bodega clerk character | front | 32', 'bodega_customer | 1.7 | customer character | front | 32']
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith('#'): continue
        m = re.match(r'set\s*=\s*(.+)$', line)
        if m: cur = m.group(1).strip(); continue
        p = [x.strip() for x in line.split('|')]
        if len(p) < 3: continue
        name = re.sub(r'[^A-Za-z0-9_-]', '_', p[0]).lower(); d = J(QUEUE, 'State', name)
        ex = lambda fn: os.path.isfile(J(d, fn))
        if DEMO: stage = {'ramen_cart_v2': 'done', 'motorbike': 'done', 'bodega_clerk_tpose': 'shape'}.get(name, 'waiting')
        else: stage = 'done' if ex('build.done') else 'build' if ex('raw.glb') else 'shape' if ex('cut.png') else 'waiting'
        fails = 0
        try: fails = int((open(J(d, 'fails.txt')).read().split() or ['0'])[0])      # Nov 22 (audit K8): the number, not the word count
        except (OSError, ValueError): pass
        fbx = unity_file(J(ASSETS, cur, name), name) if stage == 'done' else ''
        if DEMO and stage == 'done': fbx = name + ('_organic_rigged.fbx' if 'clerk' in name or name == 'motorbike' else '_textured.fbx')
        done_at = 0
        if stage == 'done':                                   # F: when it finished (for the "Complete" sort)
            try: done_at = os.path.getmtime(J(d, 'build.done'))
            except OSError: done_at = 0
        jobs.append({'name': name, 'set': cur, 'height': p[1], 'desc': p[2], 'stage': stage, 'failed': fails >= 2, 'seq': len(jobs), 'done_at': done_at,
                     'fbx': fbx, 'character': '_rigged' in os.path.basename(fbx), 'unity': unity_status(name),
                     'thumb': '/api/file?path=' + urllib.parse.quote(J(d, 'cut.png')) if ex('cut.png') else '',
                     'folder': J(ASSETS, cur, name), 'view': p[3] if len(p) > 3 else 'front', 'approved': ex('approved.txt'), 'note': review_note(d) if stage == 'done' or ex('note.txt') else '',
                     'redos': (open(J(d, 'redo.txt')).read().strip() if ex('redo.txt') else ''),
                     'claude': load_json(J(d, 'claude_review.json'), None) if ex('claude_review.json') else None,
                     'needs_review': (open(J(d, 'needs_review.txt'), encoding='utf-8', errors='replace').read().strip()[:600] if ex('needs_review.txt') else ''),
                     'pics': queue_pics(d, J(ASSETS, cur, name))})
        if stage != 'done' and fails < 2:
            try:
                w, sp = job_where(name, stage, d, now_q)
                seg = {'waiting': 0, 'shape': 1, 'build': 2}[stage]
                jobs[-1].update(where=w, step_pct=sp, pct=round((seg * 100 + (sp or 0)) / 3))
            except Exception as e: jobs[-1].update(where='', step_pct=None, pct=None, where_err=str(e)[:80])
    seen, out = set(), []
    for j in reversed(jobs):                       # a name queued twice: keep the newest line
        if j['name'] not in seen: seen.add(j['name']); out.append(j)
    return list(reversed(out))

# ----------------------------------------------------------------------------- styles: one click sets the look and what gets built
STYLE_FILE = J(QUEUE, 'styles.json')
DEFAULT_STYLES = [
 {"id": "cyberpunk", "name": "Cyberpunk", "look": "cyberpunk style, glowing neon accents in magenta and cyan, worn metal and plastic, chunky readable shapes, clean stylized 3D game asset render",
  "avoid": "", "voxels": True, "textured": False, "vpm": 32,
  "note": "Neon and worn tech. Builds a coloured game mesh and a voxel version. The look the Cyberpunk set was made with."},
 {"id": "voxel", "name": "HD voxel", "look": "blocky voxel art style, built from small cubes, bold flat colours, simple strong silhouette, large clear shapes, no fine detail, clean 3D game asset render",
  "avoid": "photorealistic, fine detail, thin wires, gradients, soft blur", "voxels": True, "textured": False, "vpm": 32,
  "note": "Pictures drawn to survive being turned into cubes: big shapes, flat colours. Builds the voxel files (.glb and MagicaVoxel .vox) plus a plain game mesh."},
 {"id": "stylized3d", "name": "Smooth 3D (stylised)", "look": "stylized 3D cartoon game asset, smooth rounded shapes, slightly exaggerated proportions, clean hand-painted colours, soft shading, like a modern animated film prop",
  "avoid": "photorealistic, voxel, pixelated, blocky cubes", "voxels": False, "textured": True, "vpm": 32,
  "note": "The Bodega Clerk look. Builds a smooth mesh with a real texture; characters also get the Unity skeleton. No voxel files."},
 {"id": "buddies", "name": "Battle Buddies (clerk look)",
  "look": "stylized 3D cartoon creature character, smooth rounded shapes, slightly exaggerated cute proportions, clean hand-painted colours, soft shading, like a modern animated film character, the same look as the Bodega Clerk",
  "avoid": "photorealistic, voxel, pixelated, blocky cubes, logos, brand names, text", "voxels": False, "textured": True, "vpm": 32, "faces": 15000,
  "note": "KC Battle Buddies creatures: the Bodega Clerk look at about 15,000 triangles (v50, Nov 16: raised from 4,500 so textures sit cleanly). Start a creature from concept art (a picture path as the 7th field)."},
 {"id": "realistic", "name": "Realistic", "look": "photorealistic, real-world proportions and materials, fine surface detail, natural colours, neutral product photograph",
  "avoid": "cartoon, stylized, voxel, toy, illustration, neon glow", "voxels": False, "textured": True, "vpm": 32,
  "note": "Photo-like pictures and a smooth textured mesh. The weakest of the four: shapes come out softer than a real scan and hidden sides are guessed. Fine for background props, not for hero objects."},
]
def styles():
    s = load_json(STYLE_FILE, None)
    if not isinstance(s, list) or not s:
        s = [dict(x) for x in DEFAULT_STYLES]
        if not DEMO:
            try: save_json(STYLE_FILE, s)
            except OSError: pass
    return [x for x in s if isinstance(x, dict) and x.get('id')]
def style_get(sid):
    return next((x for x in styles() if x['id'] == sid), None)
def style_save(b):
    name = (b.get('name') or '').strip()[:40]; look = ' '.join((b.get('look') or '').replace('|', ' ').replace('"', "'").split())[:600]
    if not name or not look: raise RuntimeError('A style needs a name and the words that describe its look.')
    sid = re.sub(r'[^a-z0-9]', '', (b.get('id') or name).lower())[:24]
    if not sid: raise RuntimeError('The style name needs at least one letter or number.')
    new = {'id': sid, 'name': name, 'look': look, 'avoid': ' '.join((b.get('avoid') or '').replace('|', ' ').replace('"', "'").split())[:400],
           'voxels': bool(b.get('voxels')), 'textured': bool(b.get('textured')), 'vpm': 16 if str(b.get('vpm')) == '16' else 64 if str(b.get('vpm')) == '64' else 32,
           'note': ' '.join((b.get('note') or '').split())[:300]}
    old = next((x for x in styles() if x['id'] == sid), {})
    try: new['faces'] = max(500, min(200000, int(b.get('faces') or old.get('faces') or 0))) if (b.get('faces') or old.get('faces')) else None
    except (TypeError, ValueError): new['faces'] = old.get('faces')
    if not new['faces']: new.pop('faces')
    if not new['voxels'] and not new['textured']: new['voxels'] = True          # a style has to build something beyond the plain mesh
    s = styles()
    if any(x['id'] == sid for x in s): s = [new if x['id'] == sid else x for x in s]
    else: s.append(new)
    save_json(STYLE_FILE, s)
    return {'message': 'Saved the style %s.' % name, 'id': sid}
def style_delete(sid):
    s = [x for x in styles() if x['id'] != sid]
    if len(s) == len(styles()): raise RuntimeError('No such style.')
    if not s: raise RuntimeError('Keep at least one style.')
    save_json(STYLE_FILE, s); return {'message': 'Style removed. Jobs already queued with it fall back to plain wording.'}
def style_reset():
    save_json(STYLE_FILE, [dict(x) for x in DEFAULT_STYLES]); return {'message': 'The four built-in styles are back to how they started. Styles you added were removed.'}

def queue_add(body):
    name = re.sub(r'[^A-Za-z0-9_-]', '_', (body.get('name') or '').strip()).lower().strip('_')
    desc = (body.get('desc') or '').replace('|', ' ').replace('\n', ' ').strip()
    try: height = float(body.get('height') or 0)
    except ValueError: height = 0
    if not name or not desc or height <= 0: raise RuntimeError('A job needs a name, a height in metres and a description.')
    aset = re.sub(r'[^A-Za-z0-9 _-]', '', body.get('set') or 'Misc').strip() or 'Misc'
    view = 'side' if body.get('view') == 'side' else 'front'
    st = style_get(body.get('style')) if body.get('style') else None
    vpm = int(body.get('vpm') or (st or {}).get('vpm') or 32)
    text = 'set = %s\r\n%s | %g | %s | %s | %d%s\r\n' % (aset, name, height, desc, view, vpm, (' | ' + st['id']) if st else '')
    if DEMO: return 'Queued %s (demo).' % name
    with open(J(QUEUE, 'Inbox', 'panel-%s-%s.txt' % (time.strftime('%Y%m%d-%H%M%S'), name)), 'w', encoding='ascii', errors='replace', newline='') as f:
        f.write(text)
    return 'Queued %s. The queue picks it up within a minute.' % name

CHAR_JOBS = {}
def character_start(body):
    """Gemini draws front/back/left/right views of a character, the panel saves them where the queue expects
    them, then queues the job - the queue builds shape, voxels and the smooth rigged version."""
    name = re.sub(r'[^A-Za-z0-9_-]', '_', (body.get('name') or '').strip()).lower().strip('_')
    desc = (body.get('desc') or '').strip(); ref = (body.get('reference') or '').strip()
    if not name or not (desc or ref): raise RuntimeError('A character needs a name and a description or a reference picture.')
    if not hybrid():
        if ref: raise RuntimeError('Starting from a reference picture needs Gemini. ' + NEED_HYBRID + ' Without it, describe the character in words instead.')
        msg = queue_add({'name': name, 'height': body.get('height') or 1.75, 'set': body.get('set') or 'Characters',
                         'desc': 'full-body character, %s' % desc, 'view': 'front', 'style': body.get('style')})
        note = 'The queue draws the front picture, then the back and side views on this PC.' if viewpack_state()['ready'] else \
               'The queue draws the front picture only: the views pack is not installed (Models page), so the back will be plain.'
        job = {'name': name, 'status': 'done', 'log': ['%s  %s %s' % (now(), msg, note)], 'error': ''}; CHAR_JOBS[name] = job
        return job
    job = {'name': name, 'status': 'starting', 'log': [], 'error': ''}; CHAR_JOBS[name] = job
    def say(m): job['log'].append('%s  %s' % (now(), m)); plog('character %s: %s' % (name, m))
    def work():
        try:
            d = J(QUEUE, 'State', name); os.makedirs(d, exist_ok=True)
            look = (style_get(body.get('style')) or {}).get('look', '')
            pose = 'A-pose: arms straight and held about 45 degrees out from the body, legs slightly apart'
            common = ('full body head to feet, same size in frame, plain pure white background, no text, no shadow, no floor. '
                      'Do not run shell commands. Answer with the file name only.')
            views = [('cut', 'FRONT view, seen from directly in front'), ('back', 'BACK view, seen from directly behind'),
                     ('left', 'LEFT SIDE view: camera on the character\'s left side, the character faces the LEFT edge of the picture'),
                     ('right', 'RIGHT SIDE view: camera on the character\'s right side, the character faces the RIGHT edge of the picture')]
            front = None
            for key, view in views:
                job['status'] = 'drawing the %s view' % ('front' if key == 'cut' else key); say(job['status'])
                ask = 'Generate ONE image with your image tool.\n'
                if front: ask += 'Reference (same character, keep style, colours and proportions exactly): %s\n' % front
                elif ref: ask += 'Reference picture of the character: %s\n' % ref
                if desc: ask += 'Character: %s\n' % desc
                if look: ask += 'Art style: %s\n' % look
                ask += 'View: %s. Pose: %s. %s' % (view, pose, common)
                text, pics = gemini_run(ask)
                if not pics: raise RuntimeError('Gemini made no picture for the %s view: %s' % (key, text[:200]))
                saved = to_png(pics[-1], J(d, key + '.png'))
                if key == 'cut': front = saved
                say('saved %s' % os.path.basename(saved))
            job['status'] = 'queued'
            say(queue_add({'name': name, 'height': body.get('height') or 1.75, 'set': body.get('set') or 'Characters',
                           'desc': 'full-body character, %s' % (desc or 'from the reference picture'), 'view': 'front', 'style': body.get('style')}))
            job['status'] = 'done'
        except Exception as e:
            job.update(status='failed', error=str(e)); say('failed: %s' % e)
    threading.Thread(target=work, daemon=True).start()
    return job

# ----------------------------------------------------------------------------- models on disk and downloads
MODEL_DIRS = {'Picture checkpoints (SDXL etc.)': J(COMFY_DIR, 'models', 'checkpoints'), 'Diffusion models (Qwen, Flux)': J(COMFY_DIR, 'models', 'diffusion_models'),
              'Text encoders': J(COMFY_DIR, 'models', 'text_encoders'), 'VAE': J(COMFY_DIR, 'models', 'vae'), 'LoRA': J(COMFY_DIR, 'models', 'loras'),
              'Chat models (.gguf)': LLM_DIR, _sn('Vision checker (⟨SMALL⟩)'): J(LLM_DIR, 'vision')}
def models_on_disk():
    if DEMO:
        return [{'folder': 'Picture checkpoints (SDXL etc.)', 'files': [{'name': 'sd_xl_base_1.0.safetensors', 'gb': 6.5}, {'name': 'hunyuan_3d_v2.1.safetensors', 'gb': 6.9}]},
                {'folder': 'Diffusion models (Qwen, Flux)', 'files': [{'name': 'qwen_image_2512_fp8_e4m3fn.safetensors', 'gb': 19.0}]},
                {'folder': 'Chat models (.gguf)', 'files': [{'name': 'Qwen3-30B-A3B-Instruct-2507-Q4_K_M.gguf', 'gb': 17.3}]}]
    out = []
    for label, d in MODEL_DIRS.items():
        files = []
        try:
            for fn in sorted(os.listdir(d)):
                p = J(d, fn)
                if os.path.isfile(p) and os.path.getsize(p) > 5 * 2**20: files.append({'name': fn, 'gb': round(os.path.getsize(p) / 2**30, 1)})
        except OSError: pass
        out.append({'folder': label, 'files': files})
    return out

DOWNLOADS = {}
ALLOWED_HOSTS = ('huggingface.co', 'hf.co', 'github.com', 'objects.githubusercontent.com', 'civitai.com')
def download_start(body):
    if not CFG.get('online'): raise RuntimeError('Online mode is off. Click Go online (top right) to download.')
    url = (body.get('url') or '').strip(); dest_dir = MODEL_DIRS.get(body.get('folder'))
    u = urllib.parse.urlparse(url)
    if u.scheme != 'https' or not any(u.hostname == h or (u.hostname or '').endswith('.' + h) for h in ALLOWED_HOSTS):
        raise RuntimeError('Give an https link from huggingface.co, github.com or civitai.com.')
    if not dest_dir: raise RuntimeError('Pick which folder the model belongs in.')
    name = re.sub(r'[^A-Za-z0-9._-]', '_', os.path.basename(u.path)) or 'model.bin'
    if not name.lower().endswith(('.safetensors', '.gguf', '.pth', '.pt', '.bin', '.ckpt')):
        raise RuntimeError('That link does not end in a model file (.safetensors, .gguf ...). On Hugging Face, copy the "download" link of the file.')
    dest = J(dest_dir, name)
    if os.path.exists(dest): raise RuntimeError('%s is already in that folder.' % name)
    job = {'name': name, 'folder': body.get('folder'), 'done': 0, 'total': 0, 'status': 'downloading', 'error': ''}; DOWNLOADS[name] = job
    def work():
        tmp = dest + '.part'
        try:
            os.makedirs(dest_dir, exist_ok=True)
            req = urllib.request.Request(url, headers={'User-Agent': 'LocalAI-panel'})
            with urllib.request.urlopen(req, timeout=60) as r, open(tmp, 'wb') as f:
                job['total'] = int(r.headers.get('Content-Length') or 0)
                free = shutil.disk_usage(dest_dir).free
                if job['total'] and job['total'] > free - 10 * 2**30:
                    raise RuntimeError('not enough room on the drive: the file is %.1f GB and only %.1f GB is free (10 GB is kept spare)' % (job['total'] / 2**30, free / 2**30))
                while job['status'] == 'downloading':
                    chunk = r.read(4 * 2**20)
                    if not chunk: break
                    f.write(chunk); job['done'] += len(chunk)
            if job['status'] == 'cancelled': os.remove(tmp); return
            os.replace(tmp, dest); job['status'] = 'done'; plog('downloaded %s' % dest)
        except Exception as e:
            job.update(status='failed', error=str(e))
            try: os.remove(tmp)
            except OSError: pass
    threading.Thread(target=work, daemon=True).start()
    return job

# ----------------------------------------------------------------------------- back and side views drawn on this PC (Qwen-Image-Edit 2511)
# Offline stand-in for the views Gemini draws in Hybrid mode: the front picture goes in, the same subject seen from
# behind and from each side comes out. Three extra model files, fetched once with the button on the Models page.
VIEW_PACK = [
    {'folder': 'Diffusion models (Qwen, Flux)', 'gb': 20.5, 'what': 'the picture-editing model',
     'url': 'https://huggingface.co/Comfy-Org/Qwen-Image-Edit_ComfyUI/resolve/main/split_files/diffusion_models/qwen_image_edit_2511_fp8mixed.safetensors'},
    {'folder': 'LoRA', 'gb': 0.9, 'what': 'the 4-step speed-up',
     'url': 'https://huggingface.co/lightx2v/Qwen-Image-Edit-2511-Lightning/resolve/main/Qwen-Image-Edit-2511-Lightning-4steps-V1.0-bf16.safetensors'},
    {'folder': 'LoRA', 'gb': 0.3, 'what': 'the camera-angle add-on',
     'url': 'https://huggingface.co/fal/Qwen-Image-Edit-2511-Multiple-Angles-LoRA/resolve/main/qwen-image-edit-2511-multiple-angles-lora.safetensors'}]
for _f in VIEW_PACK: _f['name'] = os.path.basename(_f['url'])
def viewpack_state():
    files = []
    for f in VIEW_PACK:
        have = os.path.isfile(J(MODEL_DIRS[f['folder']], f['name'])); dl = DOWNLOADS.get(f['name']) or {}
        files.append({'name': f['name'], 'what': f['what'], 'gb': f['gb'], 'have': have or (DEMO and VIEW_DEMO['have']), 'status': '' if have else dl.get('status', ''),
                      'done': dl.get('done', 0), 'total': dl.get('total', 0), 'error': dl.get('error', '')})
    try: free = round(shutil.disk_usage(COMFY_DIR if os.path.isdir(COMFY_DIR) else ROOT).free / 2**30, 1)
    except OSError: free = None
    return {'ready': all(f['have'] for f in files), 'files': files, 'free_gb': free, 'need_gb': round(sum(f['gb'] for f in files if not f['have']), 1)}
VIEW_DEMO = {'have': False}
def viewpack_start():
    st = viewpack_state()
    if st['ready']: return {'message': 'The views pack is already installed.'}
    if not CFG.get('online'): raise RuntimeError('Downloading needs the internet: switch to Free online or Hybrid (top right) first.')
    if st['free_gb'] is not None and st['free_gb'] < st['need_gb'] + 15:
        raise RuntimeError('Not enough room on the drive: %.0f GB free, and this needs %.0f GB plus working space.' % (st['free_gb'], st['need_gb']))
    if DEMO: VIEW_DEMO['have'] = True; return {'message': 'Demo: pretending the pack is installed.'}
    n = 0
    for f in VIEW_PACK:
        if os.path.isfile(J(MODEL_DIRS[f['folder']], f['name'])) or (DOWNLOADS.get(f['name']) or {}).get('status') == 'downloading': continue
        download_start({'url': f['url'], 'folder': f['folder']}); n += 1
    return {'message': 'Downloading %d file%s (%.0f GB). You can keep working; progress shows here.' % (n, '' if n == 1 else 's', st['need_gb'])}

SUGGESTED_LLM = [
    {'name': 'Qwen3-Coder-Next-UD-Q3_K_XL.gguf', 'gb': 36.3, 'title': 'Qwen3 Coder Next (80B, 3-bit)',
     'what': _sn('Coding. 80B mixture-of-experts with 3B working per word, so it stays usable with most of it in system RAM. '
             'About 9 GB goes on the ⟨CHAT⟩ and 27 GB into RAM. K-quant picked because this PC\'s Xeons lack the AVX2 the faster "IQ" files need.'),
     'url': 'https://huggingface.co/unsloth/Qwen3-Coder-Next-GGUF/resolve/main/Qwen3-Coder-Next-UD-Q3_K_XL.gguf'}]
def suggested_llm():
    have = set(llm_models())
    return [dict(s, have=s['name'] in have, status=(DOWNLOADS.get(s['name']) or {}).get('status', ''),
                 done=(DOWNLOADS.get(s['name']) or {}).get('done', 0), total=(DOWNLOADS.get(s['name']) or {}).get('total', 0)) for s in SUGGESTED_LLM]

_node_info = {}
def comfy_fill(wf):
    """fills in any required setting a node has that the workflow below does not name (newer ComfyUI versions add
    settings to old nodes), and says clearly when a node is missing altogether"""
    for nid, node in wf.items():
        cls = node['class_type']
        if cls not in _node_info:
            try: _node_info[cls] = http_json(COMFY + '/object_info/' + cls, timeout=10).get(cls)
            except urllib.error.HTTPError: _node_info[cls] = None
        info = _node_info[cls]
        if not info: raise RuntimeError('This ComfyUI has no "%s" part, so it is too old for the views model. Update ComfyUI, then try again.' % cls)
        for field, spec in (info.get('input', {}).get('required') or {}).items():
            if field in node['inputs'] or not isinstance(spec, list) or not spec: continue
            opts = spec[1] if len(spec) > 1 and isinstance(spec[1], dict) else {}
            if 'default' in opts: node['inputs'][field] = opts['default']
            elif isinstance(spec[0], list) and spec[0]: node['inputs'][field] = spec[0][0]
            elif opts.get('options'): node['inputs'][field] = opts['options'][0]
    return wf

def png_size(path):
    with open(path, 'rb') as f: head = f.read(24)
    if head[:8] != b'\x89PNG\r\n\x1a\n': raise RuntimeError('%s is not a PNG picture.' % os.path.basename(path))
    return struct.unpack('>II', head[16:24])

VIEW_WORDS = {'back': 'back view', 'left': 'right side view', 'right': 'left side view',     # the add-on names a side by where the CAMERA goes:
              'front': 'front view'}                                                         # camera to the right = the subject's left side
def wf_views(image, w, h, key, seed, prefix, best=False, prompt=None, mask=False):
    pack = {f['what']: f['name'] for f in VIEW_PACK}
    wf = {
     "1": {"class_type": "UNETLoader", "inputs": {"unet_name": pack['the picture-editing model'], "weight_dtype": "default"}},
     "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": "qwen_2.5_vl_7b_fp8_scaled.safetensors", "type": "qwen_image", "device": "default"}},
     "3": {"class_type": "VAELoader", "inputs": {"vae_name": "qwen_image_vae.safetensors"}},
     "11": {"class_type": "LoadImage", "inputs": {"image": image}},
     "12": {"class_type": "ImageScale", "inputs": {"image": ["11", 0], "upscale_method": "lanczos", "width": w, "height": h, "crop": "disabled"}},
     "13": {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["1", 0], "lora_name": pack['the camera-angle add-on'], "strength_model": 0.9}},
     "4": {"class_type": "ModelSamplingAuraFlow", "inputs": {"model": ["13", 0], "shift": 3.1}},
     "15": {"class_type": "CFGNorm", "inputs": {"model": ["4", 0], "strength": 1.0}},
     "5": {"class_type": "TextEncodeQwenImageEditPlus", "inputs": {"clip": ["2", 0], "vae": ["3", 0], "image1": ["12", 0], "prompt": prompt or "<sks> %s eye-level shot medium shot" % VIEW_WORDS[key]}},
     "6": {"class_type": "TextEncodeQwenImageEditPlus", "inputs": {"clip": ["2", 0], "vae": ["3", 0], "image1": ["12", 0], "prompt": ""}},
     "16": {"class_type": "FluxKontextMultiReferenceLatentMethod", "inputs": {"conditioning": ["5", 0], "reference_latents_method": "index_timestep_zero"}},
     "17": {"class_type": "FluxKontextMultiReferenceLatentMethod", "inputs": {"conditioning": ["6", 0], "reference_latents_method": "index_timestep_zero"}},
     "7": {"class_type": "VAEEncode", "inputs": {"pixels": ["12", 0], "vae": ["3", 0]}},
     "8": {"class_type": "KSampler", "inputs": {"model": ["15", 0], "positive": ["16", 0], "negative": ["17", 0], "latent_image": ["7", 0], "seed": seed,
                                               "steps": 40 if best else 4, "cfg": 4.0 if best else 1.0, "sampler_name": "euler", "scheduler": "simple", "denoise": 1}},
     "9": {"class_type": "VAEDecode", "inputs": {"samples": ["8", 0], "vae": ["3", 0]}},
     "10": {"class_type": "SaveImage", "inputs": {"images": ["9", 0], "filename_prefix": prefix}}}
    if not best:      # the speed-up: 4 steps instead of 40
        wf["14"] = {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["13", 0], "lora_name": pack['the 4-step speed-up'], "strength_model": 1.0}}
        wf["4"]["inputs"]["model"] = ["14", 0]
    if prompt:      # a free edit (concept art -> clean render): no camera-angle add-on
        wf["14" if "14" in wf else "4"]["inputs"]["model"] = ["1", 0]; del wf["13"]
    add_cut(wf, "9", w, h, prefix, mask=mask)      # Nov 27 (step 13): mask=True for the back/left/right views
    return wf

# ----------------------------------------------------------------------------- concept art -> the front picture the 3D step needs
# A creature drawn in any style (a pixel sprite, a card illustration with scenery) is redrawn as one clean front view on
# white in the job's style: Gemini in Hybrid mode, else the views model on this PC, else a plain cut-out of the art.
CONCEPT_JOBS = {}
def comfy_wait(cid, minutes, want='_cut'):
    t0 = time.time(); down = None
    while time.time() - t0 < minutes * 60:
        time.sleep(5)
        try: hist = http_json(COMFY + '/history/' + cid, timeout=10).get(cid); down = None
        except Exception:
            # ComfyUI gone (stopped or crashed): give up after 90 s instead of waiting out the whole time limit
            if not port_open(8188):
                down = down or time.time()
                if time.time() - down > 90: raise RuntimeError('ComfyUI stopped while this job was waiting (see the Services page).')
            continue
        if not hist: continue
        ims = [im for node in (hist.get('outputs') or {}).values() for im in node.get('images', []) if want in im['filename']]
        if ims: return J(COMFY_DIR, ims[0].get('type', 'output'), ims[0].get('subfolder', ''), ims[0]['filename'])
        if (hist.get('status') or {}).get('status_str') == 'error':
            msgs = [m[1].get('exception_message', '') for m in (hist.get('status') or {}).get('messages', []) if m and m[0] == 'execution_error']
            raise RuntimeError('ComfyUI stopped: %s' % (msgs[0] if msgs else 'see its output on the Services page')[:300])
    raise RuntimeError('ComfyUI took too long.')
def comfy_submit(wf):
    try: return http_json(COMFY + '/prompt', {'prompt': comfy_fill(wf), 'client_id': CLIENT_ID}, timeout=30)['prompt_id']
    except urllib.error.HTTPError as e: raise RuntimeError('ComfyUI refused the job: ' + e.read().decode('utf-8', 'replace')[:400])
    except OSError: raise RuntimeError('ComfyUI is not running. Start it on the Services page.')
def gemini_wait_hours(hero):
    """how long a picture waits for Gemini's allowance: hero assets wait (up to 4 h); everything else goes to the views model
    on this PC straight away when Gemini is out (CFG gemini_waits: 'hero' = default, 'always' or 'never')"""
    pol = CFG.get('gemini_waits', 'hero')
    return 4.0 if pol == 'always' or (pol == 'hero' and hero) else 0.0
def gemini_wait(job, say, hours=4.0):
    """Hybrid mode, Gemini out of pictures: wait for the allowance to come back rather than settle for a worse picture.
    Returns True when Gemini can draw again (False when not in Hybrid, no Gemini tool, or waited too long)."""
    if not gemini_ready() or hours <= 0: return False          # not a hero asset: straight to the views model, no false "waiting" message
    t0 = time.time(); told = False
    while not gemini_pics_ready():
        if time.time() - t0 > hours * 3600 or not gemini_ready(): return False
        if not told:
            say('Gemini is out of pictures for now; this is a hero asset, so waiting for it (back about %s)'
                % time.strftime('%H:%M', time.localtime(GEM['pics_out_until']))); told = True
        job['status'] = 'waiting for Gemini (back about %s)' % time.strftime('%H:%M', time.localtime(GEM['pics_out_until']))
        time.sleep(60)
    return True

MATCH_Q = ('Picture 1 is the concept art of a game creature or object (it may sit in a scene). Picture 2 is a clean picture made from it '
           'for a 3D model%s. Is picture 2 the SAME creature or object with the SAME body plan? Answer false if picture 2 is a different '
           'animal, object or a person; if picture 1 is an object, fish, plant, blob or animal without limbs and picture 2 gives it a person-like '
           'body or arms or legs it does not have; or if a key feature is missing (a hammerhead\'s hammer-shaped head, an octopus\'s eight '
           'arms, a desk\'s drawers and top, a jellyfish\'s bell and tentacles, a crystal it holds). Also answer false if the MAIN BODY COLOUR '
           'or MATERIAL changed: grey stone that became coloured skin or scales, metal that became fur, wood that became plastic, a '
           'green creature that became blue (Nov 20: a grey stone gargoyle was redrawn as a blue cartoon dragon and passed). '
           'Ignore the stand, rock, well or floor it sits on in picture 1 - judge the creature only. A different pose, a cleaner '
           'cartoon style, or the SAME colours a bit brighter or softer are fine. Answer ONLY with JSON: {"same": true/false, "why": "one short sentence"}')
def match_same(v):
    """Nov 22 (audit S16): the checker's "same" as True / False, or None when it is neither (then the next checker is
    asked). Was `v.get('same') is not False`, so "false", "no", "different" or null all counted as the same creature."""
    x = v.get('same') if isinstance(v, dict) else None
    if isinstance(x, bool): return x
    if isinstance(x, str):
        t = x.strip().lower()
        if t in ('true', 'yes', 'same'): return True
        if t in ('false', 'no', 'different', 'not same'): return False
    return None
def match_check(ref, cand, label='', view_words='', allowed=''):
    """v35 (Claude): is the redrawn picture still the creature in its reference (concept art -> front, front -> a view)?
    Free hosted vision model first, then Gemini Pro (text allowance, not pictures), then the vision checker on the 1660.
    Never blocks: if nothing can check, it comes back checked=False and the picture is used as it is."""
    q = MATCH_Q % ((', ' + view_words) if view_words else '')
    if allowed:     # Nov 20: a variant job asks for a change on purpose (Amphora on real legs) - that change is not a mismatch
        q += (' IMPORTANT: picture 2 was asked to differ from picture 1 in exactly this way, so this change (and only this) '
              'does NOT make it a different creature: %s. Judge only everything else: face, colours, markings, body shape, parts.' % allowed[:400])
    if not (os.path.isfile(ref) and os.path.isfile(cand)): return {'checked': False, 'why': 'picture missing'}
    def b64(p):
        with open(p, 'rb') as f: return base64.b64encode(f.read()).decode()
    def mime(p): return 'image/jpeg' if p.lower().endswith(('.jpg', '.jpeg')) else 'image/png'
    tried = []
    if CFG.get('online'):
        pr, c = vision_provider()
        if pr:
            m = CFG.get('vision_model') or c.get('model')
            try:
                msg = [{'role': 'user', 'content': [{'type': 'text', 'text': q},
                        {'type': 'image_url', 'image_url': {'url': 'data:%s;base64,%s' % (mime(ref), b64(ref))}},
                        {'type': 'image_url', 'image_url': {'url': 'data:%s;base64,%s' % (mime(cand), b64(cand))}}]}]
                v = find_json(chat_once(msg, pr, dict(c, model=m), timeout=120, max_tokens=300), '{')
                if match_same(v) is not None:
                    usage_add(pr['id'], 'picture_checks')
                    return {'checked': True, 'same': match_same(v), 'why': str(v.get('why') or '')[:200], 'by': m}
                if isinstance(v, dict): tried.append('%s: unclear answer %r' % (m, str(v.get('same'))[:30]))
            except Exception as e: tried.append('%s: %s' % (m, str(e)[:100]))
    if gemini_ready() and inside(ref, ROOT) and inside(cand, ROOT):
        try:
            v = gemini_json('Picture 1: %s\nPicture 2: %s\n%s' % (ref, cand, q), '{', 4)
            if match_same(v) is not None:
                usage_add('gemini', 'picture_checks')
                return {'checked': True, 'same': match_same(v), 'why': str(v.get('why') or '')[:200], 'by': 'Gemini Pro'}
            if isinstance(v, dict): tried.append('Gemini: unclear answer %r' % str(v.get('same'))[:30])
        except Exception as e: tried.append('Gemini: %s' % str(e)[:100])
    try:
        from PIL import Image
        a = Image.open(ref).convert('RGB'); b = Image.open(cand).convert('RGB'); a.thumbnail((640, 640)); b.thumbnail((640, 640))
        pair = Image.new('RGB', (a.width + b.width + 20, max(a.height, b.height)), (255, 255, 255)); pair.paste(a, (0, 0)); pair.paste(b, (a.width + 20, 0))
        pp = J(os.path.dirname(cand), 'match_pair.jpg'); pair.save(pp, quality=88)
        r = vision_ask(pp, q.replace('Picture 1', 'The left picture').replace('picture 1', 'the left picture').replace('Picture 2', 'The right picture').replace('picture 2', 'the right picture'), 300)
        v = find_json(r.get('answer') or '', '{')
        if match_same(v) is not None:
            return {'checked': True, 'same': match_same(v), 'why': str(v.get('why') or '')[:200], 'by': 'vision checker, ' + str(r.get('by') or 'local')}
        if isinstance(v, dict): tried.append('vision checker: unclear answer %r' % str(v.get('same'))[:30])
    except Exception as e: tried.append('vision checker: %s' % str(e)[:100])
    return {'checked': False, 'why': '; '.join(tried)[:300] or 'no checker available'}
CONCEPT_EXTS = ('.png', '.jpg', '.jpeg', '.webp')
def view_ref(d, front, cand):
    """Nov 27 (step 13, audit S16): what a back / side view is judged against. A creature made from concept art is compared
    with the art itself (with the job's one wanted change allowed), not with the redrawn front, which can have drifted.
    Without concept art (props) it stays the front picture. Returns match_check's ref / cand / allowed."""
    for ext in CONCEPT_EXTS:
        c = J(d, 'concept' + ext)
        if os.path.isfile(c):
            try:
                with open(J(d, 'concept_allowed.txt'), encoding='utf-8') as fh: allowed = fh.read().strip()[:200]
            except OSError: allowed = ''
            return {'ref': c, 'cand': cand, 'allowed': allowed}
    return {'ref': front, 'cand': cand, 'allowed': ''}
def match_log(d, what, r):
    try:
        with open(J(d, 'match.txt'), 'a', encoding='utf-8') as fh:
            fh.write('%s  %s: %s (%s) %s\n' % (now(), what, 'same' if r.get('same') else ('DIFFERENT' if r.get('checked') else 'not checked'), r.get('by', ''), r.get('why', '')))
    except OSError: pass
    # Nov 22 (audit S16): when nothing could check, the picture was used and nobody heard of it (fails open). The last
    # check per view is kept in match_state.json; the Claude review holds an asset whose front or a view went unchecked.
    try:
        st = load_json(J(d, 'match_state.json'), {}) or {}
        st[str(what).split()[0]] = {'checked': bool(r.get('checked')), 'same': r.get('same'), 'at': time.strftime('%Y-%m-%d %H:%M'), 'why': str(r.get('why') or '')[:160]}
        save_json(J(d, 'match_state.json'), st)
    except Exception as e: plog('match state for %s not saved: %s' % (d, e))
# Nov 20: camera level with the subject (Pixal3D copied the old look-down into a 10-33 degree tilt), flat light (no baked
# shine on the texture), nothing underneath (rocks, wells and coin stacks got baked into the mesh)
CAM_WORDS = ('Camera level with the middle of the subject, not looking down from above. Flat even lighting, no shine, no reflections. '
             'It stands on its own with nothing under it: no base, no pedestal, no rock')
KEEP_SHAPE = ('Keep exactly the body shape it has in the picture: an object stays that object, a fish stays a fish, a plant stays a plant; '
              'only give it arms or legs if the picture shows them, and never turn it into a person or a different animal')

def redraw_words(name, desc):
    """Nov 24 (main-game chat: with Gemini out, a desk's redraw came back as a fish): the redraw prompts said "creature" for
    everything. A prop gets object wording; a creature or character keeps the old words."""
    living = re.search(r'\b(creature|buddy|buddie|character|animal|monster|pet|beast|critter|person|man|woman|kid|npc|figure|clerk|citizen)\b', str(desc or ''), re.I)
    if living and not re.match(r'^(rprop_|prop_|bpart_|hw_|bld_)', str(name or '').lower()):
        return {'thing': 'creature', 'whole': 'whole body', 'render': '3D character render', 'keep': 'design, colours, face and features', 'face': ' and the same face'}
    return {'thing': 'object', 'whole': 'the whole object', 'render': '3D object render', 'keep': 'design, colours, shape and details', 'face': ''}


def concept_make(name, ref, desc, style_id='', view='front', hero=False):
    name = re.sub(r'[^A-Za-z0-9_-]', '_', str(name or '')); d = J(QUEUE, 'State', name); os.makedirs(d, exist_ok=True)
    job = {'name': name, 'status': 'starting', 'log': [], 'error': '', 'by': ''}; CONCEPT_JOBS[name] = job
    def say(m): job['log'].append('%s  %s' % (now(), m)); plog('concept %s: %s' % (name, m))
    try:
        if not os.path.isfile(ref): raise RuntimeError('The concept picture was not found: %s' % ref)
        local_ref = J(d, 'concept' + (os.path.splitext(ref)[1].lower() or '.png'))
        if os.path.abspath(ref) != os.path.abspath(local_ref): shutil.copyfile(ref, local_ref)
        ref = local_ref                          # Gemini and ComfyUI read it from inside C:\\LocalAI
        look = (style_get(style_id) or {}).get('look', 'stylized 3D cartoon character, smooth rounded shapes, clean colours, soft shading')
        m_ = re.search(r'(?i)the only change[s]?\s*(?:is|are)?\s*[:,-]?\s*(.+)', desc or '')
        allowed = re.split(r'(?<=[.;!?])\s|\n', m_.group(1).strip())[0][:200] if m_ else ''          # Nov 20: a variant asks for one change on purpose (legs). Nov 22 (audit S16): that one clause only - it took the rest of the description, which the checker was told to excuse
        keep = KEEP_SHAPE + ((' - EXCEPT this one wanted change, which must be drawn: %s' % allowed) if allowed else '')
        try:          # Nov 27 (step 13): kept for the back / side view checks, which now compare against the concept (view_ref)
            if allowed:
                with open(J(d, 'concept_allowed.txt'), 'w', encoding='utf-8') as fh: fh.write(allowed)
            elif os.path.isfile(J(d, 'concept_allowed.txt')): os.remove(J(d, 'concept_allowed.txt'))
        except OSError: pass
        side = view == 'side'
        ask_view = 'seen exactly from the side (a straight side profile)' if side else 'seen from directly in front, facing the viewer'
        out = J(d, 'cut.png')
        src_for_cut = None
        note = review_note(d); note_txt = ('\nImportant, from the user\'s review of an earlier attempt: %s' % note) if note else ''
        job['status'] = 'looking for a PC with Qwen-Image-Edit'
        W = redraw_words(name, desc)
        nprompt = ('Redraw only the %s from this picture as a single smooth 3D cartoon render, %s, %s in the frame. '
                   '%s. Keep its %s. %s. %s. Plain pure white background, '
                   'no scenery, no floor, no shadow, no card frame, no text.%s' % (W['thing'], ask_view, W['whole'], keep, W['keep'], look, CAM_WORDS, (' ' + note) if note else ''))
        who = node_edit(nprompt, ref, J(d, 'concept_render.png'), '%s_front' % name, say)
        if who: src_for_cut = J(d, 'concept_render.png'); job['by'] = who
        for attempt in range(0 if src_for_cut else 3):
            if not gemini_wait(job, say, gemini_wait_hours(hero)): break
            job['status'] = 'Gemini is redrawing the concept art'; say(job['status'])
            ask = ('Generate ONE image with your image tool.\nReference picture (concept art; it may be a small pixel-art sprite or a card '
                   'illustration with scenery): %s\nRedraw ONLY the %s from the reference as a single %s: %s. '
                   'What it is: %s. Art style: %s. Keep its %s from the reference, but as a smooth, '
                   'solid 3D model with real depth, not flat and not pixelated. %s, %s. %s. %s. Plain pure white background, no scenery, '
                   'no floor, no shadow, no card frame, no text or logos. '
                   'Do not run shell commands. Answer with the file name only.' % (ref, W['thing'], W['render'], ask_view, desc, look, W['keep'], W['whole'].capitalize(), ask_view, keep, CAM_WORDS)) + note_txt
            try:
                src_for_cut = gemini_picture(ask, J(d, 'concept_render.png'))
                job['by'] = 'Gemini'; say('Gemini redrew it'); break
            except Exception as e:
                say('Gemini could not: %s' % str(e)[:200])
        if not src_for_cut and viewpack_state()['ready']:
            need_p40('concept art for %s' % name)
            job['status'] = 'the views model is redrawing the concept art'; say(job['status'])
            os.makedirs(J(COMFY_DIR, 'input'), exist_ok=True); src = 'lb_concept_%s.png' % name; shutil.copyfile(ref, J(COMFY_DIR, 'input', src))
            prompt = ('Redraw the %s as a smooth 3D cartoon render, %s, %s, plain white background, no scenery, no frame, '
                      'no text. Keep its design and colours. %s. %s %s' % (W['thing'], ask_view, W['whole'], keep, look, note))
            cid = comfy_submit(wf_views(src, 1024, 1024, 'back', 1234, 'concept/%s' % name, bool(CFG.get('concept_best')), prompt))   # 4 steps (~10 min) unless concept_best: 40 steps took 85 min
            shutil.copyfile(comfy_wait(cid, 120), out); job['by'] = 'views model'; say('the views model redrew it')
        elif src_for_cut:
            # Gemini's picture still goes through the cut-out so the background is pure white like every other job
            os.makedirs(J(COMFY_DIR, 'input'), exist_ok=True); src = 'lb_concept_%s.png' % name; shutil.copyfile(src_for_cut, J(COMFY_DIR, 'input', src))
            wf = {"11": {"class_type": "LoadImage", "inputs": {"image": src}}}
            w, h = png_size(J(COMFY_DIR, 'input', src)) if src.endswith('.png') else (1024, 1024)
            add_cut(wf, "11", w, h, 'concept/%s' % name, mask=True)
            try: _cid = comfy_submit(wf); shutil.copyfile(comfy_wait(_cid, 10), out); save_cut_mask(_cid, out)
            except Exception as e: say('cut-out failed (%s), using the redrawn picture as it is' % str(e)[:120]); shutil.copyfile(src_for_cut, out); save_cut_mask('', out)
        else:
            # nothing can redraw: cut the creature out of the art itself (works for clean drawings, rough for scenery)
            job['status'] = 'cutting the creature out of the concept art'; say(job['status'] + ' (no Gemini and no views model)')
            os.makedirs(J(COMFY_DIR, 'input'), exist_ok=True); src = 'lb_concept_%s.png' % name; shutil.copyfile(ref, J(COMFY_DIR, 'input', src))
            wf = {"11": {"class_type": "LoadImage", "inputs": {"image": src}},
                  "12": {"class_type": "ImageScale", "inputs": {"image": ["11", 0], "upscale_method": "nearest-exact", "width": 1024, "height": 1024, "crop": "disabled"}}}
            add_cut(wf, "12", 1024, 1024, 'concept/%s' % name, mask=True)
            _cid = comfy_submit(wf); shutil.copyfile(comfy_wait(_cid, 10), out); save_cut_mask(_cid, out); job['by'] = 'cut-out only'
        # v35 (Claude): does the front still match the concept art? Redraw once with a stricter prompt, then fall back to
        # cutting the creature straight out of the art (rough for scenery, but the right creature) and flag it for review.
        if CFG.get('concept_match', True) and os.path.isfile(out):
            job['status'] = 'checking the front against the concept art'
            r = match_check(ref, out, name, allowed=allowed); match_log(d, 'front v1', r)
            if r.get('checked') and not r.get('same'):
                say('front does not match the concept (%s: %s); redrawing with a stricter prompt' % (r.get('by'), r.get('why')))
                strict = ('Redraw ONLY the thing in this picture as a clean 3D cartoon render, %s, on a plain pure white background. It must be the '
                          'very same %s: same body, same parts, same number of arms, legs, tentacles or fins as in the picture (none added, none '
                          'removed), same colours%s. %s. %s. No scenery, no floor, no shadow, no text.' % (ask_view, desc or W['thing'], W['face'], keep, CAM_WORDS))
                if allowed: strict += ' The one wanted change from the picture: %s.' % allowed
                tmp = J(d, 'concept_render2.png'); who2 = None
                try: who2 = node_edit(strict, ref, tmp, '%s_front2' % name, say)
                except Exception as e: say('stricter redraw failed: %s' % str(e)[:150])
                ok2 = False
                if who2 and os.path.isfile(tmp):
                    try: cut_to(tmp, J(d, 'cut2.png'), 'concept/%s_2' % name, mask=True)
                    except Exception: shutil.copyfile(tmp, J(d, 'cut2.png')); drop_mask(J(d, 'cut2.png'))
                    r2 = match_check(ref, J(d, 'cut2.png'), name, allowed=allowed); match_log(d, 'front v2', r2)
                    if not r2.get('checked') or r2.get('same'):
                        shutil.copyfile(J(d, 'cut2.png'), out); job['by'] = who2 + ' (stricter redraw)'; ok2 = True
                        if os.path.isfile(J(d, 'cut2_mask.png')): shutil.copyfile(J(d, 'cut2_mask.png'), J(d, 'cut_mask.png'))     # Nov 27: copied after the cut, so not older
                        else: drop_mask(out)
                if not ok2:
                    say('still not the same creature: using a plain cut-out of the concept art (flagged for review)')
                    src = 'lb_concept_%s.png' % name; os.makedirs(J(COMFY_DIR, 'input'), exist_ok=True); shutil.copyfile(ref, J(COMFY_DIR, 'input', src))
                    wf = {"11": {"class_type": "LoadImage", "inputs": {"image": src}},
                          "12": {"class_type": "ImageScale", "inputs": {"image": ["11", 0], "upscale_method": "lanczos", "width": 1024, "height": 1024, "crop": "disabled"}}}
                    add_cut(wf, "12", 1024, 1024, 'concept/%s_cutout' % name, mask=True)
                    _cid = comfy_submit(wf); shutil.copyfile(comfy_wait(_cid, 10), out); save_cut_mask(_cid, out); job['by'] = 'cut-out of the concept art'
                    with open(J(d, 'needs_review.txt'), 'w', encoding='utf-8') as fh:
                        fh.write('The redrawn front did not match the concept art twice; a plain cut-out of the art was used. %s\n' % r.get('why', ''))
            elif not r.get('checked'): say('could not check the front against the concept (%s)' % r.get('why'))
        job['status'] = 'done'; say('front picture ready (%s)' % job['by'])
    except Exception as e:
        job.update(status='failed', error=str(e)); say('failed: %s' % e)
    return dict(job)

VIEW_JOBS = {}       # name -> {status, log, error, made}
GEM_VIEW = {
    'back': 'BACK view: the camera is moved round to the exact opposite side, so you see the character from directly behind',
    'left': "LEFT SIDE view: camera on the character's left side, the character faces the LEFT edge of the picture",
    'right': "RIGHT SIDE view: camera on the character's right side, the character faces the RIGHT edge of the picture"}
def views_gemini(front, key, kind, out):
    if kind == 'prop':
        view = ('the SAME object seen from the exact opposite side: the camera goes half way round it (180 degrees) and stays at the same '
                'height and distance, so the side facing away in the reference now faces you. Show what the back really looks like '
                '(back panels, doors, vents, cables, plain sides) in the same design, colours and materials. Same size in the frame. '
                'Do not mirror or copy the front.')
    else:
        view = 'the SAME character, %s. Keep the pose, clothes, colours, style and proportions exactly' % GEM_VIEW[key]
    ask = ('Generate ONE image with your image tool.\nReference picture: %s\nDraw %s. %s. Plain pure white background, no floor, no shadow, no text. '
           'Do not run shell commands. Answer with the file name only.' % (front, view, CAM_WORDS))
    note = review_note(os.path.dirname(front))
    if note: ask += '\nImportant, from the user\'s review of an earlier attempt: %s' % note
    return gemini_picture(ask, out)

def views_engines(kind='character'):
    """what can draw extra views right now, best first"""
    e = []
    if gemini_pics_ready(): e.append('gemini')
    if viewpack_state()['ready']: e.append('local')
    return e

def views_sheet(name, d, front, todo, say):
    """Nov 20: the back and the two sides drawn by separate calls did not agree with each other (Lil Boom came out pinched, sides
    ghosted). Ask Gemini for ONE turnaround sheet - front, left, back, right in a row on one ground line - and cut it into the
    views. Every panel still goes through the cut-out and the same-creature check; anything off falls back to one view per call.
    Returns the keys it saved."""
    raw = J(d, 'sheet_raw.png')
    ask = ('Generate ONE wide image with your image tool.\nReference picture: %s\nDraw a character turnaround sheet of exactly the SAME '
           'character as the reference: four full-body views in ONE row, left to right: 1) FRONT, facing the viewer; 2) SIDE view, the '
           'character faces the LEFT edge of the picture; 3) BACK view, seen from directly behind; 4) SIDE view, the character faces the '
           'RIGHT edge of the picture. All four the same size, standing on the same ground line with the heads at the same height, '
           'with clear white space between them and nothing overlapping. Keep the design, colours, style and proportions exactly. '
           '%s. Plain pure white background, no floor, no shadow, no labels, no text. '
           'Do not run shell commands. Answer with the file name only.' % (front, CAM_WORDS))
    try: gemini_picture(ask, raw)
    except Exception as e: say('turnaround sheet: Gemini could not (%s)' % str(e)[:150]); return []
    from PIL import Image
    im = Image.open(raw).convert('RGB'); w, h = im.size
    g = im.convert('L').point(lambda v: 255 if v < 235 else 0)
    col = [any(g.getpixel((x, y)) for y in range(0, h, 4)) for x in range(w)]
    runs, x = [], 0
    while x < w:
        if col[x]:
            x0 = x
            while x < w and col[x]: x += 1
            if x - x0 > w * 0.04: runs.append((x0, x))
        else: x += 1
    if len(runs) != 4: say('turnaround sheet: found %d figures instead of 4 - drawing the views one by one' % len(runs)); return []
    saved = []
    for key, (a, b) in zip(('front', 'left', 'back', 'right'), runs):
        if key not in todo: continue
        m = max(8, (b - a) // 10); pr = J(d, key + '_raw.png')
        im.crop((max(0, a - m), 0, min(w, b + m), h)).save(pr)
        try: cut_to(pr, J(d, key + '.png'), 'views/%s_%s_sheet' % (name, key), mask=True)
        except Exception as e: say('cut-out failed (%s), using it as it is' % str(e)[:120]); shutil.copyfile(pr, J(d, key + '.png')); drop_mask(J(d, key + '.png'))
        if CFG.get('concept_match', True):
            r = match_check(**view_ref(d, front, J(d, key + '.png')), label=name, view_words='seen ' + GEM_VIEW.get(key, key)); match_log(d, key + ' view (sheet)', r)
            if r.get('checked') and not r.get('same'):
                try: os.replace(J(d, key + '.png'), J(d, key + '_sheet_rejected.png'))
                except OSError: pass
                say('turnaround sheet: the %s panel is not the same creature (%s) - drawing it on its own' % (key, r.get('why'))); continue
        saved.append(key)
    say('turnaround sheet: saved %s' % (', '.join(saved) or 'nothing'))
    return saved

def views_make(name, keys=('back', 'left', 'right'), best=False, redo=False, kind='character', hero=False):
    """draws the missing back / left / right pictures in the job's State folder from its front picture (cut.png).
    Hybrid mode: Gemini draws them; if it cannot (allowance used up), the views model on this PC takes over. Blocks until done."""
    name = re.sub(r'[^A-Za-z0-9_-]', '_', str(name or ''))
    d = J(QUEUE, 'State', name); front = J(d, 'cut.png')
    kind = 'prop' if kind == 'prop' else 'character'
    if kind == 'prop': keys = tuple(k for k in keys if k == 'back') or ('back',)
    job = {'name': name, 'status': 'starting', 'log': [], 'error': '', 'made': [], 'started': time.time(), 'by': []}; VIEW_JOBS[name] = job
    def say(m): job['log'].append('%s  %s' % (now(), m)); plog('views %s: %s' % (name, m))
    try:
        if not os.path.isfile(front): raise RuntimeError('There is no front picture yet for %s (Queue\\State\\%s\\cut.png).' % (name, name))
        todo = [k for k in keys if k in ('back', 'left', 'right') and (redo or not os.path.isfile(J(d, k + '.png')))]
        if not todo: say('all views are already there'); job['status'] = 'done'; return dict(job)
        if kind == 'character' and len(todo) >= 2 and CFG.get('view_sheet', True) and gemini_pics_ready():
            job['status'] = 'Gemini is drawing a turnaround sheet'; say(job['status'])
            for k in views_sheet(name, d, front, todo, say):
                todo.remove(k); job['made'].append(k); job['by'].append('Gemini sheet')
            if not todo: job['status'] = 'done'; return dict(job)
        for key in list(todo):                                   # a Neuron with Qwen-Image-Edit first (fast, free)
            if not edit_nodes(): break
            if kind == 'prop':
                np_ = ('Show the SAME object from the exact opposite side (the camera goes 180 degrees round it at the same height and distance). '
                       'Show what the back really looks like in the same design, colours and materials. Same size in the frame. '
                       'Plain pure white background, no floor, no shadow, no text.')
            else:
                np_ = ('Show the SAME character, %s. Keep the design, colours, style and proportions exactly. Plain pure white background, '
                       'no floor, no shadow, no text.' % GEM_VIEW[key])
            job['status'] = 'a Neuron is drawing the %s view' % key; say(job['status']); t0 = time.time()
            raw = J(d, key + '_raw.png')
            who = node_edit(np_, front, raw, '%s_%s' % (name, key), say)
            if not who: break
            try: cut_to(raw, J(d, key + '.png'), 'views/%s_%s_node' % (name, key), mask=True)
            except Exception as e: say('cut-out failed (%s), using it as it is' % str(e)[:120]); shutil.copyfile(raw, J(d, key + '.png')); drop_mask(J(d, key + '.png'))
            if CFG.get('concept_match', True):                    # v35: same creature as the front? one redraw if not
                r = match_check(**view_ref(d, front, J(d, key + '.png')), label=name, view_words='seen ' + GEM_VIEW.get(key, key)); match_log(d, key + ' view', r)
                if r.get('checked') and not r.get('same'):
                    say('%s view does not match the front (%s); redrawing once' % (key, r.get('why')))
                    np2 = np_ + (' It must be exactly the same object as in the picture: same shape, same parts, same colours, nothing added or removed, not an animal or a character.'
                                 if kind == 'prop' else ' It must be exactly the same creature as in the picture: same body, same parts, nothing added or removed.')
                    try:
                        if node_edit(np2, front, raw, '%s_%s_2' % (name, key), say):
                            try: cut_to(raw, J(d, key + '.png'), 'views/%s_%s_node2' % (name, key), mask=True)
                            except Exception: shutil.copyfile(raw, J(d, key + '.png')); drop_mask(J(d, key + '.png'))
                            r2 = match_check(**view_ref(d, front, J(d, key + '.png')), label=name, view_words='seen ' + GEM_VIEW.get(key, key)); match_log(d, key + ' view v2', r2)
                            if r2.get('checked') and not r2.get('same'):
                                # v49e: still a different subject (desk/easel came back as a bear and a raccoon). A wrong view paints the
                                # wrong thing on the model, so set it aside; without a back view the build textures from the front alone.
                                try: os.replace(J(d, key + '.png'), J(d, key + '_rejected.png'))
                                except OSError: pass
                                if key == 'back':
                                    with open(J(d, 'views.failed'), 'w', encoding='utf-8') as fh: fh.write('back view did not match the front twice - building from the front alone\n')
                                say('%s view still does not match - not used (%s_rejected.png)' % (key, key))
                                todo.remove(key); continue
                    except Exception as e: say('redraw failed: %s' % str(e)[:150])
            todo.remove(key); job['made'].append(key); job['by'].append(who)
            say('saved %s.png (%s, %d min)' % (key, who, max(1, round((time.time() - t0) / 60))))
        if not todo: job['status'] = 'done'; return dict(job)
        if gemini_ready() and gemini_wait(job, say, gemini_wait_hours(hero)):
            for key in list(todo):
                job['status'] = 'Gemini is drawing the %s view' % key; say(job['status']); t0 = time.time()
                ok_key = False
                for attempt in range(3):
                    if not gemini_wait(job, say, gemini_wait_hours(hero)): break
                    try: views_gemini(front, key, kind, J(d, key + '.png')); drop_mask(J(d, key + '.png')); ok_key = True; break
                    except Exception as e: say('Gemini could not: %s' % str(e)[:200])
                if not ok_key: break
                todo.remove(key); job['made'].append(key); job['by'].append('Gemini')
                say('saved %s.png (Gemini, %d min)' % (key, max(1, round((time.time() - t0) / 60))))
        if not todo: job['status'] = 'done'; return dict(job)
        job['engine'] = 'local'; need_p40('views for %s' % name)
        if not viewpack_state()['ready']:
            raise RuntimeError(('Gemini drew %s; ' % ', '.join(job['made']) if job['made'] else '') +
                               'the views pack is not installed, so nothing could draw %s. Models page, "Back and side views on this PC".' % ', '.join(todo))
        keys = todo
        pw, ph = png_size(front); k = (1024 * 1024 / float(pw * ph)) ** 0.5
        w, h = max(256, int(round(pw * k / 16)) * 16), max(256, int(round(ph * k / 16)) * 16)
        os.makedirs(J(COMFY_DIR, 'input'), exist_ok=True); src = 'lb_view_%s.png' % name
        shutil.copyfile(front, J(COMFY_DIR, 'input', src))
        seed = sum(ord(c) * (i + 7) for i, c in enumerate(name)) % 1000003 + 1
        for key in keys:
            if key not in ('back', 'left', 'right'): continue
            out = J(d, key + '.png')
            if os.path.isfile(out) and not redo: say('%s view is already there' % key); continue
            job['status'] = 'drawing the %s view' % key; say(job['status'] + (' (best quality, 40 steps)' if best else '')); t0 = time.time()
            prefix = 'views/%s_%s' % (name, key)
            try: r = http_json(COMFY + '/prompt', {'prompt': comfy_fill(wf_views(src, w, h, key, seed, prefix, best, mask=True)), 'client_id': CLIENT_ID}, timeout=30)
            except urllib.error.HTTPError as e: raise RuntimeError('ComfyUI refused the job: ' + e.read().decode('utf-8', 'replace')[:500])
            except OSError: raise RuntimeError('ComfyUI is not running. Start it on the Services page.')
            cid = r['prompt_id']; found = None
            while time.time() - t0 < (240 if best else 90) * 60:
                time.sleep(6)
                try: hist = http_json(COMFY + '/history/' + cid, timeout=10).get(cid)
                except Exception: continue
                if not hist: continue
                ims = [im for node in (hist.get('outputs') or {}).values() for im in node.get('images', [])]
                cut = [im for im in ims if '_cut' in im['filename']]
                if cut: found = cut[0]; break
                if (hist.get('status') or {}).get('status_str') == 'error':
                    msgs = [m[1].get('exception_message', '') for m in (hist.get('status') or {}).get('messages', []) if m and m[0] == 'execution_error']
                    raise RuntimeError('ComfyUI stopped on the %s view: %s' % (key, (msgs[0] if msgs else 'see its output on the Services page')[:400]))
            if not found: raise RuntimeError('The %s view took too long and was given up.' % key)
            shutil.copyfile(J(COMFY_DIR, found.get('type', 'output'), found.get('subfolder', ''), found['filename']), out)
            save_cut_mask(cid, out)          # Nov 27 (step 13): back_mask.png etc. (h3d_project uses <view>_mask.png)
            job['made'].append(key); job['by'].append('views model'); usage_add('local', 'pictures'); say('saved %s.png in %d min' % (key, round((time.time() - t0) / 60)))
        job['status'] = 'done'
    except Exception as e:
        job.update(status='failed', error=str(e)); say('failed: %s' % e)
    return {k: v for k, v in job.items()}
def views_start(body):
    name = str(body.get('name') or '')
    cur = VIEW_JOBS.get(re.sub(r'[^A-Za-z0-9_-]', '_', name))
    if cur and cur['status'] not in ('done', 'failed'): return cur
    kind = 'prop' if body.get('kind') == 'prop' else 'character'
    if not views_engines(kind): raise RuntimeError('Nothing can draw extra views right now: Gemini needs Hybrid mode, and the views pack (Models page) is not installed.')
    threading.Thread(target=views_make, args=(name, tuple(body.get('keys') or ('back', 'left', 'right')), body.get('quality') == 'best', bool(body.get('redo')), kind, bool(body.get('hero'))), daemon=True).start()
    time.sleep(0.3)
    return VIEW_JOBS.get(re.sub(r'[^A-Za-z0-9_-]', '_', name)) or {'name': name, 'status': 'starting'}

