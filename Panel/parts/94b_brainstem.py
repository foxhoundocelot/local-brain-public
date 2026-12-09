# 94b_brainstem.py - Brainstem, the off-site controller (Dec 5 2026, brainstem chat; Dec 6 fixes after Fable's review).
# Loads after 90t_room_phone.py.
#
# Brainstem is a small Windows app for a laptop (C:\LocalAI\Brainstem\). It is NOT a Neuron: it does no work, it is a
# remote control for this hub, at home or away. It talks to the hub through the phone door (port PORT+3, 8193 normally)
# with the phone app's v2 protocol (pairing on the home Wi-Fi with the "Add a phone" code, a P-256 key that never leaves
# the laptop, a signed handshake per session, every request encrypted and counted). No new port, firewall or Tailscale rule.
#
# This part adds ops to that door (phone_op), like 90t does:
#   bs_hello      what this device may do, hub version, whether a PIN unlock is live
#   bs_overview   the cluster on one page (numbers only from the Neurons, strings cut short)
#   bs_waiting    every question that waits for the owner: Board Room tool asks (room), agent tasks waiting for Allow
#                 (task), Local Coder changes waiting to be applied (change). Each item carries a digest of its FULL
#                 content; bodies go only to devices that may answer.
#   bs_answer     answers one item, on the hub, with the same functions the hub's own buttons call. Needs the digest of
#                 what was shown (a changed or reused id is refused) and, for anything but No / Skip, the approve PIN.
#   bs_room_tools Tools off in a Board Room (always allowed to an approver); Tools ON only if the owner allowed that.
#
# Safety (Fable review Dec 6, B1-B6, M1-M5):
#   - The approve list maps device id -> fingerprint of that device's public key; only a v2, not revoked device whose key
#     still matches may answer. EMPTY by default: a new pairing looks only.
#   - Answering needs the approve PIN, checked here (PBKDF2). A right PIN unlocks that device for 10 minutes. 5 wrong in a
#     row take the device off the approve list (only the hub can put it back). No PIN set = nobody answers remotely.
#   - "Allow for this session" and "Tools ON" are refused remotely unless the owner switched them on at the hub.
#   - Items whose text had to be cut can only be refused remotely, never allowed.
#   - The approve list, PIN and switches change only through POST /api/x/brainstem: from 127.0.0.1, Host 127.0.0.1 /
#     localhost, no Origin / Sec-Fetch-Site, not a Neuron relay, and with the X-LB-Local header = Keys\brainstem_local.key
#     (Tools\Brainstem-Approvals.bat reads it). A web page or a model's fetch tool cannot read that file.
#   - bs_answer / bs_room_tools are PHONE_CHANGES: 88_phone.py's _lb2 handler checks that tuple (global, read at call time)
#     BEFORE phone_op runs, so a look-only device away from home is refused them.
#   - Every answer, PIN failure and refused attempt is logged (agents.log + remote log, refusals rate-limited).
BS_VERSION = '1.1'
if not isinstance(CFG.get('brainstem_approve'), dict): CFG['brainstem_approve'] = {}       # 1.0 kept a bare list (never live)
CFG.setdefault('brainstem_pin', {})
CFG.setdefault('brainstem_session', False)
CFG.setdefault('brainstem_tools_on', False)
BS_ANSWERS = {'room': ('once', 'session', 'deny'), 'task': ('allow', 'deny'), 'change': ('apply', 'skip')}
BS_YES = ('once', 'session', 'allow', 'apply')
BS_TEXT, BS_DIFF = 6000, 20000                   # longer than this: shown cut, and can only be refused from Brainstem
BS_UNLOCK_S, BS_PIN_TRIES = 600, 5
BS = {'unlock': {}, 'fails': {}, 'probe': {}, 'lock': threading.Lock(), 'pin_lock': threading.Lock()}
BS_LOCAL_KEY_FILE = J(ROOT, 'Keys', 'brainstem_local.key')


def bs_local_key():
    """the secret Tools\\Brainstem-Approvals.bat sends; made once, kept in Keys\\ (never served by anything)"""
    try:
        k = open(BS_LOCAL_KEY_FILE, encoding='ascii').read().strip()
        if len(k) >= 32: return k
    except OSError: pass
    k = os.urandom(32).hex()
    try:
        os.makedirs(os.path.dirname(BS_LOCAL_KEY_FILE), exist_ok=True)
        with open(BS_LOCAL_KEY_FILE, 'w', encoding='ascii') as f: f.write(k)
    except OSError as e: plog('brainstem: could not write %s (%s)' % (BS_LOCAL_KEY_FILE, e))
    return k
