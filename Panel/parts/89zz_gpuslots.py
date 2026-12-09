# 89zz_gpuslots.py - GPU SLOTS: the Dell's P40 joins the 5060 and the MSI as a third picture card (Nov 23, code chat; handoff task B,
# plan Panel\PLAN-gpu-slots-nov23.md). Loads after every other part.
#
# The owner: "the cluster needs to work on many tasks at once towards one goal". Pictures already went to the 5060 and the MSI at
# the same time (pic_helper_loop, 70_); the P40 sat idle while they drew (Run-Queue leaves it every picture when helpers exist).
# Now the P40 takes a picture too, like one more Neuron:
#   - only with the fast Lightning workflow (Queue\wf_picture_fast.json + a Lightning LoRA, "P40 fast pictures" on), and NEVER
#     a hero asset: the picture job must say "hero": false (Run-Queue writes it since Nov 23; an older picjob.json is left alone);
#   - only when ComfyUI on the Dell has nothing queued and no P40 picture or shape claim of Run-Queue is live (one model at a time);
#   - it claims the job exactly like a Neuron ({"by": "node", "nid": "P40"}), so Run-Queue's arrival path does the rest as for any
#     other PC: cut-out, the check against the concept, redraw if it fails. The claim carries ComfyUI's prompt id, so a restart
#     picks the picture up again from ComfyUI's history.
# Also here:
#   - audit R3: no GPU picture and no Blender job is handed to a PC whose runner lane is busy (a chat's node_run there);
#   - the TripoSG race (pipeline plan): engine.txt = triposg is written as soon as a prop's picture job exists, so Run-Queue's
#     shape step never claims a TripoSG prop for a 13-minute Hunyuan shape on the P40 first (rprop_cash_register_t1, Nov 17);
#   - gpuslots_state(): one row per card for the Neurons page (ui\x_lanes.js).
# Switches (panel-config, default on): gpu_slots (the P40 picture slot), gpu_early_engine (the TripoSG engine.txt).
CFG.setdefault('gpu_slots', True)
CFG.setdefault('gpu_early_engine', True)
P40SLOT = {'lock': threading.Lock(), 'job': None, 'done': 0, 'failed': 0, 'last': '', 'why': ''}
P40_SLOT_TIMEOUT_S = 25 * 60


def _p40_claims_live():
    """Run-Queue's own P40 work: a picture or a shape claimed with the plain word "p40", still going (newer than 60 min)"""
    sd = J(QUEUE, 'State'); out = []
    for nm in (os.listdir(sd) if os.path.isdir(sd) else []):
        d = J(sd, nm)
        for claim, done in (('picture.claim', 'cut.png'), ('shape.claim', 'raw.glb')):
            f = J(d, claim)
            try:
                if os.path.isfile(J(d, done)) or time.time() - os.path.getmtime(f) > 3600: continue
                with open(f, encoding='utf-8', errors='replace') as fh: t = fh.read(64).strip()
                if t and not t.startswith('{'): out.append('%s %s' % (nm, claim.split('.')[0]))
            except OSError: pass
    return out


def p40_slot_why():
    """'' when the P40 may take a picture now, else why not (shown on the page)"""
    if not CFG.get('gpu_slots', True): return 'switched off (gpu_slots)'
    if DEMO: return 'demo mode'
    with P40SLOT['lock']:
        if P40SLOT['job']: return 'drawing %s' % P40SLOT['job']['name']
    st = p40fast_state()
    if not (st.get('on') and st.get('lora') and st.get('workflow')): return 'P40 fast pictures are off (or no Lightning file)'
    if not port_open(8188): return 'ComfyUI on the Dell is not running'
    q = comfy_queue()
    if q is None: return 'ComfyUI does not answer'
    if q.get('running') or q.get('pending'): return 'ComfyUI is busy (%d running, %d waiting)' % (q.get('running') or 0, q.get('pending') or 0)
    live = _p40_claims_live()
    if live: return 'the asset queue uses the P40 (%s)' % live[0]
    return ''


