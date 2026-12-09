# 89v_mvpaint.py - MULTI-VIEW PAINTING (Nov 20, Claude)
# The old paint step (h3d_pbr project=/back=) painted the concept picture from the front and back only (10-28% of the surface
# each) and coloured the rest from the engine's blurry texture: smeared sides, stretched bands. This paints the model from SIX
# views that MV-Adapter (ig2mv, SDXL) draws over the model's own shape, so the views line up with the mesh and each other:
#   1. here (Dell, Blender, CPU): Tools\mvpaint\h3d_mvmaps.py renders the 6 position + normal maps of <state>\clean.glb
#   2. a GPU PC (default: site.json cluster.paint_pc, here the AM5's RTX 5060 = card 0, D:\MVAdapter; Nov 26: the auto-paint also uses the MSI GE76's 3060,
#      see mv_painters; the 2060 SUPER, card 1, is Turing - no fast
#      bf16, ~100 s a step against 11 s on the 5060, Nov 23 - so it is not a paint card): downloads a pack (maps + cut.png + mvpaint_run.py) from
#      the node door, draws the 6 views, posts them back
#   3. here: Tools\mvpaint\h3d_mvbake.py paints the views onto the model's texture -> <work>\out\<name>_mv.glb/.fbx/_albedo.png
#      plus 4 preview renders, copied to Claude-Tasks\out\mvpaint_<name>\ for checking.
# Runner: {"tool":"mvpaint","name":"amphora_standing_v2"} (optional "node", "gpu", "steps", "seed", "text", "offload", "guidance",
#   "install": true = put it into Assets\<set>\<name> + remake the rig, "reuse": "<name>_<time>" = paint views drawn before) - runs in the
# background; {"tool":"mvpaint","action":"state"} shows how the jobs went. Nothing in the asset folders is replaced yet
# (that is "install", once the results are judged).
MV_DIR = J(ROOT, 'Transfers', 'mvpaint')
MV = {'lock': threading.Lock(), 'jobs': {}}
MV_TOOLS = J(TOOLS, 'mvpaint')


def mv_say(rec, m):
    rec['log'].append('%s  %s' % (now(), m)); plog('mvpaint %s: %s' % (rec['name'], m))


def mv_blender(script, args, timeout=3600):
    b = find_blender()
    if not b: raise RuntimeError('Blender was not found on this PC.')
    code, out = run_logged([b, '-b', '--factory-startup', '--python-exit-code', '1', '--python', J(MV_TOOLS, script), '--'] + args, MV_TOOLS, timeout)
    lines = [l for l in out.splitlines() if l.startswith('h3d_') or 'Error' in l or 'Traceback' in l]
    if code != 0: raise RuntimeError('%s failed: %s' % (script, ' | '.join(lines[-6:]) or out[-600:]))
    return lines