BS_LOCAL_KEY = bs_local_key()


def _bs_log(line):
    for fn in (alog, rlog_remote):
        try: fn(line)
        except Exception: pass


def _bs_try(fn, default):
    try: return fn()
    except Exception as e:
        plog('brainstem: %s failed (%r)' % (getattr(fn, '__name__', 'step'), e)); return default


def bs_dev(did): return phone_data()['devices'].get(did) or {}
def bs_dev_name(did): return str(bs_dev(did).get('name') or did)[:40]
def bs_fp(rec): return hashlib.sha256(str((rec or {}).get('pub') or '').encode('utf-8')).hexdigest()
def bs_may_approve(did):
    rec = bs_dev(did)
    if not did or not rec or rec.get('v') != 2 or rec.get('revoked') or not rec.get('pub'): return False
    want = (CFG.get('brainstem_approve') or {}).get(did)
    return bool(want) and hmac.compare_digest(str(want), bs_fp(rec))


def _bs_probe(did, what):
    """a device that is not allowed tried to answer: worth knowing (stolen or probing laptop), once a minute per device"""
    with BS['lock']:
        if time.time() - BS['probe'].get(did, 0) < 60: return
        BS['probe'][did] = time.time()
    _bs_log('brainstem: REFUSED %s from %s (%s): not on the approve list' % (what, bs_dev_name(did), did))


def bs_pin_hash(pin, salt): return hashlib.pbkdf2_hmac('sha256', str(pin).encode('utf-8'), bytes.fromhex(salt), 200000).hex()
def bs_unlocked(did):
    with BS['lock']: return BS['unlock'].get(did, 0) > time.time()
def bs_pin_check(did, pin):
    """None when this device may answer now, else the reason. One check at a time, so parallel guesses still count one by one."""
    with BS['pin_lock']:
        if not bs_may_approve(did): return 'This Brainstem may no longer answer.'
        return _bs_pin_check(did, pin)
def _bs_pin_check(did, pin):
    p = CFG.get('brainstem_pin') or {}
    if not p.get('hash'): return 'No approve PIN is set on the hub, so nothing can be approved remotely. On the hub PC: Tools\\Brainstem-Approvals.bat > set the PIN.'
    pin = str(pin or '')
    if not pin:
        return None if bs_unlocked(did) else 'Type your approve PIN (it unlocks this laptop for 10 minutes).'
    if hmac.compare_digest(bs_pin_hash(pin, p['salt']), p['hash']):
        with BS['lock']: BS['unlock'][did] = time.time() + BS_UNLOCK_S; BS['fails'].pop(did, None)
        return None
    with BS['lock']:
        n = BS['fails'][did] = BS['fails'].get(did, 0) + 1
        BS['unlock'].pop(did, None)
    if n >= BS_PIN_TRIES:
        CFG['brainstem_approve'] = {k: v for k, v in (CFG.get('brainstem_approve') or {}).items() if k != did}; save_json(CFG_FILE, CFG)
        with BS['lock']: BS['fails'].pop(did, None)
        _bs_log('brainstem: %d wrong PINs from %s (%s): it may no longer answer (put it back with Tools\\Brainstem-Approvals.bat)' % (n, bs_dev_name(did), did))
        return 'Wrong PIN %d times: this laptop may no longer answer. Only the hub can allow it again.' % n
    _bs_log('brainstem: wrong PIN from %s (%d of %d)' % (bs_dev_name(did), n, BS_PIN_TRIES))
    return 'Wrong PIN (%d of %d tries).' % (n, BS_PIN_TRIES)


def _bs_digest(parts): return hashlib.sha256(json.dumps(parts, ensure_ascii=False, default=str).encode('utf-8')).hexdigest()[:32]
def _bs_cut(s, n):
    s = str(s or '')
    return (s[:n], True) if len(s) > n else (s, False)


