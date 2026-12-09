# 89zzzzzz_status.py - WHO IS DOING WHAT: one status view of every PC (Nov 27, glia-core chat; the owner: "a status screen that tells
# me which PC is doing what task, what model it is running, how long till completion, % or an estimated time"). Loads after Glia.
#
# Read only, from what Local-Brain already knows - nothing new is asked of the PCs:
#   - what the hub handed out: pictures / shapes / 6-view paint / edits on each card (PIC_NODE, PIC_CARD), Blender builds (BH) and
#     script jobs (SJ), Glia parts (GL), tag team (the big chat model parked on a PC), chat answers in progress (NODE_BUSY);
#   - each Neuron's heartbeat: its engines and their models / state (ready, paused, drawing), the picture it is drawing and its step,
#     cards (use, memory, watts), CPU, temperature;
#   - the hub: the asset queue's step (and its model), the P40 picture slot, ComfyUI's queue, the chat AI service on the M40;
#   - the Callosum board: which Claude chat holds which PC / card.
# Percent: real when the work reports it (Glia parts, the asset queue), else an ESTIMATE from how long that PC took last time
# (89p_clusterwork's learned times), marked est. Time left: real % -> elapsed x (100 - %) / %; estimate -> usual time - elapsed.
# GET /api/x/status (no PIN, like the Callosum board), the Status page under CLUSTER and the bars on the NODES tiles (ui\x_status.js),
# runner tool {"tool":"pc_status"}, MCP pc_status.
ST_KIND_MODEL = {'picture': 'Qwen-Image', 'edit': 'Qwen-Image-Edit', 'paint': 'MV-Adapter (6-view paint)', 'shape': 'Hunyuan3D', 'shape-tsg': 'TripoSG'}
ST_CW_WHAT = {'picture': 'picture', 'edit': 'picture', 'paint': 'picture', 'shape': 'shape', 'shape-tsg': 'shape', 'build': 'build', 'script': 'build'}


def st_eta(pct, elapsed, est_total=None):
    """minutes left: from a real percent, or from the usual time when the percent is an estimate; None when unknown"""
    try:
        if est_total: return max(0.0, round((float(est_total) - float(elapsed)) / 60.0, 1))
        p = float(pct)
        if p >= 3 and elapsed > 5: return max(0.0, round(float(elapsed) * (100.0 - p) / p / 60.0, 1))
    except (TypeError, ValueError): pass
    return None


def st_learned(pc, kind):
    """how long this PC took last time for this kind of work (seconds), or the starting guess"""
    what = ST_CW_WHAT.get(kind, kind)
    try: return CW['took'].get((pc, what)) or CW_GUESS.get(what) or 300.0
    except NameError: return 300.0


def st_est(pc, kind, elapsed):
    """estimated percent and minutes left from the usual time; past the usual time: 95 % and no minutes (it is running late)"""
    took = st_learned(pc, kind)
    return {'pct': max(1, min(95, int(100 * elapsed / took))) if took else None, 'est': True,
            'left_min': st_eta(None, elapsed, took) if elapsed < took else None, 'usual_min': round(took / 60.0, 1)}


def st_job(kind, name, model='', card=None, step='', start=None, pct=None, est=False, left_min=None, usual_min=None, source='', extra=''):
    el = (time.time() - start) if start else None
    return {'kind': kind, 'name': str(name or '')[:80], 'model': str(model or '')[:80], 'card': card, 'step': str(step or '')[:120],
            'mins': round(el / 60.0, 1) if el is not None else None, 'pct': pct, 'est': bool(est), 'left_min': left_min,
            'usual_min': usual_min, 'source': source, 'extra': str(extra or '')[:120]}


def st_hold_kind(h):
    if h.get('mv'): return 'paint'
    if h.get('shape'): return 'shape-tsg' if str(h.get('job') or '').startswith('tsg') else 'shape'
    if h.get('edit'): return 'edit'
    return 'picture'


