# 89zzzz_callosum.py - the Corpus Callosum board on Local-Brain (Nov 26, callosum chat). Loads after 89zzz_cards.
#
# The board itself is Tools\callosum.py: C:\LocalAI\Callosum\chats\<chat>.json, one file per Claude chat or job, saying which
# PC / card it holds until when (cluster-check skill). This part:
#   - posts Local-Brain's own jobs there, one file per kind, so chats see them like any other chat:
#       lb-cards    pictures / shapes / 6-view paint on the Neurons' cards, and the P40 picture slot
#       lb-tagteam  the big chat model parked on a PC's cards (tag team)
#       lb-queue    Run-Queue's own P40 picture / shape steps, and ComfyUI on the Dell when it has jobs
#       lb-runner   the Claude-Tasks runner lanes
#     Every 30 s; a held file gets done_by = now + 10 min (a heartbeat: if Local-Brain stops, its holds go stale 25 min
#     later). When the job ends the file goes back to idle. Not in --demo.
#   - respects the chats' holds (switch callosum_respect, default on): a card a chat holds live (am5:5060, or am5:*) gets no
#     picture / shape / paint / tag team from Local-Brain until the chat lets go or its hold goes stale; the P40 slot waits
#     while a chat holds dell:p40 or dell:comfyui. Every job asks again on its next pass, so nothing fails, it only waits.
#   - the board card on the Neurons page (ui\x_callosum.js, GET /api/x/callosum): who holds what, stale ones greyed.
#   Dec 8 (per-part bookings): a shared part (unity: the runner's Unity slots, cpu: 2 shares) only keeps Local-Brain off when every
#   slot is held; Callosum\slots.json gets each PC's Unity slots from the runner every 30 s (so chats' claims match the runner);
#   lb-runner also posts the parts its running jobs named ("uses") or a Unity build's slot (<pc>:unity, <pc>:unity#2), never
#   the whole PC; the page and the status view say per PC what is still free.
import importlib.util as _cb_iu, datetime as _cb_dt
CFG.setdefault('callosum_respect', True)
CB_DIR = J(ROOT, 'Callosum')
CB = {'posted': {}, 'wrote': {}, 'error': '', 'last': '', 'cache': (0, None), 'lock': threading.Lock()}
CB_HEARTBEAT_MIN = 10
# PC name -> the short name the resource table uses (cluster-check skill, section 5); others: the name without "desktop-".
# repo split (Nov 27): this cluster's names live in site.json (cluster.callosum_names), not in the code.
CB_PCS = {}


def _cb_load():
    p = J(os.path.dirname(HERE), 'Tools', 'callosum.py')
    spec = _cb_iu.spec_from_file_location('callosum', p)
    m = _cb_iu.module_from_spec(spec); spec.loader.exec_module(m)
    return m


try: CBM = _cb_load()
except Exception as _e:
    CBM = None; CB['error'] = 'Tools\\callosum.py did not load: %s' % str(_e)[:200]


def cb_pc(pc):
    pc = str(pc or '').upper()
    m = dict(CB_PCS, **{str(k).upper(): v for k, v in (site('cluster.callosum_names', None) or {}).items()})
    m.update({str(k).upper(): v for k, v in (CFG.get('callosum_pcs') or {}).items()})
    if pc in m: return m[pc]
    s = re.sub(r'^desktop-', '', pc.lower())
    return re.sub(r'[^a-z0-9]', '', s) or 'pc'


def cb_card_name(gpu_name, n):
    """'GeForce RTX 2060 SUPER' -> '2060s', 'Tesla M40 24GB' -> 'm40'; unknown -> 'card1'"""
    s = str(gpu_name or '').lower()
    m = re.search(r'\b([a-z]?\d{2,4})\s*(super|ti)?\b', s.replace('geforce', '').replace('rtx', '').replace('gtx', ''))
    if not m: return 'card%d' % int(n or 0)
    return m.group(1) + {'super': 's', 'ti': 'ti'}.get(m.group(2) or '', '')


