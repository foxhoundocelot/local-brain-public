# 94x_k8s_pcs.py - REST THIS PC + WHY IS IT WAITING (k8s ideas, round 1, Dec 8 2026). Loads after every scheduler it wraps (runner,
# Glia, pictures, Blender builds, the Status view, the phone ops) and before the update gate (94z), so a fault here still fails a
# handoff cleanly. Plan: Staged\k8s-ideas\PLAN-k8s-ideas.md, ideas 2 and 7. The owner: "cherry pick what we like, build our own".
#
# 1. Rest this PC (k8s calls it cordon + drain). One small file, <install>\Callosum\pc-state.json:
#      {"am5": {"mode": "rest", "why": "driver update", "since": "2026-12-08T14:02", "by": "owner"}}
#    keyed by the PC's Callosum board name (am5, z440, dell ... from site.json cluster.callosum_names), so the panel, the board
#    tool (python Tools\callosum.py rest am5 --why "driver update" / work am5 / pcs) and the phone all say the same thing.
#    Modes: work (normal, also: not in the file), rest (finish what is running, take nothing new), off (the owner says it's gone).
#    One helper, pc_takes_work(pc), is asked by: the runner (node_run lanes and the Unity slots, before a job starts), Glia
#    (glia_pc_why: a resting PC is never picked), pictures / shapes / 6-view paint (pic_hold, card_hold), Blender builds
#    (bh_handout_one) and the hub's P40 picture slot when the hub rests. Nothing running is stopped. The asset queue
#    (Run-Queue.ps1) is its own program: Queue\PAUSED pauses that, as before.
#    Shown: the "Rest a PC" card on the Neurons page (buttons Rest this PC / Back to work / Mark as off), each PC's tile and the
#    wall board ("resting: driver update, 1 job still finishing"), phone ops 'pcs' (read) and 'pcrest' (set), runner tool
#    {"tool": "pc_rest"}, MCP tool pc_rest.
# 2. Why is it waiting (k8s: kubectl describe). Every waiting runner request, Glia part and update at the gate gets one plain
#    line: "Waiting: AM5 is resting (driver update)", "Waiting: Z440 is busy with kc-build (12 min so far)", "Waiting: no PC can
#    take it: MSI on battery, Z440 has no blender". Shown on the Jobs page, in pc_status (runner + MCP), phone op 'why', the wall
#    board's task runner tile, runner tool {"tool": "why_waiting"} and MCP tool why_waiting.
# Old behaviour is unchanged while pc-state.json is missing or every PC is at work.
PCS_MODES = ('work', 'rest', 'off')
PCS = {'lock': threading.Lock(), 'cache': (None, {}), 'err': ''}


def pcs_file():
    return J(globals().get('CB_DIR') or J(ROOT, 'Callosum'), 'pc-state.json')


def pcs_load():
    """{key: {mode, why, since, by}}, re-read only when the file changed (asked on every hand-out)"""
    f = pcs_file()
    try: st = os.stat(f); sig = (st.st_mtime_ns, st.st_size)
    except OSError: return {}
    with PCS['lock']:
        if PCS['cache'][0] == sig: return PCS['cache'][1]
        d = load_json(f, None)
        if not isinstance(d, dict):
            PCS['err'] = '%s could not be read: every PC counts as at work' % f; d = {}
        else: PCS['err'] = ''
        d = {str(k).lower(): v for k, v in d.items() if isinstance(v, dict) and v.get('mode') in PCS_MODES}
        PCS['cache'] = (sig, d)
        return d


def pcs_key(who):
    """any way of naming a PC (its name, a Neuron's id or label, 'hub', a runner lane 'pc:NAME#u2', the board name) -> the board name"""
    w = str(who or '').strip()
    lane = w[:3].lower() == 'pc:'                     # a runner lane is already a PC name, and the runner asks under RUNNER_LOCK:
    if lane: w = w[3:]                                # no NODE_LOCK then (the runner keeps that lock order)
    w = w.split('#')[0].strip()
    if not w: return ''
    if w.lower() in ('hub', 'this', 'local', 'local-brain'): w = socket.gethostname() or w
    try:
        if lane: raise StopIteration
        with NODE_LOCK: items = list(NODES.items())
        for nid, live in items:
            b = live.get('beat') or {}
            names = (str(nid).lower(), str(b.get('name') or '').lower())
            if w.lower() in names or (b.get('name') and w.lower() == str(node_label(nid)).lower()):
                w = str(b.get('name') or w); break
    except (Exception, StopIteration): pass
    try: return str(cb_pc(w) or '').lower()
    except NameError: return re.sub(r'[^a-z0-9]', '', re.sub(r'^desktop-', '', w.lower())) or 'pc'


