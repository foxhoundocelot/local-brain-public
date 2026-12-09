# 89s_blendjobs.py - BLENDER SCRIPT JOBS ON THE OTHER PCs (Nov 23, creator chat, on the owner's word: "the cluster needs to work
# on many tasks at once towards one goal")
#
# 89n_blendhelp.py hands the asset queue's builds to Neurons with Blender. This part uses the same machinery for ANY approved
# Blender script (Tools\h3d_*.py), so one goal can be split into many jobs that run on several PCs at the same time:
#   {"tool":"blendjob","script":"h3d_part_cut.py","out":"C:\\LocalAI\\Assets\\Creator\\donor_parts",
#    "jobs":[{"name":"goat","inputs":["C:\\LocalAI\\...\\live_goat.fbx", ...],"args":["live_goat.fbx","out"]}, ...]}
#   -> every job waits in a queue; free Neurons (same rules as the asset builds: Blender ready, idle, cool, not on battery,
#      ONE Blender job per PC - asset builds and script jobs count together) each take one. The PC downloads a pack (all
#      Tools\h3d_*.py + Script-Worker.ps1 + the job's input files), runs Blender headless in <work>\in with the args, zips
#      <work>\out and posts it back; it lands in <out>\<job name>\ (+ _job.log). {"tool":"blendjob","action":"state"} shows it.
#   - "dell_ok": true lets the Dell take a job when no Neuron has been free for 10 min (off by default: the point is to
#      keep the Dell for its own work). A job that fails on a PC is retried once on another PC.
# Inputs must be files inside C:\LocalAI; args must be plain names (no paths, no quotes); the result only ever lands under <out>.
import io, secrets, zipfile, urllib.parse
from collections import deque
SJ_DIR = J(ROOT, 'Transfers', 'blend', 'scripts')
SJ_TIMEOUT_S = 60 * 60
SJ_MAX_INPUT = 400 * 1048576
SJ = {'lock': threading.Lock(), 'queue': [], 'running': {}, 'done': deque(maxlen=60), 'batches': {}, 'error': ''}


def sj_busy_pcs():
    with SJ['lock']: return {r['pc'] for r in SJ['running'].values()}


# 89n bh_busy_pcs() adds sj_busy_pcs(): asset builds and script jobs share the "one Blender job per PC" rule


def sj_add(req):
    script = str(req.get('script') or '')
    if not re.match(r'^h3d_[A-Za-z0-9_]+\.py$', script) or not os.path.isfile(J(TOOLS, script)):
        raise RuntimeError('Give an approved Blender script from Tools (h3d_*.py): %s' % script)
    out = os.path.abspath(str(req.get('out') or ''))
    if not inside(out, ROOT): raise RuntimeError('The out folder must be inside %s.' % ROOT)
    jobs = req.get('jobs') or []
    if not jobs or len(jobs) > 60: raise RuntimeError('Give 1 to 60 jobs.')
    batch = time.strftime('%m%d-%H%M%S'); added = []
    for j in jobs:
        name = re.sub(r'[^A-Za-z0-9_-]', '_', str(j.get('name') or ''))[:60]
        if not name: raise RuntimeError('Every job needs a name.')
        if any(a['name'].lower() == name.lower() for a in added):     # audit R8: they would write into the same out\<name>\ folder
            raise RuntimeError('Two jobs are called %s (names must differ: they become folders).' % name)
        ins, total = [], 0
        for f in (j.get('inputs') or [])[:20]:
            f = os.path.abspath(str(f))
            if not inside(f, ROOT) or not os.path.isfile(f) or not plan_read_ok(f): raise RuntimeError('%s: input not allowed or missing: %s' % (name, f))
            total += os.path.getsize(f); ins.append(f)
        if total > SJ_MAX_INPUT: raise RuntimeError('%s: inputs are over 400 MB.' % name)
        args = [str(a) for a in (j.get('args') or [])][:20]
        for a in args:
            if re.search(r'[\\/:"\n\r`$;&|<>]', a): raise RuntimeError('%s: args must be plain names or numbers: %s' % (name, a))
        added.append({'name': name, 'batch': batch, 'script': script, 'inputs': ins, 'args': args, 'out': J(out, name),
                      'tries': [], 'added': time.time(), 'dell_ok': bool(req.get('dell_ok'))})
    with SJ['lock']:
        SJ['queue'].extend(added)
        SJ['batches'][batch] = {'script': script, 'out': out, 'jobs': [a['name'] for a in added], 'at': now()}
    plog('Blender jobs: batch %s - %d x %s queued for the other PCs' % (batch, len(added), script))
    return {'batch': batch, 'queued': [a['name'] for a in added]}