def cb_card(nid, n, pc=None):
    """the board name of card n of a Neuron, e.g. am5:5060"""
    pc = pc or (((NODES.get(nid) or {}).get('beat') or {}).get('name')) or str(nid)[:8]
    g = node_gpus(nid); n = int(n or 0)
    return '%s:%s' % (cb_pc(pc), cb_card_name(g[n].get('name') if n < len(g) else '', n))


# ---------------------------------------------------------------- reading the board
def cb_board(fresh=False):
    """the board (Tools\\callosum.board), cached 10 s: the card checks below run on every job hand-out"""
    if not CBM: return []
    t, b = CB['cache']
    if fresh or b is None or time.time() - t > 10:
        try: b = CBM.board(CB_DIR)
        except Exception as e: CB['error'] = 'board: %s' % str(e)[:200]; b = []
        CB['cache'] = (time.time(), b)
    return b


def cb_chat_holder(resource):
    """the live chat (not a Local-Brain lb-* job) that keeps this resource from Local-Brain, or None. Dec 8: a shared part
    (unity, cpu) only when every slot is held (chats and Local-Brain's own jobs together) and a chat is among them."""
    if not CBM or not CFG.get('callosum_respect', True): return None
    b = cb_board()
    if hasattr(CBM, 'blockers'):
        try: return next((e for e in CBM.blockers(resource, b, None, CB_DIR) if not e['panel_job']), None)
        except Exception as e: CB['error'] = 'board check: %s' % str(e)[:200]
    for e in b:
        if e['status'] == 'live' and not e['panel_job'] and any(CBM.same(resource, h) for h in e['holds']): return e
    return None


def cb_part_blocker(pc, part, chat='', runner_used=0, cap=1):
    """Dec 8, for the runner: why a job that named its parts must wait for this part of a PC ('' = it may start). Counts only
    chats' live holds (not Local-Brain's own lb-* files, not the asking chat), plus runner_used of the runner's own jobs."""
    if not CBM or not CFG.get('callosum_respect', True): return ''
    res = '%s:%s' % (cb_pc(pc), part)
    me = str(chat or '').strip().lower()
    mine = []
    for e in cb_board():
        if e['status'] != 'live' or e['panel_job'] or (me and e['chat'] == me): continue
        for h in e['holds']:
            if CBM.same(res, h): mine.append((e, h))
    if not mine: return ''
    walls = [e for e, h in mine if h.endswith(':*')]
    if walls: return '%s booked the whole PC (%s)' % (walls[0]['chat'], walls[0].get('doing') or '')
    if cap <= 1: return '%s holds %s (%s)' % (mine[0][0]['chat'], res, mine[0][0].get('doing') or '')
    used = len({(e['chat'], h) for e, h in mine}) + int(runner_used or 0)
    if used >= cap: return 'every %s slot is in use (%s)' % (res, ', '.join(dict.fromkeys(e['chat'] for e, _ in mine)))
    return ''


# ---------------------------------------------------------------- respecting the chats' holds
_cb_card_hold_before = card_hold
def card_hold(nid, n, rec):
    try: res = cb_card(nid, n, rec.get('node'))
    except Exception: res = None
    e = cb_chat_holder(res) if res else None
    if e:
        CB['last'] = '%s waits: %s holds %s (%s)' % (rec.get('name') or 'a job', e['chat'], res, e.get('doing') or '')
        return False
    return _cb_card_hold_before(nid, n, rec)


_cb_pic_hold_before = pic_hold
def pic_hold(nid, rec):
    try: res = cb_card(nid, 0, rec.get('node'))
    except Exception: res = None
    e = cb_chat_holder(res) if res else None
    if e:
        CB['last'] = '%s waits: %s holds %s (%s)' % (rec.get('name') or 'a job', e['chat'], res, e.get('doing') or '')
        return False
    return _cb_pic_hold_before(nid, rec)


_cb_p40_slot_why_before = p40_slot_why
def p40_slot_why():
    j = hub_p40_job()                                    # Nov 27: a runner hub script holds the P40
    if j: return 'a runner hub script holds the P40 (%s, for %s)' % (j['cid'], j['chat'] or j['tag'] or '?')
    for res in ('dell:p40', 'dell:comfyui'):
        e = cb_chat_holder(res)
        if e: return '%s holds %s on the board (%s)' % (e['chat'], res, e.get('doing') or '')
    return _cb_p40_slot_why_before()