def pcs_known():
    """board names of every PC Local-Brain knows: the hub, every Neuron that has sent a heartbeat, the board's own tables"""
    out = {pcs_key('hub')}
    try:
        for nid, live in list(NODES.items()):
            n = (live.get('beat') or {}).get('name')
            if n: out.add(pcs_key(n))
    except Exception: pass
    try: out |= {str(k).lower() for k in (getattr(CBM, 'PARTS', None) or {})}
    except Exception: pass
    for v in ((site('cluster.callosum_names', None) or {}).values() if isinstance(site('cluster.callosum_names', None), dict) else []): out.add(str(v).lower())
    out |= set(pcs_load())
    return {k for k in out if k}


def pcs_get(who):
    return pcs_load().get(pcs_key(who)) or {}


def pc_rest_why(who):
    """'' = this PC takes new work; else why not, in plain words ("resting (driver update)"). Never raises: a fault here
    (an odd site.json, say) counts as "at work" and is logged once, so no scheduler loop breaks on it."""
    try: e = pcs_get(who)
    except Exception as ex:
        if PCS.get('said') != repr(ex)[:120]: PCS['said'] = repr(ex)[:120]; plog('Rest this PC: could not check %s (counts as at work): %r' % (who, ex))
        return ''
    m = e.get('mode')
    if m not in ('rest', 'off'): return ''
    why = str(e.get('why') or '').strip()
    return ('resting' if m == 'rest' else 'switched off by you') + (' (%s)' % why[:80] if why else '')


def pc_takes_work(who): return not pc_rest_why(who)


def pcs_set(who, mode, why='', by='owner'):
    """Rest this PC / Back to work / Mark as off. Returns the plain-words answer."""
    mode = str(mode or '').strip().lower()
    mode = {'resting': 'rest', 'drain': 'rest', 'cordon': 'rest', 'back': 'work', 'working': 'work', 'gone': 'off', 'on': 'work'}.get(mode, mode)
    if mode not in PCS_MODES: raise RuntimeError('Mode is work, rest or off.')
    key = pcs_key(who)
    if not key or not re.match(r'^[a-z0-9][a-z0-9_.-]{0,47}$', key): raise RuntimeError('Which PC? Give its name.')
    if mode != 'work':                                               # a typo must not answer "safe to switch off" (work always: clears old entries)
        known = pcs_known()
        if known and key not in known: raise RuntimeError('No PC called %s. Known: %s.' % (key.upper(), ', '.join(sorted(k.upper() for k in known))))
    f = pcs_file()
    with PCS['lock']:
        d = load_json(f, {})
        if not isinstance(d, dict): d = {}
        old = d.get(key) or {}
        if mode == 'work': d.pop(key, None)
        else: d[key] = {'mode': mode, 'why': str(why or '').strip()[:120], 'since': time.strftime('%Y-%m-%dT%H:%M'), 'by': str(by or '')[:40]}
        os.makedirs(os.path.dirname(f), exist_ok=True)
        tmp = '%s.%d-%d.tmp' % (f, os.getpid(), threading.get_ident())
        with open(tmp, 'w', encoding='utf-8') as fh: json.dump(d, fh, indent=1)
        for i in range(20):                                          # Windows: a reader may have it open for a moment
            try: os.replace(tmp, f); break
            except PermissionError:
                if i == 19: raise
                time.sleep(0.05)
        PCS['cache'] = (None, {})
    left = pcs_finishing(key)
    plog('PC %s: %s%s (was %s, by %s)' % (key, mode, ' - ' + why if why else '', old.get('mode') or 'work', by))
    if mode == 'work': return '%s is back at work: it takes new jobs again.' % key.upper()
    n = len(left)
    tail = ('%d job%s still finishing there; nothing new starts.' % (n, '' if n == 1 else 's')) if n else 'Nothing is running there: safe to switch it off or update it.'
    return '%s is %s. %s' % (key.upper(), 'resting' if mode == 'rest' else 'marked as off', tail)


# ---------------------------------------------------------------- what still runs on a PC (from the Status view: every kind of job)
def _pcs_status_pcs():
    try: return st_state().get('pcs') or []
    except Exception: return []