def sj_pack(job, token):
    os.makedirs(SJ_DIR, exist_ok=True)
    path = J(SJ_DIR, token + '.zip')
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
        for f in sorted(glob.glob(J(TOOLS, 'h3d_*.py'))) + [J(TOOLS, 'Script-Worker.ps1')]:
            if os.path.isfile(f): z.write(f, 'tools/' + os.path.basename(f))
        for f in job['inputs']: z.write(f, 'in/' + os.path.basename(f))
        z.writestr('job.json', json.dumps({'name': job['name'], 'script': job['script'], 'args': job['args']}))
    return path


def sj_start_ps(rec, token, hub):
    url = 'http://%s:%d' % (hub, PORT + 1)
    return r'''
$ErrorActionPreference = 'Stop'; $ProgressPreference = 'SilentlyContinue'
$work = Join-Path '__BASE__' 'work\sj-__TOKEN__'
if (Test-Path $work) { Remove-Item $work -Recurse -Force }
New-Item -ItemType Directory -Force -Path $work | Out-Null
$zip = Join-Path $work 'pack.zip'
Invoke-WebRequest -Uri '__URL__/neuron/g/sjpack?t=__TOKEN__' -OutFile $zip -UseBasicParsing -TimeoutSec 300
Expand-Archive -Path $zip -DestinationPath $work -Force; Remove-Item $zip -Force
$w = Join-Path $work 'tools\Script-Worker.ps1'
$a = '-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "' + $w + '" -Work "' + $work + '" -Blender "__BLENDER__" -Up "__URL__/neuron/g/sjres?t=__TOKEN__" -Token "__TOKEN__" -Threads __THREADS__'
$p = Start-Process powershell.exe -ArgumentList $a -WindowStyle Hidden -PassThru
"started: worker pid $($p.Id)"
'''.replace('__BASE__', _ps_q(rec['base'])).replace('__TOKEN__', token).replace('__URL__', url).replace('__BLENDER__', _ps_q(rec['blender'])).replace('__THREADS__', str(int(rec.get('threads') or 0)))
def _ps_q(s):
    """audit R10: text going inside a single-quoted PowerShell string (a folder like "Robot Brain" broke the start script)"""
    return str(s or '').replace("'", "''")


def sj_finish(rec, ok, note):
    BH['last_end'][rec['pc']] = time.time()
    _bh_rm(rec.get('pack'))
    job = rec['job']; job['tries'].append(rec['pc'])
    if not ok and len(job['tries']) < 2:
        job['requeued'] = time.time()
        with SJ['lock']: SJ['queue'].insert(0, job)
        plog('Blender jobs: %s failed on %s (%s) - trying another PC' % (job['name'], rec['pc'], note[:160]))
        return
    SJ['done'].appendleft({'name': job['name'], 'batch': job['batch'], 'pc': rec['pc'], 'ok': ok, 'note': note[:300], 'at': now(),
                           'secs': round(time.time() - rec['t']), 'out': job['out']})
    plog('Blender jobs: %s %s on %s in %d s%s' % (job['name'], 'done' if ok else 'FAILED', rec['pc'], time.time() - rec['t'], '' if ok else ': ' + note[:200]))


def sj_claim(job, nid, name):
    """marks the PC busy at once (before the slow signed start), so the next PC can be handed a job straight away"""
    token = secrets.token_hex(12)
    rec = {'job': job, 'pc': name, 'nid': nid, 't': time.time(), 'state': 'sending', 'pack': ''}
    with SJ['lock']: SJ['running'][token] = rec
    return token, rec


def sj_handout(token, rec):
    job, nid, name = rec['job'], rec['nid'], rec['pc']
    try:
        rec['pack'] = sj_pack(job, token)
        r = node_run(name, sj_start_ps(dict(BH['pcs'][name], threads=bh_limits(name)['threads']), token, _bh_my_ip(NODES[nid]['ip'])), 300, 330)
        if not r.get('ok'): raise RuntimeError((r.get('out') or r.get('note') or 'no answer')[-300:])
        rec['state'] = 'running'
        plog('Blender jobs: %s is running %s (%s)' % (name, job['name'], job['script']))
    except Exception as e:
        with SJ['lock']: SJ['running'].pop(token, None)
        sj_finish(rec, False, 'could not start on %s: %s' % (name, e))


