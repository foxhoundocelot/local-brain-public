# 94wb_renderfarm.py - Render farm workload (Dec 8 overnight, glia-render branch): a thin layer over Glia Phase 2.
# The frame-range render farm itself is Glia's (parts\89zzzzz_glia.py: recipe glia\recipes\blender-render.json, runner
# blender-render + join ffmpeg-stitch in Tools\Glia-Worker.ps1, Tools\glia_render_setup.py). This part adds only what was missing:
#   - workload_add 'render-farm' (kind render): ok() = an accepted PC has Blender; start(goal) reads a .blend path + frames from
#     plain words and submits a blender-render job (glia_submit); status(job) = queued / running / done / failed, frames done, files.
#   - a "Render a .blend" wizard on the Jobs page (ui\x_renderfarm.js): pick the file (N:\Glia\inputs list or Browse), frames,
#     chunk size, CPU / GPU; shows which PCs will take chunks and how many parts BEFORE it starts; progress per chunk, Retry failed
#     chunks (glia_retry), the output folder and Collect (where frames + video landed).
#   - auto-retry: Glia tries a failed part once on another PC by itself; on top of that "retry failed chunks up to N times"
#     (CFG rf_retry_max, default 2, 0 = off): a light loop calls glia_retry per failed chunk, never more than N, logged.
#   - runner tool {"tool":"renderfarm","action":"pcs|plan|start|status|retry|collect|inputs"}; staff job jobs.d\render-farm.json.
RF_KIND = 'blender-render'
RF_STATE = J(GLIA_DIR, 'renderfarm.json')
RF_AUDIO = ('.wav', '.mp3', '.flac', '.m4a', '.ogg', '.aac')
RF = {'lock': threading.RLock(), 'retries': {}, 'log': [], 'loaded': False}
CFG.setdefault('rf_retry_max', 2)


# ---------------------------------------------------------------- small state: auto-retry counts + a short log
def rf_load():
    d = load_json(RF_STATE, None) or {}
    with RF['lock']:
        RF['retries'] = d.get('retries') if isinstance(d.get('retries'), dict) else {}
        RF['log'] = d.get('log') if isinstance(d.get('log'), list) else []
        RF['loaded'] = True


def rf_save():
    with RF['lock']: data = {'retries': dict(RF['retries']), 'log': list(RF['log'][-200:])}
    try: os.makedirs(GLIA_DIR, exist_ok=True); save_json(RF_STATE, data)
    except Exception as e: plog('Render farm: saving state: %s' % e)


def rf_note(text):
    with RF['lock']: RF['log'] = (RF['log'] + [{'at': time.strftime('%Y-%m-%d %H:%M:%S'), 'text': str(text)[:300]}])[-200:]
    plog('Render farm: %s' % text)


def rf_retry_max():
    try: return max(0, min(5, int(CFG.get('rf_retry_max', 2))))
    except (TypeError, ValueError): return 2


# ---------------------------------------------------------------- which PCs have Blender
def rf_pcs():
    """every accepted PC with what it has for rendering: Blender versions, ffmpeg (for the video), the share, and why it is or
    isn't taking work right now (Glia's own rules)"""
    out = []
    for nid, name in glia_names():
        c = GL['caps'].get(name) or {}
        tools = glia_tools(name)
        with NODE_LOCK: online = node_online(NODES.get(nid))
        out.append({'name': name, 'nid': nid, 'online': online, 'blender': 'blender' in tools, 'blender_vers': glia_blender_vers(name),
                    'ffmpeg': 'ffmpeg' in tools, 'share': bool(c.get('share')), 'threads': c.get('threads') or 0,
                    'checked': c.get('state') or 'not checked', 'why': glia_pc_why(nid, name) if online else 'offline'})
    return out


