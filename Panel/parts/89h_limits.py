# ----------------------------------------------------------------------------- account limits (Users page, "Account limits" card)
# Per workspace other than the owner's, all off until set:
#   daily      messages per day (0 = no limit)                       sources  'any' | 'local' (never leaves the house)
#   choices    chat choices it may use (empty = any)                 hours    {'from': 'HH:MM', 'to': 'HH:MM'} (empty = any time)
#   web / artifacts / projects / check   features on or off
# Checked in one place, limits_gate(b), by every chat path: the Chat page, the phone app and the Chat tab in Neuron windows.
# The owner's own workspace is never limited.
LIMITS_USE = J(PANEL_DIR, 'limits-usage.json')
LIMITS_LOCK = threading.Lock()
LIMITS_DEFAULT = {'daily': 0, 'sources': 'any', 'choices': [], 'hours': {}, 'web': True, 'artifacts': True, 'projects': True, 'check': True}


def limits_of(uid=None):
    uid = uid or cur_user()
    if uid == OWNER_ID: return None
    if uid == GUEST_ID: rec = {'limits': site('guest_limits', {}) or {}}
    else: rec = users_load().get(uid) or {}
    lim = dict(LIMITS_DEFAULT); lim.update({k: v for k, v in (rec.get('limits') or {}).items() if k in LIMITS_DEFAULT})
    return lim


def limits_used(uid):
    d = load_json(LIMITS_USE, {})
    return int(((d.get('users') or {}).get(uid) or {}).get('msgs', 0)) if d.get('day') == time.strftime('%Y-%m-%d') else 0


def _limits_count(uid, daily=0):
    """audit A87: check and count in one locked step, so two tabs at the same moment can not both pass at limit-1.
    -> True when counted, False when the daily limit (daily > 0) is already used up (nothing counted)."""
    with LIMITS_LOCK:
        d = load_json(LIMITS_USE, {})
        if d.get('day') != time.strftime('%Y-%m-%d'): d = {'day': time.strftime('%Y-%m-%d'), 'users': {}}
        u = d.setdefault('users', {}).setdefault(uid, {'msgs': 0})
        if daily and int(u.get('msgs', 0)) >= daily: return False
        u['msgs'] = int(u.get('msgs', 0)) + 1
        save_json(LIMITS_USE, d)
        return True


def _hhmm(s):
    m = re.match(r'^(\d{1,2}):(\d{2})$', str(s or '').strip())
    return int(m.group(1)) * 60 + int(m.group(2)) if m and int(m.group(1)) < 24 and int(m.group(2)) < 60 else None


def limits_gate(b):
    """'' when the message may go ahead (b may be changed: web off, local only ...), else the one line to answer with"""
    uid = cur_user(); lim = limits_of(uid)
    if not lim: return ''
    name = user_name(uid)
    h = lim.get('hours') or {}
    f, t = _hhmm(h.get('from')), _hhmm(h.get('to'))
    if f is not None and t is not None and f != t:
        now_m = time.localtime().tm_hour * 60 + time.localtime().tm_min
        open_now = (f <= now_m < t) if f < t else (now_m >= f or now_m < t)
        if not open_now: return '[Chat is closed for %s right now. It opens at %s.]' % (name, h.get('from'))
    daily = int(lim.get('daily') or 0)
    if daily and limits_used(uid) >= daily: return '[%s has used today\'s %d messages. More tomorrow.]' % (name, daily)
    ch = [str(x) for x in (lim.get('choices') or []) if str(x)]
    if ch:
        pre = str(b.get('preset') or b.get('kind') or '')
        if not any(pre == c or (c.endswith(':*') and pre.startswith(c[:-1])) for c in ch):
            return '[%s may use: %s. Pick one of those on the Chat page.]' % (name, ', '.join(ch))
    if lim.get('sources') == 'local':
        if b.get('kind') in ('openai', 'gemini', 'auto', 'switchyard', 'escalate'): b['kind'] = 'llama'
        b['web'] = 'off'; b['_local_only'] = True
    if not lim.get('web'): b['web'] = 'off'
    if not lim.get('artifacts'): b['artifacts'] = False
    if not lim.get('check'): b['check'] = False
    if not lim.get('projects') and proj_cur(): USER_TL.proj = None
    if not _limits_count(uid, daily): return '[%s has used today\'s %d messages. More tomorrow.]' % (name, daily)     # audit A87
    return ''


def _fx_limits(b, q, last, parts, st):
    msg = limits_gate(b)
    if msg: b['_stop'] = msg
FX_PARTS.insert(0, ('limits', _fx_limits))


def limits_set(uid, lim):
    uid = user_id_norm(uid)
    if uid == OWNER_ID: raise RuntimeError(_sn('⟨ACCOUNT⟩ (your own workspace) is never limited.'))
    clean = dict(LIMITS_DEFAULT)
    try: clean['daily'] = max(0, min(100000, int(lim.get('daily') or 0)))
    except (TypeError, ValueError): raise RuntimeError('Messages per day is a number (0 = no limit).')
    clean['sources'] = 'local' if lim.get('sources') == 'local' else 'any'
    clean['choices'] = [re.sub(r'[^\w:.*/-]', '', str(x))[:120] for x in (lim.get('choices') or []) if str(x).strip()][:30]
    hf, ht = str((lim.get('hours') or {}).get('from') or '').strip(), str((lim.get('hours') or {}).get('to') or '').strip()
    if hf or ht:
        if _hhmm(hf) is None or _hhmm(ht) is None: raise RuntimeError('Hours are like 07:00 and 22:00 (or leave both empty).')
        clean['hours'] = {'from': hf, 'to': ht}
    for k in ('web', 'artifacts', 'projects', 'check', 'pictures'): clean[k] = bool(lim.get(k, True))      # H1: + pictures from chat
    if uid == GUEST_ID: site_set('guest_limits', clean); return {'message': 'Guest limits saved.'}
    with USERS_LOCK:
        u = load_json(USERS_FILE, {}) or {}
        if uid not in u: raise RuntimeError('No such account.')
        u[uid]['limits'] = clean; save_json(USERS_FILE, u)
    plog('limits for %s: %s' % (uid, json.dumps(clean)))
    return {'message': 'Limits saved for %s.' % u[uid].get('name', uid)}


def _r_limits(h, q):
    users = [{'id': x['id'], 'name': x['name'], 'limits': limits_of(x['id']), 'used': limits_used(x['id'])} for x in users_public() if not x.get('owner')]
    try: choices = [{'id': c['id'], 'name': c['name']} for c in presets_with_nodes()['chat']]
    except Exception: choices = []
    return {'users': users, 'choices': choices}


ext_route('GET', '/api/f/limits', _r_limits)
ext_route('POST', '/api/f/limits', lambda h, b: limits_set(b.get('id'), b.get('limits') or {}))
ext_route('GET', '/f/limits.js', lambda h, q: ('FILE', J(HERE, 'ui', 'f_limits.js')))
ext_page_script('/f/limits.js')