def bs_items():
    """[(item, full digest)] for everything waiting, from the live state"""
    out = []
    if 'rt_asks_view' in globals():
        with RT_LOCK:
            asks = [dict(A) for A in RT['asks'].values() if A.get('answer') is None]
        for A in asks:
            what, cut = _bs_cut(A.get('what'), BS_TEXT)
            cut = cut or len(str(A.get('what') or '')) >= 2000          # 90x keeps only the first 2000 characters of what the seat runs
            h = _bs_digest(['room', A['id'], A.get('room'), A.get('seat'), A.get('tool'), A.get('what'), A.get('where'), A.get('ts')])
            out.append({'kind': 'room', 'id': A['id'], 'room': A.get('room'), 'title': '%s asks to use %s' % (A.get('name'), A.get('tool')),
                        'what': what, 'cut': cut, 'where': A.get('where') or '', 'ts': A.get('ts', ''), 'by': A.get('name', ''), 'h': h})
    for t in reversed(tasks_load()):
        a = agent_load(t.get('agent')) or {'name': t.get('agent')}
        if t.get('status') == 'proposed':
            what, cut = _bs_cut(t.get('goal'), BS_TEXT)
            h = _bs_digest(['task', t['id'], t.get('agent'), t.get('goal'), t.get('created'), t.get('by'), t.get('project'), t.get('case')])
            out.append({'kind': 'task', 'id': t['id'], 'title': '%s task waits for Allow' % a['name'], 'what': what, 'cut': cut,
                        'where': t.get('project') or t.get('case') or '', 'ts': t.get('created', ''), 'by': str(t.get('by') or ''), 'h': h})
        for p in t.get('proposals') or []:
            if isinstance(p, dict) and p.get('state') == 'waiting':
                what, cut = _bs_cut(p.get('diff'), BS_DIFF)
                h = _bs_digest(['change', t['id'], p.get('n'), p.get('path'), p.get('old'), p.get('new'), p.get('diff'), p.get('at')])
                out.append({'kind': 'change', 'id': '%s/%s' % (t['id'], p.get('n')), 'title': 'Change %s to %s' % (p.get('n'), p.get('path')),
                            'what': what, 'cut': cut, 'where': t.get('project') or '', 'ts': p.get('at', ''), 'by': a['name'],
                            'goal': str(t.get('goal') or '')[:600], 'h': h})
    return out


def bs_answers_for(kind):
    return [x for x in BS_ANSWERS[kind] if x != 'session' or CFG.get('brainstem_session')]


def bs_waiting(did):
    can = bs_may_approve(did); out = []
    for it in _bs_try(bs_items, []):
        it = dict(it, answers=bs_answers_for(it['kind']))
        if it['cut']: it['answers'] = [x for x in it['answers'] if x not in BS_YES]
        if not can:                                               # M1: phones and look-only laptops see that something waits, not what
            for k in ('what', 'goal', 'where'): it.pop(k, None)
            it['answers'] = []
        out.append(it)
    return out