def pcs_finishing(key, s_pcs=None):
    out = []
    for p in (s_pcs if s_pcs is not None else _pcs_status_pcs()):
        if pcs_key(p.get('name')) == key:
            out += ['%s: %s' % (j.get('kind'), j.get('name')) for j in (p.get('jobs') or []) if j.get('source') != 'activity' or j.get('kind')]
    return out


def pcs_view():
    """every PC Local-Brain knows (hub + accepted Neurons) and anything in the file, with its mode and what still runs there"""
    d = pcs_load()
    s_pcs = _pcs_status_pcs()
    out, seen = [], set()
    for p in s_pcs:
        k = pcs_key(p.get('name'))
        if not k or k in seen: continue
        seen.add(k)
        e = d.get(k) or {}
        out.append({'key': k, 'name': p.get('name'), 'label': p.get('label') or p.get('name'), 'online': bool(p.get('online')),
                    'mode': e.get('mode') or 'work', 'why': e.get('why') or '', 'since': e.get('since') or '', 'by': e.get('by') or '',
                    'finishing': pcs_finishing(k, [p]) if e.get('mode') in ('rest', 'off') else [], 'jobs': len(p.get('jobs') or [])})
    for k, e in sorted(d.items()):
        if k not in seen:
            out.append({'key': k, 'name': k.upper(), 'label': k.upper(), 'online': False, 'mode': e.get('mode'), 'why': e.get('why') or '',
                        'since': e.get('since') or '', 'by': e.get('by') or '', 'finishing': [], 'jobs': 0})
    return {'at': now(), 'pcs': out, 'file': pcs_file(), 'error': PCS['err']}


def pcs_text():
    v = pcs_view()
    lines = []
    for p in v['pcs']:
        if p['mode'] == 'work': lines.append('%s (%s): at work%s' % (p['label'], p['key'], '' if p['online'] else ', offline'))
        else:
            lines.append('%s (%s): %s%s since %s, %s' % (p['label'], p['key'], 'RESTING' if p['mode'] == 'rest' else 'OFF', ' - ' + p['why'] if p['why'] else '',
                                                          p['since'][11:16] or '?', ('%d job(s) still finishing' % len(p['finishing'])) if p['finishing'] else 'nothing running'))
    return '\n'.join(lines) or 'No PCs known.'


# ---------------------------------------------------------------- every scheduler asks pc_takes_work
_k8_runner_admit_before = runner_admit
def runner_admit(req, lane, held, held_proj):
    if pc_rest_why(lane): return None                                # resting: it waits (why_waiting says so); nothing fails
    after = req.get('_rerun_after') if isinstance(req, dict) else None
    if isinstance(after, (int, float)) and after > time.time(): return None     # a rerun waits until the first try has surely ended
    return _k8_runner_admit_before(req, lane, held, held_proj)


def _k8_nid_pc(nid, rec=None):
    try:
        with NODE_LOCK: b = (NODES.get(nid) or {}).get('beat') or {}
        return b.get('name') or (rec or {}).get('node') or nid
    except Exception: return nid


_k8_pic_hold_before = pic_hold
def pic_hold(nid, rec):
    if pc_rest_why(_k8_nid_pc(nid, rec)): return False
    return _k8_pic_hold_before(nid, rec)


_k8_card_hold_before = card_hold
def card_hold(nid, n, rec):
    if pc_rest_why(_k8_nid_pc(nid, rec)): return False
    return _k8_card_hold_before(nid, n, rec)


try:
    _k8_glia_pc_why_before = glia_pc_why
    def glia_pc_why(nid, name, job=None):
        why = pc_rest_why(name)
        if why: return why
        return _k8_glia_pc_why_before(nid, name, job)
except NameError: pass

try:                                                                  # review: bh_free feeds Blender builds, pre-builds and script jobs (sj_tick):
    _k8_bh_free_before = bh_free                                      # a resting PC must not even be offered, or a job is used up on it each tick
    def bh_free():
        return [(nid, nm) for nid, nm in _k8_bh_free_before() if not pc_rest_why(nm)]
except NameError: pass

try:
    _k8_bh_handout_one_before = bh_handout_one
    def bh_handout_one(job, nid, name):
        if pc_rest_why(name): return False
        return _k8_bh_handout_one_before(job, nid, name)
except NameError: pass

try:
    _k8_p40_slot_why_before = p40_slot_why
    def p40_slot_why():
        why = pc_rest_why('hub')
        if why: return 'the hub is %s' % why
        return _k8_p40_slot_why_before()