def rf_ok():
    pcs = rf_pcs()
    if not pcs: return False, 'no helper PCs are accepted yet (Neurons page)'
    have = [p['name'] for p in pcs if p['blender']]
    miss = [p['name'] for p in pcs if not p['blender']]
    if not have:
        unk = [p['name'] for p in pcs if p['checked'] != 'ok']
        if unk: return False, 'no PC has Blender yet (not checked: %s; press "Check PCs\' tools" on the Jobs page)' % ', '.join(unk)
        return False, 'no PC has Blender (%s checked). Install Blender on a helper PC (Blender Foundation folder or D:\\LocalAI-Blender)' % ', '.join(miss)
    return True, 'Blender on: %s%s' % (', '.join(have), ('. No Blender: %s' % ', '.join(miss)) if miss else '')


# ---------------------------------------------------------------- files: the inputs folder and a Browse list
def rf_inputs_dir(): return os.path.abspath(J(glia_out_cfg(), 'inputs'))


def rf_dir_ok(d):
    d = os.path.abspath(d)
    if re.search(r'[\\/](keys|old[\\/]settings)([\\/]|$)', d.lower()): return False
    return inside(d, ROOT) or inside(d, rf_inputs_dir())


def rf_fix_n(v):
    v = str(v or '').strip().strip('"')
    if re.match(r'^[Nn]:[\\/]', v): v = glia_share_root() + '\\' + v[3:]
    return v


def rf_browse(d='', want='blend'):
    """folders + .blend (or music) files in one allowed folder (inside C:\\LocalAI or N:\\Glia\\inputs); '' = the starting places"""
    exts = RF_AUDIO if want == 'audio' else ('.blend',)
    if not d:
        starts = [{'name': 'N:\\Glia\\inputs (cluster share)', 'path': rf_inputs_dir(), 'dir': True, 'ok': os.path.isdir(rf_inputs_dir())},
                  {'name': 'C:\\LocalAI (this hub)', 'path': ROOT, 'dir': True, 'ok': True}]
        for sub in ('Assets', 'Glia'):
            if os.path.isdir(J(ROOT, sub)): starts.append({'name': J(ROOT, sub), 'path': J(ROOT, sub), 'dir': True, 'ok': True})
        return {'dir': '', 'up': '', 'items': starts}
    d = os.path.abspath(rf_fix_n(d))
    if not rf_dir_ok(d): raise RuntimeError('that folder is not one the render farm may look in (C:\\LocalAI or N:\\Glia\\inputs)')
    if not os.path.isdir(d): raise RuntimeError('folder not found: %s' % d)
    items = []
    try: names = sorted(os.listdir(d), key=str.lower)
    except OSError as e: raise RuntimeError('cannot read %s: %s' % (d, e))
    for n in names:
        p = J(d, n)
        if n.startswith(('.', '_DELETE')) or n.lower() in ('keys', 'node_modules', '__pycache__'): continue
        if os.path.isdir(p):
            if rf_dir_ok(p): items.append({'name': n, 'path': p, 'dir': True})
        elif n.lower().endswith(exts) and plan_read_ok(p):
            try: st = os.stat(p)
            except OSError: continue
            items.append({'name': n, 'path': p, 'dir': False, 'mb': round(st.st_size / 1048576.0, 1),
                          'date': time.strftime('%Y-%m-%d %H:%M', time.localtime(st.st_mtime))})
        if len(items) >= 400: break
    up = os.path.dirname(d)
    return {'dir': d, 'up': up if up != d and rf_dir_ok(up) else '', 'items': items}


def rf_inputs():
    """the .blend and music files waiting in N:\\Glia\\inputs (the place for files over 400 MB)"""
    d = rf_inputs_dir()
    if not os.path.isdir(d): return {'dir': d, 'reachable': False, 'blends': [], 'audio': []}
    try: r = rf_browse(d, 'blend')['items']; a = rf_browse(d, 'audio')['items']
    except RuntimeError: r, a = [], []
    return {'dir': d, 'reachable': True, 'blends': [x for x in r if not x['dir']], 'audio': [x for x in a if not x['dir']]}


