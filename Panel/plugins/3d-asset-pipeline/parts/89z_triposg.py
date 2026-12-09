# 89z_triposg.py - TripoSG SHAPES FOR PROPS AND BASE ITEMS (Nov 20, Claude)
# Why: Pixal3D melted boxy props (campfire OOMed 8 times, lockers bulged, pallets merged); Hunyuan's backs are guesses. TripoSG
# (VAST/Tripo, MIT, D:\TripoSG on the AM5 media PC) gave clean, straight, right-depth shapes for the locker, campfire, pallets and
# bins in the Nov 20 test. It makes the SHAPE only - the build paints it like a Hunyuan shape and then the 6-view painter
# (89v_mvpaint.py, auto) repaints it properly. Creatures stay on Pixal3D (TripoSG carved Amphora's painted face into bumps).
#
# How: a queue job whose name starts with one of CFG triposg.prefixes (rprop_, prop_, base_, bpart_, hw_ ...) and has no
# engine.txt yet gets engine.txt = triposg when its shape job is written (auto: true). Any job can be sent by hand:
#   {"tool":"shape3d","action":"set","name":"x","engine":"triposg"}   /   {"tool":"shape3d","action":"redo","name":"x","engine":"triposg"}
# One job at a time: the PC (card 0, the same card as MV-Adapter and Pixal3D) is held in PIC_NODE like every other job, the
# Neuron downloads cut.png from the node door, runs run_triposg.py and posts the .glb back; it lands as State\<name>\raw.glb
# and Run-Queue builds it as usual. Failure -> shape.failed (Run-Queue offers it again, 3 tries); after 2 TripoSG failures the
# job is switched to the s3d default engine (Pixal3D) so it is not skipped.
# Runner: {"tool":"triposg","action":"state"} | {"tool":"triposg","action":"auto","on":false} | {"tool":"triposg","action":"set", ...CFG keys}
import secrets
CFG.setdefault('triposg', {})
for _k, _v in (('auto', True), ('prefixes', ['rprop_', 'prop_', 'base_', 'bpart_', 'hw_', 'lb_s3d_base_']), ('node', site('cluster.triposg_pc', '')),
               ('gpu', 0), ('faces', 200000), ('steps', 50), ('guidance', 7.0), ('need_mb', 6000)):
    CFG['triposg'].setdefault(_k, _v)
if 'triposg' not in S3D_ENGINES: S3D_ENGINES = S3D_ENGINES + ('triposg',)
TSG = {'lock': threading.Lock(), 'jobs': {}, 'done': 0, 'failed': 0, 'last': '', 'error': ''}

TSG_NODE_PS = r'''
$ErrorActionPreference = 'Stop'; $ProgressPreference = 'SilentlyContinue'
$root = 'D:\TripoSG'; $job = Join-Path $root 'jobs\__TOKEN__'
if (Test-Path $job) { Remove-Item $job -Recurse -Force }
New-Item -ItemType Directory -Force -Path "$job\out" | Out-Null
Invoke-WebRequest -Uri '__URL__/neuron/g/tsgpack?t=__TOKEN__' -OutFile "$job\shape.png" -UseBasicParsing -TimeoutSec 120
$ErrorActionPreference = 'Continue'
$py = @("$root\venv\Scripts\python.exe", "$root\.venv\Scripts\python.exe") | ? { Test-Path $_ } | Select -First 1
if (-not $py) { 'triposg: no venv python in D:\TripoSG' }
$lms = Join-Path $env:USERPROFILE '.lmstudio\bin\lms.exe'
if ((Test-Path $lms) -and $__UNLOAD__) { $ps = (& $lms ps 2>&1 | Out-String); if ($ps -match '(?i)identifier') { & $lms unload --all 2>&1 | Out-Null; 'LM Studio unloaded' } }
$need = __NEED__
for ($i = 0; $i -lt 120; $i++) {
  $q = (& nvidia-smi --id=__GPU__ --query-gpu=memory.used,memory.total --format=csv,noheader,nounits 2>$null) -split ','
  if ($q.Count -ge 2 -and ([int]$q[1] - [int]$q[0]) -ge $need) { break }
  if ($i -eq 0) { "card __GPU__ busy ($($q[0].Trim()) MB used): waiting for $need MB free" }
  Start-Sleep 15
}
$env:HF_HUB_OFFLINE = '1'; $env:PYTHONUNBUFFERED = '1'; $env:CUDA_DEVICE_ORDER = 'PCI_BUS_ID'; $env:CUDA_VISIBLE_DEVICES = '__GPU__'
if ($py) { & $py "$root\run_triposg.py" "$job\out" "$job\shape.png" --steps __STEPS__ --guidance __GUID__ --seed __SEED__ --faces __FACES__ 2>&1 | % { "$_" } | Select-String -Pattern 'triposg:|Error|Traceback|out of memory' | Select -Last 12 | % { $_.Line } }
$g = "$job\out\shape.glb"; $ok = Test-Path $g
for ($i = 0; $i -lt 5; $i++) {
  try {
    if ($ok) { Invoke-WebRequest -Uri "__URL__/neuron/g/tsgres?t=__TOKEN__&ok=1" -Method Post -InFile $g -ContentType 'model/gltf-binary' -UseBasicParsing -TimeoutSec 600 -Headers @{ 'X-TSG-Token' = '__TOKEN__' } | Out-Null }
    else { Invoke-WebRequest -Uri "__URL__/neuron/g/tsgres?t=__TOKEN__&ok=0" -Method Post -Body 'x' -UseBasicParsing -TimeoutSec 60 -Headers @{ 'X-TSG-Token' = '__TOKEN__' } | Out-Null }
    'sent'; break
  } catch { Start-Sleep 10 }
}
Remove-Item $job -Recurse -Force -EA SilentlyContinue
'''