def bs_answer(did, a):
    a = a if isinstance(a, dict) else {}
    if not bs_may_approve(did):
        _bs_probe(did, 'an answer')
        return {'error': 'This Brainstem may look but not answer. On the hub PC: Tools\\Brainstem-Approvals.bat.'}
    kind, iid, ans, h = str(a.get('kind') or ''), str(a.get('id') or '')[:60], str(a.get('answer') or ''), str(a.get('h') or '')
    if kind not in BS_ANSWERS or ans not in BS_ANSWERS[kind]: return {'error': 'Unknown answer.'}
    if ans not in bs_answers_for(kind): return {'error': '"Allow for this session" is off for remote answers (the hub can switch it on). Use Allow once.'}
    if ans in BS_YES:
        why = bs_pin_check(did, a.get('pin'))
        if why: return {'error': why, 'pin': True}
    live = next((x for x in _bs_try(bs_items, []) if x['kind'] == kind and x['id'] == iid), None)
    if not live: return {'error': 'That question is no longer waiting (answered on the hub, or it timed out).', 'waiting': bs_waiting(did)}
    if not h or not hmac.compare_digest(live['h'], h): return {'error': 'This question changed since you looked. Look again.', 'waiting': bs_waiting(did)}
    if live['cut'] and ans in BS_YES: return {'error': 'Too long to show in full here: answer it on the hub.'}
    who = bs_dev_name(did)
    try:
        if kind == 'room':
            with RT_LOCK:
                A = RT['asks'].get(iid)
                if not A or A['answer'] is not None: return {'error': 'That question is no longer waiting.', 'waiting': bs_waiting(did)}
                if _bs_digest(['room', A['id'], A.get('room'), A.get('seat'), A.get('tool'), A.get('what'), A.get('where'), A.get('ts')]) != h:
                    return {'error': 'This question changed since you looked. Look again.', 'waiting': bs_waiting(did)}
                A['answer'] = ans; A['ev'].set()                       # the same two steps as the hub page's ask_answer (90x)
            msg = {'once': 'Allowed once.', 'session': 'Allowed for this session.', 'deny': 'Said no.'}[ans]
        elif kind == 'task':
            msg = agents_post({'action': ans, 'id': iid}).get('message', 'Done.')
        else:
            tid, _, n = iid.rpartition('/')
            t = task_get(tid)
            if not t or t.get('agent') != CODER_ID: return {'error': 'No such coding task.'}
            msg = code_apply(tid, int(n), skip=(ans == 'skip')).get('message', 'Done.')
    except (RuntimeError, ValueError) as e: return {'error': str(e)[:300]}
    _bs_log('brainstem %s answered %s %s: %s (%s)' % (who, kind, iid, ans, live['title'][:120]))
    return {'message': msg, 'waiting': bs_waiting(did)}


def _bs_room_known(rid):
    rid = str(rid or '')
    if not re.match(r'^[A-Za-z0-9_-]{1,60}$', rid): return None
    if rid in ROOMS: return rid
    try: names = os.listdir(room_dir())
    except OSError: names = []
    return rid if (rid + '.jsonl') in names or (rid + '.meta.json') in names else None


def _bs_risky_folder(p):
    p = os.path.normcase(os.path.realpath(os.path.abspath(str(p or ''))))
    root = os.path.normcase(os.path.realpath(os.path.abspath(ROOT)))
    if p == root or p == os.path.dirname(root) or len(p) <= 3: return True
    return any(p == x or p.startswith(x + os.sep) for x in (os.path.normcase(os.path.realpath(J(ROOT, d))) for d in ('Keys', 'Panel', 'Tools', 'Neuron')))


def bs_room_tools(did, a):
    a = a if isinstance(a, dict) else {}
    if not bs_may_approve(did): _bs_probe(did, 'a Tools switch'); return {'error': 'Only a Brainstem on the approve list can switch Tools.'}
    rid = _bs_room_known(a.get('room'))
    if not rid: return {'error': 'No such Board Room.'}
    R = room_get(rid); on = a.get('on') is True
    if on:
        if not CFG.get('brainstem_tools_on'): return {'error': 'Switching Tools ON from away is off (the hub can allow it). Tools OFF always works.'}
        why = bs_pin_check(did, a.get('pin'))
        if why: return {'error': why, 'pin': True}
        w = str(R.get('workdir') or '') or J(CFG.get('room_tools_root') or J(ROOT, 'Workspace', 'rooms'), R['id'])
        if _bs_risky_folder(w): return {'error': 'This room works in %s: Tools ON for that folder only from the hub itself.' % w}
    room_board_post(R, 'tools', {'on': on})
    _bs_log('brainstem %s: Tools %s in room %s' % (bs_dev_name(did), 'on' if on else 'off', R['id']))
    return {'message': 'Tools are %s in %s.' % ('on' if R.get('tools') else 'off', R['id']), 'tools': bool(R.get('tools')),
            'workdir': str(R.get('workdir') or '')}


def _bs_num(v):
    try: f = float(v)
    except (TypeError, ValueError): return None
    return round(f, 1) if f == f and abs(f) < 1e9 else None
def _bs_str(v, n=60): return re.sub(r'[\x00-\x1f]', ' ', str(v if v is not None else ''))[:n]