def st_node_jobs(nid, pc, beat):
    out, nowt = [], time.time()
    pic = beat.get('pic') or {}
    with PIC_LOCK:
        held = [(0, PIC_NODE.get(nid))] + [(n, h) for (i, n), h in sorted(PIC_CARD.items(), key=lambda kv: kv[0][1]) if i == nid]
    for n, h in held:
        if not h or h.get('tt'): continue
        kind = st_hold_kind(h)
        el = nowt - float(h.get('at') or nowt)
        e = st_est(pc, kind, el)
        step = pic.get('step') if (pic.get('job') and str(pic.get('job')) == str(h.get('job'))) or (n == 0 and pic.get('job')) else ''
        label = {'picture': 'drawing a picture', 'edit': 'editing a picture', 'paint': 'painting 6 views', 'shape': 'making a 3D shape', 'shape-tsg': 'making a 3D shape'}[kind]
        out.append(st_job(label, h.get('name'), ST_KIND_MODEL.get(kind), n, step or 'on card %d' % n, float(h.get('at') or nowt), e['pct'], True, e['left_min'],
                          e['usual_min'], 'cards'))
    try:
        with BH['lock']: bj = [j for j in BH['jobs'].values() if j.get('pc') == pc]
        for j in bj:
            el = nowt - j['t']; e = st_est(pc, 'build', el)
            out.append(st_job('Blender asset build', j.get('name'), 'Blender (CPU)', None, 'cleanup, game mesh, voxels, rig', j['t'], e['pct'], True, e['left_min'], e['usual_min'], 'blendhelp'))
    except NameError: pass
    try:
        with SJ['lock']: sj = [r for r in SJ['running'].values() if r.get('pc') == pc]
        for r in sj:
            el = nowt - r['t']; e = st_est(pc, 'script', el)
            out.append(st_job('Blender script job', r['job'].get('name'), 'Blender (CPU)', None, r['job'].get('script'), r['t'], e['pct'], True, e['left_min'], e['usual_min'], 'blendjob'))
    except NameError: pass
    try:
        with GL['lock']: gp = [(dict(p), dict(GL['jobs'].get(p['job']) or {})) for p in GL['parts'].values() if p['pc'] == pc and p['state'] in ('sending', 'running')]
        for p, j in gp:
            el = nowt - (p.get('start') or nowt)
            model = 'Blender' if 'blender' in (j.get('needs') or []) else ('ffmpeg' if 'ffmpeg' in (j.get('needs') or []) else 'CPU')
            out.append(st_job('Glia: %s' % (j.get('title') or j.get('kind')), p['name'], model, None, p.get('step') or p['state'], p.get('start'), p.get('pct'), False,
                              st_eta(p.get('pct'), el), None, 'glia', '%s W' % p['w'] if p.get('w') is not None else ''))
    except NameError: pass
    try:
        if pc in tt_cfg() and tt_state(pc).get('mode') in ('tagteam', 'switching'):
            s = tt_state(pc)
            out.append(st_job('chat model parked (tag team)', 'big chat model on both cards', tt_cfg()[pc].get('model'), None, s.get('mode'), s.get('since'), None, False, None, None, 'tagteam'))
    except NameError: pass
    with NODE_LOCK: busy = NODE_BUSY.get(nid, 0); st = dict(NODE_STATS.get(nid) or {})
    if busy:
        out.append(st_job('answering a chat', '%d answer%s' % (busy, 's' if busy > 1 else ''), st.get('last_model') or '', chat_card(pc), ('last speed %s tok/s' % st['tps']) if st.get('tps') else '',
                          None, None, False, None, None, 'chat'))
    if pic.get('job') and not any(j['source'] == 'cards' for j in out):            # drawing for someone else (Studio, a faces job...)
        el = float(pic.get('secs') or 0); e = st_est(pc, 'picture', el)
        out.append(st_job('drawing', pic.get('name') or pic.get('job'), 'ComfyUI', 0, pic.get('step'), nowt - el, e['pct'], True, e['left_min'], e['usual_min'], 'heartbeat'))
    return out


def st_apps(pc, beat):
    """Neuron 2.13.0+: watched programs running on the PC (Unity build / editor, Blender background job, ffmpeg encode, games).
    A Blender / ffmpeg process started by Local-Brain itself ('ours': in a LocalAI-Glia / LocalAI-Blender folder) is left out
    when the hub already shows that job."""
    out, nowt = [], time.time()
    ours_shown = False
    try:
        with BH['lock']: ours_shown = any(j.get('pc') == pc for j in BH['jobs'].values())
        with GL['lock']: ours_shown = ours_shown or any(p['pc'] == pc and p['state'] in ('sending', 'running') for p in GL['parts'].values())
    except NameError: pass
    for a in beat.get('apps') or []:
        if a.get('ours') and ours_shown: continue
        since = float(a.get('since') or 0) or None
        out.append(st_job(a.get('kind') or 'program running', a.get('detail') or a.get('name') or '', '', None, a.get('name') or '', since if since and since < nowt + 60 else None,
                          None, False, None, None, 'app'))
    return out


