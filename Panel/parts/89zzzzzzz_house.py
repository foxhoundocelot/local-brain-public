# ----------------------------------------------------------------------------- house runners, hub part (Nov 30, PLAN-house-runners.md)
# A house runner is a PC or phone that is not the hub (the Surface, the owner's own phone) and keeps an eye on the hub. It
# WATCHES ONLY: no P40, no scripts toward the Dell, no restart button, no start door (the owner's answers, Nov 27 21:40).
#   - A Neuron is a house runner when its heartbeat carries extra.watch.on = true (neuron.ini house_runner = yes) or the tag
#     "house". It gets no chat / picture / Glia job from then on (unless house_runners_work is on in panel-config.json).
#   - Every accepted Neuron's heartbeat reply carries house.health: panel up (it answered), ComfyUI, chat AI, asset queue,
#     free disk on C: and D:, each service with "since". house.health.alarm_for = ["panel"]: only the panel / Dell being down
#     raises an alarm (answer 7); the rest is for showing. house.health.quiet = "23:00-07:00": alarms then wait until morning.
#   - A house runner also gets house.chores: the Neurons to ping and the cluster share to check for free space (answer 5).
#     Stale Callosum holds stay with the hub: the board lives on the Dell and a runner gets no door to it.
#   - It sends extra.watch.outages (hub down from-to, what) with its first heartbeat after the hub is back, and
#     extra.watch.chores (ping results, share free GB). The hub logs every new outage once, acks it (house.ack) so the
#     runner can drop it, and shows a House runners card on the Neurons page.
#   - The phone watches over Tailscale through the remote panel (answer 6): GET /api/x/house is its health check (the
#     panel answering = up), POST /api/x/house/report sends its outages (owner only, same PIN gate as every remote call).
HOUSE_FILE = J(PLOGS, 'house-runners.json')
HOUSE = {'lock': threading.RLock(), 'runners': {}, 'outages': [], 'svc': {}, 'health': None, 'health_at': 0.0, 'loaded': False}
HOUSE_QUIET_DEFAULT = '23:00-07:00'
HOUSE_QUIET_RE = re.compile(r'^([01]\d|2[0-3]):[0-5]\d-([01]\d|2[0-3]):[0-5]\d$')
HOUSE_TIME_RE = re.compile(r'^\d{4}-\d\d-\d\d[ T]\d\d:\d\d(:\d\d)?$')


def house_load():
    if HOUSE['loaded']: return
    d = load_json(HOUSE_FILE, {}) or {}
    HOUSE['runners'] = d.get('runners') if isinstance(d.get('runners'), dict) else {}
    HOUSE['outages'] = [o for o in (d.get('outages') or []) if isinstance(o, dict)][-100:]
    HOUSE['loaded'] = True


def house_save():
    try: save_json(HOUSE_FILE, {'runners': HOUSE['runners'], 'outages': HOUSE['outages'][-100:]})
    except Exception as e: plog('house runners: could not save %s: %s' % (HOUSE_FILE, e))


def house_quiet():
    q = str(CFG.get('house_quiet') or HOUSE_QUIET_DEFAULT).strip()
    return q if HOUSE_QUIET_RE.match(q) else HOUSE_QUIET_DEFAULT


def _house_raw_watch(b):
    ex = b.get('extra') if isinstance(b, dict) else None
    w = ex.get('watch') if isinstance(ex, dict) else None
    return w if isinstance(w, dict) else None


def node_is_house(nid):
    """a Neuron that said it is a house runner (extra.watch.on, from neuron.ini house_runner = yes) or has the tag "house" """
    house_load()
    live = NODES.get(nid) or {}
    if (HOUSE['runners'].get(nid) or {}).get('on') and node_online(live): return True
    return 'house' in (((live.get('beat') or {}).get('tags')) or [])


def _house_disk(d):
    try:
        u = shutil.disk_usage(d + ':\\')
        return {'d': d, 'free': round(u.free / 1e9, 1), 'total': round(u.total / 1e9, 1)}
    except Exception: return None


