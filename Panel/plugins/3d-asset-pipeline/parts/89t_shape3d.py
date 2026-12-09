# ----------------------------------------------------------------------------- 3D engines (Nov 18, Claude - Fable): Pixal3D / TRELLIS.2
# Why: Hunyuan gives a bare shape and the build then paints it from the front picture, which smears every side the picture
# did not show. Pixal3D and TRELLIS.2 make the shape AND its texture together (base colour, normal, roughness), so the sides
# and back come out painted. They need a newer ComfyUI and an RTX card, so they run in a second ComfyUI (D:\ComfyUI-3D, port
# 8189) on the Neurons that have it (Neuron 2.9.6+ reports "pixal3d" / "pixal3d-mv" / "trellis2" in its pictures role).
#
# How a queue job gets an engine:  Queue\State\<name>\engine.txt  holding  pixal3d  or  trellis2  (no file = Hunyuan, as before).
#   - Run-Queue.ps1 phase 2 leaves such a job for the other PCs (like a hero asset); here it is handed to a free Neuron
#     that has the engine, with the job's cut.png. The .glb comes back as raw.glb exactly like a Hunyuan shape.
#   - Build-Chain.ps1 sees that raw.glb carries its own texture and keeps it (Tools\h3d_pbr.py) instead of repainting.
#   - If the Neuron fails, or no PC with the engine has been online for s3d.wait_min minutes, shape.failed is written;
#     Run-Queue then writes engine.fallback and the P40 makes the shape with Hunyuan (the old way), so nothing gets stuck.
# Settings: CFG['s3d'] = {default: '' | 'pixal3d' | 'trellis2' (engine for NEW props/creatures; '' = Hunyuan),
#                         faces: 50000 (triangles of the model that comes back), tex: 2048 (texture size),
#                         trellis2_pcs: [PC names with 8 GB+ cards], multiview: false, wait_min: 20}
# Runner tool (Claude-Tasks\in\<x>.json):
#   {"tool":"shape3d","action":"state"}
#   {"tool":"shape3d","action":"set","name":"prop_x","engine":"pixal3d"}          engine for one job ("hunyuan" removes it)
#   {"tool":"shape3d","action":"redo","name":"prop_x","engine":"pixal3d"}         remake a finished asset with the engine
#   {"tool":"shape3d","action":"default","engine":"pixal3d"}                      engine for new jobs ("" = Hunyuan)
#   {"tool":"shape3d","action":"try","name":"lil_boom","engine":"pixal3d-mv","tag":"t1"}   a test outside the queue:
#        result in Queue\Tries3D\<tag>\ (model.glb, try.json, the pictures that were sent). Optional: node, faces, tex, views,
#        dir (a folder inside C:\LocalAI with cut.png + back/left/right.png, instead of the job's own)
#   {"tool":"shape3d","action":"push","node":"AM5 media PC","path":"C:\\LocalAI\\...","folder":"x"}   a file to a Neuron's inbox
CFG.setdefault('s3d', {})
for _k, _v in (('default', ''), ('faces', 50000), ('tex', 2048), ('trellis2_pcs', list(site('cluster.trellis2_pcs', None) or [])), ('multiview', False), ('mv_views', ['front', 'back']), ('wait_min', 20)):
    CFG['s3d'].setdefault(_k, _v)
# Dec 8 (report card row 17: archivo ran out of card memory on the 8 GB 5060 and the 6 GB 3060 three times and was skipped):
# after a plain one-picture try runs out of memory, the same PC gets one more go with these lighter settings, by node type
# (both templates use the same nodes). The big ones: the 1536 upsample and 768 remesh grids, the 2048 normal bake, MoGe batch 4.
# Applied only to that retry, so jobs that fit today keep their full quality. Change it in panel-config s3d.lite.
CFG['s3d'].setdefault('lite', {'Trellis2UpsampleStage': {'target_resolution': 1024}, 'RemeshMesh': {'resolution': 512},
                               'BakeNormalMapFromMesh': {'resolution': 1024}, 'BakeAmbientOcclusion': {'resolution': 1024, 'samples': 32},
                               'MoGeInference': {'batch_size': 1}, 'RenderUVAtlas': {'resolution': 1024}, 'tex': 2048})
S3D = {'boot': time.time(), 'seen': {}, 'tries': {}, 'last': '', 'error': '', 'done': 0, 'failed': 0, 'local': threading.local(), 'sent': {}}
S3D_ENGINES = ('pixal3d', 'trellis2')
S3D_TRY_DIR = J(QUEUE, 'Tries3D')
S3D_HUMAN_RE = re.compile(r'(?i)\b(character|citizen|person|man|woman|kid|people|npc|figure|clerk)\b')
# Dec 8 (Owner: props went down the character road): "kid bed", "baby crib", "child seat" are objects, not people
S3D_KID_THING_RE = re.compile(r"(?i)\b(kid|child|baby|toddler)'s\s+\w+|\b(kids|babies|toddlers)'\s+\w+|"
                              r"\b(kid|kids|child|children|baby|toddler)[\s-]+(bed|beds|bunk|crib|cot|chair|seat|stool|desk|table|toy|toys|bike|bicycle|"
                              r"scooter|wagon|car|room|size|sized|stroller|pram|cup|plate|bowl|book|shoe|shoes|swing|slide|pool|tent|blanket|pillow|dresser|"
                              r"wardrobe|shelf|lamp|backpack|bag|lunchbox|bottle|rattle|helmet|jacket|clothes|playpen|playhouse|sandbox|potty|monitor|gate|"
                              r"mobile|kitchen|tricycle|trike)\b")
S3D_ADULT_RE = re.compile(r'(?i)\b(character|citizen|person|man|woman|people|npc|clerk|figure)\b')
# Review fix: out-of-memory comes in several wordings (ComfyUI, raw CUDA, PyTorch); any of them earns the lighter retry
S3D_OOM_RE = re.compile(r'(?i)out of memory|outofmemory|cuda_?error_?memory_?allocation|cudaErrorMemoryAllocation|'
                        r'allocation on device .* would exceed|CUBLAS_STATUS_ALLOC_FAILED|not enough (gpu |video )?memory')
def s3d_is_oom(why): return bool(S3D_OOM_RE.search(str(why or '')))
S3D_OOM_FREE_MAX = 6          # at most this many uncounted out-of-memory retries per asset, ever (node_fails entries expire after a day)
def s3d_is_human(desc):
    desc = str(desc or '')
    if not S3D_HUMAN_RE.search(desc): return False
    return not (S3D_KID_THING_RE.search(desc) and not S3D_ADULT_RE.search(desc))
S3D_CLEAR = ('raw.glb', 'clean.glb', 'build.done', 'build.claim', 'buildjob.json', 'remote.built', 'remote.log', 'build.failed', 'claude_review.json',
             'claude_review.tries', 'claude_review.failed', 'mesh_check.json', 'needs_review.txt', 'approved.txt', 'shape.failed', 'shape.claim',
             'engine.fallback', 'engine.used', 'views.failed', 'back.redraw', 'back.bad',
             'fails.txt', 'engine_tries.txt', 'node_fails.json', 'pictries.txt', 'mv.fails', 's3d_oom_free.txt', 'shape.claim.oom')      # Nov 22 (audit K6): a redo of a skipped asset really runs again


def s3d_engine(d):
    """the engine a job asks for ('' = Hunyuan): engine.txt, unless the job already fell back (engine.fallback)"""
    try:
        with open(J(d, 'engine.txt'), encoding='utf-8-sig') as f: e = f.read().strip().lower()
    except OSError: return ''
    if e not in S3D_ENGINES or os.path.isfile(J(d, 'engine.fallback')): return ''
    return e


def s3d_node_tags(live):
    b = (live or {}).get('beat') or {}
    r = next((x for x in b.get('roles', []) if x.get('engine') == 'comfyui'), None)
    if not r or ver_tuple(b.get('neuron')) < (2, 9, 6): return set()
    return {m for m in (r.get('models') or []) if m in ('pixal3d', 'pixal3d-mv', 'trellis2')}


def s3d_can(name, tag):
    if tag == 'trellis2' and str(name).upper() not in {str(x).upper() for x in (CFG['s3d'].get('trellis2_pcs') or [])}: return False
    return True


def s3d_nodes(tag, free_only=True):
    """[(nid, name)] Neurons that have this engine (free ones first in line, like every picture job)"""
    out = []
    if free_only:
        for nid, nm in pic_nodes_ready():
            if tag in s3d_node_tags(NODES.get(nid)) and s3d_can(nm, tag): out.append((nid, nm))
        return out
    with NODE_LOCK:
        for nid, live in NODES.items():
            if node_online(live) and tag in s3d_node_tags(live):
                nm = (live.get('beat') or {}).get('name') or nid[:8]
                if s3d_can(nm, tag): out.append((nid, nm))
    return out