def st_runner_jobs(pc):
    """what a Claude chat (or Local-Brain) runs on this PC's runner lane right now, e.g. a Unity test sent with node_run"""
    busy = globals().get('runner_pc_busy')               # Dec 8: a PC can run 2-3 Unity builds at once (60: runner_unity_slots)
    if busy:
        try: lanes = busy(pc)
        except Exception: lanes = []
    else:
        try:
            with RUNNER_LOCK: lanes = [dict(RUNNER_LANES.get('pc:' + str(pc).upper()) or {})]
        except NameError: return []
    return [st_job('runner task', lane['busy'], '', None, 'sent through Claude-Tasks', lane.get('since') or None, None, False, None, None, 'runner')
            for lane in lanes if lane.get('busy')]


def st_engines(beat):
    """what each engine on the PC has: chat (LM Studio / llama) with its models, pictures (ComfyUI) - and its state"""
    out = []
    for r in beat.get('roles') or []:
        ms = [m for m in (r.get('models') or []) if m]
        out.append({'role': r.get('role'), 'engine': r.get('engine'), 'state': r.get('state'), 'models': ms[:6], 'model': ms[0] if ms else ''})
    return out


def st_board(pc_short):
    try:
        b = cb_board()
    except NameError: return []
    out = []
    for e in b:
        if e.get('status') != 'live': continue
        hs = [h for h in e.get('holds') or [] if str(h).split(':')[0] == pc_short]
        if hs: out.append({'chat': e['chat'], 'holds': hs, 'doing': e.get('doing') or '', 'until': e.get('done_by') or '', 'panel_job': bool(e.get('panel_job'))})
    return out


def st_parts(pc_short):
    """Dec 8 (per-part bookings): this PC on the Callosum board in plain words: {'state': 'free' | 'partly' | 'whole', 'free': [...],
    'text'}. "partly" = chats use some parts, the rest can still be booked (so nobody reads the PC as taken)."""
    try:
        if not CBM or not hasattr(CBM, 'pc_summary'): return None
        sm = CBM.pc_summary(pc_short, CB_DIR, None, cb_board())
        return {'state': sm['state'], 'free': sm['free'][:12], 'text': sm['text'][:300]}
    except Exception: return None


def st_cards(gpus, uses):
    out = []
    for i, g in enumerate(gpus or []):
        out.append({'n': i, 'name': str(g.get('name') or 'GPU').replace('NVIDIA ', ''), 'util': g.get('util'), 'temp': g.get('temp'),
                    'mem': g.get('mem'), 'mem_total': g.get('mem_total'), 'watts': g.get('watts'), 'use': uses.get(i, '')})
    return out


def st_chat_model():
    """the hub's chat AI model: the one picked on the Models page, else the first .gguf (as the service starts it)"""
    try:
        ms = llm_models()
        return CFG.get('llm_model') if CFG.get('llm_model') in ms else (ms[0] if ms else (CFG.get('llm_model') or ''))
    except Exception: return CFG.get('llm_model') or ''