MV_NODE_PS = r'''
$ErrorActionPreference = 'Stop'; $ProgressPreference = 'SilentlyContinue'
$root = 'D:\MVAdapter'; $job = Join-Path $root 'jobs\__TOKEN__'
if (Test-Path $job) { Remove-Item $job -Recurse -Force }
New-Item -ItemType Directory -Force -Path $job | Out-Null
Invoke-WebRequest -Uri '__URL__/neuron/g/mvpack?t=__TOKEN__' -OutFile "$job\pack.zip" -UseBasicParsing -TimeoutSec 300
Expand-Archive -Path "$job\pack.zip" -DestinationPath $job -Force; Remove-Item "$job\pack.zip" -Force
Copy-Item "$job\mvpaint_run.py" "$root\mvpaint_run.py" -Force
# the 30B chat model in LM Studio sits on both cards: let it go (it loads again on its next request)
# (Continue first: lms writes "No models are currently loaded" to stderr, which 'Stop' turns into a fatal error)
$ErrorActionPreference = 'Continue'
$lms = Join-Path $env:USERPROFILE '.lmstudio\bin\lms.exe'
if ((Test-Path $lms) -and $__UNLOAD__) { $ps = (& $lms ps 2>&1 | Out-String); if ($ps -match '(?i)identifier') { & $lms unload --all 2>&1 | Out-Null; 'LM Studio unloaded' } }
# a job the panel doesn't know about (sent before a restart, the picture ComfyUI) can still be on the card: wait for it
# (Nov 26: 6000 MB, or the card's size less 900 MB on a smaller card - the MSI's 6 GB 3060 never has 6000 MB free; its paint peaks at 5.2 GB)
$smi = 'nvidia-smi'; $need = 6000
for ($i = 0; $i -lt 120; $i++) {
  $q = (& $smi --id=__GPU__ --query-gpu=memory.used,memory.total --format=csv,noheader,nounits 2>$null) -split ','
  if ($q.Count -ge 2) { $need = [Math]::Min(6000, [int]$q[1] - 900) }
  if ($q.Count -ge 2 -and ([int]$q[1] - [int]$q[0]) -ge $need) { break }
  if ($i -eq 0) { "card __GPU__ busy ($($q[0].Trim()) MB used): waiting for $need MB free" }
  Start-Sleep 15
}
$env:HF_HUB_OFFLINE = '1'; $env:PYTHONUNBUFFERED = '1'; $env:CUDA_DEVICE_ORDER = 'PCI_BUS_ID'     # --gpu N = nvidia-smi's card N
& "$root\venv\Scripts\python.exe" "$root\mvpaint_run.py" $job --gpu __GPU__ --steps __STEPS__ --seed __SEED__ --offload __OFFLOAD__ --guidance __GUID__ __TEXT__ 2>&1 | % { "$_" } | Select-String -Pattern 'mvpaint:|Error|error|Traceback|out of memory' | Select -Last 16 | % { $_.Line }
$ok = Test-Path "$job\view_5.png"
$zip = "$job\views.zip"
if ($ok) { Compress-Archive -Path "$job\view_*.png", "$job\views.jpg", "$job\ref_in.png" -DestinationPath $zip -Force }
for ($i = 0; $i -lt 5; $i++) {
  try {
    if ($ok) { Invoke-WebRequest -Uri "__URL__/neuron/g/mvres?t=__TOKEN__&ok=1" -Method Post -InFile $zip -ContentType 'application/zip' -UseBasicParsing -TimeoutSec 600 -Headers @{ 'X-MV-Token' = '__TOKEN__' } | Out-Null }
    else { Invoke-WebRequest -Uri "__URL__/neuron/g/mvres?t=__TOKEN__&ok=0" -Method Post -Body 'x' -UseBasicParsing -TimeoutSec 60 -Headers @{ 'X-MV-Token' = '__TOKEN__' } | Out-Null }
    'sent'; break
  } catch { Start-Sleep 10 }
}
Remove-Item $job -Recurse -Force -EA SilentlyContinue
'''


def mv_mask_fits(d):
    """Nov 27 (KC chat request 5): BiRefNet's own mask of the cut-out (white = object) belongs to cut.png only when it is not
    older than it (a re-cut makes a new mask; an old mask beside a new hand-made cut.png would cut the wrong shape)."""
    c, m = J(d, 'cut.png'), J(d, 'cut_mask.png')
    try: return os.path.isfile(c) and os.path.isfile(m) and os.path.getmtime(m) >= os.path.getmtime(c) - 2
    except OSError: return False