def sj_run_local(job):
    """the Dell itself (only with dell_ok, after 10 min with no free Neuron)"""
    token = secrets.token_hex(12); rec = {'job': job, 'pc': (socket.gethostname() or 'HUB').upper(), 'nid': '', 't': time.time(), 'state': 'running', 'pack': ''}
    with SJ['lock']: SJ['running'][token] = rec
    try:
        blender = find_blender()
        if not blender: raise RuntimeError('Blender was not found on the Dell.')
        work = J(SJ_DIR, 'local-' + token); os.makedirs(J(work, 'in')); os.makedirs(J(work, 'out'))
        for f in job['inputs']: shutil.copyfile(f, J(work, 'in', os.path.basename(f)))
        code, out = run_logged([blender, '-b', '--factory-startup', '--python-exit-code', '1', '--python', J(TOOLS, job['script']), '--'] + job['args'], J(work, 'in'), SJ_TIMEOUT_S)
        dest = job['out']; os.makedirs(dest, exist_ok=True)
        if code == 0:
            for f in glob.glob(J(work, 'in', 'out', '*')) + glob.glob(J(work, 'out', '*')):
                if os.path.isfile(f): shutil.copyfile(f, J(dest, os.path.basename(f)))
        with open(J(dest, '_job.log'), 'w', encoding='utf-8') as fh: fh.write(out[-60000:])
        shutil.rmtree(work, ignore_errors=True)
        ok, note = code == 0, 'exit %s' % code
    except Exception as e: ok, note = False, str(e)
    with SJ['lock']: SJ['running'].pop(token, None)
    job['tries'].append('hub')                          # no second try after the Dell
    sj_finish(rec, ok, note)