def house_health():
    """the small health block for heartbeat replies (cached 10 s: every Neuron beats every 5 s)"""
    if HOUSE['health'] is not None and time.time() - HOUSE['health_at'] < 10: return HOUSE['health']
    def up(name):
        try: return bool(svc_running(name))
        except Exception: return None
    svcs = {'panel': True, 'comfy': up('comfy'), 'chat': up('llama'), 'queue': up('queue')}
    stamp = time.strftime('%Y-%m-%d %H:%M')
    out = {}
    for k, v in svcs.items():
        old = HOUSE['svc'].get(k)
        if not old or old.get('up') != v: HOUSE['svc'][k] = old = {'up': v, 'since': stamp}
        out[k] = {'up': v, 'since': old['since']}
    out['queue']['paused'] = os.path.isfile(J(ROOT, 'Queue', 'PAUSED'))
    h = {'at': stamp, 'hub': (socket.gethostname() or 'Local-Brain').upper(), 'services': out,
         'disks': [x for x in (_house_disk('C'), _house_disk('D')) if x], 'alarm_for': ['panel'], 'quiet': house_quiet()}
    HOUSE['health'], HOUSE['health_at'] = h, time.time()
    return h


def _house_clean_outage(o, who):
    if not isinstance(o, dict): return None
    fr = _s(o.get('from'), 20)
    if not HOUSE_TIME_RE.match(fr): return None
    to = _s(o.get('to'), 20)
    if to and not HOUSE_TIME_RE.match(to): to = ''
    what = o.get('what') if o.get('what') in ('panel', 'dell') else 'panel'
    return {'who': who, 'from': fr.replace('T', ' '), 'to': to.replace('T', ' '), 'what': what, 'note': _s(o.get('note'), 160)}


def house_take(key, name, w, kind='neuron'):
    """a runner's watch report (a heartbeat's extra.watch, or the phone's POST). Returns the outage 'from' times it may drop."""
    house_load()
    ack, new = [], []
    with HOUSE['lock']:
        r = HOUSE['runners'].setdefault(key, {'first_seen': time.strftime('%Y-%m-%d %H:%M')})
        try: every = max(10, min(3600, int(w.get('every_s') or 60)))
        except (TypeError, ValueError): every = 60
        was_on = r.get('on')
        r.update(name=_s(name, 40), kind=kind, on=bool(w.get('on', True)), every_s=every, last=time.strftime('%Y-%m-%d %H:%M:%S'), last_t=time.time(),
                 charging=w.get('charging') if isinstance(w.get('charging'), bool) else None, away=bool(w.get('away')))
        changed = was_on != r['on']
        ch = w.get('chores') if isinstance(w.get('chores'), dict) else None
        if ch:
            pings = [{'pc': _s(p.get('pc'), 40), 'ok': bool(p.get('ok')), 'ms': _num(p.get('ms'))} for p in (ch.get('pings') or [])[:20] if isinstance(p, dict) and p.get('pc')]
            r['chores'] = {'at': time.strftime('%Y-%m-%d %H:%M'), 'pings': pings, 'share_free_gb': _num(ch.get('share_free_gb')),
                           'share_ok': ch.get('share_ok') if isinstance(ch.get('share_ok'), bool) else None}
            down = sorted(p['pc'] for p in pings if not p['ok'])
            if down != (r.get('pings_down') or []):
                if down: plog('House runner %s: no answer from %s' % (r['name'], ', '.join(down)))
                else: plog('House runner %s: every Neuron answers again' % r['name'])
                r['pings_down'] = down
            changed = True
        seen = {(o['who'], o['from'], o['what']): o for o in HOUSE['outages']}
        for o in (w.get('outages') or [])[:20]:
            c = _house_clean_outage(o, r['name'])
            if not c: continue
            k = (c['who'], c['from'], c['what'])
            if k in seen:
                x = seen[k]
                if c['to'] and not x.get('to'): x['to'] = c['to']; new.append(x)
            else:
                seen[k] = c; HOUSE['outages'].append(c); new.append(c)
            ack.append(c['from'])        # logged: the runner may drop it (it sends outages only once the hub answers again)
        HOUSE['outages'] = HOUSE['outages'][-100:]
        if changed and r['on']: plog('House runner %s is watching the hub (every %d s)' % (r['name'], every))
        if new or changed: house_save()
    for c in new:
        plog('House runner %s saw the %s down from %s to %s%s' % (c['who'], 'Dell' if c['what'] == 'dell' else 'hub', c['from'],
                                                                  c['to'] or '(still down when sent)', (': ' + c['note']) if c['note'] else ''))
    return sorted(set(ack))