def mv_install(rec, work):
    r"""Nov 20 b: put the 6-view paint into the finished asset: repaint <name>_textured and <name>_game (glb/fbx/_albedo) from the
    views, then remake the creature rig from the repainted _textured (the rig is built from it). Old files go to old\<time>.
    A model that doesn't line up with the views (less than 60% painted) is left alone."""
    name = rec['name']
    hits = glob.glob(J(ROOT, 'Assets', '*', name, name + '_textured.glb')) or glob.glob(J(ROOT, 'Assets', '*', name, name + '_game.glb'))
    if not hits: raise RuntimeError('install: no Assets\\*\\%s\\%s_textured.glb or _game.glb' % (name, name))
    dest = os.path.dirname(hits[0]); old = J(dest, 'old', time.strftime('%Y%m%d-%H%M%S') + '-before-mvpaint'); os.makedirs(old, exist_ok=True)
    done = []; baked = []
    # Nov 20 c: bake every version first and swap them in only if all pass (the campfire got a new _textured and kept its old
    # _game when the game mesh failed). The check is against the first bake of the same shape (rec ref_pct): a bowl full of
    # stones can't be 60% seen by any camera, and a lower share there is the shape, not a paint that doesn't line up.
    ref = rec.get('ref_pct') or 0
    need = 60 if not ref else min(60, max(30, int(ref * 0.75)))
    for kind in ('textured', 'game'):
        src = J(dest, '%s_%s.glb' % (name, kind))
        if not os.path.isfile(src): continue
        tmp = J(work, 'inst_' + kind); os.makedirs(tmp, exist_ok=True)
        lines = mv_blender('h3d_mvbake.py', [src, work, J(tmp, '%s_%s.glb' % (name, kind)), str(rec.get('sharp', 6))])
        m = re.search(r'(\d+)% of the surface painted', ' '.join(lines)); pct = int(m.group(1)) if m else 0
        if pct < need: raise RuntimeError('install: %s only %d%% painted (needs %d%%, the shape itself %d%%) - it does not line up with the views, nothing replaced' % (kind, pct, need, ref))
        baked.append((kind, tmp, pct, any('UVS CHANGED' in l or 'new UVs' in l for l in lines)))
    for kind, tmp, pct, reuv in baked:
        if reuv:   # Nov 22: the bake gave the model new UVs - the old normal / mask / ORM maps no longer fit, Unity must not hook them up
            for ext in ('_normal.png', '_mask.png', '_orm.png'):
                f = J(dest, '%s_%s%s' % (name, kind, ext))
                if os.path.isfile(f): shutil.move(f, J(old, os.path.basename(f)))
        for ext in ('.glb', '.fbx', '_albedo.png'):
            f = J(dest, '%s_%s%s' % (name, kind, ext)); n = J(tmp, '%s_%s%s' % (name, kind, ext))
            if os.path.isfile(f): shutil.copy2(f, J(old, os.path.basename(f)))
            if os.path.isfile(n): shutil.copyfile(n, f)
        done.append('%s %d%%' % (kind, pct)); mv_say(rec, 'installed the new paint on %s_%s (%d%% of it painted from the views)' % (name, kind, pct))
    rig = J(dest, name + '_rigged.glb')
    if os.path.isfile(rig):
        hm = re.search(r'height ([\d.]+) m', open(J(dest, 'info.txt'), encoding='utf-8', errors='replace').read()) if os.path.isfile(J(dest, 'info.txt')) else None
        h = hm.group(1) if hm else '1.0'
        for ext in ('.glb', '.fbx'):
            if os.path.isfile(J(dest, name + '_rigged' + ext)): shutil.copy2(J(dest, name + '_rigged' + ext), J(old, name + '_rigged' + ext))
        b = find_blender(); code = 1
        for scr in ('h3d_rig_limbs.py', 'h3d_rig_creature.py'):
            code, _ = run_logged([b, '-b', '--factory-startup', '--python-exit-code', '1', '--python', J(TOOLS, scr), '--',
                                  J(dest, name + '_textured.glb'), J(dest, name + '_rigged'), h], TOOLS, 1800)
            if code == 0: done.append('rig remade (%s)' % scr); break
        if code != 0:
            for ext in ('.glb', '.fbx'):
                if os.path.isfile(J(old, name + '_rigged' + ext)): shutil.copyfile(J(old, name + '_rigged' + ext), J(dest, name + '_rigged' + ext))
            done.append('rig FAILED - old rig put back')
        mv_say(rec, done[-1])
    rec['installed'] = dest; return done