# ---------------------------------------------------------------- posting Local-Brain's own jobs
def cb_panel_holds():
    """{file: (holds, doing)} for Local-Brain's own jobs right now"""
    out = {'lb-cards': ([], []), 'lb-tagteam': ([], []), 'lb-queue': ([], []), 'lb-runner': ([], [])}
    with PIC_LOCK:
        held = [(nid, 0, h) for nid, h in PIC_NODE.items()] + [(k[0], k[1], h) for k, h in PIC_CARD.items()]
    for nid, n, h in held:
        h = h or {}
        try: res = cb_card(nid, n, h.get('node'))
        except Exception: continue
        if h.get('tt'):
            k = 'lb-tagteam'; out[k][0].extend([res, '%s:lmstudio' % res.split(':')[0]])
            out[k][1].append('chat model parked on %s' % res)
        else:
            kind = 'paint' if h.get('mv') else 'shape' if h.get('shape') else 'picture'
            out['lb-cards'][0].append(res); out['lb-cards'][1].append('%s %s on %s' % (kind, h.get('name') or '?', res))
    try:
        with P40SLOT['lock']: j = P40SLOT.get('job')
        if j:
            out['lb-cards'][0].extend(['dell:p40', 'dell:comfyui']); out['lb-cards'][1].append('picture %s on dell:p40 (P40 slot)' % j.get('name'))
    except NameError: pass
    try: live = _p40_claims_live()
    except Exception: live = []
    if live:
        out['lb-queue'][0].extend(['dell:queue', 'dell:p40']); out['lb-queue'][1].append('asset queue: %s' % ', '.join(live[:3]))
    try:
        if port_open(8188):
            q = comfy_queue() or {}
            if q.get('running') or q.get('pending'):
                out['lb-queue'][0].extend(['dell:comfyui', 'dell:p40'])
                out['lb-queue'][1].append('ComfyUI on the Dell: %d running, %d waiting' % (q.get('running') or 0, q.get('pending') or 0))
    except Exception: pass
    try:
        lanes = [l for l in (runner_state().get('lanes') or []) if l.get('busy')]
        if lanes:
            out['lb-runner'][0].append('dell:runner')
            out['lb-runner'][1].extend('runner: %s (%s lane)' % (str(l['busy'])[:60], l['lane']) for l in lanes)
        if 'runner_parts_now' in globals():                     # Dec 8: the parts the runner's jobs use on each PC (a slot each)
            for pc, jobs in runner_parts_now().items():
                short, seen = cb_pc(pc), {}
                for parts in jobs:
                    for part in parts:
                        seen[part] = seen.get(part, 0) + 1
                        out['lb-runner'][0].append('%s:%s%s' % (short, part, '' if seen[part] == 1 else '#%d' % seen[part]))
    except Exception: pass
    j = hub_p40_job()                                    # Nov 27: a runner hub script with "p40": true
    if j:
        out['lb-runner'][0].extend(['dell:runner', 'dell:p40'])
        out['lb-runner'][1].append('hub script %s on dell:p40 for %s' % (j['cid'], j['chat'] or j['tag'] or '?'))
    return {k: (list(dict.fromkeys(h)), '; '.join(d)) for k, (h, d) in out.items()}


def cb_slots_now():
    """Dec 8: {<board pc name>: {"unity": n}} from the runner's Unity slots, for Callosum\\slots.json"""
    out = {}
    try:
        for pc, u in ((runner_state().get('unity') or {}).items()):
            n = (u or {}).get('slots')
            if isinstance(n, int) and n >= 1: out.setdefault(cb_pc(pc), {})['unity'] = n
    except Exception: pass
    return out


