# 94j_heartbeat.py - SERVICE HEARTBEAT (Dec 8). GPU-Watch and the asset sync stopped at noon on Dec 5 and nothing said so for
# three days. Now every watched background service is checked every HB_EVERY seconds and goes QUIET when its newest sign of
# life is older than it should be:
#   - a heartbeat file: the script writes Logs\heartbeat\<service>.json on every loop (Tools\heartbeat.ps1: time, pid, status,
#     every, quiet_after). Any service that writes one is watched, whatever its name;
#   - no heartbeat file (an older script, or one that cannot write it): alive while its process runs (the panel's own scan).
# How old is too old: site.json heartbeat.quiet_after.<service> (seconds), else the script's own quiet_after, else its every x
# HB_MARGIN, never under HB_MIN_S.
# Off on purpose: stopping a service on the Services page marks it off (panel setting heartbeat_off) and starting it clears
# that; site.json heartbeat.off lists services that are always off on this install. Off services never alert.
# Alerts: one panel-log line when a service goes quiet and one when it comes back - never more for the same stretch. The open
# stretches are kept in Logs\heartbeat\_episodes.json, so a panel restart does not alert again.
# A heartbeat time more than HB_FUTURE_S ahead of this PC's clock is not trusted: the file's own write time is used instead.
# Which services: site.json heartbeat.watch (a list), else HB_DEFAULT_WATCH, plus every service with a heartbeat file.
# Shown: the note and a "beat" field on the Services page (/api/state services[]), GET /api/x/heartbeat (POST {name, off} to
# mark a service off or back on), runner tool {"tool":"heartbeat"}.
HB_DIR = J(LOGS, 'heartbeat')
HB_EVERY, HB_MARGIN, HB_MIN_S, HB_FUTURE_S = 30, 3, 60, 300
HB_DEFAULT_WATCH = ('gpuwatch', 'assetsync', 'queue', 'mailbox')
HB = {'state': {}, 'episodes': None, 'checked': 0.0, 'alerts': [], 'lock': threading.Lock()}


def hb_names():
    w = site('heartbeat.watch')
    names = list(w) if isinstance(w, list) else list(HB_DEFAULT_WATCH)
    try:
        for f in sorted(os.listdir(HB_DIR)):
            n = f[:-5]
            if f.endswith('.json') and n and not n.startswith('_') and n not in names: names.append(n)
    except OSError: pass
    return names


def hb_off_set():
    v = site('heartbeat.off') or []
    off = set([v] if isinstance(v, str) else [str(x) for x in v if x])
    return off | set(str(x) for x in (CFG.get('heartbeat_off') or []))


def hb_mark_off(name, off=True):
    """off=True: the owner switched it off (no alerts); False: watched again"""
    cur = [str(x) for x in (CFG.get('heartbeat_off') or [])]
    new = sorted(set(cur) | {name}) if off else [x for x in cur if x != name]
    if new != cur:
        CFG['heartbeat_off'] = new
        try: save_json(CFG_FILE, CFG)
        except Exception as e: plog('heartbeat: could not save the off list: %r' % e)
    return {'name': name, 'off': name in new}


def hb_read(name):
    """the heartbeat file as a dict (+ _mtime), {} with _mtime when it is unreadable, None when there is none"""
    p = J(HB_DIR, name + '.json')
    try: mt = os.path.getmtime(p)
    except OSError: return None
    try:
        with open(p, encoding='utf-8-sig') as f: b = json.load(f)
    except (OSError, ValueError): b = {}
    if not isinstance(b, dict): b = {}
    b['_mtime'] = mt
    return b


def _hb_num(v):
    try: return float(v) if v not in (None, '') else None
    except (TypeError, ValueError): return None


def hb_quiet_after(name, b=None):
    o = site('heartbeat.quiet_after') or {}
    v = _hb_num(o.get(name)) if isinstance(o, dict) else None
    if v: return max(10.0, v)
    v = _hb_num((b or {}).get('quiet_after'))
    if v: return max(10.0, v)
    return max(float(HB_MIN_S), (_hb_num((b or {}).get('every')) or 0.0) * HB_MARGIN)


def hb_ago(s):
    s = int(max(0, s or 0))
    return '%d s' % s if s < 90 else '%d min' % round(s / 60.0) if s < 5400 else '%.1f hours' % (s / 3600.0) if s < 172800 else '%.1f days' % (s / 86400.0)


def hb_title(name):
    return (SERVICES.get(name) or {}).get('title') or name