def mv_run(rec):
    name = rec['name']; d = J(QUEUE, 'State', name); work = rec['work']
    if rec.get('reuse'):                          # views already drawn earlier: just paint them on (and install)
        try:
            rec['state'] = 'painting the earlier views onto the model'; mv_say(rec, rec['state'] + ' (%s)' % work)
            if rec.get('install'): mv_say(rec, 'install: ' + ', '.join(mv_install(rec, work))); mv_mark(name, True)
            rec['state'] = 'done'
        except Exception as e:
            rec['state'] = 'failed'; rec['error'] = str(e)[:400]; mv_say(rec, 'failed: %s' % e)
        return
    try:
        model = J(d, 'clean.glb')
        if not os.path.isfile(model): raise RuntimeError('no clean.glb in Queue\\State\\%s (build it first)' % name)
        if not os.path.isfile(J(d, 'cut.png')): raise RuntimeError('no cut.png in Queue\\State\\%s' % name)
        os.makedirs(work, exist_ok=True)
        rec['state'] = 'rendering the 6 shape maps (Blender)'; mv_say(rec, rec['state'])
        for l in mv_blender('h3d_mvmaps.py', [model, work, str(rec['res'])]): mv_say(rec, l)
        pack = J(work, 'pack.zip')
        with zipfile.ZipFile(pack, 'w', zipfile.ZIP_DEFLATED) as z:
            z.write(J(work, 'control.npy'), 'control.npy'); z.write(J(d, 'cut.png'), 'ref.png'); z.write(J(MV_TOOLS, 'mvpaint_run.py'), 'mvpaint_run.py')
            if mv_mask_fits(d): z.write(J(d, 'cut_mask.png'), 'ref_mask.png')   # Nov 27: the cut-out's own mask as the ref's edge
            if os.path.isfile(J(MV_TOOLS, 'check_concept.py')): z.write(J(MV_TOOLS, 'check_concept.py'), 'check_concept.py')   # Dec 3: 2D-ink-art warning, imported by mvpaint_run.py
        rec['pack'] = pack
        nid, live = node_find(rec['node'])
        ip = live.get('ip') or ''
        rec['nid'] = nid; rec['ip'] = ip
        url = 'http://%s:%d' % (_bh_my_ip(ip), PORT + 1)
        text = ('--text "%s"' % rec['text'].replace('"', "'")) if rec.get('text') else ''
        ps = (MV_NODE_PS.replace('__TOKEN__', rec['token']).replace('__URL__', url).replace('__GPU__', str(int(rec['gpu']))).replace('__UNLOAD__', 'true' if card_unloads_chat(rec['node'], rec['gpu']) else 'false')
              .replace('__STEPS__', str(int(rec['steps']))).replace('__OFFLOAD__', rec['offload']).replace('__GUID__', '%g' % rec['guidance']).replace('__SEED__', str(int(rec['seed']))).replace('__TEXT__', text))
        # hold the card it paints on (Nov 24: that card only - a paint on card 1 used to hold card 0 and left the 5060 idle)
        rec['state'] = 'waiting for %s card %d to be free' % (rec['node'], rec['gpu']); mv_say(rec, rec['state']); tw = time.time()
        while True:
            if card_hold(nid, rec['gpu'], {'job': 'mvpaint-' + rec['token'], 'name': 'mvpaint_' + name, 'node': rec['node'], 'at': time.time(), 'edit': True, 'mv': True}):
                rec['held'] = nid; break
            if time.time() - tw > 3600: raise RuntimeError('%s stayed busy for an hour' % rec['node'])
            time.sleep(20)
        rec['state'] = 'drawing the 6 views on %s' % rec['node']; mv_say(rec, rec['state']); t0 = time.time()
        r = node_run(rec['node'], ps, 3000, 3100)
        for l in str(r.get('out') or '').splitlines():
            if l.strip(): mv_say(rec, '  ' + l.strip()[:200])
        if r.get('pending'): raise RuntimeError('no answer from %s in 50 minutes' % rec['node'])
        if not rec.get('views_ok'): raise RuntimeError('%s did not send the views back (%s)' % (rec['node'], (r.get('error') or r.get('out') or '')[-300:]))
        mv_say(rec, 'views drawn in %d min' % round((time.time() - t0) / 60))
        rec['state'] = 'painting the views onto the model (Blender)'; mv_say(rec, rec['state'])
        out = J(work, 'out'); os.makedirs(out, exist_ok=True)
        for l in mv_blender('h3d_mvbake.py', [model, work, J(out, name + '_mv.glb'), str(rec.get('sharp', 6)), J(work, 'prev')]):
            mv_say(rec, l)
            m = re.search(r'(\d+)% of the surface painted', l)
            if m: rec['ref_pct'] = int(m.group(1))
        chk = J(ROOT, 'Claude-Tasks', 'out', 'mvpaint_' + name); os.makedirs(chk, exist_ok=True)
        for f in glob.glob(J(work, 'prev', '*.png')) + [J(work, 'views.jpg'), J(work, 'ref_in.png'), J(out, name + '_mv_albedo.png')]:
            if os.path.isfile(f): shutil.copyfile(f, J(chk, os.path.basename(f)))
        if rec.get('install'):
            rec['state'] = 'installing into the asset folder'; mv_say(rec, 'install: ' + ', '.join(mv_install(rec, work)))
            mv_mark(name, True)
        rec['state'] = 'done'; rec['out'] = out; mv_say(rec, 'done - results in %s, check pictures in %s' % (out, chk))
    except Exception as e:
        rec['state'] = 'failed'; rec['error'] = str(e)[:400]; mv_say(rec, 'failed: %s' % e)
        if rec.get('install'): mv_mark(name, False)
    finally:
        if rec.get('held'):
            card_release(rec['held'], rec['gpu'], 'mvpaint-' + rec['token'])
        try: os.remove(rec.get('pack') or '')
        except OSError: pass