def cb_write_slots():
    """keep Callosum\\slots.json in step with the runner (only when it changes); chats' claim / pick / free read it"""
    if not CBM: return
    d = cb_slots_now()
    if not d or CB.get('slots') == d: return
    try:
        CBM.ensure(CB_DIR)
        CBM._write_json(J(CB_DIR, 'slots.json'), dict(d, _note='Written by Local-Brain every 30 s from the runner (Unity builds each PC runs at once). Do not edit.'))
        CB['slots'] = d
    except Exception as e: CB['error'] = 'slots.json: %s' % str(e)[:200]


def cb_post_tick(force=False):
    """write the lb-* files that changed; a held one again every 4 min (its done_by is a 10 min heartbeat)"""
    if not CBM: return
    cb_write_slots()
    me = socket.gethostname().lower()
    for chat, (holds, doing) in cb_panel_holds().items():
        sig = (tuple(holds), doing)
        last = CB['wrote'].get(chat, 0)
        if not force and CB['posted'].get(chat) == sig and (not holds or time.time() - last < 240): continue
        if not holds and chat not in CB['posted'] and not force:
            old = CBM.read_chat(chat, CB_DIR)                 # first pass after a start: clear only a file that still holds something
            if not old or not old.get('holds'): CB['posted'][chat] = sig; continue
        try:
            prev = CB['posted'].get(chat)
            since = (CBM.read_chat(chat, CB_DIR) or {}).get('since') if prev and prev[0] and holds else None
            CBM.post(chat, holds, doing or ('idle' if not holds else ''), CBM.now_dt() + _cb_dt.timedelta(minutes=CB_HEARTBEAT_MIN) if holds else None,
                     me, 'Local-Brain job (written by the panel every 30 s)', CB_DIR, since=since)
            CB['posted'][chat] = sig; CB['wrote'][chat] = time.time(); CB['error'] = ''
        except Exception as e: CB['error'] = 'posting %s: %s' % (chat, str(e)[:200])
    CB['cache'] = (0, None)


def cb_loop():
    time.sleep(15)
    while True:
        try: cb_post_tick()
        except Exception as e: CB['error'] = 'tick: %s' % str(e)[:200]
        time.sleep(30)


# ---------------------------------------------------------------- the page
def cb_state():
    if not CBM: return {'problem': CB['error'] or 'Tools\\callosum.py is missing', 'board': [], 'at': now()}
    b = cb_board(fresh=True)
    rows = [{k: e.get(k) for k in ('chat', 'pc', 'doing', 'holds', 'since', 'done_by', 'note', 'status', 'why', 'mins_left', 'panel_job')} for e in b]
    inbox = {}
    d = J(CB_DIR, 'inbox')
    for nm in (os.listdir(d) if os.path.isdir(d) else []):
        n = len(glob.glob(J(d, nm, '*.json')))
        if n: inbox[nm] = n
    pcs = []                                                     # Dec 8: per PC, in plain words: what is in use, what is still free
    if hasattr(CBM, 'pc_summary'):
        names = list(CBM.PARTS)
        for e in b:
            if e['status'] == 'live': names += [h.split(':')[0] for h in e['holds'] if ':' in h]
        for pc in dict.fromkeys(names):
            try: sm = CBM.pc_summary(pc, CB_DIR, None, b)
            except Exception: continue
            pcs.append({k: sm.get(k) for k in ('pc', 'state', 'free', 'text')})
    return {'board': rows, 'pcs': pcs, 'inbox': inbox, 'at': now(), 'stale_after_min': CBM.STALE_AFTER_MIN, 'respect': bool(CFG.get('callosum_respect', True)),
            'exists': os.path.isdir(J(CB_DIR, 'chats')), 'folder': CB_DIR, 'last': CB['last'], 'problem': CB['error']}


ext_route('GET', '/api/x/callosum', lambda h, q: cb_state())
ext_route('GET', '/x/callosum.js', lambda h, q: ('FILE', J(HERE, 'ui', 'x_callosum.js')))
ext_page_script('/x/callosum.js')
ext_runner_tool('callosum', lambda req: cb_state())          # {"tool":"callosum"} = the board, for chats that only have the runner
RUNNER_READ_ONLY['callosum'] = lambda r: True
ext_background(cb_loop)