except NameError: pass


# ---------------------------------------------------------------- the Status view (Neurons tiles, wall board, each Neuron's Cluster tab, pc_status)
def _k8_mark(d):
    try:
        e = pcs_get(d.get('name'))
        if e.get('mode') not in ('rest', 'off'): return d
        n = len(d.get('jobs') or [])
        why = str(e.get('why') or '').strip()
        word = 'resting' if e['mode'] == 'rest' else 'switched off by you'
        d['mode'] = e['mode']; d['rest_why'] = why
        d['paused'] = '%s%s: %s' % (word, ' (%s)' % why[:60] if why else '', ('%d job%s still finishing' % (n, '' if n == 1 else 's')) if n else 'nothing running')
    except Exception: pass
    return d


_k8_st_node_before = st_node
def st_node(nid, live): return _k8_mark(_k8_st_node_before(nid, live))


_k8_st_hub_before = st_hub
def st_hub(): return _k8_mark(_k8_st_hub_before())


# ---------------------------------------------------------------- 2. why is it waiting
def _k8_age_min(path):
    try: return round((time.time() - os.path.getmtime(path)) / 60.0, 1)
    except OSError: return None


def _k8_runner_waiting(limit=40):
    """[(tag, path, request)] still in Claude-Tasks\\in, oldest first (the runner's own order)"""
    out = []
    def mt(f):
        try: return os.path.getmtime(f)
        except OSError: return 0
    fs = sorted(glob.glob(J(TASK_IN, '*.json')), key=mt)[:limit]
    with RUNNER_LOCK: taken = set(RUNNER_TAKEN)
    for f in fs:
        if f in taken: continue
        out.append((os.path.splitext(os.path.basename(f))[0], f, load_json(f, None)))
    return out


def _k8_word(pc):
    """the name the owner knows a PC by (AM5, Z440), not its Windows name"""
    try: return pcs_key(pc).upper() or str(pc)
    except Exception: return str(pc)


def why_runner(tag, req, ahead=None):
    """one plain line: why this runner request has not started"""
    if not isinstance(req, dict): return 'Waiting: the request file is not readable JSON yet (still being written?)'
    if not CFG.get('runner', True): return 'Waiting: the task runner is switched off (Services page)'
    try:
        if ug_handing_over(): return 'Waiting: Local-Brain is restarting for an update; it starts right after'
    except NameError: pass
    lane = runner_lane(req)
    if lane == 'free':
        with RUNNER_LOCK: n = len((RUNNER_LANES.get('free') or {}).get('jobs') or {})
        return 'Waiting: all %d quick-job places are in use' % RUNNER_FREE_MAX if n >= RUNNER_FREE_MAX else 'Starting in a moment'
    pc = lane[3:]
    word = _k8_word(pc)
    why = pc_rest_why(pc)
    if why: return 'Waiting: %s is %s' % (word, why)
    after = req.get('_rerun_after')
    if isinstance(after, (int, float)) and after > time.time():
        return 'Waiting: picked up again after a crash; starts at %s, once the first try has surely ended' % time.strftime('%H:%M', time.localtime(after))
    rw = (globals().get('RUNNER_WAIT') or {}).get(tag)                 # per-part bookings (per-part-holds branch): a chat's hold
    if rw: return 'Waiting: %s' % rw
    if req.get('tool') in RUNNER_NODE_TOOLS and not node_is_hub(req.get('node')):
        try:
            nid, live = node_find(req.get('node'))
            if not node_online(live): return 'Waiting: %s is offline (it fails when it starts, unless it comes back)' % node_label(nid)
        except Exception: return 'Waiting: no Neuron called "%s" (it fails when it starts)' % str(req.get('node'))[:40]
    if ahead and ahead.get(lane): return 'Waiting: behind %s for %s (same PC, in order)' % (ahead[lane], word)
    busy = runner_pc_busy(pc)
    if busy:
        b = busy[0]
        mins = round((time.time() - (b.get('since') or time.time())) / 60.0)
        return 'Waiting: %s is busy with %s (%d min so far)%s' % (word, str(b.get('busy') or '?')[:80], mins, ' and %d more' % (len(busy) - 1) if len(busy) > 1 else '')
    try:
        e = cb_chat_holder('%s:*' % cb_pc(pc))
        if e: return 'Waiting: %s holds all of %s on the board (%s)' % (e['chat'], word, e.get('doing') or '')
    except Exception: pass
    return 'Starting in a moment'