def _mv_rec(h):
    q = urllib.parse.parse_qs(h.path.partition('?')[2]); token = (q.get('t') or [''])[0][:40]
    with MV['lock']: rec = MV['jobs'].get(token)
    if not rec: raise PermissionError('no such paint job')
    if h.client_address[0] != rec.get('ip'): raise PermissionError('not your paint job')
    return token, rec, q


def _r_mvpack(h):
    try: token, rec, q = _mv_rec(h)
    except PermissionError as e: return h.send(403, {'error': str(e)})
    p = rec.get('pack')
    if not p or not os.path.isfile(p): return h.send(404, {'error': 'no pack'})
    n = os.path.getsize(p)
    h.send_response(200); h.send_header('Content-Type', 'application/zip'); h.send_header('Content-Length', str(n)); h.send_header('Cache-Control', 'no-store'); h.end_headers()
    with open(p, 'rb') as f: shutil.copyfileobj(f, h.wfile, 1048576)


def _r_mvres(h):
    try: token, rec, q = _mv_rec(h)
    except PermissionError as e: return h.send(403, {'error': str(e)})
    if h.headers.get('X-MV-Token') != token: return h.send(403, {'error': 'bad token'})
    n = int(h.headers.get('Content-Length') or 0)
    if n <= 0 or n > 512 * 1048576: return h.send(413, {'error': 'too big'})
    data = h.rfile.read(n)
    if (q.get('ok') or ['0'])[0] == '1':
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            for m in z.namelist():
                b = os.path.basename(m)
                if re.fullmatch(r'view_[0-5]\.png|views\.jpg|ref_in\.png', b): open(J(rec['work'], b), 'wb').write(z.read(m))
        rec['views_ok'] = os.path.isfile(J(rec['work'], 'view_5.png'))
    return h.send(200, {'ok': True})


ext_door_route('GET', '/neuron/g/mvpack', _r_mvpack)
ext_door_route('POST', '/neuron/g/mvres', _r_mvres)