def house_chores():
    """what a house runner checks for the hub: every accepted Neuron's address (ping) and the cluster share's free space"""
    pcs = []
    with NODE_LOCK:
        saved = nodes_saved()
        for nid, live in NODES.items():
            b = live.get('beat') or {}
            if not ((saved.get(nid) or {}).get('approved') and b.get('name')) or (HOUSE['runners'].get(nid) or {}).get('on'): continue
            try:
                if node_is_phone(nid): continue
            except NameError: pass
            pcs.append({'pc': b['name'], 'ip': live.get('ip', '')})
    return {'ping': sorted(pcs, key=lambda x: x['pc'])[:20], 'every_s': 300, 'share': house_share()}


def house_share():
    """the cluster share as a \\\\PC\\share path, from site.json (storage.share, else the share part of storage.unity_inbox).
    No PC names in the code (repo split): an empty answer means the runner skips the share check."""
    cands = []
    try: cands = [site('storage.share')] + list(site('storage.unity_inbox') or [])
    except Exception: pass
    for c in cands:
        m = re.match(r'^(\\\\[^\\/]+\\[^\\/]+)', str(c or ''))
        if m: return m.group(1)
    return ''


_node_beat_before_house = node_beat
def node_beat(ip, b):
    reply = _node_beat_before_house(ip, b)
    try:
        if isinstance(reply, dict) and reply.get('accepted'):
            house_load()
            nid = str(b.get('id') or '')
            w = _house_raw_watch(b)
            house = {'health': house_health()}
            if (w and w.get('on')) or 'house' in (b.get('tags') or []):
                house['ack'] = house_take(nid, (b.get('name') or 'NODE'), w or {'on': True})
                house['chores'] = house_chores()
            elif (HOUSE['runners'].get(nid) or {}).get('on'):
                with HOUSE['lock']: HOUSE['runners'][nid]['on'] = False; house_save()
                plog('House runner %s switched off (house_runner = no)' % (b.get('name') or nid))
            reply['house'] = house
    except Exception as e: plog('house runners: %r' % e)
    return reply


# ---- house runners get no work (their job is to watch); house_runners_work = true in panel-config.json lets them work too
def _house_free(nid):
    if CFG.get('house_runners_work'): return True
    try: return not node_is_house(nid)
    except Exception: return True

_chat_nodes_ready_before_house = chat_nodes_ready
def chat_nodes_ready(even_unreachable=False):
    r = _chat_nodes_ready_before_house(even_unreachable)
    return r if even_unreachable else [x for x in r if _house_free(x[0])]      # picked by name in a chat: still allowed

_pic_nodes_ready_before_house = pic_nodes_ready
def pic_nodes_ready():
    return [x for x in _pic_nodes_ready_before_house() if _house_free(x[0])]

try:
    _glia_names_before_house = glia_names
    def glia_names():
        want = {str(x).upper() for x in (CFG.get('glia_pcs') or [])}       # named on purpose in glia_pcs: still allowed
        return [x for x in _glia_names_before_house() if _house_free(x[0]) or x[1] in want]
except NameError: pass