def why_glia(p, names=None):
    try:
        job = glia_part_job(p)
        names = names if names is not None else glia_names()
        if not names: return 'Waiting: no helper PC is online for Glia'
        whys = []
        for nid, name in names:
            if len(names) > 1 and name in (p.get('tries') or []):
                whys.append('%s failed it before' % name); continue
            w = glia_pc_why(nid, name, job)
            if not w: return 'Starting in a moment (%s is free)' % name
            whys.append('%s %s' % (name, w))
        return 'Waiting: no PC can take it: ' + '; '.join(whys[:4]) + ('; ...' if len(whys) > 4 else '')
    except Exception as e: return 'Waiting (the reason could not be worked out: %s)' % str(e)[:80]


def why_waiting():
    items = []
    try:
        ahead = {}
        for tag, f, req in _k8_runner_waiting(40):
            why = why_runner(tag, req, ahead)
            try:
                lane = runner_lane(req) if isinstance(req, dict) else ''
                if lane and lane != 'free': ahead.setdefault(lane, tag)
            except Exception: pass
            items.append({'kind': 'runner', 'name': tag, 'what': str((req or {}).get('tool') or '?') if isinstance(req, dict) else '?', 'why': why, 'mins': _k8_age_min(f)})
    except Exception as e: items.append({'kind': 'runner', 'name': '?', 'what': '', 'why': 'could not list: %s' % str(e)[:100], 'mins': None})
    try:
        with GL['lock']:
            q = sorted([dict(p) for p in GL['parts'].values() if p.get('state') == 'queued' and not (GL['jobs'].get(p['job']) or {}).get('cancelled')],
                       key=lambda p: (GL['jobs'].get(p['job'], {}).get('created', 0), p.get('idx', 0)))
        names = glia_names() if q else []
        for p in q[:30]:
            items.append({'kind': 'glia', 'name': '%s / %s' % (p.get('job'), p.get('name')), 'what': str((GL['jobs'].get(p.get('job')) or {}).get('kind') or ''),
                          'why': (p.get('note') + '. ' if p.get('note') else '') + why_glia(p, names),
                          'mins': round((time.time() - float((GL['jobs'].get(p.get('job')) or {}).get('created') or time.time())) / 60.0, 1)})
    except NameError: pass
    except Exception as e: items.append({'kind': 'glia', 'name': '?', 'what': '', 'why': 'could not list: %s' % str(e)[:100], 'mins': None})
    try:
        s = ug_state()
        if s.get('pending'):
            p = s['pending']
            w = s.get('waiting_for') or []
            items.append({'kind': 'update', 'name': p.get('what') or '', 'what': p.get('kind') or '',
                          'why': ('Waiting: ' + '; '.join(w[:3])) if w else ('Waiting for Apply' if s.get('state') == 'ready' else 'Going in now'), 'mins': s.get('mins')})
    except NameError: pass
    except Exception as e: items.append({'kind': 'update', 'name': '?', 'what': '', 'why': 'could not read the gate: %s' % str(e)[:100], 'mins': None})
    return {'at': now(), 'items': items, 'count': len(items)}


def why_text(v=None):
    v = v or why_waiting()
    if not v['items']: return 'Nothing is waiting.'
    kinds = {'runner': 'runner', 'glia': 'Glia part', 'update': 'update'}
    return '\n'.join('%s %s%s: %s' % (kinds.get(i['kind'], i['kind']), i['name'], ' (%s)' % i['what'] if i.get('what') else '', i['why']) for i in v['items'])


_k8_st_text_before = st_text
def st_text(s=None):
    t = _k8_st_text_before(s)
    try:
        v = why_waiting()
        if v['items']: t += '\nWaiting, and why:\n' + '\n'.join('  - ' + l for l in why_text(v).splitlines()[:15])
    except Exception: pass
    return t


# ---------------------------------------------------------------- page, phone, runner, MCP
def _k8_pcs_post(h, b):
    try: _f_bind(h, b, True)
    except NameError: pass
    try:
        if not is_owner(): return {'_status': 403, 'error': 'only the owner can rest a PC'}
    except NameError: pass
    msg = pcs_set(b.get('pc'), b.get('mode'), b.get('why') or '', 'owner (Neurons page)')
    return dict(pcs_view(), message=msg)