# ---- Nov 20 b: AUTO - every creature and prop whose build finishes gets the 6-view paint (one at a time), then a fresh Claude review
# Any asset with <name>_textured.glb or <name>_game.glb and no _organic.glb (people keep their own humanoid rig and paint).
# The creature rig is remade only when the asset has one. Only builds finished after the switch was first turned on (CFG mvpaint.since), so
# the old library isn't repainted in one go - {"tool":"mvpaint","action":"backfill","names":[...]} does chosen ones.
# State\<name>\mv.done = painted (a rebuild newer than it gets painted again); mv.fails = failures (2 = given up).
# Off: {"tool":"mvpaint","action":"auto","on":false}.
# On for new builds only: {"tool":"mvpaint","action":"auto","on":true,"from_now":true} (sets mvpaint.since to now).
def mv_mark(name, ok):
    d = J(QUEUE, 'State', name)
    try:
        if ok:
            with open(J(d, 'mv.done'), 'w') as f: f.write(now())
            if os.path.isfile(J(d, 'mv.fails')): os.remove(J(d, 'mv.fails'))
            # the review looked at the old paint: let the review loop look again
            dest = (glob.glob(J(ROOT, 'Assets', '*', name)) or [''])[0]
            for fn in ('claude_review.json', 'claude_review.tries', 'claude_review.failed', 'needs_review.txt'):
                for base in (d, dest):
                    if base and os.path.isfile(J(base, fn)): os.remove(J(base, fn))
        else:
            n = 0
            try: n = int(open(J(d, 'mv.fails')).read().strip() or 0)
            except (OSError, ValueError): n = 0
            with open(J(d, 'mv.fails'), 'w') as f: f.write(str(n + 1))
    except OSError as e: plog('mvpaint %s: could not mark it (%s)' % (name, e))


def _mv_busy():
    with MV['lock']: return [r for r in MV['jobs'].values() if r.get('state') not in ('done', 'failed')]


def _mv_candidate(nm, since):
    d = J(QUEUE, 'State', nm); bd = J(d, 'build.done')
    if not os.path.isfile(bd) or os.path.exists(J(d, 'build.claim')): return False
    tb = os.path.getmtime(bd)
    if tb < since or time.time() - tb < 120: return False
    if os.path.isfile(J(d, 'mv.done')) and os.path.getmtime(J(d, 'mv.done')) >= tb: return False
    try:
        if int(open(J(d, 'mv.fails')).read().strip() or 0) >= 2: return False
    except (OSError, ValueError): pass
    if not (os.path.isfile(J(d, 'clean.glb')) and os.path.isfile(J(d, 'cut.png'))): return False
    # Nov 20 b: creatures AND props (anything with a game model); people (_organic) keep their own humanoid paint and rig
    hits = glob.glob(J(ROOT, 'Assets', '*', nm, nm + '_textured.glb')) or glob.glob(J(ROOT, 'Assets', '*', nm, nm + '_game.glb'))
    if not hits: return False
    dest = os.path.dirname(hits[0])
    return not os.path.isfile(J(dest, nm + '_organic.glb'))


def mv_start(name, install=True, auto=False, **kw):
    token = secrets.token_hex(12)
    rec = {'name': name, 'token': token, 'node': kw.get('node') or mv_default_pc(), 'gpu': card_for(kw.get('node') or mv_default_pc(), 'paint'), 'offload': 'sequential', 'guidance': 3.0,
           'steps': 30, 'seed': 42, 'res': 640, 'sharp': 6, 'install': install, 'auto': auto, 'text': '', 'state': 'starting', 'log': [],
           'error': '', 'work': J(MV_DIR, name + '_' + time.strftime('%H%M%S')), 'started': now()}
    with MV['lock']: MV['jobs'][token] = rec
    _bh_thread(mv_run, rec); return rec


# Nov 26 (two painters): CFG mvpaint.painters lists the PCs that paint, best first (default: the AM5's RTX 5060, then the MSI
# GE76's RTX 3060 Laptop 6 GB - 7.0 min for the views against 5.4 on the 5060, Nov 24). Every painter that is online, not on
# battery, not painting already and whose paint card (card_jobs "paint", else card 0) nobody holds gets the next asset, so two
# assets paint at once. A painter's card is held for the whole paint (card_hold), so pictures / shapes skip it meanwhile.
# repo split (Nov 27): this cluster's paint PCs live in site.json (cluster.paint_pcs / cluster.paint_pc), not in the code
MV_PAINTERS = ()
def mv_default_pc():
    return str(site('cluster.paint_pc', '') or (mv_painters() or [''])[0])


def mv_painters():
    v = CFG.get('mvpaint', {}).get('painters')
    if not (isinstance(v, list) and v): v = site('cluster.paint_pcs', None) or list(MV_PAINTERS)
    return [str(x).upper() for x in v] if isinstance(v, list) else []