def st_hub():
    nowt = time.time()
    with LOCK: hw = dict(HW)
    jobs = []
    try:
        q = None if DEMO else queue_now()
        if q:
            qj = next((j for j in ((cluster_summary().get('queue') or {}).get('jobs') or []) if j.get('name') == q.get('name')), {})   # cached (90b)
            el = nowt - (q.get('since') or nowt)
            sp = qj.get('step_pct')
            jobs.append(st_job('asset queue: %s' % q.get('step'), q.get('name'), STEP_MODEL.get(q.get('step'), ''), None,
                               'step %s%%' % sp if sp is not None else q.get('step'), q.get('since'), qj.get('pct'), False,
                               st_eta(sp, el) if sp is not None else None, None, 'queue'))
    except Exception: pass
    try:
        with P40SLOT['lock']: j = P40SLOT.get('job')
        if j:
            t0 = float(j.get('t') or nowt); e = st_est((socket.gethostname() or 'HUB').upper(), 'picture', nowt - t0)
            jobs.append(st_job('drawing a picture (P40 slot)', j.get('name'), 'Qwen-Image', None, 'on the P40', t0, e['pct'], True, e['left_min'], e['usual_min'], 'p40slot'))
    except NameError: pass
    jobs += st_runner_jobs(socket.gethostname() or 'HUB')
    if LIVE.get('tps_now'):
        jobs.append(st_job('answering a chat', 'Minerva', st_chat_model(), None, '%s tok/s' % LIVE.get('tps_now'), None, None, False, None, None, 'chat'))
    comfy = {}
    try:
        if port_open(8188): comfy = comfy_queue() or {}
    except Exception: pass
    svc = {}
    try: svc = {s['name']: s for s in svc_state_ext()}
    except Exception: pass
    if comfy and (comfy.get('running') or comfy.get('pending')) and not any(j['source'] in ('queue', 'p40slot') for j in jobs):
        jobs.append(st_job('ComfyUI on the P40', '%d running, %d waiting' % (comfy.get('running') or 0, comfy.get('pending') or 0), 'pictures / 3D', None,
                           'sent by Studio, a chat or a Claude chat', None, None, False, None, None, 'comfy'))
    uses = {}
    for i, g in enumerate(hw.get('gpus') or []):
        nm = str(g.get('name') or '')
        if 'P40' in nm: uses[i] = 'pictures + 3D (ComfyUI)%s' % (', %d running, %d waiting' % (comfy.get('running') or 0, comfy.get('pending') or 0) if comfy else '')
        elif 'M40' in nm: uses[i] = 'chat AI: %s%s' % (st_chat_model() or '?', '' if (svc.get('llama') or {}).get('up', True) else ' (off)')
        elif '1660' in nm: uses[i] = 'display + vision checker'
    w = sum(float(g.get('watts') or 0) for g in hw.get('gpus') or []) + sum(float(c.get('watts') or 0) for c in hw.get('cpus') or [])
    ct = [c.get('temp') for c in (hw.get('cpus') or []) if c.get('temp') is not None]
    engines = [{'role': 'chat', 'engine': 'llama.cpp', 'state': 'ready' if (svc.get('llama') or {}).get('up') else 'off', 'model': st_chat_model(), 'models': []},
               {'role': 'pictures', 'engine': 'ComfyUI', 'state': 'ready' if (svc.get('comfy') or {}).get('up') else 'off', 'model': '', 'models': []}]
    return {'id': 'hub', 'name': (socket.gethostname() or 'HUB').upper(), 'label': 'Dell (hub)', 'online': True, 'cpu': hw.get('cpu_pct'),
            'temp': round(max(ct)) if ct else None, 'w': round(w, 1) if w else None, 'a': round(w / 120.0, 2) if w else None, 'paused': '',
            'cards': st_cards(hw.get('gpus'), uses), 'engines': engines, 'jobs': jobs, 'board': st_board('dell'), 'parts': st_parts('dell')}


def st_node(nid, live):
    b = live.get('beat') or {}; hw = b.get('hw') or {}
    pc = str(b.get('name') or '').upper()
    online = node_online(live)
    jobs = (st_node_jobs(nid, pc, b) + st_runner_jobs(pc) + st_apps(pc, b)) if online else []
    uses = {}
    for j in jobs:
        if j['card'] is not None and j['source'] in ('cards', 'heartbeat'): uses[j['card']] = '%s (%s)' % (j['kind'], j['model'])
    cc = chat_card(pc)
    chat = next((e for e in st_engines(b) if e['role'] == 'chat'), None)
    if chat and chat['state'] in ('ready', 'drawing') and chat['model']:
        for i in ([cc] if cc is not None else range(len(hw.get('gpus') or []))):
            uses.setdefault(i, 'chat: %s' % chat['model'])
    try: w = glia_pc_watts(pc, hw) if online else None
    except NameError: w = None
    paused = next((e['state'] for e in st_engines(b) if e['state'] == 'paused'), '')
    why = str(b.get('pause_why') or '').strip()
    try: label = node_label(nid)
    except Exception: label = pc
    return {'id': nid, 'name': pc, 'label': label, 'online': online, 'cpu': hw.get('cpu'), 'temp': hw.get('cpu_temp'), 'on_battery': bool(hw.get('on_battery')),
            'w': w, 'a': round(w / 120.0, 2) if w else None,
            'paused': ('paused: %s' % why if why else 'paused (a program it pauses for is running)') if paused or why else '',
            'cards': st_cards(hw.get('gpus'), uses), 'engines': st_engines(b), 'jobs': jobs, 'board': st_board(cb_pc(pc)) if 'cb_pc' in globals() else [],
            'parts': st_parts(cb_pc(pc)) if 'cb_pc' in globals() else None}


