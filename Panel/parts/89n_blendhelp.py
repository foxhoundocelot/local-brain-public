# 89n_blendhelp.py - BLENDER ON THE OTHER PCs (Nov 16, BLOCK G chat)
#
# The asset queue's build step (cleanup, game mesh, voxels, textured mesh, rigs: Tools\Build-Chain.ps1) runs on the CPU and
# was the bottleneck: one asset at a time on the Dell while the other PCs sat idle. Now:
#   - Run-Queue.ps1 writes buildjob.json for every asset ready to build and claims from the FRONT (build.claim = "local").
#   - This part hands the LAST unclaimed ones to free Neurons that have Blender (build.claim = JSON with the node and a token):
#     a signed command downloads a build pack from the node door (the Dell's own current Tools scripts + the job's files),
#     unpacks it under <drive>\LocalAI-Blender\work\ and starts Tools\Blend-Worker.ps1 in the background (below-normal priority).
#   - The worker sends the result zip back to the node door: the asset files go straight into the asset folder, clean.glb into
#     the job's state folder, then remote.built (Run-Queue finishes it: pictures, info.txt, build.done). A failure, a timeout
#     (BH_TIMEOUT_S) or the PC going offline writes build.failed instead and the Dell builds it after all.
#   - Blender: a PC that has Blender 5.x in Program Files uses it; otherwise "Install" downloads the same version as the Dell
#     (x64 or arm64) from download.blender.org into <drive>\LocalAI-Blender\ (D: when the PC has one with 20 GB free, else C:).
# A PC that is drawing a picture or a 3D shape, on battery, or busy (CPU over BH_CPU_BUSY %) gets no build.
import io, secrets
BH_DIR = J(ROOT, 'Transfers', 'blend')
BH_TIMEOUT_S = 150 * 60
BH_CPU_BUSY = 60
BH = {'lock': threading.Lock(), 'pcs': {}, 'jobs': {}, 'recent': deque(maxlen=30), 'tick': 0, 'error': ''}
BH_JOBS_FILE = J(BH_DIR, 'jobs.json')         # builds out on other PCs survive a panel restart (their results still land)
CFG.setdefault('blend_on', True)
CFG.setdefault('blend_pcs', [])          # PC names in the order they get builds; empty = every accepted Neuron
# Nov 16 (04:48, the shop laptop ran hot): per-PC heat limits, like the MSI's picture cool-down. No new build while the CPU is at
# max_temp or over (it goes again once it is down to resume), rest_s seconds of rest after each build, and Blender limited to
# `threads` threads (0 = all). Settable per PC in CFG['blend_limits'] / runner tool blendhelp action=limits.
CFG.setdefault('blend_limits', {})    # per PC, set with the runner (blendhelp action=limits); kept in panel-config.json
BH_LIMIT_DEFAULT = {'max_temp': 90, 'resume': 80, 'rest_s': 0, 'threads': 0}
BH.update(hot=set(), last_end={})


def bh_limits(pc):
    out = dict(BH_LIMIT_DEFAULT)
    out.update({k: v for k, v in ((CFG.get('blend_limits') or {}).get(str(pc).upper()) or {}).items() if k in BH_LIMIT_DEFAULT})
    return out


def bh_heat_ok(pc, hw):
    """False while this PC is too hot for another build (with hysteresis), or still resting after the last one"""
    lim = bh_limits(pc)
    try: t = float(hw.get('cpu_temp')) if hw.get('cpu_temp') is not None else None
    except (TypeError, ValueError): t = None
    if t is not None:
        if t >= lim['max_temp']: BH['hot'].add(pc)
        elif t <= lim['resume']: BH['hot'].discard(pc)
    if pc in BH['hot']: return False
    return time.time() - BH['last_end'].get(pc, 0) >= float(lim['rest_s'] or 0)


def bh_save():
    try:
        os.makedirs(BH_DIR, exist_ok=True)
        with BH['lock']: data = {t: {k: v for k, v in r.items()} for t, r in BH['jobs'].items() if r.get('state') == 'building'}
        save_json(BH_JOBS_FILE, data)
    except Exception as e: plog('Blender helper: could not save the build list: %s' % e)


def bh_load():
    d = load_json(BH_JOBS_FILE, {})
    if isinstance(d, dict):
        for t, r in d.items():
            if isinstance(r, dict) and r.get('dir') and r.get('nid'): BH['jobs'][t] = r


