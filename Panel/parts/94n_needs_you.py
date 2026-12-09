# 94n_needs_you.py - NEEDS YOU (Dec 8 2026, Owner: "when Local-Brain, agy or you need me to click Allow or make a user action,
# I want the kiosk to alert me"). One list of everything that waits on the owner, for the wall status panel (tile + pop-up +
# a short spoken nudge) and for anything else that wants it (GET /api/x/needs-you).
#
# Where the items come from:
#   - Local-Brain itself, read live every time (nothing to clear: an item goes when it is answered):
#       Board Room tool asks (90x, "Gemini wants to use run_command"), agent tasks waiting for Allow, Local Coder changes waiting
#       for Apply (both through 94b_brainstem.py's bs_items), and an update that waits for its Apply button (94z, auto-apply off).
#   - Claude Code on this PC: Tools\needs_you_post.py, run by Claude Code hooks (PermissionRequest / Notification / AskUserQuestion
#     = add; PostToolUse / UserPromptSubmit / Stop / SessionEnd = clear). One item per Claude session.
#   - anything else (a script, a .bat): POST /api/x/needs-you {"action": "add", "src": "Local-Brain", "key": "...", "title": "..."}.
# Pushed items need a clear; if one never comes (a window closed mid-question) they drop off after NY_MAX_AGE.
# Adding and clearing is for programs on this PC only (127.0.0.1, no browser headers): a web page or another PC cannot.
# The on/off switch (needs_you, on by default) and the spoken name (needs_you_name, empty = no name) are on the Neurons page
# (Phone app card > Needs You alerts) and in this route's "set" action.
#
# The kiosk sounds: Kiosk-Sounds\<slot>.wav|.mp3|.ogg next to Local-Brain's folder (slots: needs_you, chime, alert, alarm).
# A file there replaces the board's built-in sound for that slot; no file = the soft built-in one. Not in git, not in the public
# build (that one always uses the built-in sounds).
import base64
CFG.setdefault('needs_you', True)
CFG.setdefault('needs_you_name', '')
NY_FILE = J(ROOT, 'Logs', 'needs-you.json')
NY_SRCS = ('Local-Brain', 'Claude', 'agy')
NY_MAX_AGE = 4 * 3600          # a pushed item nobody cleared drops off after this (Claude's: NY_MAX_AGE_CLAUDE, its window may be gone)
NY_MAX_AGE_CLAUDE = 2 * 3600
NY_SETTLE = 4                  # a pushed item shows only after it has waited this long (a prompt answered at once never pops up)
NY_MAX = 60
NY_SOUND_DIR = J(ROOT, 'Kiosk-Sounds')
NY_SLOTS = ('needs_you', 'chime', 'alert', 'alarm', 'boot')     # boot (2.7.44): the line the board says when it starts
NY_SOUND_MAX = 1500000
NY = {'lock': threading.Lock(), 'items': {}, 'seen': {}}
try:
    with open(NY_FILE, encoding='utf-8') as _f: _d = json.load(_f)
    NY['items'] = {k: v for k, v in (_d.get('items') or {}).items() if isinstance(v, dict)}
    NY['seen'] = {k: float(v) for k, v in (_d.get('seen') or {}).items()}
except Exception: pass


def _ny_txt(s, n):
    return re.sub(r'\s+', ' ', re.sub(r'[\x00-\x1f\x7f]', ' ', str(s if s is not None else ''))).strip()[:n]


def _ny_save():
    try:
        tmp = NY_FILE + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f: json.dump({'items': NY['items'], 'seen': NY['seen']}, f)
        os.replace(tmp, NY_FILE)
    except Exception: pass