# ---------------------------------------------------------------- plan (before submitting) and start
def rf_cannot(name, joblike):
    """'' or why this PC can never take this job's chunks (checked apart from Glia's temporary reasons, which come first in
    glia_pc_why: a paused PC without Blender must still show as "cannot")"""
    c = GL['caps'].get(name) or {}
    if c.get('state') != 'ok': return 'capability check not done yet (press "Check PCs\' tools")'
    if 'blender' not in glia_tools(name): return 'has no Blender'
    want = joblike.get('blender_ver') or ''
    if want and want not in glia_blender_vers(name): return 'has Blender %s, job needs %s' % ('/'.join(glia_blender_vers(name)) or '?', want)
    if joblike.get('need_share') and not c.get('share'): return 'cannot reach the cluster share'
    if joblike.get('heat') == 'gpu' and not glia_gpu_cards(name): return 'no card Glia may use for GPU parts (Limits and power)'
    return ''


def rf_recipe():
    rec = glia_recipes().get(RF_KIND)
    if not rec: raise RuntimeError('the Glia recipe %s is missing (Panel\\glia\\recipes\\%s.json)' % (RF_KIND, RF_KIND))
    return rec


def rf_params(b):
    """the wizard / runner fields -> recipe params (unknown keys dropped; Glia checks every value again on submit)"""
    rec = rf_recipe()
    raw = b.get('params') if isinstance(b.get('params'), dict) else b
    return {k: raw.get(k) for k in rec['params'] if raw.get(k) not in (None, '')}