def tsg_is_prop(name):
    n = str(name or '').lower()
    return not n.startswith('card_') and any(n.startswith(p) for p in (CFG['triposg'].get('prefixes') or []))


def tsg_busy():
    with TSG['lock']: return [r for r in TSG['jobs'].values() if r.get('state') not in ('done', 'failed')]


def tsg_claim_ok(rec):
    c = shape_claim_read(rec['dir']) or {}
    return c.get('job') == rec['jid']


def tsg_run(rec):
    name, d, nid = rec['name'], rec['dir'], rec['nid']
    try:
        url = 'http://%s:%d' % (_bh_my_ip(rec['ip']), PORT + 1)
        c = CFG['triposg']
        ps = (TSG_NODE_PS.replace('__TOKEN__', rec['token']).replace('__URL__', url).replace('__GPU__', str(int(rec.get('card') or 0))).replace('__UNLOAD__', 'true' if rec.get('unload', True) else 'false')
              .replace('__NEED__', str(int(c.get('need_mb') or 6000))).replace('__STEPS__', str(int(c.get('steps') or 50)))
              .replace('__GUID__', '%g' % float(c.get('guidance') or 7)).replace('__SEED__', str(int(rec['seed'])))
              .replace('__FACES__', str(int(c.get('faces') or 0))))
        rec['state'] = 'making the shape on %s' % rec['node']; t0 = time.time()
        r = node_run(rec['node'], ps, 2400, 2500)
        rec['out'] = [l.strip()[:200] for l in str(r.get('out') or '').splitlines() if l.strip()][-12:]
        if r.get('pending'): raise RuntimeError('no answer from %s in 40 minutes' % rec['node'])
        if not rec.get('glb'): raise RuntimeError('%s sent no shape back (%s)' % (rec['node'], ' | '.join(rec['out'][-4:]) or r.get('error') or '?'))
        if not tsg_claim_ok(rec): raise RuntimeError('the job was taken back while it ran (timeout or restart) - shape dropped')
        tmp = J(d, 'raw.glb.part')
        with open(tmp, 'wb') as f: f.write(rec.pop('glb'))
        s3d_glb_stamp(tmp, {'lb_engine': 'triposg', 'lb_views': ['front'], 'lb_matte': s3d_matte(name)})
        os.replace(tmp, J(d, 'raw.glb'))
        try:
            with open(J(d, 'engine.used'), 'w', encoding='utf-8') as f: f.write('triposg on %s, %s' % (rec['node'], time.strftime('%Y-%m-%d %H:%M')))
        except OSError: pass
        secs = time.time() - t0
        TSG['done'] += 1; TSG['last'] = '%s by %s in %.1f min' % (name, rec['node'], secs / 60)
        S3D['done'] += 1; S3D['last'] = '%s with triposg by %s' % (name, rec['node'])
        SHAPE_STATS['done'] += 1; PIC_LAST[nid] = time.time()
        rec['state'] = 'done'; plog('TripoSG: %s made %s in %.1f min' % (rec['node'], name, secs / 60))
    except Exception as e:
        rec['state'] = 'failed'; rec['error'] = str(e)[:300]; TSG['failed'] += 1; TSG['error'] = '%s: %s' % (name, rec['error'])
        plog('TripoSG: %s failed: %s' % (name, e))
        if tsg_claim_ok(rec) and not os.path.isfile(J(d, 'raw.glb')):
            shape_fail(d, name, '%s (triposg): %s' % (rec['node'], str(e)[:200]))
            # two TripoSG failures: hand it to the default engine (Pixal3D) instead of letting Run-Queue skip it
            if sum(1 for x in s3d_fails(d) if x.get('engine') == 'triposg') >= 2:
                alt = str(CFG['s3d'].get('default') or '')
                try:
                    if alt in S3D_ENGINES and alt != 'triposg':
                        with open(J(d, 'engine.txt'), 'w', encoding='utf-8') as f: f.write(alt)
                    else: os.remove(J(d, 'engine.txt'))
                    plog('TripoSG: %s failed twice - switched to %s' % (name, alt or 'Hunyuan'))
                except OSError: pass
    finally:
        card_release(nid, rec.get('card') or 0, rec['jid'])          # Nov 24: only the card this job holds