def ny_push(b):
    """add / clear / clear_session one pushed item (from Tools\\needs_you_post.py or any program on this PC)"""
    b = b if isinstance(b, dict) else {}
    act = str(b.get('action') or 'add')
    src = str(b.get('src') or 'Local-Brain')
    if src not in NY_SRCS: src = 'Local-Brain'
    key, sess = _ny_txt(b.get('key'), 80), _ny_txt(b.get('session'), 80)
    now = time.time()
    with NY['lock']:
        if act == 'add':
            if not key: raise ValueError('key is needed')
            title = _ny_txt(b.get('title'), 120) or ('%s needs you' % src)
            where = _ny_txt(b.get('where'), 120)
            me = os.environ.get('COMPUTERNAME') or ''
            if me and hub_name() != 'this PC': where = where.replace(me, hub_name())     # "Claude on HUB-PC" -> the hub's own name
            iid = '%s:%s' % (src, key)
            old = NY['items'].get(iid) or {}
            NY['items'][iid] = {'id': iid, 'src': src, 'title': title, 'where': where, 'session': sess,
                                'since': old.get('since') if old.get('title') == title else now, 'pushed': True}
            if len(NY['items']) > NY_MAX:
                for k in sorted(NY['items'], key=lambda k: NY['items'][k].get('since') or 0)[:len(NY['items']) - NY_MAX]: NY['items'].pop(k, None)
            if not old: plog('needs you: + %s: %s' % (src, title))
        elif act == 'clear':
            if not NY['items'].pop('%s:%s' % (src, key), None): return {'ok': True, 'cleared': 0}
        elif act == 'clear_session':
            gone = [k for k, v in NY['items'].items() if v.get('src') == src and sess and v.get('session') == sess]
            for k in gone: NY['items'].pop(k, None)
            if not gone: return {'ok': True, 'cleared': 0}
        else: raise ValueError('unknown action')
        _ny_save()
    return {'ok': True}


def _ny_seat_src(name):
    n = str(name or '').lower()
    if 'agy' in n or 'gem' in n: return 'agy'
    if any(w in n for w in ('claude', 'opus', 'sonnet', 'fable', 'haiku')): return 'Claude'
    return 'Local-Brain'


def _ny_derived():
    """what Local-Brain itself waits on, read live (no clearing needed)"""
    out = []
    if 'bs_items' in globals():
        try: items = bs_items()
        except Exception as e: items = []; plog('needs you: Local-Brain list failed (%r)' % e)
        for it in items:
            k = it.get('kind')
            if k == 'room':
                src = _ny_seat_src(it.get('by'))
                out.append({'id': 'room:%s' % it['id'], 'src': src, 'title': '%s wants to use %s' % (_ny_txt(it.get('by'), 30) or 'A seat', _ny_txt(it.get('title', '').rpartition(' use ')[2], 40) or 'a tool'),
                            'where': 'Local-Brain > Board Room %s' % _ny_txt(it.get('room'), 40)})
            elif k == 'task':
                out.append({'id': 'task:%s' % it['id'], 'src': 'Local-Brain', 'title': _ny_txt(it.get('title'), 90) or 'A task waits for Allow',
                            'where': 'Local-Brain > Agents page'})
            elif k == 'change':
                out.append({'id': 'change:%s' % it['id'], 'src': 'Local-Brain', 'title': 'Local Coder change waits for Apply',
                            'where': 'Local-Brain > Code page'})
    ug = globals().get('UG')
    try:
        p = ug and ug.get('pending')
        if p and p.get('auto') is False and ug.get('state') == 'idle':
            out.append({'id': 'update:%s' % _ny_txt(p.get('at'), 10), 'src': 'Local-Brain', 'title': 'An update is ready: press Apply',
                        'where': 'Local-Brain > About page'})
    except Exception: pass
    return out