def hb_check_one(name, t=None, off=None):
    """one service: status ok | quiet | off | unknown, how old its last sign of life is, and a line in plain words"""
    t = time.time() if t is None else t
    off = hb_off_set() if off is None else off
    r = {'name': name, 'title': hb_title(name), 'status': 'unknown', 'age': None, 'quiet_after': None, 'how': '', 'said': '', 'note': ''}
    if name in off:
        r.update(status='off', note='Switched off on purpose, so it is not watched.'); return r
    b = hb_read(name)
    if b is not None:
        ts = _hb_num(b.get('time')); last, r['how'] = b['_mtime'], 'heartbeat file'
        if ts is not None and ts <= t + HB_FUTURE_S: last = min(ts, t)
        elif ts is not None: r['how'] = 'heartbeat file (its time is ahead of this PC\'s clock, so the file time is used)'
        qa = hb_quiet_after(name, b); age = max(0.0, t - last)
        r.update(age=round(age, 1), quiet_after=qa, said=str(b.get('status') or '')[:60], pid=b.get('pid'))
        if age <= qa: r['status'] = 'ok'
        else: r.update(status='quiet', note='Quiet: no sign of life for %s (it should check in at least every %s).' % (hb_ago(age), hb_ago(qa)))
        return r
    if name in SERVICES:
        if not SCAN.get('scanned') and 'match' in SERVICES[name] and 'alive' not in SERVICES[name]:
            r['note'] = 'Not checked yet.'; return r
        r['how'] = 'process'
        if svc_running(name): r['status'] = 'ok'
        else: r.update(status='quiet', note='Not running (no heartbeat file and no process).')
        return r
    r['note'] = 'No heartbeat file and no process to look for.'
    return r


def _hb_episodes():
    if HB['episodes'] is None:
        e = load_json(J(HB_DIR, '_episodes.json'), {})
        HB['episodes'] = e if isinstance(e, dict) else {}
    return HB['episodes']


def hb_alert(text):
    plog(text)
    HB['alerts'] = (HB['alerts'] + [{'t': time.strftime('%m-%d %H:%M'), 'text': text}])[-30:]


def hb_tick(t=None):
    """check every watched service; alert once when one goes quiet and once when it is back (or switched off)"""
    t = time.time() if t is None else t
    off = hb_off_set()
    res = {n: hb_check_one(n, t, off) for n in hb_names()}
    with HB['lock']:
        ep = _hb_episodes(); changed = False
        for n, r in res.items():
            if r['status'] == 'quiet' and n not in ep:
                ep[n] = {'since': round(t - (r['age'] or 0)), 'alerted': time.strftime('%m-%d %H:%M')}; changed = True
                hb_alert('Service ALERT: %s has gone quiet. %s' % (r['title'], r['note']))
            elif r['status'] in ('ok', 'off') and n in ep:
                e = ep.pop(n); changed = True
                hb_alert('Service back: %s %s (it was quiet for %s).' % (r['title'], 'is alive again' if r['status'] == 'ok' else 'was switched off on purpose',
                                                                         hb_ago(t - (e.get('since') or t))))
        for n in [x for x in ep if x not in res]: ep.pop(n); changed = True
        if changed:
            try: os.makedirs(HB_DIR, exist_ok=True); save_json(J(HB_DIR, '_episodes.json'), ep)
            except Exception as e: plog('heartbeat: could not save _episodes.json: %r' % e)
        HB['state'], HB['checked'] = res, t
    return res


def hb_state():
    if time.time() - HB['checked'] > 5: hb_tick()
    st = HB['state']
    return {'services': [st[n] for n in st], 'quiet': [n for n in st if st[n]['status'] == 'quiet'],
            'alerts': HB['alerts'][-10:], 'checked': round(HB['checked']), 'every_s': HB_EVERY}


def hb_text():
    s = hb_state(); lines = []
    for r in s['services']:
        what = {'ok': 'OK' + (' (last sign %s ago)' % hb_ago(r['age']) if r['age'] is not None else ' (running)'),
                'quiet': r['note'], 'off': 'off on purpose', 'unknown': r['note'] or 'not known'}[r['status']]
        lines.append('%s: %s' % (r['title'], what))
    return '\n'.join(lines) or 'No services are watched.'


def hb_loop():
    while True:
        try:
            if not DEMO: hb_tick()
        except Exception as e: plog('heartbeat check failed: %r' % e)
        time.sleep(HB_EVERY)


# the Services page: each watched service's entry gets "beat", and a quiet one says so in its note
_hb_svc_state_ext, _hb_svc_stop, _hb_svc_start = svc_state_ext, svc_stop, svc_start
def svc_state_ext():
    out = _hb_svc_state_ext()
    for s in out:
        r = HB['state'].get(s.get('name'))
        if not r: continue
        s['beat'] = {k: r.get(k) for k in ('status', 'age', 'quiet_after', 'how', 'note')}
        if r['status'] == 'quiet' and not s.get('note'): s['note'] = r['note']
    return out
def svc_stop(name):
    msg = _hb_svc_stop(name)
    if name in SERVICES: hb_mark_off(name, True)
    return msg
def svc_start(name):
    if name in SERVICES: hb_mark_off(name, False)
    return _hb_svc_start(name)


def _hb_post(h, b):
    name = str((b or {}).get('name') or '')
    if not name or '/' in name or '\\' in name or name.startswith('_'): raise RuntimeError('Which service?')
    r = hb_mark_off(name, bool(b.get('off'))); HB['checked'] = 0.0
    return dict(r, message='%s is %s.' % (hb_title(name), 'marked off on purpose (no alerts)' if r['off'] else 'watched again'))


ext_route('GET', '/api/x/heartbeat', lambda h, q: hb_state())
ext_route('POST', '/api/x/heartbeat', _hb_post)
ext_runner_tool('heartbeat', lambda req: {'ok': True, 'text': hb_text(), 'heartbeat': hb_state()})
ext_background(hb_loop)