def sj_watch():
    for token, rec in list(SJ['running'].items()):
        if rec['state'] != 'running' or not rec['nid']: continue
        with NODE_LOCK: live = NODES.get(rec['nid'])
        gone = not node_online(live) and time.time() - (live or {}).get('t', 0) > 600
        if gone or time.time() - rec['t'] > SJ_TIMEOUT_S:
            with SJ['lock']: SJ['running'].pop(token, None)
            sj_finish(rec, False, '%s went offline' % rec['pc'] if gone else 'no result after %d min' % (SJ_TIMEOUT_S // 60))


def sj_tick():
    if not CFG.get('nodes_on'): return
    sj_watch()
    with SJ['lock']: waiting = bool(SJ['queue'])
    if not waiting: return
    for nid, name in bh_free():                          # free, cool, Blender-ready PCs, idle ones first (89n rules)
        with SJ['lock']:
            pick = next((j for j in SJ['queue'] if name not in j['tries']), None)
            if not pick: continue
            SJ['queue'].remove(pick)
        token, rec = sj_claim(pick, nid, name)
        _bh_thread(sj_handout, token, rec)               # all free PCs start at the same time (node_run waits 10-30 s for "started")
    with SJ['lock']:                                     # audit R7: tried on every Blender PC there is and nothing else for 30 min: give up loudly
        names = {n for _, n in bh_names()}
        stuck = [j for j in SJ['queue'] if j['tries'] and not j['dell_ok'] and names and names <= set(j['tries'])
                 and time.time() - j.get('requeued', j['added']) > 1800]
        for j in stuck: SJ['queue'].remove(j)
    for j in stuck:
        SJ['done'].appendleft({'name': j['name'], 'batch': j['batch'], 'pc': ', '.join(j['tries']), 'ok': False, 'at': now(), 'secs': 0, 'out': j['out'],
                               'note': 'failed on every Blender PC that could take it (%s); add "dell_ok": true or fix the script' % ', '.join(j['tries'])})
        plog('Blender jobs: %s gave up - failed on %s' % (j['name'], ', '.join(j['tries'])))
    with SJ['lock']:
        late = [j for j in SJ['queue'] if j['dell_ok'] and time.time() - j['added'] > 600 and 'hub' not in j['tries']]
        local_busy = any(not r['nid'] for r in SJ['running'].values())
        if late and not local_busy: SJ['queue'].remove(late[0])
    if late and not local_busy: _bh_thread(sj_run_local, late[0])


def sj_loop():
    time.sleep(45)
    while True:
        try: sj_tick()
        except Exception as e: SJ['error'] = str(e)[:200]; plog('Blender jobs: %s' % e)
        time.sleep(10)


ext_background(sj_loop)


def _sj_busy():
    """audit R1: restart_panel waits while script jobs are queued or running (they are only in memory)"""
    with SJ['lock']: q, r = len(SJ['queue']), len(SJ['running'])
    return ['Blender script jobs (%d running, %d waiting)' % (r, q)] if q or r else []
ext_busy_check(_sj_busy)


def _sj_rec(h):
    q = urllib.parse.parse_qs(h.path.partition('?')[2])
    token = (q.get('t') or [''])[0][:40]
    with SJ['lock']: rec = SJ['running'].get(token)
    if not rec or not rec['nid']: raise PermissionError('no such job')
    with NODE_LOCK: ip = (NODES.get(rec['nid']) or {}).get('ip')
    if h.client_address[0] != ip: raise PermissionError('not your job')
    return token, rec, q


def _r_sjpack(h):
    try: token, rec, q = _sj_rec(h)
    except PermissionError as e: return h.send(403, {'error': str(e)})
    p = rec.get('pack')
    if not p or not os.path.isfile(p): return h.send(404, {'error': 'no pack'})
    n = os.path.getsize(p)
    h.send_response(200); h.send_header('Content-Type', 'application/zip'); h.send_header('Content-Length', str(n)); h.send_header('Cache-Control', 'no-store'); h.end_headers()
    with open(p, 'rb') as f: shutil.copyfileobj(f, h.wfile, 1048576)


def _r_sjres(h):
    try: token, rec, q = _sj_rec(h)
    except PermissionError as e: return h.send(403, {'error': str(e)})
    if h.headers.get('X-Build-Token') != token: return h.send(403, {'error': 'bad token'})
    n = int(h.headers.get('Content-Length') or 0)
    if n <= 0 or n > 1024 * 1048576: return h.send(413, {'error': 'too big'})
    data = h.rfile.read(n)
    ok = (q.get('ok') or ['0'])[0] == '1'; why = (q.get('why') or [''])[0][:2000]
    with SJ['lock']: SJ['running'].pop(token, None)
    note = 'ok'
    try:
        dest = os.path.abspath(rec['job']['out'])
        if not inside(dest, ROOT): raise ValueError('out folder outside %s' % ROOT)
        os.makedirs(dest, exist_ok=True)
        if ok:
            files = 0
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                if z.testzip() is not None: raise ValueError('the result zip is damaged')
                for m in z.infolist():
                    parts = _bh_safe_member(m.filename)
                    if not parts or m.is_dir() or m.filename.endswith(('/', '\\')): continue
                    if parts == ['job.log']: target = J(dest, '_job.log')
                    elif parts[0] == 'out' and len(parts) > 1: target = os.path.abspath(J(dest, *parts[1:]))
                    else: continue
                    if not inside(target, dest) and target != os.path.abspath(J(dest, '_job.log')): continue
                    os.makedirs(os.path.dirname(target), exist_ok=True)
                    with z.open(m) as src, open(target + '.part', 'wb') as out: shutil.copyfileobj(src, out)
                    os.replace(target + '.part', target); files += 1
            note = '%d files' % files
            sj_finish(rec, True, note)
        else:
            with open(J(dest, '_job.log'), 'w', encoding='utf-8') as f: f.write((why + '\n\n' + data.decode('utf-8', 'replace'))[-60000:])
            sj_finish(rec, False, (why or data.decode('utf-8', 'replace'))[:300])
    except Exception as e:
        sj_finish(rec, False, 'the result from %s could not be used: %s' % (rec['pc'], e)); note = 'bad result'
    return h.send(200, {'ok': True, 'note': note})


ext_door_route('GET', '/neuron/g/sjpack', _r_sjpack)
ext_door_route('POST', '/neuron/g/sjres', _r_sjres)


def sj_state():
    free = [n for _, n in bh_free()]                     # outside SJ's lock: bh_free -> bh_busy_pcs -> sj_busy_pcs takes it
    pcs = {n: (BH['pcs'].get(n) or {}).get('state', '?') for _, n in bh_names()}
    with SJ['lock']:
        return {'queue': [{'name': j['name'], 'batch': j['batch'], 'script': j['script'], 'tried_on': j['tries']} for j in SJ['queue']],
                'running': [{'name': r['job']['name'], 'pc': r['pc'], 'state': r['state'], 'mins': round((time.time() - r['t']) / 60, 1)} for r in SJ['running'].values()],
                'done': list(SJ['done'])[:30], 'batches': dict(list(SJ['batches'].items())[-10:]), 'last_error': SJ['error'],
                'free_pcs': free, 'blender_pcs': pcs}


def _sj_runner(req):
    """Claude-Tasks: {"tool":"blendjob","script":..,"out":..,"jobs":[..]} or {"tool":"blendjob","action":"state"}"""
    if str(req.get('action') or '') == 'state' or not req.get('jobs'): return dict(sj_state(), ok=True)
    r = sj_add(req)
    return dict(sj_state(), ok=True, **r)


ext_runner_tool('blendjob', _sj_runner)