_ST = {'at': 0.0, 'data': None, 'lock': threading.Lock()}


def st_state():
    """the whole view, built at most every 3 s (every open page and the tiles ask)"""
    with _ST['lock']:
        if _ST['data'] is not None and time.time() - _ST['at'] < 3: return _ST['data']
        d = _st_build(); _ST.update(at=time.time(), data=d); return d


def _st_build():
    pcs = [st_hub()]
    with NODE_LOCK: items = list(NODES.items())
    saved = nodes_saved()
    for nid, live in sorted(items, key=lambda kv: str(((kv[1].get('beat') or {}).get('name')) or '')):
        if not (saved.get(nid) or {}).get('approved'): continue
        try:
            if node_is_phone(nid): continue
        except NameError: pass
        try: pcs.append(st_node(nid, live))
        except Exception as e: pcs.append({'id': nid, 'name': str(((live.get('beat') or {}).get('name')) or nid), 'online': False, 'jobs': [], 'cards': [], 'engines': [],
                                           'board': [], 'error': str(e)[:160]})
    waiting = {}
    try: waiting['asset queue'] = int((cluster_summary().get('queue') or {}).get('left') or 0)      # cluster_summary is cached (90b)
    except Exception: pass
    try:
        with GL['lock']: waiting['Glia parts'] = sum(1 for p in GL['parts'].values() if p['state'] == 'queued')
    except NameError: pass
    try:
        with SJ['lock']: waiting['Blender script jobs'] = len(SJ['queue'])
    except NameError: pass
    working = [p for p in pcs if p.get('jobs')]
    return {'at': now(), 'pcs': pcs, 'waiting': waiting, 'working': len(working), 'jobs': sum(len(p.get('jobs') or []) for p in pcs),
            'online': sum(1 for p in pcs if p.get('online'))}


def st_text(s=None):
    """plain-words version for the runner / MCP"""
    s = s or st_state()
    lines = ['%d PCs online, %d working, %d jobs. Waiting: %s.' % (s['online'], s['working'], s['jobs'], ', '.join('%s %d' % kv for kv in s['waiting'].items()) or 'nothing')]
    for p in s['pcs']:
        head = '%s (%s): %s' % (p.get('label') or p['name'], p['name'], 'offline' if not p.get('online') else (p.get('paused') or ('%s W / %s A' % (p['w'], p['a']) if p.get('w') else 'online')))
        lines.append(head)
        for j in p.get('jobs') or []:
            pct = '' if j['pct'] is None else ' %s%d%%' % ('about ' if j['est'] else '', j['pct'])
            left = '' if j['left_min'] is None else ', about %s min left' % j['left_min']
            who = ', %s' % j['step'] if j.get('source') == 'activity' and j.get('step') else ''       # Dec 8: "started by a Claude chat"
            lines.append('  - %s: %s [%s]%s%s%s%s' % (j['kind'], j['name'], j['model'] or '-', pct, left, ', %s min so far' % j['mins'] if j['mins'] is not None else '', who))
        if not p.get('jobs') and p.get('online'): lines.append('  - idle')
        for x in p.get('also') or []: lines.append('  also running (not counted as work): %s' % x)
        if p.get('services'): lines.append('  always on: %s' % ', '.join(p['services']))
        for c in p.get('cards') or []:
            if c.get('use'): lines.append('  card %d %s: %s' % (c['n'], c['name'], c['use']))
        for h in p.get('board') or []:
            if not h['panel_job']: lines.append('  %s uses %s until %s: %s' % (h['chat'], ', '.join(h['holds']), h['until'], h['doing']))
        if (p.get('parts') or {}).get('state') == 'partly': lines.append('  still free to book: %s' % ', '.join(p['parts']['free']))
    return '\n'.join(lines)