def tsg_card(nid, nname):
    """Nov 24: the card TripoSG uses on this PC - card_jobs "triposg", else triposg.gpu. A card the heartbeat does not show
    (dropped off) falls back to card 0. None = wait: it is the chat card and a chat is running there, or it is short of
    free memory and the job may not unload LM Studio to make room (chat pinned to another card)."""
    c = CFG['triposg']
    card = card_for(nname, 'triposg', int(c.get('gpu') or 0))
    if card <= 0: return 0
    free = card_free_mb(nid, card)
    if free is None: return 0
    if chat_card(nname) == card and NODE_BUSY.get(nid): return None
    if free < float(c.get('need_mb') or 6000) * 0.9 and not card_unloads_chat(nname, card): return None    # full, and not of a chat model it may unload
    return card


def tsg_handout():
    c = CFG['triposg']
    jobs = _shape_jobs_open_before_tsg()
    for j in jobs:                                     # new props and base items get TripoSG before the s3d default is written
        if j['engine'] or not c.get('auto', True) or not tsg_is_prop(j['name']): continue
        if os.path.exists(J(j['dir'], 'engine.txt')) or os.path.exists(J(j['dir'], 'engine.fallback')): continue
        try:
            with open(J(j['dir'], 'engine.txt'), 'w', encoding='utf-8') as f: f.write('triposg')
            j['engine'] = 'triposg'; plog('TripoSG: %s is a prop - its shape will be made with TripoSG' % j['name'])
        except OSError: pass
    todo = [j for j in jobs if j['engine'] == 'triposg']
    if not todo or tsg_busy(): return
    try: nid, live = node_find(c.get('node') or site('cluster.triposg_pc', '')); up = node_online(live)
    except Exception: nid, live, up = None, None, False
    if not up:                                         # PC off: after s3d.wait_min the job goes back to the queue (counts a try)
        wait = max(3, float(CFG['s3d'].get('wait_min') or 20)) * 60
        S3D['seen'].setdefault('triposg', S3D['boot'])
        for j in todo:
            if time.time() - os.path.getmtime(J(j['dir'], 'shapejob.json')) > wait and time.time() - S3D['seen']['triposg'] > wait:
                s3d_offline(j['dir'], j['name'], 'the TripoSG PC has been offline for %d minutes' % (wait // 60))      # Nov 22: wait, don't count
        return
    S3D['seen']['triposg'] = time.time()
    job = todo[0]; nname = (live.get('beat') or {}).get('name') or nid[:8]
    jid = 'shape-%s-%d' % (job['name'][:40], int(time.time()))
    card = tsg_card(nid, nname)
    if card is None: return                            # Nov 24: its card is short of memory or chatting: next pass
    if not card_hold(nid, card, {'job': jid, 'name': job['name'], 'node': nname, 'at': time.time(), 'shape': True}):
        return                                         # the card is busy (picture, Pixal3D, 6-view paint): next pass
    claim = {'by': 'node', 'nid': nid, 'node': nname, 't': time.time(), 'at': now(), 'engine': 'triposg', 'job': jid, 'views': ['front']}
    try:
        fd = os.open(J(job['dir'], 'shape.claim'), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        with os.fdopen(fd, 'w', encoding='utf-8') as f: f.write(json.dumps(claim))
    except FileExistsError:
        card_release(nid, card, jid)
        return
    token = secrets.token_hex(12)
    rec = {'token': token, 'jid': jid, 'name': job['name'], 'dir': job['dir'], 'nid': nid, 'node': nname, 'ip': live.get('ip') or '',
           'seed': int(job.get('seed') or 42), 'card': card, 'unload': card_unloads_chat(nname, card), 'state': 'starting', 'started': now(), 'error': ''}
    with TSG['lock']:
        TSG['jobs'][token] = rec
        for k in [k for k, v in TSG['jobs'].items() if v.get('state') in ('done', 'failed')][:-20]: TSG['jobs'].pop(k, None)
    plog('TripoSG: %s is making %s' % (nname, job['name']))
    _bh_thread(tsg_run, rec)


_shape_jobs_open_before_tsg = shape_jobs_open
def shape_jobs_open():
    jobs = _shape_jobs_open_before_tsg()
    if getattr(S3D['local'], 'no_tsg', False): return [j for j in jobs if j.get('engine') != 'triposg']
    return jobs


_s3d_handout_before_tsg = s3d_handout
def s3d_handout():
    try: tsg_handout()
    except Exception as e: TSG['error'] = str(e)[:200]; plog('TripoSG: %s' % e)
    S3D['local'].no_tsg = True                         # the Pixal3D hand-out must not see (and time out) TripoSG jobs
    try: _s3d_handout_before_tsg()
    finally: S3D['local'].no_tsg = False


# The 6-view painter grabs the card again within seconds of finishing (backfill), so a waiting TripoSG shape never saw the card
# free (21:30 Nov 20: 8 s gap, the hand-out runs every 10 s). Shapes go first: an automatic paint is put back while one waits.
_mv_start_before_tsg = mv_start
def mv_start(name, install=True, auto=False, **kw):
    if auto and CFG['triposg'].get('auto', True):
        try: wait = tsg_busy() or [j for j in _shape_jobs_open_before_tsg() if j['engine'] == 'triposg']
        except Exception: wait = []
        if wait:
            MV.setdefault('backfill', []).insert(0, name)
            if time.time() - TSG.get('said', 0) > 600:
                TSG['said'] = time.time(); plog('mvpaint: %s waits - a TripoSG shape goes first on the card' % name)
            return None
    return _mv_start_before_tsg(name, install=install, auto=auto, **kw)


# ---- node door: the cut-out down, the .glb up
def _tsg_rec(h):
    q = urllib.parse.parse_qs(h.path.partition('?')[2]); token = (q.get('t') or [''])[0][:40]
    with TSG['lock']: rec = TSG['jobs'].get(token)
    if not rec or rec.get('state') in ('done', 'failed'): raise PermissionError('no such shape job')
    if h.client_address[0] != rec.get('ip'): raise PermissionError('not your shape job')
    return token, rec, q


def _r_tsgpack(h):
    try: token, rec, q = _tsg_rec(h)
    except PermissionError as e: return h.send(403, {'error': str(e)})
    p = J(rec['dir'], 'cut.png')
    if not os.path.isfile(p): return h.send(404, {'error': 'no cut.png'})
    with open(p, 'rb') as f: data = f.read()
    h.send_response(200); h.send_header('Content-Type', 'image/png'); h.send_header('Content-Length', str(len(data))); h.send_header('Cache-Control', 'no-store'); h.end_headers()
    h.wfile.write(data)


def _r_tsgres(h):
    try: token, rec, q = _tsg_rec(h)
    except PermissionError as e: return h.send(403, {'error': str(e)})
    if h.headers.get('X-TSG-Token') != token: return h.send(403, {'error': 'bad token'})
    n = int(h.headers.get('Content-Length') or 0)
    if n <= 0 or n > 256 * 1048576: return h.send(413, {'error': 'too big'})
    data = h.rfile.read(n)
    if (q.get('ok') or ['0'])[0] == '1':
        if data[:4] != b'glTF' or len(data) < 2000: return h.send(400, {'error': 'not a .glb'})
        rec['glb'] = data
    return h.send(200, {'ok': True})


ext_door_route('GET', '/neuron/g/tsgpack', _r_tsgpack)
ext_door_route('POST', '/neuron/g/tsgres', _r_tsgres)
ext_busy_check(lambda: ['TripoSG shape of %s' % r['name'] for r in tsg_busy()])


def _tsg_runner(req):
    a = str(req.get('action') or 'state'); c = CFG['triposg']
    if a == 'auto': c['auto'] = bool(req.get('on', True)); save_json(CFG_FILE, CFG)
    elif a == 'set':
        for k in ('prefixes', 'node', 'gpu', 'faces', 'steps', 'guidance', 'need_mb'):
            if k in req: c[k] = req[k]
        save_json(CFG_FILE, CFG)
    elif a != 'state': raise RuntimeError('action: state, auto or set')
    waiting = []
    for j in _shape_jobs_open_before_tsg():
        if j['engine'] == 'triposg': waiting.append(j['name'])
    with TSG['lock']: jobs = [{k: v for k, v in r.items() if k not in ('glb', 'token')} for r in TSG['jobs'].values()]
    return {'cfg': c, 'done': TSG['done'], 'failed': TSG['failed'], 'last': TSG['last'], 'error': TSG['error'], 'waiting': waiting, 'jobs': jobs}


ext_runner_tool('triposg', _tsg_runner)