ext_route('GET', '/api/x/pcs', lambda h, q: pcs_view())
ext_route('POST', '/api/x/pcs', _k8_pcs_post)
ext_route('GET', '/api/x/why', lambda h, q: why_waiting())
ext_route('GET', '/x/k8s.js', lambda h, q: ('FILE', J(HERE, 'ui', 'x_k8s.js')))
ext_page_script('/x/k8s.js')


def _k8_runner_pc_rest(r):
    if r.get('pc') and r.get('mode'):
        msg = pcs_set(r['pc'], r['mode'], r.get('why') or '', str(r.get('chat') or r.get('by') or 'runner')[:40])
        return {'ok': True, 'message': msg, 'text': pcs_text()}
    return {'ok': True, 'text': pcs_text(), 'pcs': pcs_view()['pcs']}


ext_runner_tool('pc_rest', _k8_runner_pc_rest)
ext_runner_tool('why_waiting', lambda r: dict(why_waiting(), ok=True, text=why_text()))
RUNNER_READ_ONLY['pc_rest'] = lambda r: True                          # a quick file write or read: the free lane
RUNNER_READ_ONLY['why_waiting'] = lambda r: True

try:
    ext_mcp_tool('why_waiting', {'description': 'Why each waiting Local-Brain job has not started yet: runner requests (Claude-Tasks), Glia parts, '
                                                'updates at the gate. One plain line each, e.g. "Waiting: AM5 is resting (driver update)".',
                                 'schema': {'type': 'object', 'properties': {}}, 'fn': lambda a: why_text()}, by='k8s')
    ext_mcp_tool('pc_rest', {'description': 'Rest a cluster PC (finish what runs, take nothing new), put it back to work, or mark it off. '
                                            'No arguments = list every PC and its mode. Only when the owner asked for it.',
                             'schema': {'type': 'object', 'properties': {'pc': {'type': 'string', 'description': 'PC name (am5, z440, ...)'},
                                                                         'mode': {'type': 'string', 'enum': ['work', 'rest', 'off']},
                                                                         'why': {'type': 'string'}, 'chat': {'type': 'string', 'description': 'your chat name'}}},
                             'fn': lambda a: _k8_runner_pc_rest(a or {}).get('message', '') + '\n' + pcs_text()}, by='k8s')
except Exception as _e: plog('k8s: MCP tools not added: %s' % _e)

try:
    PANEL_OPS = tuple(PANEL_OPS) + ('pcs', 'why')                    # the wall board may read these; 'pcrest' changes things (owner phones only)
    PHONE_CHANGES = tuple(PHONE_CHANGES) + ('pcrest',)               # a look-only phone away from home may read, not rest a PC
    _k8_phone_op_before = phone_op
    def phone_op(did, op, a):
        if op == 'pcs': return pcs_view()
        if op == 'why': return why_waiting()
        if op == 'pcrest': return dict(pcs_view(), message=pcs_set((a or {}).get('pc'), (a or {}).get('mode'), (a or {}).get('why') or '', 'owner (phone)'))
        return _k8_phone_op_before(did, op, a)
except NameError: pass

try:
    _k8_phone_runner_before = phone_runner
    def phone_runner():
        """the wall board's Task runner tile: waiting requests show as lines too ("tag: Waiting: AM5 is resting"), so the board
        says why without an app update; 'why' has the full list"""
        r = _k8_phone_runner_before()
        try:
            w = [i for i in why_waiting()['items'] if i['kind'] == 'runner']
            r['why'] = w[:10]
            r['lanes'] = list(r.get('lanes') or []) + [{'lane': 'waiting', 'busy': '%s: %s' % (i['name'], i['why']), 'secs': int((i.get('mins') or 0) * 60), 'last': ''} for i in w[:3]]
        except Exception: pass
        return r
except NameError: pass


# ---------------------------------------------------------------- the safe-to-rerun answer says it ran twice
_k8_run_task_before = run_task
def run_task(path, lane=None):
    req = load_json(path, None)
    note = req.get('_rerun_note') if isinstance(req, dict) else None
    r = _k8_run_task_before(path, lane)
    if note:
        tag = os.path.splitext(os.path.basename(path))[0]
        try:
            out = load_json(J(TASK_OUT, tag + '.json'), None)
            if isinstance(out, dict):
                out['picked_up_again'] = note
                if req.get('_orig_sha1'): out['request_sha1'] = req['_orig_sha1']      # the sender's hash of what it sent
                save_json(J(TASK_OUT, tag + '.json'), out)
        except Exception as e: rlog('%s: could not add the rerun note to the answer: %r' % (tag, e))
    return r