bh_load()


def bh_hub_version():
    exe = find_blender()
    if not exe: return ''
    m = re.search(r'Blender[\\/ ]+(\d+\.\d+)', exe)
    try:
        r = subprocess.run([exe, '--version'], capture_output=True, text=True, timeout=60, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        v = re.search(r'Blender (\d+\.\d+\.\d+)', r.stdout or '')
        if v: return v.group(1)
    except Exception: pass
    return (m.group(1) + '.0') if m else ''


def _bh_ver():
    if not BH.get('ver'): BH['ver'] = bh_hub_version() or '5.2.3'
    return BH['ver']


def bh_names():
    """[(nid, PC name)] accepted Neurons, in the blend_pcs order (others after, unless blend_pcs is set)"""
    want = [str(x).upper() for x in (CFG.get('blend_pcs') or [])]
    with NODE_LOCK:
        saved = nodes_saved()
        all_ = [(nid, str((live.get('beat') or {}).get('name') or '').upper()) for nid, live in NODES.items() if (saved.get(nid) or {}).get('approved')]
    if want: return sorted([x for x in all_ if x[1] in want], key=lambda x: want.index(x[1]))
    return sorted(all_, key=lambda x: x[1])


BH_FIND_PS = r'''
$base = if ((Test-Path 'D:\') -and ((Get-PSDrive D -ErrorAction SilentlyContinue).Free -gt 20GB)) { 'D:\LocalAI-Blender' } else { "$env:SystemDrive\LocalAI-Blender" }
$c = @(); foreach ($r in @("$env:ProgramFiles\Blender Foundation", $base)) { if (Test-Path $r) { $c += @(Get-ChildItem $r -Recurse -Depth 2 -Filter blender.exe -ErrorAction SilentlyContinue | Where-Object { $_.FullName -notmatch '\\work\\' } | ForEach-Object FullName) } }
$best = ''; $ver = ''
foreach ($x in $c) { try { $v = (& $x --version 2>$null | Select-Object -First 1); if ($v -match 'Blender (\d+\.\d+\.\d+)') { if (-not $best -or [version]$Matches[1] -gt [version]$ver) { $best = $x; $ver = $Matches[1] } } } catch { } }
$free = 0; try { $free = [math]::Round((Get-PSDrive ($base.Substring(0,1))).Free / 1GB) } catch { }
[ordered]@{ blender = $best; version = $ver; base = $base; arch = $env:PROCESSOR_ARCHITECTURE; free_gb = $free; cores = (Get-CimInstance Win32_Processor | Measure-Object NumberOfLogicalProcessors -Sum).Sum } | ConvertTo-Json -Compress
'''


def _bh_json_out(r):
    out = str((r or {}).get('out') or '')
    m = re.search(r'\{.*\}', out, re.S)
    if not m: raise RuntimeError(((r or {}).get('note') or 'no answer')[:200])
    return json.loads(m.group(0))


def bh_probe(pc):
    """asks one PC whether it has Blender -> its record"""
    nid, live = node_find(pc)
    name = str((live.get('beat') or {}).get('name') or pc).upper()
    rec = dict(BH['pcs'].get(name) or {}, name=name, checked=time.time())
    try:
        d = _bh_json_out(node_run(name, BH_FIND_PS, 90, 100))
        rec.update(blender=d.get('blender') or '', version=d.get('version') or '', base=d.get('base') or '', arch=d.get('arch') or '',
                   free_gb=d.get('free_gb'), cores=d.get('cores'), note='')
        if rec['blender'] and str(rec['version']).split('.')[:1] == _bh_ver().split('.')[:1]: rec['state'] = 'ready'
        elif rec['blender']: rec.update(state='old', note='Blender %s there; the Dell has %s - Install puts %s next to it' % (rec['version'], _bh_ver(), _bh_ver()))
        else: rec.update(state='missing', note='no Blender yet - Install downloads Blender %s (%s)' % (_bh_ver(), 'arm64' if rec['arch'] == 'ARM64' else 'x64'))
    except Exception as e:
        rec.update(state='offline' if 'offline' in str(e) else 'error', note=str(e)[:200])
    with BH['lock']: BH['pcs'][name] = rec
    return rec


def bh_install_ps(ver, arch):
    mm = '.'.join(ver.split('.')[:2])
    pkg = 'blender-%s-windows-%s' % (ver, 'arm64' if arch == 'ARM64' else 'x64')
    return r'''
$ErrorActionPreference = 'Stop'; $ProgressPreference = 'SilentlyContinue'
$base = if ((Test-Path 'D:\') -and ((Get-PSDrive D -ErrorAction SilentlyContinue).Free -gt 20GB)) { 'D:\LocalAI-Blender' } else { "$env:SystemDrive\LocalAI-Blender" }
New-Item -ItemType Directory -Force -Path $base | Out-Null
$zip = Join-Path $base '__PKG__.zip'; $dir = Join-Path $base '__PKG__'
if (-not (Test-Path (Join-Path $dir 'blender.exe'))) {
  [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
  Invoke-WebRequest -Uri 'https://download.blender.org/release/Blender__MM__/__PKG__.zip' -OutFile $zip -UseBasicParsing
  Expand-Archive -Path $zip -DestinationPath $base -Force
  Remove-Item $zip -Force
}
$v = & (Join-Path $dir 'blender.exe') --version 2>$null | Select-Object -First 1
"installed: $dir\blender.exe ($v)"
'''.replace('__PKG__', pkg).replace('__MM__', mm)


def bh_install(pc):
    nid, live = node_find(pc)
    name = str((live.get('beat') or {}).get('name') or pc).upper()
    rec = BH['pcs'].get(name) or bh_probe(name)
    with BH['lock']: BH['pcs'][name] = dict(rec, state='installing', note='downloading Blender %s (about 400 MB) ...' % _bh_ver())
    r = node_run(name, bh_install_ps(_bh_ver(), rec.get('arch') or 'AMD64'), 1800, 1830)
    plog('Blender helper: install on %s: %s' % (name, (r.get('note') or '')[:200]))
    rec = bh_probe(name)
    if rec.get('state') != 'ready':
        with BH['lock']: BH['pcs'][name] = dict(rec, state='error', note=('install did not work: ' + str(r.get('out') or r.get('note') or ''))[-300:])
    return BH['pcs'][name]


def _bh_thread(fn, *a):
    def run():
        try: fn(*a)
        except Exception as e: plog('Blender helper: %s' % e)
    threading.Thread(target=run, daemon=True).start()


# ---- work to hand out
def bh_jobs_open():
    """build jobs the queue offered and nobody claimed yet, the LAST ones first (the queue works from the front)"""
    out = []
    for f in glob.glob(J(QUEUE, 'State', '*', 'buildjob.json')):
        d = os.path.dirname(f)
        if any(os.path.exists(J(d, x)) for x in ('build.claim', 'build.done', 'remote.built', 'build.failed')): continue
        try: bj = load_json(f, None)
        except Exception: bj = None
        if isinstance(bj, dict) and bj.get('name') and os.path.isfile(J(d, 'raw.glb')): out.append(dict(bj, dir=d))
    return sorted(out, key=lambda x: -int(x.get('order') or 0))


def bh_busy_pcs():
    with BH['lock']: busy = {j['pc'] for j in BH['jobs'].values()}
    return busy | (sj_busy_pcs() if 'sj_busy_pcs' in globals() else set())      # Nov 23: + Blender script jobs (89s_blendjobs.py)


def bh_free():
    """[(nid, name)] PCs that can take a build now, best first.
    Nov 20 (the owner): spread the work - PCs doing nothing come first. Only when none is idle may a PC that is drawing a
    picture or a 3D shape on its GPU take a build as its SECOND job, and only if it has room: CPU under 40 %, 6 GB RAM free,
    not hot, not on battery. Never more than one build per PC."""
    busy, idle, second = bh_busy_pcs(), [], []
    for nid, name in bh_names():
        rec = BH['pcs'].get(name) or {}
        if rec.get('state') != 'ready' or name in busy: continue
        with NODE_LOCK:
            live = NODES.get(nid)
            if not node_online(live): continue
            b = live.get('beat') or {}
        hw = b.get('hw') or {}
        if hw.get('on_battery') or not bh_heat_ok(name, hw): continue
        try: cpu = float(hw.get('cpu') or 0)
        except (TypeError, ValueError): cpu = 0.0
        gpu_job = pc_busy(nid)                       # Nov 24: a job on any card
        if not gpu_job:
            if cpu <= BH_CPU_BUSY: idle.append((nid, name))
            continue
        try: ram_free = float(hw.get('ram_total') or 0) - float(hw.get('ram_used') or 0)
        except (TypeError, ValueError): ram_free = 0.0
        if cpu <= 40 and ram_free >= 6: second.append((nid, name))
    return idle or second


def _bh_my_ip(peer):
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.connect((peer, 9)); ip = s.getsockname()[0]; s.close(); return ip
    except OSError: return socket.gethostname()


BH_PACK_TOOLS = ('Build-Chain.ps1', 'Blend-Worker.ps1', 'rig_measure.py')


def bh_pack(job, token):
    """the zip a PC downloads: the Dell's current build scripts, the rig lists, the job's input files and job.json"""
    os.makedirs(BH_DIR, exist_ok=True)
    path = J(BH_DIR, token + '.zip')
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
        for f in sorted(glob.glob(J(TOOLS, 'h3d_*.py'))) + [J(TOOLS, x) for x in BH_PACK_TOOLS]:
            if os.path.isfile(f): z.write(f, 'tools/' + os.path.basename(f))
        for f in ('rig_spine.txt', 'rig_limbs.txt'):
            if os.path.isfile(J(QUEUE, f)): z.write(J(QUEUE, f), 'tools/' + f)
        for f in ('raw.glb', 'cut.png', 'cut_mask.png', 'back.png', 'back_mask.png', 'left.png', 'left_mask.png', 'right.png', 'right_mask.png'):      # Nov 27: view masks, each after its picture
            if os.path.isfile(J(job['dir'], f)): z.write(J(job['dir'], f), 'state/' + f)
        z.writestr('job.json', json.dumps({k: job.get(k) for k in ('name', 'height', 'vpm', 'creature', 'ischar', 'style', 'voxels', 'textured', 'faces')}))
    return path


def bh_start_ps(rec, token, hub):
    url = 'http://%s:%d' % (hub, PORT + 1)
    return r'''
$ErrorActionPreference = 'Stop'; $ProgressPreference = 'SilentlyContinue'
$work = Join-Path '__BASE__' 'work\__TOKEN__'
if (Test-Path $work) { Remove-Item $work -Recurse -Force }
New-Item -ItemType Directory -Force -Path $work | Out-Null
$zip = Join-Path $work 'pack.zip'
Invoke-WebRequest -Uri '__URL__/neuron/g/bpack?t=__TOKEN__' -OutFile $zip -UseBasicParsing -TimeoutSec 300
Expand-Archive -Path $zip -DestinationPath $work -Force; Remove-Item $zip -Force
$w = Join-Path $work 'tools\Blend-Worker.ps1'
$a = '-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "' + $w + '" -Work "' + $work + '" -Blender "__BLENDER__" -Up "__URL__/neuron/g/bres?t=__TOKEN__" -Token "__TOKEN__" -Threads __THREADS__'
$p = Start-Process powershell.exe -ArgumentList $a -WindowStyle Hidden -PassThru
"started: worker pid $($p.Id)"
'''.replace('__BASE__', rec['base']).replace('__TOKEN__', token).replace('__URL__', url).replace('__BLENDER__', rec['blender']).replace('__THREADS__', str(int(rec.get('threads') or 0)))


def bh_claim(job, nid, name, token):
    claim = {'by': 'node', 'nid': nid, 'node': name, 'token': token, 't': time.time(), 'at': now()}
    fd = os.open(J(job['dir'], 'build.claim'), os.O_CREAT | os.O_EXCL | os.O_WRONLY)       # the queue may have just taken it
    with os.fdopen(fd, 'w', encoding='utf-8') as f: f.write(json.dumps(claim))


def bh_fail(job_rec, why):
    """gives the build back to the Dell (Run-Queue builds it when it sees build.failed)"""
    BH['last_end'][job_rec.get('pc')] = time.time()
    d = job_rec['dir']
    try:
        if not os.path.exists(J(d, 'build.done')):
            with open(J(d, 'build.failed'), 'w', encoding='utf-8') as f: f.write(why[:300])
    except OSError as e: plog('Blender helper: could not write build.failed for %s: %s' % (job_rec['name'], e))
    BH['recent'].appendleft({'name': job_rec['name'], 'pc': job_rec['pc'], 'ok': False, 'note': why[:200], 'at': now(), 'secs': round(time.time() - job_rec['t'])})
    plog('Blender helper: %s on %s failed: %s' % (job_rec['name'], job_rec['pc'], why[:200]))


def bh_handout_one(job, nid, name):
    token = secrets.token_hex(12)
    try: bh_claim(job, nid, name, token)
    except FileExistsError: return False
    rec = dict(job, pc=name, nid=nid, token=token, t=time.time(), state='sending', pack='')
    with BH['lock']: BH['jobs'][token] = rec
    try:
        rec['pack'] = bh_pack(job, token)
        r = node_run(name, bh_start_ps(dict(BH['pcs'][name], threads=bh_limits(name)['threads']), token, _bh_my_ip(NODES[nid]['ip'])), 300, 330)
        if not r.get('ok'): raise RuntimeError((r.get('out') or r.get('note') or 'no answer')[-300:])
        rec['state'] = 'building'; bh_save()
        plog('Blender helper: %s is building %s' % (name, job['name']))
    except Exception as e:
        with BH['lock']: BH['jobs'].pop(token, None)
        bh_fail(rec, 'could not start it on %s: %s' % (name, e))
        _bh_rm(rec.get('pack'))
    return True


def _bh_rm(p):
    try:
        if p and os.path.isfile(p): os.remove(p)
    except OSError: pass


def bh_watch():
    """timeouts and PCs that went offline -> build.failed (the Dell builds it)"""
    for token, rec in list(BH['jobs'].items()):
        if rec['state'] == 'sending': continue
        with NODE_LOCK: live = NODES.get(rec['nid'])
        gone = not node_online(live) and time.time() - (live or {}).get('t', 0) > 600
        if gone or time.time() - rec['t'] > BH_TIMEOUT_S or os.path.exists(J(rec['dir'], 'build.done')):
            with BH['lock']: BH['jobs'].pop(token, None)
            _bh_rm(rec.get('pack')); bh_save()
            if not os.path.exists(J(rec['dir'], 'build.done')):
                bh_fail(rec, '%s went offline' % rec['pc'] if gone else 'no result from %s after %d min' % (rec['pc'], BH_TIMEOUT_S // 60))


# ---- early builds (humans-faces chat request, 04:15): Run-Queue does pictures -> views -> shapes -> builds for the WHOLE batch, so
# ready builds waited behind new assets' picture / shape steps (~1h45m tonight). Here every asset that already has its 3D shape (and
# its views, or views.failed) gets buildjob.json at once, so the Neurons build it while the P40 / 5060 do the earlier steps. Run-Queue
# phase 3 finishes them later as usual (remote.built -> pictures, info.txt, build.done). Same style rules as Run-Queue's Get-Style.
_BH_CHAR = re.compile(r'(?i)\b(character|citizen|person|man|woman|kid|npc|figure|clerk)\b')
_BH_CREATURE = re.compile(r'(?i)\b(creature|buddy|buddie)\b')


def bh_style(sid, set_name):
    if not sid: sid = 'cyberpunk' if 'cyber' in str(set_name).lower() else '_plain'
    st = next((x for x in styles() if x.get('id') == sid), None)
    if st:
        return {'style': sid, 'voxels': st.get('voxels') is not False, 'textured': st.get('textured') is True, 'faces': int(st.get('faces') or 50000)}
    return {'style': sid, 'voxels': True, 'textured': False, 'faces': 50000}


def bh_prebuild():
    """writes buildjob.json for assets that are ready to build now (see above); returns how many it offered"""
    try:
        with open(J(QUEUE, 'Jobs.txt'), encoding='utf-8-sig', errors='replace') as f: lines = f.read().splitlines()
    except OSError: return 0
    cur, n, order = 'Misc', 0, 1000
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith('#'): continue
        m = re.match(r'set\s*=\s*(.+)$', line)
        if m: cur = m.group(1).strip(); continue
        p = [x.strip() for x in line.split('|')]
        if len(p) < 3: continue
        name = re.sub(r'[^A-Za-z0-9_-]', '_', p[0]).lower()
        try: h = float(p[1])
        except ValueError: continue
        if h <= 0 or (len(p) >= 8 and p[7].lower() == 'card'): continue
        d = J(QUEUE, 'State', name); ex = lambda fn: os.path.exists(J(d, fn))
        order += 1
        if not ex('raw.glb') or ex('build.done') or ex('buildjob.json') or ex('build.claim') or ex('remote.built') or ex('build.failed'): continue
        if not ex('back.png') and not ex('views.failed'): continue          # its views are still to come: Run-Queue decides then
        try:
            with open(J(d, 'fails.txt'), encoding='utf-8') as f: fails = int((f.read().strip() or '0').split()[0])
        except (OSError, ValueError): fails = 0
        if fails >= 2: continue
        try: vpm = int(p[4]) if len(p) >= 5 and p[4] else 32
        except ValueError: vpm = 32
        sid = re.sub(r'[^A-Za-z0-9_-]', '', p[5]).lower() if len(p) >= 6 and p[5] else ''
        creature = bool(_BH_CREATURE.search(p[2]))
        bj = dict(bh_style(sid, cur), name=name, set=cur, height=h, vpm=vpm, creature=creature, ischar=bool(_BH_CHAR.search(p[2])) and not creature,
                  dest=J(ASSETS, cur, name), order=order, batch='early-' + time.strftime('%Y%m%d'))
        try:
            with open(J(d, 'buildjob.json.part'), 'w', encoding='utf-8') as f: json.dump(bj, f)
            os.replace(J(d, 'buildjob.json.part'), J(d, 'buildjob.json')); n += 1
        except OSError as e: plog('Blender helper: could not offer %s early: %s' % (name, e))
    if n: plog('Blender helper: %d asset(s) ready to build offered to the other PCs early' % n)
    return n


def bh_tick():
    BH['tick'] += 1
    if not CFG.get('nodes_on'): return
    if BH['tick'] % 90 == 1:                                        # every ~15 min: who has Blender (in the background)
        for nid, name in bh_names():
            rec = BH['pcs'].get(name) or {}
            if rec.get('state') != 'installing': _bh_thread(bh_probe, name)
    bh_watch()
    if not CFG.get('blend_on'): return
    if BH['tick'] % 3 == 0 and bh_free():                         # every ~30 s, only when a PC could take one
        try: bh_prebuild()
        except Exception as e: plog('Blender helper: early builds: %s' % e)
    jobs = bh_jobs_open()
    if not jobs: return
    for nid, name in bh_free():
        if not jobs: break
        job = jobs.pop(0)
        _bh_thread(bh_handout_one, job, nid, name)


def bh_loop():
    time.sleep(40)
    while True:
        try: bh_tick()
        except Exception as e: BH['error'] = str(e)[:200]; plog('Blender helper: %s' % e)
        time.sleep(10)


ext_background(bh_loop)


# ---- node door: the pack out, the result in
def _bh_rec(h):
    q = urllib.parse.parse_qs(h.path.partition('?')[2])
    token = (q.get('t') or [''])[0][:40]
    with BH['lock']: rec = BH['jobs'].get(token)
    if not rec: raise PermissionError('no such build')
    with NODE_LOCK: ip = (NODES.get(rec['nid']) or {}).get('ip')
    if h.client_address[0] != ip: raise PermissionError('not your build')
    return token, rec, q


def _r_bpack(h):
    try: token, rec, q = _bh_rec(h)
    except PermissionError as e: return h.send(403, {'error': str(e)})
    p = rec.get('pack')
    if not p or not os.path.isfile(p): return h.send(404, {'error': 'no pack'})
    n = os.path.getsize(p)
    h.send_response(200); h.send_header('Content-Type', 'application/zip'); h.send_header('Content-Length', str(n)); h.send_header('Cache-Control', 'no-store'); h.end_headers()
    with open(p, 'rb') as f: shutil.copyfileobj(f, h.wfile, 1048576)


def _bh_safe_member(name):
    n = name.replace('\\', '/').lstrip('/')
    parts = [x for x in n.split('/') if x not in ('', '.')]
    if not parts or '..' in parts or ':' in parts[0]: return None
    return parts


def bh_sweep_old(name, dest):
    """Nov 22 (audit K3): move the previous build's model files out of the asset folder before a helper PC's result is
    unpacked, so nothing stale survives a rebuild (old _game.fbx / albedo / normal maps). Same pattern as
    Move-OldBuildOutputs in Tools\\Build-Chain.ps1 - keep them equal."""
    rx = re.compile(r'^' + re.escape(name) + r'_(game|textured|organic|rigged|organic_rigged|voxels_\d+)(\.glb|\.fbx|\.vox|_(albedo|normal|mask|orm)\.png)$|^Image(_\d+)?\.png$', re.I)
    try: old = [f for f in os.listdir(dest) if rx.match(f) and os.path.isfile(J(dest, f))]
    except OSError: return 0
    if not old: return 0
    to = J(dest, 'old', time.strftime('%Y%m%d-%H%M%S') + '-before-build'); os.makedirs(to, exist_ok=True)
    for f in old: shutil.move(J(dest, f), J(to, f))
    return len(old)
def bh_receive(rec, data, ok, why):
    """a PC's result: the asset files -> the asset folder, clean.glb -> the state folder, then remote.built"""
    d, name = rec['dir'], rec['name']
    secs = round(time.time() - rec['t']); BH['last_end'][rec['pc']] = time.time()
    if os.path.exists(J(d, 'build.done')): return 'already built here'
    if not ok:
        try:
            with open(J(d, 'remote.log'), 'w', encoding='utf-8') as f: f.write(data.decode('utf-8', 'replace')[-20000:])
        except OSError: pass
        bh_fail(rec, (why or data.decode('utf-8', 'replace'))[:300].splitlines()[0] if (why or data) else 'the build failed on %s' % rec['pc'])
        return 'noted'
    dest = os.path.abspath(rec.get('dest') or '')
    if not dest or not inside(dest, ASSETS): raise ValueError('asset folder outside Assets: %s' % dest)
    os.makedirs(dest, exist_ok=True)
    n_files, log = 0, ''
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        if z.testzip() is not None: raise ValueError('the result zip is damaged')
        swept = bh_sweep_old(name, dest)
        if swept: plog('Blender helper: moved %d files of the previous build of %s to old\\' % (swept, name))
        for m in z.infolist():
            parts = _bh_safe_member(m.filename)
            if not parts or m.is_dir() or m.filename.endswith(('/', '\\')): continue
            if parts[0] == 'out' and len(parts) > 1: target = J(dest, *parts[1:])
            elif parts == ['state', 'clean.glb']: target = J(d, 'clean.glb')
            elif parts == ['build.log']: log = z.read(m).decode('utf-8', 'replace'); continue
            else: continue
            target = os.path.abspath(target)
            if not (inside(target, dest) or target == os.path.abspath(J(d, 'clean.glb'))): continue
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with z.open(m) as src, open(target + '.part', 'wb') as out: shutil.copyfileobj(src, out)
            os.replace(target + '.part', target); n_files += 1
    if not n_files: raise ValueError('the result had no files')
    with open(J(d, 'remote.log'), 'w', encoding='utf-8') as f: f.write(log[-60000:])
    with open(J(d, 'remote.built'), 'w', encoding='utf-8') as f: json.dump({'node': rec['pc'], 'secs': secs, 'files': n_files, 'at': now()}, f)
    BH['recent'].appendleft({'name': name, 'pc': rec['pc'], 'ok': True, 'note': '%d files' % n_files, 'at': now(), 'secs': secs})
    plog('Blender helper: %s built %s in %d min (%d files)' % (rec['pc'], name, secs // 60, n_files))
    return 'ok'


def _r_bres(h):
    try: token, rec, q = _bh_rec(h)
    except PermissionError as e: return h.send(403, {'error': str(e)})
    if h.headers.get('X-Build-Token') != token: return h.send(403, {'error': 'bad token'})
    n = int(h.headers.get('Content-Length') or 0)
    if n <= 0 or n > 1024 * 1048576: return h.send(413, {'error': 'too big'})
    data = h.rfile.read(n)
    ok = (q.get('ok') or ['0'])[0] == '1'
    why = (q.get('why') or [''])[0][:2000]
    with BH['lock']: BH['jobs'].pop(token, None)
    bh_save()
    try: note = bh_receive(rec, data, ok, why)
    except Exception as e:
        bh_fail(rec, 'the result from %s could not be used: %s' % (rec['pc'], e)); note = 'bad result'
    finally: _bh_rm(rec.get('pack'))
    return h.send(200, {'ok': True, 'note': note})


ext_door_route('GET', '/neuron/g/bpack', _r_bpack)
ext_door_route('POST', '/neuron/g/bres', _r_bres)


# ---- the page
def bh_state():
    names = [n for _, n in bh_names()]
    pcs = []
    for n in names:
        r = BH['pcs'].get(n) or {'name': n, 'state': 'unknown', 'note': 'not checked yet'}
        pcs.append({k: r.get(k) for k in ('name', 'state', 'note', 'version', 'arch', 'cores', 'free_gb', 'blender')})
    with BH['lock']:
        jobs = [{'name': j['name'], 'pc': j['pc'], 'state': j['state'], 'mins': round((time.time() - j['t']) / 60, 1)} for j in BH['jobs'].values()]
    for p in pcs:
        p['limits'] = bh_limits(p['name']); p['hot'] = p['name'] in BH['hot']
        rest = float(p['limits']['rest_s'] or 0) - (time.time() - BH['last_end'].get(p['name'], 0))
        p['resting_s'] = int(rest) if rest > 0 else 0
    return {'on': bool(CFG.get('blend_on')), 'order': CFG.get('blend_pcs') or [], 'hub_version': _bh_ver(), 'pcs': pcs, 'jobs': jobs,
            'open': len(bh_jobs_open()), 'recent': list(BH['recent'])[:12], 'error': BH['error']}


def _r_bh_get(h, q):
    return bh_state()                    # status only (PC names, Blender versions): no workspace needed


def _r_bh_post(h, b):
    _f_bind(h, b, True)
    if not is_owner(): return {'_status': 403, 'error': 'only the owner can change this'}
    a = str(b.get('action') or '')
    if a == 'on': CFG['blend_on'] = bool(b.get('on')); save_json(CFG_FILE, CFG)
    elif a == 'order':
        CFG['blend_pcs'] = [str(x).upper()[:40] for x in (b.get('pcs') or []) if str(x).strip()][:20]; save_json(CFG_FILE, CFG)
    elif a == 'check':
        for nid, name in bh_names(): _bh_thread(bh_probe, name)
    elif a == 'install':
        pc = str(b.get('pc') or '')
        if not pc: return {'error': 'which PC?'}
        _bh_thread(bh_install, pc)
    else: return {'error': 'unknown action'}
    return dict(bh_state(), ok=True)


ext_route('GET', '/api/g/blendhelp', _r_bh_get)
ext_route('POST', '/api/g/blendhelp', _r_bh_post)
ext_route('GET', '/g/blendhelp.js', lambda h, q: ('FILE', J(HERE, 'ui', 'g_blendhelp.js')))
ext_page_script('/g/blendhelp.js')


def _bh_runner(req):
    """Claude-Tasks: {"tool":"blendhelp","action":"state|check|install|order|on","pc":..,"pcs":[..],"on":true}"""
    a = str(req.get('action') or 'state')
    if a == 'check':
        return {'pcs': [bh_probe(n) for _, n in bh_names()]}
    if a == 'install':                                          # in the background (a few minutes each); "state" shows how it went
        for pc in (req.get('pcs') or [req.get('pc')]):
            if pc: _bh_thread(bh_install, str(pc))
        return dict(bh_state(), note='installing in the background')
    if a == 'order':
        CFG['blend_pcs'] = [str(x).upper()[:40] for x in (req.get('pcs') or []) if str(x).strip()][:20]; save_json(CFG_FILE, CFG)
    if a == 'on':
        CFG['blend_on'] = bool(req.get('on')); save_json(CFG_FILE, CFG)
    if a == 'limits':                                          # {"pc": .., "max_temp": .., "resume": .., "rest_s": .., "threads": ..}
        pc = str(req.get('pc') or '').upper()
        cur = dict((CFG.get('blend_limits') or {}).get(pc) or {})
        for k in BH_LIMIT_DEFAULT:
            if k in req: cur[k] = int(req[k])
        lim = dict(CFG.get('blend_limits') or {}); lim[pc] = cur; CFG['blend_limits'] = lim; save_json(CFG_FILE, CFG)
    return bh_state()


ext_runner_tool('blendhelp', _bh_runner)