def ny_list():
    if not CFG.get('needs_you', True): return []
    now = time.time(); out = []
    with NY['lock']:
        gone = [k for k, v in NY['items'].items() if now - float(v.get('since') or 0) > (NY_MAX_AGE_CLAUDE if v.get('src') == 'Claude' else NY_MAX_AGE)]
        for k in gone: NY['items'].pop(k, None)
        pushed = [dict(v) for v in NY['items'].values() if now - float(v.get('since') or 0) >= NY_SETTLE]
        der = _ny_derived(); changed = bool(gone)
        for d in der:
            if d['id'] not in NY['seen']: NY['seen'][d['id']] = now; changed = True
            d['since'] = NY['seen'][d['id']]
        live = {d['id'] for d in der}
        for k in [k for k in NY['seen'] if k not in live]: NY['seen'].pop(k, None); changed = True
        if changed: _ny_save()
    for v in pushed + der:
        out.append({'id': v['id'], 'src': v['src'], 'title': v.get('title') or '', 'where': v.get('where') or '',
                    'since': round(float(v.get('since') or now), 1), 'age_s': int(now - float(v.get('since') or now))})
    out.sort(key=lambda x: x['since'])
    return out


def ny_sounds():
    """{slot: [file name, mtime]} for the kiosk sounds found in Kiosk-Sounds\\ (the board fetches a slot again when its mtime changes)"""
    o = {}
    for s in NY_SLOTS:
        for ext in ('.wav', '.mp3', '.ogg'):
            p = J(NY_SOUND_DIR, s + ext)
            try:
                if os.path.isfile(p) and 0 < os.path.getsize(p) <= NY_SOUND_MAX: o[s] = [s + ext, int(os.path.getmtime(p))]; break
            except OSError: pass
    return o


def ny_sound(a):
    s = str((a or {}).get('slot') or '')
    if s not in NY_SLOTS: return {'error': 'unknown sound'}
    f = (ny_sounds().get(s) or [None])[0]
    if not f: return {'error': 'no sound file for %s' % s}
    with open(J(NY_SOUND_DIR, f), 'rb') as fh: data = fh.read(NY_SOUND_MAX + 1)
    if len(data) > NY_SOUND_MAX: return {'error': 'sound file too big'}
    return {'slot': s, 'type': {'wav': 'audio/wav', 'mp3': 'audio/mpeg', 'ogg': 'audio/ogg'}[f.rsplit('.', 1)[1]], 'data': base64.b64encode(data).decode()}


def ny_view():
    items = ny_list()
    return {'on': bool(CFG.get('needs_you', True)), 'name': _ny_txt(CFG.get('needs_you_name'), 30), 'n': len(items), 'items': items[:12],
            'sounds': ny_sounds()}


def _ny_program(h):
    return (_is_loop(h.client_address[0]) and not getattr(h, '_nui', None) and h.headers.get('Origin') is None
            and h.headers.get('Sec-Fetch-Site') is None)


def ny_api_post(h, b):
    b = b if isinstance(b, dict) else {}
    if b.get('action') == 'set':
        if 'on' in b: CFG['needs_you'] = bool(b.get('on'))
        if 'name' in b: CFG['needs_you_name'] = _ny_txt(b.get('name'), 30)
        save_json(CFG_FILE, CFG); plog('needs you: alerts %s' % ('on' if CFG['needs_you'] else 'off'))
        return dict(ny_view(), message='Needs You alerts %s.' % ('on' if CFG['needs_you'] else 'off'))
    if not _ny_program(h): raise PermissionError('Only a program on this PC can add or clear a Needs You item.')
    return ny_push(b)


ext_route('GET', '/api/x/needs-you', lambda h, q: ny_view())
ext_route('POST', '/api/x/needs-you', ny_api_post)
ext_route('GET', '/x/needs_you.js', lambda h, q: ('FILE', J(HERE, 'ui', 'x_needs_you.js')))
ext_page_script('/x/needs_you.js')

PANEL_OPS = tuple(PANEL_OPS) + ('needs_you', 'sound')
_phone_op_before_needs_you = phone_op
def phone_op(did, op, a):
    if op == 'needs_you': return ny_view()
    if op == 'sound': return ny_sound(a)
    return _phone_op_before_needs_you(did, op, a)
_NY_PREV_POLL = panel_poll
def panel_poll(did, a):
    r = _NY_PREV_POLL(did, a)
    try: r['needs_you'] = ny_view()
    except Exception as e: plog('needs you: panel data failed: %r' % e)
    return r