def _p40_workflow(job):
    st = p40fast_state(); lora = st['lora']
    with open(J(QUEUE, 'wf_picture_fast.json'), encoding='utf-8-sig') as f: txt = f.read()
    steps = 4 if re.search(r'4.?step', lora, re.I) else 8
    wf = json.loads(txt.replace('__LORA__', lora).replace('"steps": 8', '"steps": %d' % steps))
    wf = {k: v for k, v in wf.items() if k in ('1', '2', '3', '4', '5', '6', '7', '8', '9', '10', '40')}     # the picture only; the queue cuts it out
    for nid, n in wf.items():
        ins = n.get('inputs') or {}
        for k, v in list(ins.items()):
            if v == '__POS__': ins[k] = str(job.get('pos') or '')
            elif v == '__NEG__': ins[k] = str(job.get('neg') or '')
            elif k == 'seed': ins[k] = int(job.get('seed') or 0)
            elif k == 'filename_prefix': ins[k] = 'p40slot/%s_pic' % job['name']
    return wf


def _p40_fetch(pid):
    """the finished picture's path from ComfyUI's history, None while it is still running"""
    h = http_json(COMFY + '/history/' + pid, timeout=10) or {}
    rec = h.get(pid)
    if not rec: return None
    st = (rec.get('status') or {})
    if st.get('status_str') == 'error': raise RuntimeError('ComfyUI stopped the picture with an error')
    for out in (rec.get('outputs') or {}).values():
        for im in out.get('images') or []:
            if im.get('type') == 'output':
                return J(COMFY_DIR, 'output', im.get('subfolder') or '', im['filename'])
    if st.get('completed'): raise RuntimeError('ComfyUI finished but saved no picture')
    return None