def house_state():
    house_load()
    t = time.time(); rows = []
    with HOUSE['lock']:
        for key, r in HOUSE['runners'].items():
            age = int(t - r['last_t']) if r.get('last_t') else None
            late = age is None or age > max(180, 3 * int(r.get('every_s') or 60))
            if r.get('kind') == 'phone': late = False                  # a phone checks only while charging: quiet is normal
            rows.append({'key': key, 'name': r.get('name') or key, 'kind': r.get('kind') or 'neuron', 'on': bool(r.get('on')), 'every_s': r.get('every_s'),
                         'last': r.get('last') or '', 'age_s': age, 'late': bool(late), 'charging': r.get('charging'), 'away': r.get('away'),
                         'chores': r.get('chores'), 'pings_down': r.get('pings_down') or []})
        outs = list(HOUSE['outages'])
    today = time.strftime('%Y-%m-%d')
    rows.sort(key=lambda x: (not x['on'], x['name']))
    return {'at': time.strftime('%Y-%m-%d %H:%M:%S'), 'runners': rows, 'health': house_health(), 'quiet': house_quiet(),
            'outages_today': [o for o in outs if o['from'].startswith(today)], 'outages': outs[-15:][::-1], 'work': bool(CFG.get('house_runners_work'))}


def _house_get(h, q): return house_state()


def _house_post(h, b):
    _f_bind(h, b, True)
    if not is_owner(): return {'_status': 403, 'error': 'only the owner can do this'}
    if str(b.get('action') or 'report') != 'report': return {'error': 'unknown action'}
    name = _s(b.get('name'), 40) or 'PHONE'
    w = b.get('watch') if isinstance(b.get('watch'), dict) else {}
    ack = house_take('phone:' + re.sub(r'[^\w-]', '_', name.lower())[:40], name, dict(w, on=w.get('on', True)), kind='phone')
    return {'ok': True, 'ack': ack, 'health': house_health()}


ext_route('GET', '/api/x/house', _house_get)
ext_route('POST', '/api/x/house/report', _house_post)
ext_route('GET', '/x/house.js', lambda h, q: ('FILE', J(HERE, 'ui', 'x_house.js')))
ext_page_script('/x/house.js')


_selftest_run_before_house = selftest_run
def selftest_run(deep=True):
    r = _selftest_run_before_house(deep)
    try:
        s = house_state(); on = [x for x in s['runners'] if x['on']]
        if not on:
            ST['results'].append({'name': 'House runners', 'ok': True,
                                  'text': 'None set up yet (house_runner = yes in neuron.ini on the Surface, "Watch the hub" in the phone app).'})
        else:
            late = [x['name'] for x in on if x['late']]
            newest = min((x['age_s'] for x in on if x['age_s'] is not None), default=None)
            ST['results'].append({'name': 'House runners', 'ok': not late,
                                  'text': '%d house runner(s) (%s), last check %s ago%s. Outages seen today: %d.' % (
                                      len(on), ', '.join(x['name'] for x in on), ('%d s' % newest) if newest is not None else 'never',
                                      ('; quiet for too long: ' + ', '.join(late)) if late else '', len(s['outages_today']))})
    except Exception as e: ST['results'].append({'name': 'House runners', 'ok': False, 'text': str(e)[:300]})
    return r


# ---- the phone app (2.7.5): "Watch the hub" reports over its own encrypted link (op "house"), not the web page
# The phone checks the hub's phone door in the background while it charges (no fingerprint there, so no report then); the
# outages it saw go up the next time the app is open. Not in PHONE_CHANGES: a look-only phone away from home may report too.
_phone_op_before_house = phone_op
def phone_op(did, op, a):
    if op != 'house': return _phone_op_before_house(did, op, a)
    try: name = str((phone_data().get('devices') or {}).get(did, {}).get('name') or '')[:40]
    except Exception: name = ''
    name = name or 'PHONE'
    w = a.get('watch') if isinstance(a.get('watch'), dict) else {}
    if not w.get('on', True):
        key = 'phone:' + re.sub(r'[^\w-]', '_', name.lower())[:40]
        with HOUSE['lock']:
            house_load()
            if (HOUSE['runners'].get(key) or {}).get('on'): HOUSE['runners'][key]['on'] = False; house_save(); plog('House runner %s switched off (phone)' % name)
        return {'ok': True, 'ack': [], 'health': house_health()}
    ack = house_take('phone:' + re.sub(r'[^\w-]', '_', name.lower())[:40], name, dict(w, on=True), kind='phone')
    return {'ok': True, 'ack': ack, 'health': house_health()}