def rf_plan(b):
    """what would run: frames, chunks, Blender version, file mode, and which PCs take chunks (now / later / never), all before
    anything is queued. Never raises for a bad value: it is listed in 'problems'."""
    rec = rf_recipe()
    raw = rf_params(b)
    problems, params = [], {}
    for k, spec in rec['params'].items():
        try: params[k] = _glia_param(k, spec, raw.get(k))
        except Exception as e: problems.append(str(e)); params[k] = spec.get('default')
    try: fs, fe, ch = int(params.get('start') or 0), int(params.get('end') or 0), max(1, int(params.get('chunk') or 1))
    except (TypeError, ValueError): fs, fe, ch = 1, 1, 1
    if fe < fs: problems.append('The last frame comes before the first one.'); fe = fs
    nfr = fe - fs + 1
    ch2 = max(1, ch, -(-nfr // GLIA_MAX_PARTS))
    chunks = [[a, min(fe, a + ch2 - 1)] for a in range(fs, fe + 1, ch2)]
    fmode, fmb = '', 0
    sc = params.get('scene')
    if not raw.get('scene'): problems.insert(0, 'Pick a .blend file first.')
    for k, spec in rec['params'].items():                  # the same size check glia_submit makes, for the .blend and the music
        v = params.get(k)
        if spec.get('type') != 'file' or not v or str(v).lower() in [str(a).lower() for a in spec.get('allow') or []] or not os.path.isfile(str(v)): continue
        try:
            fr = glia_file_rec(k, v, spec, (rec.get('inputs') or {}).get('max_mb', 400))
            if k == 'scene': fmode, fmb = fr['mode'], round(fr['size'] / 1048576.0, 1)
        except Exception as e: problems.append(str(e))
    ver = glia_pick_ver() if str(params.get('version') or 'auto').lower() == 'auto' else _glia_mm(params.get('version'))
    gpu = params.get('device') == 'gpu'
    joblike = {'needs': ['blender'], 'heat': 'gpu' if gpu else 'cpu', 'blender_ver': ver, 'need_share': fmode == 'share'}
    allpcs = rf_pcs()
    pcs = []
    for p in allpcs:
        why = 'offline' if not p['online'] else rf_cannot(p['name'], joblike)
        if why: when = 'never'
        else:
            why = glia_pc_why(p['nid'], p['name'], joblike)
            when = 'later' if why else 'now'
        pcs.append({'name': p['name'], 'when': when, 'why': why or 'free: takes a chunk as soon as the job starts',
                    'blender_vers': p['blender_vers'], 'threads': p['threads'], 'ffmpeg': p['ffmpeg']})
    use = [p for p in pcs if p['when'] != 'never']
    tot = sum(max(1, int(p['threads'] or 1)) for p in use) or 1
    for p in pcs: p['est_chunks'] = round(len(chunks) * max(1, int(p['threads'] or 1)) / tot) if p['when'] != 'never' else 0
    stitch = params.get('stitch') == 'yes'
    ff = [p['name'] for p in allpcs if p['ffmpeg']]
    if not ver: problems.append('No PC has Blender yet (or its version is unknown): nothing can render.')
    if not use: problems.append('No PC can take these chunks (see the reasons below).')
    if stitch and not ff: problems.append('No PC has ffmpeg, so the video cannot be stitched: set Video to "frames only", or install ffmpeg from the PC lanes below.')
    return {'can_start': not problems, 'problems': problems, 'frames': [fs, fe], 'n_frames': nfr, 'chunk': ch2, 'chunk_grew': ch2 != ch,
            'chunks': chunks, 'parts': len(chunks) + (1 if stitch else 0), 'stitch': stitch, 'stitch_pcs': ff, 'blender': ver,
            'device': 'GPU' if gpu else 'CPU', 'file': sc or '', 'file_mode': fmode, 'file_mb': fmb, 'pcs': pcs,
            'out': J(glia_out_cfg(), '<job>-%s' % RF_KIND), 'retry_max': rf_retry_max()}


def rf_start(b, by='page'):
    params = rf_params(b)
    if not params.get('scene'): raise RuntimeError('Pick a .blend file first.')
    title = str(b.get('title') or '').strip() or 'Render %s' % os.path.splitext(os.path.basename(str(params['scene'])))[0]
    r = glia_submit({'kind': RF_KIND, 'params': params, 'title': title[:80]}, by)
    rf_note('%s queued %s (%s, %d parts) by %s' % (title[:60], r['job'], os.path.basename(str(params['scene'])), r['parts'], by))
    rf_save()
    return r


RF_GOAL_PATH = re.compile(r'"([^"]+\.blend)"|(\\\\[^\s"]+?\.blend|[A-Za-z]:[\\/][^"\n]*?\.blend)(?=[\s,;!?)]|\.(?:\s|$)|$)|(?<![\w\\/:.-])([\w.-]+\.blend)(?=[\s,;!?)]|\.(?:\s|$)|$)', re.I)


def rf_goal(goal):
    """plain words -> params: 'N:\\Glia\\inputs\\clip.blend frames 1-120 chunk 10 gpu', '"C:\\LocalAI\\x\\my scene.blend" 1 to 48',
    'clip.blend' (looked up in N:\\Glia\\inputs), 'test' (Glia's own test scene)"""
    g = str(goal or '').strip()
    if not g: raise RuntimeError('Say which .blend to render, e.g. N:\\Glia\\inputs\\clip.blend frames 1-120 (optional: chunk 10, gpu, no video).')
    m = RF_GOAL_PATH.search(g)
    if m:
        path = m.group(1) or m.group(2) or m.group(3)
        if m.group(3): path = J(rf_inputs_dir(), path)
        rest = (g[:m.start()] + ' ' + g[m.end():]).lower()
    elif re.match(r'^\s*test\b', g, re.I): path, rest = 'test', g.lower()[4:]
    else: raise RuntimeError('No .blend file in "%s". Give its full path (inside C:\\LocalAI or N:\\Glia\\inputs) or a file name from N:\\Glia\\inputs.' % g[:120])
    p = {'scene': path}
    mm = re.search(r'(\d+)\s*(?:-|to|\.\.|through|thru)\s*(\d+)', rest)
    if mm: p['start'], p['end'] = int(mm.group(1)), int(mm.group(2))
    else:
        mm = re.search(r'\bframe\s+(\d+)\b', rest)
        if mm: p['start'] = p['end'] = int(mm.group(1))
    mm = re.search(r'chunks?\s*(?:of|size|=)?\s*(\d+)', rest) or re.search(r'(\d+)\s*frames?\s*(?:per|a|each)\s*chunk', rest)
    if mm: p['chunk'] = int(mm.group(1))
    mm = re.search(r'(\d+)\s*samples', rest)
    if mm: p['samples'] = int(mm.group(1))
    if re.search(r'\bgpu\b', rest): p['device'] = 'gpu'
    if re.search(r'\b(no video|no stitch|frames only)\b', rest): p['stitch'] = 'no'
    return p


# ---------------------------------------------------------------- status, collect, retry
def rf_job(jid):
    job = GL['jobs'].get(str(jid or ''))
    if not job: raise RuntimeError('no render job called %s (it may have been cleared from the Jobs page)' % jid)
    if job.get('kind') != RF_KIND: raise RuntimeError('%s is a %s job, not a render' % (jid, job.get('kind')))
    return job


def rf_job_dir(job):
    return job.get('out') or J(glia_out_cfg(), '%s-%s' % (job['id'], job['kind']))


def rf_parts(jid):
    with GL['lock']: ps = sorted([dict(p) for p in GL['parts'].values() if p['job'] == jid], key=lambda p: p['idx'])
    with RF['lock']: rt = dict(RF['retries'])
    return [{'id': p['id'], 'name': p['name'], 'role': p.get('role') or 'chunk', 'frames': p.get('frames'), 'state': p['state'], 'pc': p.get('pc') or '',
             'pct': p.get('pct'), 'note': p.get('note') or '', 'tries': p.get('tries') or [], 'auto_retries': int(rt.get(p['id']) or 0)} for p in ps]


def rf_retry_left(jid):
    mx = rf_retry_max()
    return [p for p in rf_parts(jid) if p['state'] == 'failed' and p['auto_retries'] < mx]


RF_COL_CACHE_S = 20


def _rf_ls(d):
    """names in a folder; [] when it is not there; None when the share did not answer"""
    try: return sorted(os.listdir(d)) if os.path.isdir(d) else []
    except OSError: return None


def rf_collect(jid, logs=True):
    """where the frames, the video and each chunk's log landed (logs=False: no per-chunk stats, for the page's 5 s poll)"""
    job = rf_job(jid)
    d = rf_job_dir(job)
    fr = J(d, 'frames'); vd = J(d, 'video')
    fl, vl = _rf_ls(fr), _rf_ls(vd)
    frames = [f for f in fl or [] if f.lower().endswith(('.png', '.exr', '.jpg', '.tif', '.tiff'))]
    videos = [J(vd, f) for f in vl or [] if f.lower().endswith(('.mp4', '.mov', '.mkv', '.webm'))]
    lg = [J(d, p['name'], '_job.log') for p in rf_parts(jid) if os.path.isfile(J(d, p['name'], '_job.log'))] if logs and fl is not None else []
    fs, fe = (job.get('frames') or [0, -1])[:2]
    return {'folder': d, 'exists': os.path.isdir(d), 'frames_dir': fr, 'frames': len(frames), 'frames_wanted': fe - fs + 1,
            'first': frames[0] if frames else '', 'last': frames[-1] if frames else '', 'videos': videos, 'logs': lg,
            'unreachable': fl is None or vl is None}


def rf_collect_cached(jid):
    """the page polls every 5 s: the output folders (often on the share) are looked at at most every RF_COL_CACHE_S seconds"""
    with RF['lock']: hit = (RF.setdefault('col', {})).get(jid)
    if hit and time.time() - hit[0] < RF_COL_CACHE_S: return hit[1]
    c = rf_collect(jid, logs=False)
    with RF['lock']:
        RF['col'][jid] = (time.time(), c)
        for k in [k for k, v in RF['col'].items() if time.time() - v[0] > 600]: RF['col'].pop(k, None)
    return c


def rf_status(jid, light=False):
    job = rf_job(jid)
    st, cnt = glia_job_status(job['id'])
    parts = rf_parts(job['id'])
    chunks = [p for p in parts if p['role'] != 'join']
    join = [p for p in parts if p['role'] == 'join']
    fs, fe = (job.get('frames') or [0, -1])[:2]
    done_fr = sum(p['frames'][1] - p['frames'][0] + 1 for p in chunks if p['state'] == 'done' and p.get('frames'))
    left = rf_retry_left(job['id'])
    if st in ('running', 'queued'): state = st
    elif st == 'done': state = 'done'
    elif left and not job.get('cancelled') and st != 'cancelled': state = 'running'      # the auto-retry loop picks these up within a minute
    else: state = 'failed'
    if job.get('cancelled') or st == 'cancelled': left = []
    cdone = sum(1 for p in chunks if p['state'] == 'done')
    run = ['%s on %s' % (p['name'], p['pc']) for p in parts if p['state'] in ('running', 'sending')]
    bad = [p['name'] for p in chunks if p['state'] == 'failed']
    text = '%s: %d of %d frames done (%d of %d chunks)' % ({'queued': 'Waiting for a free PC', 'running': 'Rendering', 'done': 'Done',
                                                           'failed': 'Stopped'}[state], done_fr, fe - fs + 1, cdone, len(chunks))
    if run: text += '; running: %s' % ', '.join(run[:6])
    if bad: text += '; failed chunks: %s%s' % (', '.join(bad[:8]), ' (retrying by itself)' if left else ' (press Retry failed chunks)')
    if join: text += '; video: %s' % {'waiting': 'waits for every chunk', 'queued': 'waits for a PC with ffmpeg', 'done': 'stitched'}.get(join[0]['state'], join[0]['state'])
    if st == 'cancelled': text += ' (cancelled)'
    col = rf_collect_cached(job['id']) if light else rf_collect(job['id'], logs=False)
    if col.get('unreachable'): text += '; the output folder cannot be reached right now'
    files = ([col['frames_dir']] if col['frames'] else []) + col['videos']
    return {'id': job['id'], 'state': state, 'glia_state': st, 'counts': cnt, 'text': text, 'frames_done': done_fr, 'frames_total': fe - fs + 1,
            'files': files, 'folder': col['folder'], 'parts': parts, 'title': job.get('title'), 'at': job.get('at'), 'blender': job.get('blender_ver') or '',
            'device': 'GPU' if job.get('heat') == 'gpu' else 'CPU', 'scene': (job.get('params') or {}).get('scene', ''), 'retries_left': len(left),
            'pill': 'cancelled' if (job.get('cancelled') or st == 'cancelled') and state != 'done' else state}


def rf_retry(jid, part=None, by='page'):
    job = rf_job(jid)
    if part and (GL['parts'].get(part) or {}).get('job') != job['id']: raise RuntimeError('%s is not a chunk of %s' % (part, job['id']))
    r = glia_retry(None if part else job['id'], part or None)
    rf_note('%s: %s queued again by %s (%d)' % (job['id'], part or 'failed chunks', by, r.get('queued_again', 0)))
    rf_save()
    return r


# ---------------------------------------------------------------- the auto-retry loop
def rf_auto_tick():
    """every failed chunk of a render job (not cancelled) goes back in the queue, at most rf_retry_max times per chunk"""
    mx = rf_retry_max()
    if mx <= 0: return 0
    with GL['lock']:
        jobs = {j['id'] for j in GL['jobs'].values() if j.get('kind') == RF_KIND and not j.get('cancelled')}
        failed = [(p['id'], p['job'], p['name'], str(p.get('note') or '')) for p in GL['parts'].values() if p['job'] in jobs and p['state'] == 'failed']
    n = 0
    for pid, jid, name, note in failed:
        with GL['lock']:                       # re-checked under Glia's lock: a cancel or a manual retry in between wins
            p = GL['parts'].get(pid); job = GL['jobs'].get(jid) or {}
            if not p or p.get('state') != 'failed' or job.get('cancelled'): continue
            with RF['lock']:
                k = int(RF['retries'].get(pid) or 0)
                if k >= mx: continue
                RF['retries'][pid] = k + 1
            last = list(p.get('tries') or [])[-1:]
            glia_retry(None, pid)              # RLock: same thread; glia_retry clears the job's cancelled flag, checked False above
            p['tries'] = last                  # one more try per auto-retry (not Glia's try + retry again); another PC first
        rf_note('auto-retry %d of %d: %s / %s (it failed: %s)' % (k + 1, mx, jid, name, note[:120] or 'no reason given'))
        n += 1
    with GL['lock']: live = set(GL['parts'])
    with RF['lock']:
        gone = [x for x in RF['retries'] if x not in live]
        for pid in gone: RF['retries'].pop(pid, None)             # jobs cleared from the Jobs page
    if n or gone: rf_save()
    return n


def rf_loop():
    time.sleep(60)
    while True:
        try: rf_auto_tick()
        except Exception as e: plog('Render farm auto-retry: %s' % e)
        time.sleep(30)


rf_load()
ext_background(rf_loop)


# ---------------------------------------------------------------- page, runner, workload
def rf_state():
    with GL['lock']: jids = [j['id'] for j in sorted(GL['jobs'].values(), key=lambda j: -j['created']) if j.get('kind') == RF_KIND][:15]
    jobs = []
    for jid in jids:
        try: jobs.append(rf_status(jid, light=True))
        except Exception as e:                                   # shown, never silently dropped
            jobs.append({'id': jid, 'state': 'failed', 'pill': 'failed', 'title': jid, 'text': 'status could not be read: %s' % str(e)[:160],
                         'frames_done': 0, 'frames_total': 0, 'files': [], 'folder': '', 'parts': [], 'device': '', 'blender': '', 'retries_left': 0})
    ok, why = rf_ok()
    with RF['lock']: lg = list(RF['log'][-15:])
    return {'ok': True, 'ready': ok, 'why': why, 'pcs': rf_pcs(), 'jobs': jobs, 'retry_max': rf_retry_max(), 'inputs_dir': rf_inputs_dir(),
            'out_root': glia_out_cfg(), 'log': lg[::-1], 'glia_on': bool(CFG.get('glia_on', True)), 'nodes_on': bool(CFG.get('nodes_on'))}


RF_READS = ('state', 'pcs', 'plan', 'status', 'collect', 'inputs', 'browse')
RF_OPEN_READS = ('state', 'pcs', 'plan', 'status', 'collect')       # no workspace PIN (Glia's page read is open too); file lists need it


def rf_goal_or(b):
    """runner / chat: a "goal" in plain words stands in for the fields"""
    if b.get('goal') and not b.get('scene') and not isinstance(b.get('params'), dict): return dict(rf_goal(b['goal']), title=b.get('title'))
    return b


def rf_action(b, by='page'):
    a = str(b.get('action') or 'state')
    if a == 'state': return rf_state()
    if a == 'pcs':
        ok, why = rf_ok(); return {'ok': True, 'ready': ok, 'why': why, 'pcs': rf_pcs()}
    if a == 'plan': return dict(rf_plan(rf_goal_or(b)), ok=True)
    if a == 'start':
        b = rf_goal_or(b)
        ok, why = rf_ok()
        if not ok: raise RuntimeError('cannot render yet: %s' % why)
        return dict(rf_start(b, by), ok=True)
    if a == 'status':
        if b.get('job'): return dict(rf_status(b['job']), ok=True)
        return {'ok': True, 'jobs': rf_state()['jobs']}
    if a == 'collect': return dict(rf_collect(b.get('job')), ok=True)
    if a == 'retry': return dict(rf_retry(b.get('job'), b.get('part'), by), ok=True)
    if a == 'cancel':
        job = rf_job(b.get('job')); r = glia_cancel(job['id']); rf_note('%s cancelled by %s' % (job['id'], by)); rf_save(); return dict(r, ok=True)
    if a == 'inputs': return dict(rf_inputs(), ok=True)
    if a == 'browse': return dict(rf_browse(b.get('dir') or '', 'audio' if b.get('want') == 'audio' else 'blend'), ok=True)
    if a == 'settings':
        try: n = int(b.get('retry_max'))
        except (TypeError, ValueError): raise RuntimeError('retry failed chunks: a number from 0 to 5')
        CFG['rf_retry_max'] = max(0, min(5, n)); save_json(CFG_FILE, CFG)
        rf_note('auto-retry set to %d by %s' % (CFG['rf_retry_max'], by)); rf_save()
        return {'ok': True, 'retry_max': CFG['rf_retry_max']}
    raise RuntimeError('unknown render farm action: %s (have: pcs, plan, start, status, retry, collect, cancel, inputs, browse, settings)' % a)


def _rf_get(h, q):
    """read-only, like Glia's page read"""
    try: return rf_state()
    except Exception as e: return {'ok': False, 'error': str(e)[:300]}


def _rf_post(h, b):
    a = str(b.get('action') or 'state')
    if a in RF_OPEN_READS:
        try: return rf_action(b, 'page')
        except Exception as e: return {'ok': False, 'error': str(e)[:300]}
    _f_bind(h, b, True)                   # a wrong / missing PIN -> 403 'Wrong PIN ...': the page asks for it and tries again
    if a not in RF_READS and not is_owner(): return {'_status': 403, 'error': 'only the owner can start or change renders'}
    try: return rf_action(b, str(b.get('by') or 'page')[:20])
    except Exception as e: return {'ok': False, 'error': str(e)[:300]}


def _rf_runner(req):
    """Claude-Tasks: {"tool":"renderfarm","action":"pcs|plan|start|status|retry|collect", "goal": "N:\\Glia\\inputs\\x.blend 1-48"}"""
    try: return rf_action(req, str(req.get('by') or 'runner')[:20])
    except Exception as e: return {'ok': False, 'error': str(e)[:300]}


ext_route('GET', '/api/x/renderfarm', _rf_get)
ext_route('POST', '/api/x/renderfarm', _rf_post)
ext_route('GET', '/x/renderfarm.js', lambda h, q: ('FILE', J(HERE, 'ui', 'x_renderfarm.js')))
ext_page_script('/x/renderfarm.js')
ext_runner_tool('renderfarm', _rf_runner)
RUNNER_READ_ONLY['renderfarm'] = lambda r: str(r.get('action') or 'state') in RF_READS


def _rf_wl_start(goal, by):
    p = rf_goal(goal)
    r = rf_start(p, by)
    return {'id': r['job'], 'text': 'queued render %s: %s, %d parts%s' % (r['job'], os.path.basename(str(p['scene'])), r['parts'],
                                                                          ', Blender %s' % r['blender'] if r.get('blender') else '')}


def _rf_wl_status(jid):
    s = rf_status(jid)
    return {'state': s['state'], 'text': s['text'], 'files': s['files'], 'frames_done': s['frames_done'], 'frames_total': s['frames_total'],
            'folder': s['folder'], 'parts': [{k: p[k] for k in ('name', 'state', 'pc', 'pct', 'note')} for p in s['parts']]}


workload_add({'id': 'render-farm', 'name': 'Blender render farm', 'kind': 'render',
              'what': 'Renders the frames of a .blend in chunks on every free PC with Blender, then stitches a video.',
              'ok': rf_ok, 'start': _rf_wl_start, 'status': _rf_wl_status})