def _p40_run(job, claim, pid=None):
    d = job['dir']; name = job['name']; t0 = time.time()
    try:
        if not pid:
            need_p40('P40 picture slot: %s' % name)
            pid = comfy_submit(_p40_workflow(job))
            claim['prompt_id'] = pid
            with open(J(d, 'picture.claim'), 'w', encoding='utf-8') as f: f.write(json.dumps(claim))
            plog('GPU slots: the P40 is drawing %s (fast model)' % name)
        while time.time() - t0 < P40_SLOT_TIMEOUT_S:
            time.sleep(5)
            if os.path.isfile(J(d, 'cut.png')) or os.path.isfile(J(d, 'remote.failed')): raise RuntimeError('the queue moved on without it')
            src = _p40_fetch(pid)
            if src:
                tmp = J(d, 'remote.png.part'); shutil.copyfile(src, tmp); os.replace(tmp, J(d, 'remote.png'))
                secs = time.time() - float(claim.get('t') or t0)
                P40SLOT['done'] += 1; P40SLOT['last'] = '%s in %.1f min' % (name, secs / 60)
                PIC_STATS['done'] += 1; PIC_STATS['last'] = '%s by the P40%s' % (name, ' in %.1f min' % (secs / 60))
                plog('GPU slots: the P40 drew %s in %.1f min' % (name, secs / 60))
                return
        raise RuntimeError('no picture after %d minutes' % (P40_SLOT_TIMEOUT_S // 60))
    except Exception as e:
        P40SLOT['failed'] += 1; P40SLOT['last'] = '%s failed: %s' % (name, str(e)[:120])
        if not os.path.isfile(J(d, 'cut.png')): pic_fail(d, name, 'the P40 slot: %s' % e)
    finally:
        with P40SLOT['lock']: P40SLOT['job'] = None


def p40_slot_tick():
    why = p40_slot_why(); P40SLOT['why'] = why
    if why: return
    jobs = [j for j in pic_jobs_open() if j.get('hero') is False]          # never a hero, never a job without the hero mark
    if not jobs: P40SLOT['why'] = 'no non-hero picture waiting'; return
    job = jobs[-1]                                                         # like the Neurons: from the back (the queue draws from the front)
    claim = {'by': 'node', 'nid': 'P40', 'node': 'P40 (Dell)', 't': time.time(), 'at': now(), 'job': 'p40-%s-%d' % (job['name'][:40], int(time.time()))}
    try:
        fd = os.open(J(job['dir'], 'picture.claim'), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        with os.fdopen(fd, 'w', encoding='utf-8') as f: f.write(json.dumps(claim))
    except FileExistsError: return
    with P40SLOT['lock']: P40SLOT['job'] = {'name': job['name'], 't': time.time(), 'job': claim['job']}
    threading.Thread(target=_p40_run, args=(job, claim), daemon=True, name='p40 slot').start()


def p40_slot_resume():
    """after a restart: a P40 claim with a ComfyUI prompt id is watched again (ComfyUI kept drawing)"""
    sd = J(QUEUE, 'State')
    for nm in (os.listdir(sd) if os.path.isdir(sd) else []):
        d = J(sd, nm); c = pic_claim_read(d)
        if not c or c.get('nid') != 'P40' or not c.get('prompt_id') or any(os.path.isfile(J(d, f)) for f in ('cut.png', 'remote.png', 'remote.failed')): continue
        with P40SLOT['lock']:
            if P40SLOT['job']: return
            P40SLOT['job'] = {'name': nm, 't': float(c.get('t') or time.time()), 'job': c.get('job')}
        plog('GPU slots: watching the P40 picture of %s again (after a restart)' % nm)
        threading.Thread(target=_p40_run, args=({'dir': d, 'name': nm}, c, c['prompt_id']), daemon=True, name='p40 slot').start()
        return


def early_engine_tick():
    """the TripoSG race: a prop gets engine.txt = triposg as soon as its picture job exists (89z's own rule, earlier)"""
    if not (CFG.get('gpu_early_engine', True) and (CFG.get('triposg') or {}).get('auto', True)): return
    sd = J(QUEUE, 'State')
    for nm in (os.listdir(sd) if os.path.isdir(sd) else []):
        d = J(sd, nm)
        if not tsg_is_prop(nm) or not os.path.isfile(J(d, 'picjob.json')): continue
        if any(os.path.exists(J(d, f)) for f in ('engine.txt', 'engine.fallback', 'raw.glb', 'shape.claim', 'build.done')): continue
        try:
            with open(J(d, 'engine.txt'), 'w', encoding='utf-8') as f: f.write('triposg')
            plog('GPU slots: %s will get a TripoSG shape (engine.txt written early)' % nm)
        except OSError: pass


# ---- stage 2 (CFG gpu_early, off until the timed test says it helps): a prop whose picture was accepted gets its back view and
# then its shape at once, instead of waiting until every picture of the batch is done (Run-Queue works step by step: all
# pictures, then all views, then all shapes). Only props (TripoSG prefixes): characters need Run-Queue's own view rules.
# Run-Queue then finds back.png / raw.glb already there and skips them; a views job still running is joined, not repeated.
CFG.setdefault('gpu_early', False)
EARLY = {'views': 0, 'shapes': 0, 'last': ''}
def early_tick():
    if not CFG.get('gpu_early', False) or os.path.exists(J(QUEUE, 'PAUSED')): return
    jobs = s3d_jobs_txt() or {}
    sd = J(QUEUE, 'State'); running_views = sum(1 for v in VIEW_JOBS.values() if v.get('status') not in ('done', 'failed'))
    for nm in sorted(jobs):
        d = J(sd, nm)
        if not tsg_is_prop(nm) or not os.path.isfile(J(d, 'cut.png')) or os.path.isfile(J(d, 'picjob.json')) or os.path.isfile(J(d, 'build.done')): continue
        try: fails = int((open(J(d, 'fails.txt'), encoding='utf-8').read().split() or ['0'])[0])
        except (OSError, ValueError): fails = 0
        if fails >= 2: continue
        has_back = os.path.isfile(J(d, 'back.png')) or os.path.isfile(J(d, 'views.failed'))
        if not has_back:
            if running_views >= 1: continue
            if re.search(r'\b(character|citizen|person|man|woman|kid|people|npc|figure|clerk)\b', str(jobs[nm].get('desc') or ''), re.I): continue
            try:
                views_start({'name': nm, 'kind': 'prop', 'keys': ['back']}); running_views += 1; EARLY['views'] += 1; EARLY['last'] = 'views %s' % nm
                plog('GPU slots: back view of %s started early (its picture is done)' % nm)
            except Exception as e: plog('GPU slots: early views for %s not started: %s' % (nm, e))
            continue
        if os.path.isfile(J(d, 'raw.glb')) or os.path.isfile(J(d, 'shapejob.json')) or os.path.exists(J(d, 'shape.claim')): continue
        try:
            sj = {'name': nm, 'seed': 12345, 'order': 0, 'batch': 'early-' + time.strftime('%Y%m%d-%H%M%S')}
            with open(J(d, 'shapejob.json.part'), 'w', encoding='utf-8') as f: json.dump(sj, f)
            os.replace(J(d, 'shapejob.json.part'), J(d, 'shapejob.json'))
            EARLY['shapes'] += 1; EARLY['last'] = 'shape %s' % nm
            plog('GPU slots: shape of %s offered early (picture and back view are done)' % nm)
        except OSError as e: plog('GPU slots: early shape for %s not offered: %s' % (nm, e))


def gpu_slot_loop():
    time.sleep(30)
    try: p40_slot_resume()
    except Exception as e: plog('GPU slots: %r' % e)
    while True:
        try:
            early_engine_tick()
            early_tick()
            p40_slot_tick()
        except Exception as e: P40SLOT['why'] = 'error: %s' % str(e)[:120]; plog('GPU slots: %r' % e)
        time.sleep(10)


ext_background(gpu_slot_loop)


# ---- audit R3: one answer to "is this PC busy" - GPU pictures and Blender jobs keep off a PC whose runner lane is working
def _lane_busy(name):
    try:
        busy = globals().get('runner_pc_busy')           # Dec 8: every Unity slot of the PC counts, not only its own lane
        if busy: return '; '.join(x['busy'] for x in busy(name))
        with RUNNER_LOCK: st = RUNNER_LANES.get('pc:' + str(name or '').upper()) or {}
        return st.get('busy') or ''
    except Exception: return ''
_pic_nodes_ready_before_slots = pic_nodes_ready
def pic_nodes_ready():
    return [(nid, nm) for nid, nm in _pic_nodes_ready_before_slots() if not _lane_busy(nm)]
_bh_free_before_slots = bh_free
def bh_free():
    return [(nid, nm) for nid, nm in _bh_free_before_slots() if not _lane_busy(nm)]


# ---- the page: one row per card
def gpuslots_state():
    rows = []
    with P40SLOT['lock']: pj = dict(P40SLOT['job']) if P40SLOT['job'] else None
    rows.append({'card': 'P40 (Dell)', 'doing': ('picture: %s' % pj['name']) if pj else '', 'secs': round(time.time() - pj['t']) if pj else 0,
                 'why_not': '' if pj else (P40SLOT.get('why') or ''), 'last': P40SLOT.get('last') or '', 'done': P40SLOT['done'], 'failed': P40SLOT['failed']})
    try: ps = pic_state()
    except Exception: ps = {'nodes': []}
    held = {}
    with PIC_LOCK:
        for nid, h in PIC_NODE.items():
            held[str(h.get('node') or (NODES.get(nid) or {}).get('beat', {}).get('name') or nid).upper()] = h
    for n in ps.get('nodes') or []:
        nm = str(n.get('name') or '?'); h = held.get(nm.upper())
        kind = ('shape' if h.get('shape') else 'redraw' if h.get('edit') else 'paint' if h.get('mv') else 'picture') if h else ''
        why = ''
        if not h and not n.get('job'):
            why = ('too hot (%s C)' % n['hot']) if n.get('hot') else ('on battery' if n.get('on_battery') else ('runner lane busy: ' + _lane_busy(nm)) if _lane_busy(nm) else str(n.get('state') or ''))
        rows.append({'card': nm, 'doing': ('%s: %s' % (kind, h.get('name'))) if h else (('picture: ' + n['job']) if n.get('job') else ''),
                     'secs': round(time.time() - float(h.get('at') or time.time())) if h else (n.get('secs') or 0), 'why_not': why, 'last': '', 'done': None, 'failed': None})
    return {'on': bool(CFG.get('gpu_slots', True)), 'cards': rows, 'pictures_done': PIC_STATS.get('done'), 'last_picture': PIC_STATS.get('last')}


def _gpuslots_runner(req):
    """{"tool":"gpuslots"} = the state; "on": true/false = the P40 picture slot; "early": true/false = stage 2 (early views + shapes)"""
    ch = False
    if 'on' in req: CFG['gpu_slots'] = bool(req.get('on')); ch = True
    if 'early' in req: CFG['gpu_early'] = bool(req.get('early')); ch = True
    if ch: save_json(CFG_FILE, CFG)
    return dict(gpuslots_state(), ok=True, early=bool(CFG.get('gpu_early', False)), early_counts=dict(EARLY))


ext_runner_tool('gpuslots', _gpuslots_runner)
RUNNER_READ_ONLY['gpuslots'] = lambda r: 'on' not in r and 'early' not in r                  # the state is a quick read (free lane)
ext_route('GET', '/api/g/gpuslots', lambda h, q: gpuslots_state())