def mv_free_painters():
    """painters that can take a paint job right now, in the painters order"""
    busy = {str(r.get('node') or '').upper() for r in _mv_busy()}
    out = []
    for pc in mv_painters():
        if pc in busy: continue
        try: nid, live = node_find(pc)
        except Exception: continue
        if not node_online(live): continue
        b = live.get('beat') or {}
        if (b.get('hw') or {}).get('on_battery') and not b.get('work_on_battery'): continue
        if card_held(nid, card_for(pc, 'paint')): continue
        out.append(pc)
    return out


def mv_auto_loop():
    time.sleep(120)
    while True:
        try:
            c = CFG.setdefault('mvpaint', {})
            if c.get('auto', True):
                if not c.get('since'): c['since'] = time.time(); save_json(CFG_FILE, CFG)
                # only painters that are online get work (else every job would count a failure)
                for pc in mv_free_painters():
                    taken = {r['name'] for r in _mv_busy()}
                    todo = list(MV.setdefault('backfill', []))
                    pick = None
                    while todo and not pick:
                        n = todo.pop(0); MV['backfill'] = todo
                        if n not in taken and os.path.isfile(J(QUEUE, 'State', n, 'clean.glb')): pick = n
                    if not pick:
                        for nm in sorted(os.listdir(J(QUEUE, 'State'))):
                            if nm not in taken and _mv_candidate(nm, float(c['since'])): pick = nm; break
                    if not pick: break
                    plog('mvpaint: %s - painting it from 6 views on %s and installing it (auto)' % (pick, pc))
                    mv_start(pick, install=True, auto=True, node=pc)
        except Exception as e: plog('mvpaint auto: %s' % e)
        time.sleep(60)


ext_background(mv_auto_loop)
ext_busy_check(lambda: ['6-view painting of %s' % r['name'] for r in _mv_busy()])


def _mv_runner(req):
    a = str(req.get('action') or 'run')
    if a == 'painters':                           # Nov 26: {"tool":"mvpaint","action":"painters","pcs":["PC-NAME-1","PC-NAME-2"]}
        if 'pcs' in req:
            pcs = [re.sub(r'[^A-Za-z0-9_-]', '', str(x)).upper() for x in (req.get('pcs') or [])][:8]
            c = CFG.setdefault('mvpaint', {})
            if pcs: c['painters'] = pcs
            else: c.pop('painters', None)            # [] = back to the default list
            save_json(CFG_FILE, CFG)
        return {'painters': mv_painters(), 'free_now': mv_free_painters()}
    if a == 'state':
        with MV['lock']: return {'auto': CFG.get('mvpaint', {}), 'painters': mv_painters(), 'backfill': MV.get('backfill', []),
                                 'jobs': [{k: v for k, v in r.items() if k not in ('pack',)} for r in MV['jobs'].values()][-10:]}
    if a == 'auto':
        c = CFG.setdefault('mvpaint', {}); c['auto'] = bool(req.get('on', True))
        if req.get('from_now'): c['since'] = time.time()   # Nov 23 (code chat): only builds finished from now on, not every build since the first switch-on
        save_json(CFG_FILE, CFG)
        return {'auto': CFG['mvpaint']}
    if a == 'backfill':
        names = [re.sub(r'[^A-Za-z0-9_-]', '', str(n)) for n in (req.get('names') or [])][:200]
        MV['backfill'] = [n for n in names if n]; return {'backfill': MV['backfill'], 'note': 'painted one at a time while auto is on'}
    name = re.sub(r'[^A-Za-z0-9_-]', '', str(req.get('name') or ''))
    if not name: raise RuntimeError('No asset name.')
    token = secrets.token_hex(12)
    rec = {'name': name, 'token': token, 'node': str(req.get('node') or mv_default_pc()), 'gpu': int(req['gpu']) if req.get('gpu') is not None else card_for(str(req.get('node') or mv_default_pc()), 'paint'), 'offload': str(req.get('offload') or 'sequential'), 'guidance': float(req.get('guidance') or 3.0),
           'steps': int(req.get('steps') or 30), 'seed': int(req.get('seed') or 42), 'res': int(req.get('res') or 640),        # 640 + guidance 3 fits the 5060's 8 GB (768 + CFG does not)
           'sharp': float(req.get('sharp') or 6), 'install': bool(req.get('install')), 'text': str(req.get('text') or ''), 'state': 'starting', 'log': [], 'error': '',
           'work': J(MV_DIR, name + '_' + time.strftime('%H%M%S')), 'started': now()}
    if rec['offload'] not in ('none', 'model', 'sequential'): raise RuntimeError('offload must be none, model or sequential')
    if req.get('reuse'):                          # a work folder from an earlier run (Transfers\mvpaint\<name>_<time>)
        w = J(MV_DIR, re.sub(r'[^A-Za-z0-9_-]', '', str(req['reuse'])))
        if not all(os.path.isfile(J(w, f)) for f in ('view_5.png', 'control.npy', 'norm.json')): raise RuntimeError('reuse: no finished views in %s' % w)
        rec.update(work=w, reuse=True)
    with MV['lock']: MV['jobs'][token] = rec
    _bh_thread(mv_run, rec)
    return {'started': name, 'token': token, 'note': 'running in the background; {"tool":"mvpaint","action":"state"} to follow it'}