def bs_overview(did):
    st = _bs_try(remote_status, {}) or {}
    status = {'cpu': _bs_num(st.get('cpu')), 'ram_used': _bs_num(st.get('ram_used')), 'ram_total': _bs_num(st.get('ram_total')),
              'gpus': [{'name': _bs_str(g.get('name')), 'temp': _bs_num(g.get('temp')), 'util': _bs_num(g.get('util')), 'watts': _bs_num(g.get('watts'))}
                       for g in (st.get('gpus') or []) if isinstance(g, dict)][:6]}
    def nodes():
        out = []
        for n in node_list():
            hw = n.get('hw') if isinstance(n.get('hw'), dict) else {}
            gpus = [{'name': _bs_str(g.get('name')), 'temp': _bs_num(g.get('temp')), 'util': _bs_num(g.get('util')), 'watts': _bs_num(g.get('watts'))}
                    for g in (hw.get('gpus') or []) if isinstance(g, dict)][:4]
            out.append({'name': _bs_str(n.get('name'), 40), 'online': bool(n.get('online')), 'usable': bool(n.get('usable')), 'busy': _bs_num(n.get('busy')) or 0,
                        'profile': _bs_str(n.get('profile_title') or n.get('profile')), 'neuron': _bs_str(n.get('neuron'), 20), 'gpus': gpus,
                        'cpu': _bs_num(hw.get('cpu_pct')), 'note': _bs_str(n.get('problem') or n.get('link_note'), 200)})
        return out[:40]
    def board():
        s = cb_state()
        return {'rows': [{'chat': _bs_str(r.get('chat'), 40), 'pc': _bs_str(r.get('pc'), 30), 'doing': _bs_str(r.get('doing'), 120),
                          'holds': [_bs_str(x, 40) for x in (r.get('holds') if isinstance(r.get('holds'), list) else [r.get('holds')]) if x][:8],
                          'done_by': _bs_str(r.get('done_by'), 30), 'mins_left': _bs_num(r.get('mins_left'))}
                         for r in s.get('board') or [] if str(r.get('status') or '') not in ('idle', 'done')][:40], 'problem': _bs_str(s.get('problem'), 200)}
    def queue():
        js = queue_jobs()
        return {'paused': bool(queue_paused()), 'total': len(js), 'failed': sum(1 for j in js if j.get('failed')),
                'running': [_bs_str(j.get('name'), 40) for j in js if j.get('stage') and not j.get('failed') and j.get('pct') not in (None, 100)][:6]}
    def agents(): return {'approved': sum(1 for t in tasks_load() if t.get('status') == 'approved')}
    w = bs_waiting(did)
    return {'hub': _bs_str(hub_name(), 40), 'version': _bs_str(LB_VERSION, 20), 'time': time.strftime('%Y-%m-%d %H:%M:%S'), 'status': status,
            'nodes': _bs_try(nodes, []), 'callosum': _bs_try(board, {'rows': [], 'problem': 'board did not load'}),
            'queue': _bs_try(queue, {}), 'agents': _bs_try(agents, {}), 'waiting': len(w),
            'waiting_kinds': {k: sum(1 for x in w if x['kind'] == k) for k in BS_ANSWERS}}


_phone_op_before_brainstem = phone_op
def phone_op(did, op, a):
    if op in ('bs_hello', 'bs_overview', 'bs_waiting', 'bs_answer', 'bs_room_tools'):
        try:
            if op == 'bs_hello':
                return {'hub': hub_name(), 'version': LB_VERSION, 'brainstem': BS_VERSION, 'device': bs_dev_name(did), 'can_approve': bs_may_approve(did),
                        'pin_set': bool((CFG.get('brainstem_pin') or {}).get('hash')), 'unlocked': bs_unlocked(did),
                        'session_ok': bool(CFG.get('brainstem_session')), 'tools_on_ok': bool(CFG.get('brainstem_tools_on')),
                        'paid_ok': bool(CFG.get('remote_paid')) and hybrid()}
            if op == 'bs_overview': return bs_overview(did)
            if op == 'bs_waiting': return {'waiting': bs_waiting(did), 'can_approve': bs_may_approve(did), 'unlocked': bs_unlocked(did)}
            if op == 'bs_answer': return bs_answer(did, a)
            return bs_room_tools(did, a)
        except Exception as e:
            plog('brainstem: %s error %r' % (op, e)); return {'error': 'hub error (%s)' % type(e).__name__}
    return _phone_op_before_brainstem(did, op, a)


PHONE_CHANGES = tuple(PHONE_CHANGES) + ('bs_answer', 'bs_room_tools')