ext_route('GET', '/api/x/status', lambda h, q: {'text': st_text()} if (q.get('text') or [''])[0] == '1' else st_state())
ext_route('GET', '/x/status.js', lambda h, q: ('FILE', J(HERE, 'ui', 'x_status.js')))
ext_page_script('/x/status.js')
ext_runner_tool('pc_status', lambda req: {'ok': True, 'text': st_text(), 'status': st_state()})
RUNNER_READ_ONLY['pc_status'] = lambda r: True



# ---------------------------------------------------------------- Neuron 2.13.0 (Nov 27): the heartbeat says why it paused and what runs
_node_clean_before_status = node_clean
def node_clean(b):
    d = _node_clean_before_status(b)
    try:
        if isinstance(d, dict) and isinstance(b, dict):
            d['pause_why'] = _s(b.get('pause_why'), 120)
            apps = []
            for a in (b.get('apps') or [])[:10] if isinstance(b.get('apps'), list) else []:
                if not isinstance(a, dict): continue
                apps.append({'name': _s(a.get('name'), 40), 'kind': _s(a.get('kind'), 40), 'detail': _s(a.get('detail'), 80),
                             'since': _num(a.get('since')), 'ours': bool(a.get('ours'))})
            d['apps'] = apps
    except Exception as e: plog('status: heartbeat apps: %s' % e)
    return d


def st_compact():
    """the Status view, trimmed for the heartbeat reply (each Neuron's Cluster tab draws it)"""
    s = st_state()
    keep = ('kind', 'name', 'model', 'card', 'step', 'mins', 'pct', 'est', 'left_min', 'usual_min')
    return {'at': s['at'], 'working': s['working'], 'jobs': s['jobs'], 'online': s['online'], 'waiting': s['waiting'],
            'pcs': [{'name': p.get('name'), 'label': p.get('label'), 'online': p.get('online'), 'paused': p.get('paused') or '', 'w': p.get('w'), 'a': p.get('a'),
                     'jobs': [{k: j.get(k) for k in keep} for j in (p.get('jobs') or [])[:12]], 'more': max(0, len(p.get('jobs') or []) - 12),
                     'also': (p.get('also') or [])[:4],       # Dec 8 (activity): wait loops, open editors, things left running
                     'board': [h for h in (p.get('board') or []) if not h.get('panel_job')][:3], 'parts': p.get('parts')} for p in s['pcs']]}


_node_beat_before_status = node_beat
def node_beat(ip, b):
    reply = _node_beat_before_status(ip, b)
    try:
        if isinstance(reply, dict) and isinstance(reply.get('cluster'), dict):
            reply['cluster'] = dict(reply['cluster'], status=st_compact())      # a copy: the cached summary stays as it is
    except Exception as e: plog('status for the Neurons: %s' % e)
    return reply


# a new Neuron goes to one PC first: auto-update is switched off (runner node_update auto=false), that PC is updated by name,
# and the Status page shows "auto-update is off, N PCs on an older Neuron" with a button that turns it back on for the rest
def st_rollout():
    try: cur = neuron_bundle()['version']
    except Exception: cur = ''
    vers = {}
    with NODE_LOCK:
        saved = nodes_saved()
        for nid, live in NODES.items():
            bt = live.get('beat') or {}
            if bt.get('name') and (saved.get(nid) or {}).get('approved') and node_online(live):
                try:
                    if node_is_phone(nid): continue
                except NameError: pass
                vers[str(bt['name']).upper()] = bt.get('neuron') or ''
    older = sorted(pc for pc, v in vers.items() if v and cur and ver_tuple(v) < ver_tuple(cur))
    auto = bool(CFG.get('neuron_auto_update'))
    return {'package': cur, 'auto': auto, 'versions': vers, 'older': older, 'held': (not auto) and bool(older)}


def _st_post(h, b):
    _f_bind(h, b, True)
    if not is_owner(): return {'_status': 403, 'error': 'only the owner can do this'}
    if str(b.get('action') or '') == 'rollout':          # "Send to all PCs": Neuron auto-update back on
        CFG['neuron_auto_update'] = True; save_json(CFG_FILE, CFG)
        plog('Neuron auto-update turned back on from the Status page (package %s)' % st_rollout()['package'])
        return {'ok': True, 'rollout': st_rollout()}
    return {'error': 'unknown action'}


ext_route('POST', '/api/x/status', _st_post)
ext_route('GET', '/api/x/status/rollout', lambda h, q: st_rollout())