# ---- pictures for the engines
def s3d_mask_file(path):
    """Nov 22 (audit K9/K11): BiRefNet's own mask next to the picture (<stem>_mask.png, white = object), if it belongs to
    it (not older than the picture). Same rule as Tools/h3d_project.py mask_file."""
    m = os.path.splitext(path)[0] + '_mask.png'
    try:
        if os.path.isfile(m) and os.path.getmtime(m) >= os.path.getmtime(path) - 120: return m
    except OSError: pass
    return ''
def s3d_cutout(path):
    """(RGBA picture, bounding box) of an object drawn on a plain white background: the white that touches the edge becomes
    clear, and so does a big pure-white patch closed in by the object (the gap under a handle).
    Nov 22: with BiRefNet's mask next to it, that mask IS the alpha - the white guess punched holes into white parts
    (amphora: +3.7% of the object) and the engine built from a picture with black holes."""
    from PIL import Image, ImageDraw
    im = Image.open(path).convert('RGB')
    w, h = im.size
    mf = s3d_mask_file(path)
    if mf:
        try:
            mk = Image.open(mf).convert('L')
            if mk.size == (w, h):
                alpha = mk.point(lambda v: 255 if v > 127 else 0)
                box = alpha.getbbox()
                if box:
                    out = im.convert('RGBA'); out.putalpha(alpha)
                    return out, box
        except OSError as e: plog('3D engines: mask %s not usable (%s) - guessing the background' % (mf, e))
    m = im.copy(); key = (255, 0, 254)
    for xy in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1), (w // 2, 0), (w // 2, h - 1), (0, h // 2), (w - 1, h // 2)):
        if min(m.getpixel(xy)) >= 232: ImageDraw.floodfill(m, xy, key, thresh=28)
    r, g, b = m.split()
    is_key = Image.merge('RGB', (r.point(lambda v: 255 if v == 255 else 0), g.point(lambda v: 255 if v == 0 else 0), b.point(lambda v: 255 if v == 254 else 0))).convert('L').point(lambda v: 255 if v == 255 else 0)
    white = Image.merge('RGB', tuple(c.point(lambda v: 255 if v >= 249 else 0) for c in im.split())).convert('L').point(lambda v: 255 if v == 255 else 0)
    from PIL import ImageChops
    inner = ImageChops.subtract(white, is_key)             # pure white that the edge fill did not reach
    px = inner.load(); tries = 0
    for y in range(8, h, 16):
        for x in range(8, w, 16):
            if px[x, y] != 255 or tries >= 40: continue
            tries += 1
            ImageDraw.floodfill(inner, (x, y), 128)
            big = inner.histogram()[128] > 0.002 * w * h
            inner = inner.point(lambda v, big=big: (100 if big else 50) if v == 128 else v); px = inner.load()
    clear = ImageChops.lighter(is_key, inner.point(lambda v: 255 if v == 100 else 0))
    alpha = clear.point(lambda v: 0 if v == 255 else 255)
    box = alpha.getbbox()
    out = im.convert('RGBA'); out.putalpha(alpha)
    return out, box


def s3d_views(d, want=('front', 'left', 'back', 'right'), size=1024):
    """{view: PNG bytes}: the job's pictures on black, all at ONE scale (the same object height in every view, the widest view
    filling the frame less a 1/1.1 margin), which is how the multi-view model expects them. A blank (all white) view is left out."""
    import io
    from PIL import Image
    files = {'front': 'cut.png', 'left': 'left.png', 'back': 'back.png', 'right': 'right.png'}
    cut = {}
    for v in want:
        f = J(d, files[v])
        if not os.path.isfile(f): continue
        if v == 'back' and os.path.isfile(J(d, 'back.bad')): continue          # its back did not match the front twice
        im, box = s3d_cutout(f)
        if not box: continue
        bw, bh = box[2] - box[0], box[3] - box[1]
        if bw < im.size[0] * 0.05 or bh < im.size[1] * 0.05: continue
        crop = im.crop(box)
        # a "painted clay" that stayed white / grey is not a view: skip pictures with next to no colour or contrast
        # Nov 20: measure the object only - the see-through part of the box counted as white, so thin things (the street lamp
        # fills ~20% of its box) were thrown out as "blank" ("No usable front picture")
        sm = crop.resize((64, 64)); raw = sm.convert('RGB').tobytes(); al = sm.split()[-1].tobytes()
        st = [raw[i * 3:i * 3 + 3] for i in range(64 * 64) if al[i] > 127] or [b'\xff\xff\xff']
        lum = [(p[0] + p[1] + p[2]) / 3 for p in st]; sat = [max(p) - min(p) for p in st]
        # Nov 22: a front with a real mask is the object itself, even when it is white or grey (fridge, statue)
        if sum(lum) / len(lum) > 215 and sum(sat) / len(sat) < 12 and not (v == 'front' and s3d_mask_file(f)): continue
        cut[v] = crop
    if 'front' not in cut: raise RuntimeError('No usable front picture (cut.png).')
    fh = cut['front'].size[1]
    scaled = {v: (c if v == 'front' else c.resize((max(1, round(c.size[0] * fh / c.size[1])), fh), Image.LANCZOS)) for v, c in cut.items()}
    big = max(max(c.size) for c in scaled.values())
    k = (size / 1.1) / big
    out = {}
    for v, c in scaled.items():
        c2 = c.resize((max(1, round(c.size[0] * k)), max(1, round(c.size[1] * k))), Image.LANCZOS)
        canvas = Image.new('RGBA', (size, size), (0, 0, 0, 255))
        canvas.alpha_composite(c2, ((size - c2.size[0]) // 2, (size - c2.size[1]) // 2))
        buf = io.BytesIO(); canvas.convert('RGB').save(buf, 'PNG', optimize=True); out[v] = buf.getvalue()
    return out


# ---- the ComfyUI jobs (API form, made from ComfyUI's own templates; checked against ComfyUI 0.46)
def s3d_workflow(engine, images, name, seed_add=0, faces=None, tex=None, lite=False):
    """engine: pixal3d / trellis2 (images = {'front': file name}) or pixal3d-mv (images = {view: file name}).
    lite = the lighter settings (CFG s3d.lite) for a retry on a card that ran out of memory"""
    mv = engine == 'pixal3d-mv'
    with open(J(QUEUE, 'wf_shape_pixal3d_mv.json' if mv else 'wf_shape_pixal3d.json'), encoding='utf-8-sig') as f: wf = json.load(f)
    faces = int(faces or CFG['s3d'].get('faces') or 50000); tex = int(tex or CFG['s3d'].get('tex') or 2048)
    lt = (CFG['s3d'].get('lite') or {}) if lite else {}
    if lt.get('tex'): tex = min(tex, int(lt['tex']))
    for nid, n in wf.items():
        ct, ins = n.get('class_type'), n.get('inputs', {})
        if ct == 'Save3DAdvanced': ins['filename_prefix'] = '3d/neuron_%s' % name
        elif ct == 'DecimateMesh': ins['target_face_count'] = max(2000, min(700000, faces))
        elif ct == 'PrimitiveInt': ins['value'] = max(512, min(4096, tex))                  # the one texture-size knob in both templates
        elif ct == 'KSampler' and seed_add: ins['seed'] = int(ins.get('seed') or 0) + int(seed_add)
        elif ct == 'PrimitiveBoolean': ins['value'] = engine == 'trellis2'                  # the template's Pixal3D / TRELLIS.2 switch
        elif ct == 'LoadImage' and not mv: ins['image'] = images['front']
        if isinstance(lt.get(ct), dict):
            for k_, v_ in lt[ct].items():
                if k_ in ins and not isinstance(ins[k_], list): ins[k_] = v_
    if mv:
        cond = next(n for n in wf.values() if n.get('class_type') == 'Pixal3DMultiViewConditioning')
        for v in ('front', 'left', 'back', 'right'):
            if v in images: wf['view_' + v] = {'class_type': 'LoadImage', 'inputs': {'image': images[v]}}; cond['inputs'][v] = ['view_' + v, 0]
            else: cond['inputs'].pop(v, None)
    return wf


S3D_FREE_PS = r"""$lms = Join-Path $env:USERPROFILE '.lmstudio\bin\lms.exe'
if ((Test-Path $lms) -and $__UNLOAD__) { $ps = (& $lms ps 2>&1 | Out-String); if ($ps -match '(?i)identifier') { & $lms unload --all 2>&1 | Out-Null; 'LM Studio models unloaded' } }
# pre-flight: wait (up to 90 s) until the first card - the one the 3D ComfyUI runs on - has room for Pixal3D
$need = 0; $free = 0; $tot = 0
for ($i = 0; $i -lt 9; $i++) {
  $q = (nvidia-smi --query-gpu=memory.free,memory.total --format=csv,noheader,nounits 2>$null | Select-Object -First 1)
  if (-not $q) { break }
  $free, $tot = ($q -split ',') | % { [int]$_.Trim() }
  $need = [math]::Min(6500, $tot - 700)
  if ($free -ge $need) { break }
  Start-Sleep 10
}
"card 0: $free of $tot MB free (needs $need)" + $(if ($free -lt $need) { ' - LOW' } else { '' })"""
class S3DBusy(Exception):
    """Nov 22 (audit S2/B4): the card is still full after the wait - not a failure of the asset or the PC"""
S3D_BUSY_UNTIL = {}
def s3d_free_vram(nname):
    """Nov 20: the AM5 media PC kept an LM Studio model on both cards (6.7 + 6.0 of 8 GB), so Pixal3D ran out of memory
    (campfire x3) or crawled past the 30-minute limit (storage locker arrived 30 min after being failed). Before a 3D job:
    unload LM Studio (it loads again on its next request), then wait up to 90 s (the helper loop waits with it) for the first card (the 3D ComfyUI's)
    to have 6.5 GB free (a 6 GB card: total less 0.7 GB).
    Nov 22 (audit S2/B4): if the card is still full ("- LOW") the job is NOT sent: it used to be sent anyway, ran out of
    memory and became a permanent node_fails entry plus a counted try (base_campfire: skipped after 3). Raises S3DBusy
    instead - the hand-out frees the PC and tries again later, nothing counted. No answer from the PC = send as before."""
    try:
        r = node_run(nname, S3D_FREE_PS.replace('__UNLOAD__', 'true' if card_unloads_chat(nname, 0) else 'false'), 120, 140)
        out = ' / '.join(l.strip() for l in str(r.get('out') or '').splitlines() if l.strip())[:220]
        plog('3D engines: memory on %s before the job: %s' % (nname, out or 'no answer'))
    except Exception as e:
        plog('3D engines: could not free memory on %s (%s) - sending anyway' % (nname, e)); return
    if '- LOW' in out: raise S3DBusy('%s: the card is still full (%s)' % (nname, out))


def s3d_send(nid, nname, jid, name, engine, d, seed_add=0, faces=None, tex=None, views=None, keep=None, overrides=None, lite=False):
    """sends one job to a Neuron's 3D ComfyUI. Multi-view when asked for (engine pixal3d-mv); returns the engine really used.
    lite (Dec 8): one picture, lighter settings - the last try on a card that ran out of memory"""
    if lite: engine = 'trellis2' if engine == 'trellis2' else 'pixal3d'
    safe = re.sub(r'[^\w-]', '', name)[:50]
    s3d_free_vram(nname)
    if engine == 'pixal3d-mv':
        # Nov 18: front + back by default. With the side pictures too, Lil Boom came out too thin with a pinched base (the
        # side views are drawn separately and do not agree with each other); front + back kept the shape. mv_views changes it.
        pics = s3d_views(d, tuple(views or CFG['s3d'].get('mv_views') or ('front', 'back')))
        if len(pics) < 2: engine = 'pixal3d'
    if engine == 'pixal3d-mv':
        images = {v: 'lb_s3d_%s_%s.png' % (safe, v) for v in pics}
        S3D['sent'][jid] = sorted(pics)
        data = {images[v]: pics[v] for v in pics}
    else:
        images = {'front': 'lb_s3d_%s.png' % safe}
        with open(J(d, 'cut.png'), 'rb') as f: data = {images['front']: f.read()}
        S3D['sent'][jid] = ['front']
    if keep:
        os.makedirs(keep, exist_ok=True)
        for fn, b in data.items():
            with open(J(keep, fn), 'wb') as f: f.write(b)
    wf = s3d_workflow(engine, images, safe, seed_add, faces, tex, lite=lite)
    # overrides: {"<node id>": {"<input>": value}} - test runs try other settings (steps, grid, remesh) without new templates;
    # CFG['s3d']['wf_set'] does the same for every job once a setting has proved itself
    for src_ in (CFG['s3d'].get('wf_set') or {}, overrides or {}):
        for nid_, ins in src_.items():
            if str(nid_) in wf and isinstance(ins, dict):
                for k_, v_ in ins.items():
                    if not isinstance(wf[str(nid_)]['inputs'].get(k_), list): wf[str(nid_)]['inputs'][k_] = v_
    node_cmd(nid, 'draw_picture', {'job': jid, 'name': name, 'want': '3d', 'comfy': '3d', 'workflow': wf, 'timeout_min': SHAPE_TIMEOUT_S // 60 - 2,
                                  'images': {fn: base64.b64encode(b).decode('ascii') for fn, b in data.items()}})
    return engine


# ---- the queue: engine jobs go to Neurons with the engine, never to the plain Hunyuan hand-out
_shape_jobs_open_before_s3d = shape_jobs_open
def shape_jobs_open():
    jobs = _shape_jobs_open_before_s3d()
    for j in jobs: j['engine'] = s3d_engine(j['dir'])
    if getattr(S3D['local'], 'plain_only', False): return [j for j in jobs if not j['engine']]
    return jobs


def s3d_apply_default(jobs):
    e = str(CFG['s3d'].get('default') or '')
    if e not in S3D_ENGINES: return
    desc = None
    for j in jobs:
        d = j['dir']
        if j['engine'] or os.path.isfile(J(d, 'engine.txt')) or j['name'].startswith('card_'): continue
        if desc is None: desc = {k: v['desc'] for k, v in s3d_jobs_txt().items()}
        if s3d_is_human(desc.get(j['name'], '')) and 'creature' not in desc.get(j['name'], '').lower(): continue      # people keep the shared body flow
        try:
            with open(J(d, 'engine.txt'), 'w', encoding='utf-8') as f: f.write(e)
            j['engine'] = e
        except OSError: pass


def s3d_mask(path, n=128):
    """(n x n object mask cropped to the object, width / height) of a picture on white, or None"""
    im, box = s3d_cutout(path)
    if not box: return None
    a = im.crop(box).split()[-1].resize((n, n))
    return [v > 127 for v in a.tobytes()], (box[2] - box[0]) / max(1, box[3] - box[1])


def s3d_back_ok(d):
    """(ok, overlap): does back.png show the same object as cut.png from behind? Its outline must match the mirrored front's
    (overlap 0.70 or more) at the same width/height. The queue's backs measured 0.82-1.00 (Nov 18)."""
    if not os.path.isfile(J(d, 'back.png')): return False, 0.0
    try: mf, mb = s3d_mask(J(d, 'cut.png')), s3d_mask(J(d, 'back.png'))
    except Exception: return False, 0.0
    if not mf or not mb: return False, 0.0
    n = 128; fm = [mf[0][r * n + (n - 1 - c)] for r in range(n) for c in range(n)]
    inter = sum(1 for x, y in zip(fm, mb[0]) if x and y); uni = sum(1 for x, y in zip(fm, mb[0]) if x or y)
    iou = inter / max(uni, 1)
    import math
    return (iou >= 0.70 and abs(math.log(mf[1] / max(mb[1], 1e-6))) < 0.3), round(iou, 2)


def s3d_back_gate(job):
    """before a front + back engine job goes out: 'ok' (back matches), 'front' (use the front only) or 'wait' (a new back
    is being drawn). A missing or mismatched back is redrawn ONCE through the queue's views (Gemini, else the views model);
    if that one does not match either, back.bad is written and the job goes out front-only."""
    d, name = job['dir'], job['name']
    if os.path.isfile(J(d, 'back.bad')): return 'front'
    vj = VIEW_JOBS.get(name)
    if vj and vj.get('status') not in ('done', 'failed'):
        return 'wait' if time.time() - float(vj.get('started') or time.time()) < 40 * 60 else 'front'
    ok, iou = s3d_back_ok(d)
    if ok: return 'ok'
    tried = os.path.isfile(J(d, 'back.redraw'))
    if tried:
        if os.path.isfile(J(d, 'back.png')):
            with open(J(d, 'back.bad'), 'w', encoding='utf-8') as f: f.write('%s  redrawn back still does not match the front (outline overlap %.2f)' % (now(), iou))
            plog('3D engines: %s - the redrawn back still does not match the front (%.2f): made from the front picture only' % (name, iou))
        return 'front'
    with open(J(d, 'back.redraw'), 'w', encoding='utf-8') as f: f.write('%s  overlap %.2f' % (now(), iou))
    if os.path.isfile(J(d, 'back.png')):
        old = J(d, 'old', time.strftime('%Y%m%d-%H%M%S') + '-backcheck'); os.makedirs(old, exist_ok=True)
        shutil.move(J(d, 'back.png'), J(old, 'back.png'))
    desc = (s3d_jobs_txt().get(name) or {}).get('desc', '')
    kind = 'character' if (s3d_is_human(desc) or re.search(r'(?i)\b(creature|buddy)\b', desc)) else 'prop'
    try:
        views_start({'name': name, 'kind': kind, 'keys': ['back']})
        plog('3D engines: %s - %s; drawing a new back before the engine runs' % (name, 'no back picture' if iou == 0 else 'its back does not match the front (outline overlap %.2f)' % iou))
        return 'wait'
    except Exception as e:
        plog('3D engines: %s - could not draw a new back (%s): front picture only' % (name, e)); return 'front'


# Nov 20: remember which PC failed which asset, so a retry doesn't go straight back to the same doomed card
# (base_campfire OOMed on the 8 GB 5060 eight times in a row). After an out-of-memory with pixal3d-mv, that PC gets one
# more go with plain pixal3d (one view, less memory); any other failure there (timeout, a second OOM) = skip that PC.
NODE_FAIL_TTL = 24 * 3600
def _s3d_fail_t(x, fallback):
    if isinstance(x.get('ts'), (int, float)): return x['ts']
    try:                                    # older entries: "MM-DD HH:MM:SS" (this year) or only "HH:MM:SS" -> the file's own time
        t = time.strptime('%s %s' % (time.strftime('%Y'), x.get('at', '')), '%Y %m-%d %H:%M:%S')
        return min(time.mktime(t), time.time())
    except (ValueError, TypeError): return fallback
def s3d_fails(d):
    """Nov 22 (audit K6): entries older than a day no longer count - a PC that failed during the LM Studio VRAM problem
    (base_campfire) was barred for good. Fixed causes (VRAM freed, panel restarted) now get a fresh try the next day."""
    f = J(d, 'node_fails.json')
    try:
        with open(f, encoding='utf-8') as fh: fl = json.load(fh)
    except (OSError, ValueError): return []
    mt = os.path.getmtime(f) if os.path.isfile(f) else time.time()
    return [x for x in fl if isinstance(x, dict) and time.time() - _s3d_fail_t(x, mt) < NODE_FAIL_TTL]


_shape_fail_before_s3d = shape_fail
def shape_fail(d, name, why):
    try:
        c = {}
        try:
            with open(J(d, 'shape.claim'), encoding='utf-8') as f: c = json.loads(f.read() or '{}')
        except (OSError, ValueError): c = {}
        node = c.get('node') if isinstance(c, dict) else None
        if not node:
            with NODE_LOCK: names = [((l.get('beat') or {}).get('name') or '') for l in NODES.values()]
            node = next((n for n in names if n and n.upper() in str(why).upper()), None)
        if node:
            fl = s3d_fails(d)
            fl.append({'node': node, 'engine': (c.get('engine') if isinstance(c, dict) else None) or '?',
                       'oom': s3d_is_oom(why), 'at': now(), 'ts': time.time()})
            with open(J(d, 'node_fails.json'), 'w', encoding='utf-8') as f: f.write(json.dumps(fl[-20:]))
            # Dec 8 (row 17): out of memory, and some PC still has a try left (an untried one, or a lighter go on this one):
            # hand it out again here instead of writing shape.failed - that counted one of the queue's 3 tries each time, so
            # archivo was SKIPPED after three out-of-memory errors without ever getting a lighter try.
            # Safe to drop the claim here: this path only runs for an error the Neuron sent back (shape_receive, after
            # pic_release - the PC has stopped), never for a timeout; engine jobs are never taken by the P40 (Run-Queue
            # Engine3D) or the plain Hunyuan hand-out (shape_jobs_open above), so only s3d_handout picks it up again, next pass.
            # The claim is moved away in one step, and only if it is still the claim of the job that failed.
            e = 'trellis2' if str(c.get('engine') or '').startswith('trellis2') else 'pixal3d'
            nf = J(d, 's3d_oom_free.txt'); used = 0
            try:
                with open(nf, encoding='utf-8') as fh: used = int((fh.read() or '0').strip() or 0)
            except (OSError, ValueError): used = 0
            if fl[-1]['oom'] and used < S3D_OOM_FREE_MAX and s3d_engine(d) and not os.path.isfile(J(d, 'allow_fallback.txt')) \
                    and s3d_pick({'dir': d}, s3d_nodes(e, free_only=False)):
                now_c = shape_claim_read(d) or {}
                if not c or now_c.get('job') == c.get('job'):
                    try: os.replace(J(d, 'shape.claim'), J(d, 'shape.claim.oom'))
                    except OSError: pass
                    with open(nf, 'w', encoding='utf-8') as fh: fh.write(str(used + 1))
                    plog('3D engines: %s ran out of card memory on %s - handing it out again with a lighter try (not counted as a failed try, %d of %d)' % (name, node, used + 1, S3D_OOM_FREE_MAX))
                    return
    except Exception as e: plog('3D engines: could not note the failed PC for %s: %s' % (name, e))
    return _shape_fail_before_s3d(d, name, why)


def s3d_step(mine):
    """Dec 8: the next try on one PC from its failures on this asset: 'full', 'plain' (one picture), 'lite' (one picture,
    lighter settings) or None (that PC is done with it). Only out-of-memory failures earn a lighter try; anything else
    (timeout, broken output) bars that PC as before."""
    if not mine: return 'full'
    if not all(x.get('oom') for x in mine) or len(mine) >= 3: return None
    used = [str(x.get('engine') or '?') for x in mine]
    if any(u.endswith('-lite') for u in used): return None
    if all(u == 'pixal3d-mv' for u in used): return 'plain'
    return 'lite'
def s3d_pick(job, nodes):
    """(nid, name, step) - the first PC that hasn't used up its tries on this asset (step: see s3d_step); None if they all have.
    Untried PCs come first, so a lighter retry only happens when no other PC can take the job at full settings."""
    fl = s3d_fails(job['dir'])
    later = {}
    for nid, nm in nodes:
        st = s3d_step([x for x in fl if str(x.get('node', '')).upper() == str(nm).upper()])
        if st == 'full': return nid, nm, st
        if st: later.setdefault(st, (nid, nm, st))
    return later.get('plain') or later.get('lite')


S3D_OFFLINE_SAID = {}
def s3d_offline(d, name, why):
    """Nov 22 (audit K7): the engine PC is simply off. This used to be a shape failure - re-sent every 10 s against the old
    shapejob.json time, so Run-Queue counted 3 tries and SKIPPED every engine job within a minute. Now the job waits (said
    once an hour). Only with allow_fallback.txt does it go back to the queue for a Hunyuan shape, as before."""
    if os.path.isfile(J(d, 'allow_fallback.txt')): return shape_fail(d, name, why)
    if time.time() - S3D_OFFLINE_SAID.get(name, 0) > 3600:
        S3D_OFFLINE_SAID[name] = time.time(); plog('3D engines: %s waits - %s (not counted as a failed try)' % (name, why))
def s3d_handout():
    jobs = [j for j in shape_jobs_open()]
    s3d_apply_default(jobs)
    jobs = [j for j in jobs if j['engine']]
    for e in S3D_ENGINES:
        if s3d_nodes(e, free_only=False): S3D['seen'][e] = time.time()
    if not jobs: return
    wait = max(3, float(CFG['s3d'].get('wait_min') or 20)) * 60
    for job in jobs:
        e = job['engine']; d = job['dir']
        nodes = s3d_nodes(e)
        if not nodes:
            # nobody has the engine at all (PC off, at work): give up after wait_min so the P40 makes it the old way
            age = time.time() - os.path.getmtime(J(d, 'shapejob.json'))
            if age > wait and time.time() - S3D['seen'].get(e, S3D['boot']) > wait:
                s3d_offline(d, job['name'], 'no PC with %s has been online for %d minutes' % (e, wait // 60))
            continue
        pick = s3d_pick(job, nodes)
        if not pick:
            # every free PC already failed it: wait while a PC that hasn't tried it is busy, else hand it back to the queue
            # (it counts a try; after 3 it is skipped, or allow_fallback.txt gives it a Hunyuan shape on the P40)
            if s3d_pick(job, s3d_nodes(e, free_only=False)): continue
            fl = s3d_fails(d)
            _shape_fail_before_s3d(d, job['name'], 'every PC with %s already failed it (%s)' % (e, ', '.join(sorted({str(x.get('node')) for x in fl}))))
            continue
        nid, nname, step = pick
        plain = step in ('plain', 'lite'); lite = step == 'lite'
        if time.time() < S3D_BUSY_UNTIL.get(nid, 0): continue          # Nov 22: its card was full a moment ago - try later
        mv = (not plain) and e == 'pixal3d' and CFG['s3d'].get('multiview') and 'pixal3d-mv' in s3d_node_tags(NODES.get(nid))
        if mv and 'back' in (CFG['s3d'].get('mv_views') or ['front', 'back']):
            try: gate = s3d_back_gate(job)
            except Exception as ex: gate = 'front'; plog('3D engines: back check for %s failed: %s' % (job['name'], ex))
            if gate == 'wait': continue
        claim = {'by': 'node', 'nid': nid, 'node': nname, 't': time.time(), 'at': now(), 'engine': e}
        try:
            fd = os.open(J(d, 'shape.claim'), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            with os.fdopen(fd, 'w', encoding='utf-8') as f: f.write(json.dumps(claim))
        except FileExistsError: continue
        try:
            jid = 'shape-%s-%d' % (job['name'][:40], int(time.time()))
            if not pic_hold(nid, {'job': jid, 'name': job['name'], 'node': nname, 'at': time.time(), 'shape': True}):
                try: os.remove(J(d, 'shape.claim'))          # Nov 22 (audit S10): the card was taken meanwhile - next pass
                except OSError: pass
                continue
            claim['job'] = jid
            use = e
            if mv or (not plain and e == 'pixal3d' and CFG['s3d'].get('multiview') and 'pixal3d-mv' in s3d_node_tags(NODES.get(nid))): use = 'pixal3d-mv'
            if step == 'plain': plog('3D engines: %s ran out of memory on %s with pixal3d-mv before: trying plain pixal3d there' % (job['name'], nname))
            if lite: plog('3D engines: %s ran out of memory on %s before: trying once more there with lighter settings (one picture, smaller grids)' % (job['name'], nname))
            use = s3d_send(nid, nname, jid, job['name'], use, d, seed_add=int(job.get('seed') or 12345) - 12345, lite=lite)
            if lite: use += '-lite'
            claim['engine'] = use; claim['views'] = S3D['sent'].pop(jid, ['front'])
            with open(J(d, 'shape.claim'), 'w', encoding='utf-8') as f: f.write(json.dumps(claim))
            plog('3D engines: %s is making %s with %s' % (nname, job['name'], use))
        except S3DBusy as ex:
            pic_release(nid, jid); S3D_BUSY_UNTIL[nid] = time.time() + 300
            try: os.remove(J(d, 'shape.claim'))
            except OSError: pass
            plog('3D engines: %s waits - %s; that PC is left alone for 5 minutes (not counted as a failure)' % (job['name'], ex))
        except Exception as ex:
            pic_release(nid, jid)
            shape_fail(d, job['name'], 'could not send it to %s: %s' % (nname, ex))


_shape_handout_before_s3d = shape_handout
def shape_handout():
    try: s3d_handout()
    except Exception as e: S3D['error'] = str(e)[:200]; plog('3D engines: %s' % e)
    S3D['local'].plain_only = True                    # the Hunyuan hand-out must not see the engine jobs
    try: _shape_handout_before_s3d()
    finally: S3D['local'].plain_only = False


S3D_JOBS = {'mt': None, 'jobs': {}}


def s3d_jobs_txt():
    """{name: {'desc', 'style', 'set'}} straight from Queue\\Jobs.txt (re-read only when the file changes). queue_jobs() also
    checks every asset's files and is far too slow to call from the loops here"""
    f = J(QUEUE, 'Jobs.txt')
    try: mt = os.path.getmtime(f)
    except OSError: return {}
    if S3D_JOBS['mt'] == mt: return S3D_JOBS['jobs']
    out, cur = {}, ''
    try:
        with open(f, encoding='utf-8-sig', errors='replace') as fh: lines = fh.read().splitlines()
    except OSError: return S3D_JOBS['jobs']
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith('#'): continue
        m = re.match(r'set\s*=\s*(.+)$', line)
        if m: cur = m.group(1).strip(); continue
        p_ = [x.strip() for x in line.split('|')]
        if len(p_) < 3: continue
        name = re.sub(r'[^A-Za-z0-9_-]', '_', p_[0]).lower()
        sid = re.sub(r'[^A-Za-z0-9_-]', '', p_[5]).lower() if len(p_) >= 6 and p_[5] else ('cyberpunk' if 'cyber' in cur.lower() else '_plain')
        out[name] = {'desc': p_[2], 'style': sid, 'set': cur}
    S3D_JOBS.update(mt=mt, jobs=out)
    return out


S3D_MATTE_RE = re.compile(r'(?i)\b(matte|flat colou?rs?|cartoon|stylized|stylised|toon)\b')


def s3d_matte(name):
    """True when the asset's description or its style's wording asks for a flat, non-shiny look (Jobs.txt fields 3 and 6,
    style wording from Queue/styles.json). Stamped into the model so the build - on the Dell or a helper PC - takes the
    shine off (Tools/h3d_pbr.py matte=)"""
    j = s3d_jobs_txt().get(name)
    if not j: return False
    look = ''
    try: look = next((str(x.get('look') or '') for x in (load_json(STYLE_FILE, None) or DEFAULT_STYLES) if x.get('id') == j['style']), '')
    except Exception: pass
    return bool(S3D_MATTE_RE.search(j['desc'] + ' ' + look))


def s3d_glb_stamp(path, extras):
    """writes which engine and pictures made a model into the .glb itself (asset.extras), so the build - on the Dell or on
    a helper PC - knows whether a back picture may be painted on (Tools/h3d_pbr.py back=)"""
    import struct
    try:
        with open(path, 'rb') as f: b = f.read()
        if b[:4] != b'glTF': return
        n = struct.unpack('<I', b[12:16])[0]
        j = json.loads(b[20:20 + n].decode('utf-8'))
        j.setdefault('asset', {}).setdefault('extras', {}).update(extras)
        js = json.dumps(j, separators=(',', ':')).encode('utf-8'); js += b' ' * ((4 - len(js) % 4) % 4)
        rest = b[20 + n:]
        out = b[:8] + struct.pack('<I', 20 + len(js) + len(rest)) + struct.pack('<I', len(js)) + b'JSON' + js + rest
        with open(path + '.stamp', 'wb') as f: f.write(out)
        os.replace(path + '.stamp', path)
    except Exception as e: plog('3D engines: could not mark %s: %s' % (path, e))


_shape_receive_before_s3d = shape_receive
def shape_receive(nid, node, name, b):
    t = S3D['tries'].get(str(b.get('job') or ''))
    if t is not None:                                 # a test outside the queue
        if t['nid'] != nid: raise ValueError('that model was not asked of this node')
        if b.get('error'): t['error'] = _s(b.get('error'), 300)
        elif b.get('file'):                               # a rig test: the rigged .fbx / .glb under its own name
            try: data = base64.b64decode(str(b.get('file') or ''), validate=True)
            except (ValueError, TypeError): raise ValueError('bad file data')
            fn = re.sub(r'[^\w.-]', '_', os.path.basename(str(b.get('filename') or 'rigged.bin')))[:80]
            with open(J(t['dir'], fn + '.part'), 'wb') as f: f.write(data)
            os.replace(J(t['dir'], fn + '.part'), J(t['dir'], fn))
            t['secs'] = _num(b.get('seconds')); t['mb'] = round(len(data) / 1048576, 1); t['file'] = fn
        else:
            try: glb = base64.b64decode(str(b.get('glb') or ''), validate=True)
            except (ValueError, TypeError): raise ValueError('bad shape data')
            if glb[:4] != b'glTF': raise ValueError('not a .glb')
            with open(J(t['dir'], 'model.glb.part'), 'wb') as f: f.write(glb)
            os.replace(J(t['dir'], 'model.glb.part'), J(t['dir'], 'model.glb'))
            s3d_glb_stamp(J(t['dir'], 'model.glb'), {'lb_engine': t.get('engine', ''), 'lb_views': S3D['sent'].pop(str(b.get('job') or ''), ['front'])})
            t['secs'] = _num(b.get('seconds')); t['mb'] = round(len(glb) / 1048576, 1)
        t['ev'].set(); return {'ok': True}
    d = J(QUEUE, 'State', name); c = shape_claim_read(d) or {}
    r = _shape_receive_before_s3d(nid, node, name, b)
    if c.get('engine') and os.path.isfile(J(d, 'raw.glb')) and not b.get('error'):
        try:
            with open(J(d, 'engine.used'), 'w', encoding='utf-8') as f: f.write('%s on %s, %s' % (c['engine'], node, time.strftime('%Y-%m-%d %H:%M')))
        except OSError: pass
        s3d_glb_stamp(J(d, 'raw.glb'), {'lb_engine': c['engine'], 'lb_views': c.get('views') or ['front'], 'lb_matte': s3d_matte(name)})
        S3D['done'] += 1; S3D['last'] = '%s with %s by %s' % (name, c['engine'], node)
    elif c.get('engine') and b.get('error'): S3D['failed'] += 1
    return r


# ---- tests outside the queue
def s3d_try(req):
    name = re.sub(r'[^A-Za-z0-9_-]', '_', str(req.get('name') or ''))
    engine = str(req.get('engine') or 'pixal3d').lower()
    if engine not in ('pixal3d', 'pixal3d-mv', 'trellis2'): raise RuntimeError('engine: pixal3d, pixal3d-mv or trellis2')
    d = J(QUEUE, 'State', name)
    if req.get('dir'):                                # pictures from another folder (cut.png + back/left/right.png), inside C:\\LocalAI
        d = os.path.realpath(str(req['dir']))
        if not inside(d, ROOT): raise RuntimeError('The picture folder must be inside %s.' % ROOT)
    if not name or not os.path.isfile(J(d, 'cut.png')): raise RuntimeError('No cut.png for %s in %s.' % (name, d))
    tag = re.sub(r'[^A-Za-z0-9_-]', '_', str(req.get('tag') or '%s_%s_%s' % (name, engine, time.strftime('%H%M%S'))))[:80]
    out = J(S3D_TRY_DIR, tag); os.makedirs(out, exist_ok=True)
    for fn in ('model.glb', 'try.json'):
        if os.path.isfile(J(out, fn)): os.remove(J(out, fn))
    rec = {'tag': tag, 'name': name, 'engine': engine, 'state': 'waiting for a free PC', 'started': now(), 'dir': out}
    def note(**kw):
        rec.update(kw)
        with open(J(out, 'try.json'), 'w', encoding='utf-8') as f: json.dump({k: v for k, v in rec.items() if k not in ('ev',)}, f, indent=1)
    note()
    def run():
        nid = None; jid = 'shape-try-%s-%d' % (tag[:30], int(time.time()))
        try:
            base = 'pixal3d' if engine == 'pixal3d-mv' else engine
            t0 = time.time(); pick = None
            while time.time() - t0 < 45 * 60 and pick is None:
                for n_id, nm in s3d_nodes(engine if engine != 'pixal3d-mv' else 'pixal3d-mv'):
                    if req.get('node') and str(req['node']).upper() not in (str(nm).upper(), n_id.upper()):
                        try:
                            if node_find(req['node'])[0] != n_id: continue
                        except Exception: continue
                    with PIC_LOCK:
                        if n_id in PIC_NODE: continue
                        PIC_NODE[n_id] = {'job': jid, 'name': 'try3d_' + tag, 'node': nm, 'at': time.time(), 'edit': True}      # 'edit': nobody else times it out
                    pick = (n_id, nm); break
                if pick is None: time.sleep(10)
            if pick is None: raise RuntimeError('no free PC with %s for 45 minutes' % base)
            nid, nname = pick
            t = {'nid': nid, 'dir': out, 'ev': threading.Event(), 'error': '', 'secs': None, 'mb': None, 'engine': engine}
            S3D['tries'][jid] = t
            used = s3d_send(nid, nname, jid, 'try3d_' + tag, engine, d, seed_add=int(req.get('seed_add') or 0), faces=req.get('faces'), tex=req.get('tex'),
                            views=req.get('views'), keep=J(out, 'sent'), overrides=req.get('set'))
            note(state='running on %s' % nname, node=nname, used=used, faces=int(req.get('faces') or CFG['s3d']['faces']), tex=int(req.get('tex') or CFG['s3d']['tex']))
            plog('3D engines: test %s on %s (%s)' % (tag, nname, used))
            t1 = time.time()
            while not t['ev'].wait(5):
                live = NODES.get(nid)
                if time.time() - t1 > 40 * 60: raise RuntimeError('nothing came back after 40 minutes')
                if not node_online(live) and time.time() - (live or {}).get('t', 0) > 120: raise RuntimeError('%s went offline' % nname)
            if t['error']: raise RuntimeError(t['error'])
            note(state='done', seconds=t['secs'], minutes=round((t['secs'] or 0) / 60, 1), glb_mb=t['mb'], finished=now())
            plog('3D engines: test %s done in %.1f min (%s MB)' % (tag, (t['secs'] or 0) / 60, t['mb']))
        except Exception as e:
            note(state='failed', error=str(e)[:400], finished=now()); plog('3D engines: test %s failed: %s' % (tag, e))
        finally:
            S3D['tries'].pop(jid, None)
            if nid:
                with PIC_LOCK:
                    if (PIC_NODE.get(nid) or {}).get('job') == jid: PIC_NODE.pop(nid, None)
    threading.Thread(target=run, daemon=True).start()
    return {'started': tag, 'folder': out}


# ---- rig tests (Nov 18): UniRig / Make-it-Animatable in the 3D ComfyUI on a Neuron, to compare with our own rigs
S3D_RIG_GRAPHS = {
    # method: (loader class, loader inputs, rig class, rig inputs besides trimesh / model / fbx_name)
    'unirig':        ('UniRigLoadModel', {'precision': 'auto', 'attn_backend': 'auto'}, 'UniRigAutoRig', {'skeleton_template': 'mixamo', 'target_face_count': 50000}),
    'unirig-animal': ('UniRigLoadModel', {'precision': 'auto', 'attn_backend': 'auto'}, 'UniRigAutoRig', {'skeleton_template': 'articulationxl', 'target_face_count': 50000}),
    'mia':           ('MIALoadModel', {'precision': 'fp32', 'attn_backend': 'auto'}, 'MIAAutoRig', {'no_fingers': False, 'use_normal': False, 'reset_to_rest': True}),
}


def s3d_rig_try(req):
    """{"action":"rig","mesh":"<.glb on this PC>","method":"unirig|unirig-animal|mia","node":"<PC>","tag":..,"set":{node id: {input: value}}}
    -> Queue\\Tries3D\\<tag>\\ gets the rigged file back (want=file, .fbx / .glb)"""
    mesh = os.path.abspath(str(req.get('mesh') or ''))
    if not inside(mesh, ROOT) or not os.path.isfile(mesh): raise RuntimeError('No mesh at %s (it must be under C:\\LocalAI).' % mesh)
    method = str(req.get('method') or 'unirig')
    if method not in S3D_RIG_GRAPHS: raise RuntimeError('method: ' + ', '.join(S3D_RIG_GRAPHS))
    tag = re.sub(r'[^A-Za-z0-9_-]', '_', str(req.get('tag') or 'rig_%s_%s' % (os.path.splitext(os.path.basename(mesh))[0], method)))[:60]
    out = J(S3D_TRY_DIR, tag); os.makedirs(out, exist_ok=True)
    lc, lin, rc, rin = S3D_RIG_GRAPHS[method]
    # One fixed upload name: with comfy-env isolation the loader's file list is read once when ComfyUI starts,
    # so only a name that already existed then passes validation. Each PC keeps a placeholder lbrig_mesh.glb in input\
    # and every rig job overwrites it (one job per PC at a time).
    if os.path.splitext(mesh)[1].lower() != '.glb': raise RuntimeError('rig tests take a .glb mesh')
    fn = 'lbrig_mesh.glb'
    wf = {'1': {'class_type': lc, 'inputs': dict(lin)},
          '2': {'class_type': 'UniRigLoadMesh', 'inputs': {'source_folder': 'input', 'file_path': fn}},
          '3': {'class_type': rc, 'inputs': dict(rin, trimesh=['2', 0], model=['1', 0], fbx_name=tag)},
          '4': {'class_type': 'UniRigPreviewRiggedMesh', 'inputs': {'fbx_output_path': ['3', 0]}}}
    for nid_, ins in (req.get('set') or {}).items():
        if str(nid_) in wf and isinstance(ins, dict): wf[str(nid_)]['inputs'].update(ins)
    rec = {'tag': tag, 'name': os.path.basename(mesh), 'engine': 'rig:' + method, 'state': 'waiting for a free PC', 'started': now(), 'dir': out}
    def note(**kw):
        rec.update(kw)
        with open(J(out, 'try.json'), 'w', encoding='utf-8') as f: json.dump({k: v for k, v in rec.items() if k != 'ev'}, f, indent=1)
    note()
    with open(mesh, 'rb') as f: data = f.read()
    def run():
        nid = None; jid = 'shape-rig-%s-%d' % (tag[:30], int(time.time()))
        try:
            t0 = time.time(); pick = None
            while time.time() - t0 < 45 * 60 and pick is None:
                for n_id, nm in pic_nodes_ready():
                    if req.get('node') and str(req['node']).upper() != str(nm).upper(): continue
                    with PIC_LOCK:
                        if n_id in PIC_NODE: continue
                        PIC_NODE[n_id] = {'job': jid, 'name': 'rig_' + tag, 'node': nm, 'at': time.time(), 'edit': True}
                    pick = (n_id, nm); break
                if pick is None: time.sleep(10)
            if pick is None: raise RuntimeError('no free PC for 45 minutes')
            nid, nname = pick
            t = {'nid': nid, 'dir': out, 'ev': threading.Event(), 'error': '', 'secs': None, 'mb': None, 'engine': 'rig:' + method}
            S3D['tries'][jid] = t
            node_cmd(nid, 'draw_picture', {'job': jid, 'name': 'rig_' + tag, 'want': 'file', 'ext': ['.fbx', '.glb'], 'comfy': '3d', 'step': 'rigging',
                                          'workflow': wf, 'images': {fn: base64.b64encode(data).decode('ascii')}})
            note(state='running on %s' % nname, node=nname, method=method)
            plog('3D engines: rig test %s on %s (%s)' % (tag, nname, method))
            if not t['ev'].wait(50 * 60): raise RuntimeError('no answer from %s in 50 minutes' % nname)
            if t['error']: raise RuntimeError(t['error'])
            note(state='done', seconds=t['secs'], minutes=round((t['secs'] or 0) / 60, 1), file=t.get('file'), mb=t['mb'], finished=now())
            plog('3D engines: rig test %s done in %.1f min (%s)' % (tag, (t['secs'] or 0) / 60, t.get('file')))
        except Exception as e:
            note(state='failed: %s' % str(e)[:300]); plog('3D engines: rig test %s failed: %s' % (tag, e))
        finally:
            S3D['tries'].pop(jid, None)
            if nid:
                with PIC_LOCK:
                    if (PIC_NODE.get(nid) or {}).get('job') == jid: PIC_NODE.pop(nid, None)
    threading.Thread(target=run, daemon=True).start()
    return {'started': tag, 'folder': out}


def s3d_set(name, engine):
    name = re.sub(r'[^A-Za-z0-9_-]', '_', str(name or '')); d = J(QUEUE, 'State', name)
    if not name or not os.path.isdir(d): raise RuntimeError('No queue job called %s.' % name)
    engine = str(engine or '').lower()
    if engine in ('', 'hunyuan'):
        for fn in ('engine.txt', 'engine.fallback'):
            if os.path.isfile(J(d, fn)): os.remove(J(d, fn))
        return d, ''
    if engine not in S3D_ENGINES: raise RuntimeError('engine: pixal3d, trellis2 or hunyuan')
    with open(J(d, 'engine.txt'), 'w', encoding='utf-8') as f: f.write(engine)
    if os.path.isfile(J(d, 'engine.fallback')): os.remove(J(d, 'engine.fallback'))
    return d, engine


def s3d_redo(name, engine):
    d, engine = s3d_set(name, engine)
    old = J(d, 'old', time.strftime('%Y%m%d-%H%M%S') + '-shape3d'); os.makedirs(old, exist_ok=True)
    moved = []
    for fn in S3D_CLEAR:
        if os.path.exists(J(d, fn)): shutil.move(J(d, fn), J(old, fn)); moved.append(fn)
    plog('3D engines: %s will be remade with %s (moved %s to %s)' % (name, engine or 'Hunyuan', ', '.join(moved) or 'nothing', old))
    return {'name': name, 'engine': engine or 'hunyuan', 'moved': moved, 'old': old,
            'note': 'the queue remakes the shape and the build on its next pass (it must be in Jobs.txt and the queue not paused)'}


def s3d_push(req):
    """a file on this PC -> a Neuron's inbox folder (Downloads\\From Local-Brain\\<folder>), the same signed way as the Files page"""
    path = os.path.realpath(str(req.get('path') or ''))
    if not inside(path, ROOT) or not os.path.isfile(path): raise RuntimeError('Only files inside %s can be sent.' % ROOT)
    nid, live = node_find(req.get('node'))
    if not node_online(live): raise RuntimeError('%s is offline.' % node_label(nid))
    name = _xsafe_name(os.path.basename(path)); folder = _xsafe_folder(req.get('folder') or '')
    xid = _cid('x'); dd = J(XFER_DIR, xid); os.makedirs(dd, exist_ok=True); dst = J(dd, name)
    shutil.copyfile(path, dst)
    h = hashlib.sha256()
    with open(dst, 'rb') as f:
        for chunk in iter(lambda: f.read(1048576), b''): h.update(chunk)
    n = os.path.getsize(dst); cid = _cid('f')
    cmd = signed({'k': 'file', 'cid': cid, 'node': str(live['beat'].get('id') or nid), 'exp': int(time.time()) + 3600, 'xid': xid,
                  'name': name, 'folder': folder, 'size': n, 'sha256': h.hexdigest()})
    rec = {'id': xid, 'node': nid, 'pc': node_label(nid), 'name': name, 'folder': folder, 'size': n, 'got': n, 'state': 'sent',
           'note': 'waiting for %s to fetch it' % node_label(nid), 'at': time.strftime('%H:%M:%S'), 't': time.time(), 'path': dst, 'sha': h.hexdigest(), 'cid': cid}
    with XFER_LOCK: XFER[xid] = rec
    with NODE_LOCK: NODE_CMDS.setdefault(nid, []).append({'cmd': cid, 'action': 'get_file', 'args': {'signed': cmd}})
    plog('Files: %s (%d KB) -> %s' % (name, n // 1024, node_label(nid)))
    return {'sent': name, 'to': node_label(nid), 'folder': folder, 'bytes': n}


# An asset waiting for a 3D engine PC is not picture work for the Dell: without this the P40's ComfyUI was started (and the
# chat AI moved off the P40) for a job the Dell never touches. Its extra views and its Blender build still count as before.
_image_work_waiting_before_s3d = image_work_waiting
S3D_WAIT_CACHE = {'t': 0.0, 'n': 0}


def s3d_engine_waiting():
    """how many assets are waiting for a 3D engine PC (marked for an engine, shape job written, no model yet). Cheap: only
    the State folders are listed (no Jobs.txt parse - queue_jobs() is slow with ~900 jobs and this runs on every /api/state),
    and the answer is kept for 20 s"""
    now_ = time.time()
    if now_ - S3D_WAIT_CACHE['t'] < 20: return S3D_WAIT_CACHE['n']
    n = 0; sd = J(QUEUE, 'State')
    try:
        for e in os.scandir(sd):
            if not e.is_dir(): continue
            d = e.path
            if os.path.isfile(J(d, 'engine.txt')) and os.path.isfile(J(d, 'shapejob.json')) and not os.path.isfile(J(d, 'raw.glb')) \
                    and not os.path.isfile(J(d, 'engine.fallback')): n += 1
    except OSError: pass
    S3D_WAIT_CACHE.update(t=now_, n=n)
    return n


# An asset waiting for a 3D engine PC is not picture work for the Dell: without this the P40's ComfyUI was started (and the
# chat AI moved off the P40) for a job the Dell never touches. Its extra views and its Blender build still count as before.
def image_work_waiting():
    n = _image_work_waiting_before_s3d()
    if n:
        try:
            if not queue_paused(): n -= s3d_engine_waiting()
        except Exception: pass
    return max(n, 0)


def s3d_why_busy(nid, live):
    """'' when this PC could take a 3D job now, else the reason in plain words (the same checks pic_nodes_ready makes)"""
    try:
        b = (live or {}).get('beat') or {}; nm = str(b.get('name') or '')
        if not node_online(live): return 'offline'
        if not (nodes_saved().get(nid) or {}).get('approved'): return 'not approved'
        if nid in PIC_NODE: return 'busy with %s' % (PIC_NODE[nid].get('name') or 'a picture job')
        if (b.get('hw') or {}).get('on_battery') and not b.get('work_on_battery'): return 'on battery'
        r = next((x for x in b.get('roles', []) if x.get('engine') == 'comfyui'), None)
        if not r: return 'no pictures role'
        if r.get('state') not in ('ready', 'standby'): return 'pictures role is "%s"' % r.get('state')
        if 'draw_picture' not in b.get('actions', []): return 'Neuron cannot draw'
        if (b.get('pic') or {}).get('job'): return 'drawing (%s)' % (b.get('pic') or {}).get('job')
        if pic_hot(b): return 'too hot (%s C)' % pic_hot(b)
        if pic_resting(nid, b): return 'resting between jobs (cool-down rule)'
        try:
            if nm.upper() in tt_busy_pcs(): return 'in tag team (the chat model has its cards)'
        except NameError: pass
        return ''
    except Exception as e: return 'unknown (%s)' % e


S3D_READY = {'t': 0.0, 'r': None, 'told': False}


def s3d_readiness():
    """is the engine ready to be the default for new assets? Compares the automatic review (claude_review.json: score 1-10,
    verdict keep / redo) of engine-made assets with Hunyuan-made ones. Ready when at least 5 engine assets were reviewed,
    at least 4 in 5 got "keep", and their average score beats Hunyuan's by half a point or more. Worked out every 10 min."""
    now_ = time.time()
    if S3D_READY['r'] is not None and now_ - S3D_READY['t'] < 600: return S3D_READY['r']
    eng, hun = [], []
    sd = J(QUEUE, 'State')
    try: dirs = [e.path for e in os.scandir(sd) if e.is_dir()]
    except OSError: dirs = []
    for d in dirs:
        rv = J(d, 'claude_review.json')
        if not os.path.isfile(rv) or not os.path.isfile(J(d, 'build.done')): continue
        r = load_json(rv, {}) or {}
        try: sc = float(r.get('score'))
        except (TypeError, ValueError): continue
        keep = str(r.get('verdict') or '').lower().startswith('keep')
        (eng if os.path.isfile(J(d, 'engine.used')) else hun).append((sc, keep, os.path.basename(d)))
    avg = lambda L: round(sum(x[0] for x in L) / len(L), 1) if L else None
    out = {'engine_n': len(eng), 'engine_avg': avg(eng), 'engine_keep': sum(1 for x in eng if x[1]),
           'hunyuan_n': len(hun), 'hunyuan_avg': avg(hun), 'hunyuan_keep': sum(1 for x in hun if x[1]),
           'engine_assets': sorted(x[2] for x in eng)[:40]}
    ready = (len(eng) >= 5 and out['engine_keep'] >= 0.8 * len(eng) and out['hunyuan_avg'] is not None
             and out['engine_avg'] >= out['hunyuan_avg'] + 0.5)
    out['ready'] = bool(ready) and not CFG['s3d'].get('default')
    out['need'] = '' if ready else ('%d more engine-made asset%s with a review' % (5 - len(eng), '' if 5 - len(eng) == 1 else 's') if len(eng) < 5
                                    else 'at least 4 in 5 "keep" (now %d of %d)' % (out['engine_keep'], len(eng)) if out['engine_keep'] < 0.8 * len(eng)
                                    else 'an average half a point over Hunyuan (%.1f vs %.1f)' % (out['engine_avg'], out['hunyuan_avg'] or 0))
    if out['ready'] and not S3D_READY['told']:
        S3D_READY['told'] = True
        plog('3D engines: TIME TO SWITCH - engine-made assets now score %.1f on average (%d of %d "keep") against Hunyuan\'s %.1f; '
             'make Pixal3D the default on the Asset queue page, card "3D engines"' % (out['engine_avg'], out['engine_keep'], len(eng), out['hunyuan_avg']))
        try:
            with open(J(QUEUE, 'Tries3D', 'READY-TO-SWITCH.txt'), 'w', encoding='utf-8') as f:
                f.write('%s  engine avg %.1f (%d of %d keep) vs Hunyuan %.1f. Set Pixal3D as the default for new assets: Asset queue page, card "3D engines".\n'
                        % (now(), out['engine_avg'], out['engine_keep'], len(eng), out['hunyuan_avg']))
        except OSError: pass
    S3D_READY.update(t=now_, r=out)
    return out


def s3d_state():
    jobs = []
    sd = J(QUEUE, 'State')
    for nm in (os.listdir(sd) if os.path.isdir(sd) else []):
        d = J(sd, nm)
        if not os.path.isfile(J(d, 'engine.txt')): continue
        used = ''
        try:
            with open(J(d, 'engine.used'), encoding='utf-8') as f: used = f.read().strip()
        except OSError: pass
        jobs.append({'name': nm, 'engine': s3d_engine(d) or 'hunyuan (fell back)', 'made': used, 'shape': os.path.isfile(J(d, 'raw.glb')), 'built': os.path.isfile(J(d, 'build.done'))})
    pcs = []
    with NODE_LOCK:
        for nid, live in NODES.items():
            tags = s3d_node_tags(live)
            b = (live or {}).get('beat') or {}
            if tags or ver_tuple(b.get('neuron')) < (2, 9, 6):
                pcs.append({'pc': b.get('name') or nid[:8], 'neuron': b.get('neuron'), 'online': node_online(live), 'engines': sorted(tags), 'free': not s3d_why_busy(nid, live), 'why_not': s3d_why_busy(nid, live)})
    tries = []
    for t in sorted(os.listdir(S3D_TRY_DIR) if os.path.isdir(S3D_TRY_DIR) else [])[-12:]:
        tries.append(load_json(J(S3D_TRY_DIR, t, 'try.json'), {'tag': t}))
    try: ready = s3d_readiness()
    except Exception as e: ready = {'error': str(e)[:200]}
    return {'settings': CFG['s3d'], 'pcs': pcs, 'jobs': jobs, 'tries': tries, 'done': S3D['done'], 'failed': S3D['failed'], 'last': S3D['last'], 'error': S3D['error'],
            'ready': ready}


def _s3d_runner(req):
    a = str(req.get('action') or 'state')
    if a == 'set': d, e = s3d_set(req.get('name'), req.get('engine')); return {'name': req.get('name'), 'engine': e or 'hunyuan'}
    if a == 'redo': return s3d_redo(req.get('name'), req.get('engine') or 'pixal3d')
    if a == 'rebuild': return review_asset({'name': req.get('name'), 'action': 'redo', 'what': 'build'})      # same model, current build tools
    if a == 'default':
        e = str(req.get('engine') or '').lower()
        if e not in ('', 'hunyuan') + S3D_ENGINES: raise RuntimeError('engine: pixal3d, trellis2 or "" (Hunyuan)')
        CFG['s3d']['default'] = '' if e == 'hunyuan' else e
        for k in ('faces', 'tex', 'wait_min'):
            if k in req: CFG['s3d'][k] = int(req[k])
        if 'multiview' in req: CFG['s3d']['multiview'] = bool(req['multiview'])
        if isinstance(req.get('mv_views'), list): CFG['s3d']['mv_views'] = [v for v in req['mv_views'] if v in ('front', 'back', 'left', 'right')] or ['front', 'back']
        if isinstance(req.get('trellis2_pcs'), list): CFG['s3d']['trellis2_pcs'] = [str(x) for x in req['trellis2_pcs']][:12]
        save_json(CFG_FILE, CFG)
        return {'settings': CFG['s3d']}
    if a == 'try': return s3d_try(req)
    if a == 'rig': return s3d_rig_try(req)
    if a == 'push': return s3d_push(req)
    return s3d_state()


ext_runner_tool('shape3d', _s3d_runner)
def _s3d_get(h, q):
    r = s3d_state()
    if (q.get('assets') or [''])[0] == '1':
        try: r['assets'] = sorted(n for n, v in s3d_jobs_txt().items() if not n.startswith('card_') and v['set'] != 'KC_CardArt')
        except Exception: r['assets'] = []
    return r


def _s3d_post(h, b):
    """the 3D engines card on the Asset queue page (ui\\x_shape3d.js); owner only, like the Blender card"""
    try:
        _f_bind(h, b, True)
        if not is_owner(): return {'_status': 403, 'error': 'only the owner can change this'}
    except NameError: return {'_status': 403, 'error': 'this panel has no workspace check'}
    a = str(b.get('action') or '')
    if a not in ('set', 'redo', 'rebuild', 'default'): return {'error': 'unknown action'}
    req = {k: b[k] for k in ('action', 'name', 'engine', 'multiview', 'mv_views') if k in b}
    if a == 'default' and 'engine' not in req: req['engine'] = CFG['s3d'].get('default') or ''
    r = _s3d_runner(req)
    return dict(s3d_state(), ok=True, result=r)


ext_route('GET', '/api/x/shape3d', _s3d_get)
ext_route('POST', '/api/x/shape3d', _s3d_post)
ext_route('GET', '/x/shape3d.js', lambda h, q: ('FILE', J(HERE, 'ui', 'x_shape3d.js')))
ext_page_script('/x/shape3d.js')
ext_busy_check(lambda: ['3D engine test %s' % t for t in S3D['tries']])