# ---- the local switches: only Tools\Brainstem-Approvals.bat on this PC (B4)
def _bs_local_program(h):
    port = h.server.server_address[1] if getattr(h, 'server', None) else PORT
    host = str(h.headers.get('Host') or '').lower()
    return (_is_loop(h.client_address[0]) and not getattr(h, '_nui', None) and h.headers.get('Origin') is None
            and h.headers.get('Sec-Fetch-Site') is None and host in ('127.0.0.1:%d' % port, 'localhost:%d' % port)
            and hmac.compare_digest(str(h.headers.get('X-LB-Local') or '').encode(), BS_LOCAL_KEY.encode()))


def bs_prune():
    """drop approve entries whose device is gone, revoked, not v2 or has another key now"""
    allow = CFG.get('brainstem_approve') or {}
    keep = {k: v for k, v in allow.items() if bs_may_approve(k)}
    if keep != allow: CFG['brainstem_approve'] = keep; save_json(CFG_FILE, CFG)


def bs_api_get(h, q):
    if not _bs_local_program(h): raise PermissionError('Only Tools\\Brainstem-Approvals.bat on this PC can read this.')
    bs_prune()
    return {'devices': [{'id': k, 'name': v.get('name', ''), 'paired': v.get('created', ''), 'last_used': v.get('last_used', ''),
                         'last_where': v.get('last_where', ''), 'look_only': bool(v.get('look_only')), 'approve': bs_may_approve(k)}
                        for k, v in sorted(phone_data()['devices'].items()) if v.get('v') == 2 and not v.get('revoked')],
            'pin_set': bool((CFG.get('brainstem_pin') or {}).get('hash')), 'session': bool(CFG.get('brainstem_session')),
            'tools_on': bool(CFG.get('brainstem_tools_on')), 'phone_door_on': bool(PHONE.get('srv')), 'away': phone_away_mode()}


def bs_api_post(h, b):
    if not _bs_local_program(h): raise PermissionError('Only Tools\\Brainstem-Approvals.bat on this PC can change this.')
    b = b if isinstance(b, dict) else {}; act = b.get('action') or 'approve'
    if act == 'approve':
        did = str(b.get('device') or '')[:40]; rec = bs_dev(did)
        if not rec or rec.get('v') != 2 or rec.get('revoked') or not rec.get('pub'): raise ValueError('No such paired device (or it is revoked, or an old v1 phone).')
        allow = {k: v for k, v in (CFG.get('brainstem_approve') or {}).items() if k != did}
        if b.get('approve') is True: allow[did] = bs_fp(rec)
        CFG['brainstem_approve'] = allow; save_json(CFG_FILE, CFG)
        with BS['lock']: BS['unlock'].pop(did, None); BS['fails'].pop(did, None)
        _bs_log('brainstem: %s %s answer questions from away (set on the hub)' % (bs_dev_name(did), 'MAY now' if did in allow else 'may no longer'))
        return {'ok': True, 'approve': did in allow, 'device': bs_dev_name(did)}
    if act == 'pin':
        pin = str(b.get('pin') or '')
        if pin and not re.match(r'^\S{6,64}$', pin): raise ValueError('The PIN needs 6 or more characters, no spaces.')
        salt = os.urandom(16).hex()
        CFG['brainstem_pin'] = {'salt': salt, 'hash': bs_pin_hash(pin, salt), 'set': time.strftime('%Y-%m-%d %H:%M')} if pin else {}
        save_json(CFG_FILE, CFG)
        with BS['lock']: BS['unlock'].clear(); BS['fails'].clear()
        _bs_log('brainstem: approve PIN %s (on the hub)' % ('changed' if pin else 'removed: nothing can be approved remotely'))
        return {'ok': True, 'pin_set': bool(pin)}
    if act in ('session', 'tools_on'):
        CFG['brainstem_' + act] = b.get('on') is True; save_json(CFG_FILE, CFG)
        _bs_log('brainstem: remote %s %s (on the hub)' % ({'session': '"allow for this session"', 'tools_on': 'Tools ON'}[act], 'allowed' if CFG['brainstem_' + act] else 'off'))
        return {'ok': True, act: CFG['brainstem_' + act]}
    raise ValueError('Unknown action.')


ext_route('GET', '/api/x/brainstem', bs_api_get)
ext_route('POST', '/api/x/brainstem', bs_api_post)