ext_runner_tool('mvpaint', _mv_runner)
RUNNER_READ_ONLY['mvpaint'] = lambda r: str(r.get('action') or 'run') == 'state' or (r.get('action') == 'painters' and 'pcs' not in r)


# ---- Nov 22: "6-view painting" card on the Asset queue page (ui\x_mvpaint.js) - read-only progress of the paint jobs:
# auto on/off, what the backfill still has to do, every job of this panel run (newest first) with its state, last log lines,
# time spent and the 4 check renders. The pictures come from Claude-Tasks\out\mvpaint_<name>.
MV_PICS = ('mv_0.png', 'mv_1.png', 'mv_2.png', 'mv_3.png', 'views.jpg')


def _mv_checkdir(name): return J(ROOT, 'Claude-Tasks', 'out', 'mvpaint_' + name)


def _mv_get(h, q):
    with MV['lock']:
        recs = list(MV['jobs'].values())
        todo = list(MV.get('backfill') or [])
    out = []
    for r in reversed(recs[-30:]):
        d = _mv_checkdir(r['name']); pics = []
        for f in MV_PICS:
            p = J(d, f)
            if os.path.isfile(p): pics.append({'f': f, 't': int(os.path.getmtime(p))})
        st = r.get('state') or ''
        out.append({'name': r['name'], 'state': st, 'error': r.get('error') or '', 'started': r.get('started') or '',
                    'install': bool(r.get('install')), 'auto': bool(r.get('auto')), 'node': r.get('node') or '',
                    'v2': bool(str(r.get('text') or '').lower().startswith('v2')), 'log': (r.get('log') or [])[-5:], 'pics': pics,
                    'live': st not in ('done', 'failed')})
    try: v2 = json.load(open(J(MV_TOOLS, 'mv_v2.json')))
    except Exception: v2 = {}
    return {'auto': bool(CFG.get('mvpaint', {}).get('auto', True)), 'backfill': todo, 'jobs': out,
            'v2fill': 'all assets' if v2.get('all') else ('%d test assets' % len(v2.get('names') or []) if v2.get('names') else 'off')}


def _mv_pic(h, q):
    n = re.sub(r'[^A-Za-z0-9_-]', '', (q.get('n') or [''])[0]); f = (q.get('f') or [''])[0]
    if not n or f not in MV_PICS: return {'_status': 404, 'error': 'no such picture'}
    p = J(_mv_checkdir(n), f)
    if not os.path.isfile(p): return {'_status': 404, 'error': 'no such picture'}
    return ('FILE', p)


ext_route('GET', '/api/x/mvpaint', _mv_get)
ext_route('GET', '/api/x/mvpaint/pic', _mv_pic)
ext_route('GET', '/x/mvpaint.js', lambda h, q: ('FILE', J(HERE, 'ui', 'x_mvpaint.js')))
ext_page_script('/x/mvpaint.js')
