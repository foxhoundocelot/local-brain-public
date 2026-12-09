# 94c_schedule.py - Dec 6: work schedule from a photo, and the sleep plan that follows from it.
# The phone app (Shifts tab) takes a photo of a printed work schedule; the hub reads it with its own vision checker (Qwen3-VL on the
# small card, vision_ask in 10_hardware_services), keeps only the rows of the name set below, and the owner checks/fixes the shifts on
# the phone before they are saved. Status panels get the next 8 days of shifts and tonight's sleep plan inside their own 15 s poll
# (panel_poll), so nothing new listens anywhere and nothing leaves the house.
# Sleep plan: wake = shift start - wake_before_min, bedtime = wake - sleep_h. The panel warns warn_min before bedtime and rings at wake.
# The hub keeps its OWN calendar (Dec 6, owner's call): work shifts from photos or typed in, and his own events. Google is only a
# plug-in on the panel side (the board merges its synced Google calendar in when it has one); nothing here needs Google.
# Everything personal (the name, the shifts, the photos) lives in Panel\schedule\ (not in git). The code ships with no name.
import base64, datetime as _dt, json as _json, os, re, threading, time, uuid
SCHED_DIR = J(PANEL_DIR, 'schedule'); SCHED_FILE = J(SCHED_DIR, 'schedule.json'); SCHED_SCANS = J(SCHED_DIR, 'scans')
SCHED_LOCK = threading.Lock(); SCHED_READ = threading.Lock()
SCHED_JOBS = {}                                    # job id -> {state: reading|done|failed, t, shifts, off, note, error}
SCHED_DEFAULTS = {'name': '', 'sleep_h': 9.0, 'wake_before_min': 90, 'warn_min': 30, 'alarm': True, 'label': 'Work'}
SCHED_KEEP_SCANS = 10

def sched_data():
    d = load_json(SCHED_FILE, None)
    if not isinstance(d, dict): d = {}
    cfg = dict(SCHED_DEFAULTS); cfg.update({k: v for k, v in (d.get('cfg') or {}).items() if k in SCHED_DEFAULTS})
    d['cfg'] = cfg; d['shifts'] = [s for s in (d.get('shifts') or []) if isinstance(s, dict) and s.get('date')]
    return d
def sched_store(d):
    os.makedirs(SCHED_DIR, exist_ok=True); save_json(SCHED_FILE, d)

# ----------------------------------------------------------------------------- reading times and dates the way schedules write them
def sched_time(s):
    """'7', '7a', '7:30 AM', '0730', '19:00', '3:30p' -> 'HH:MM' (24 h), or '' when it is not a time"""
    s = str(s or '').strip().lower().replace('.', '').replace(' ', '')
    m = re.match(r'^(\d{1,2})(?::?(\d{2}))?(a|am|p|pm)?$', s)
    if not m: return ''
    h, mi, ap = int(m.group(1)), int(m.group(2) or 0), m.group(3) or ''
    if s.isdigit() and len(s) in (3, 4): h, mi = int(s[:-2]), int(s[-2:])
    if ap.startswith('p') and h < 12: h += 12
    if ap.startswith('a') and h == 12: h = 0
    if h > 24 or mi > 59: return ''
    return '%02d:%02d' % (h % 24, mi)
def sched_date(s, today=None):
    """'2026-12-08', '12/8', '12/8/26', 'Dec 8', 'Mon 12/8' -> 'YYYY-MM-DD' (the year nearest today when it is missing or odd)"""
    today = today or _dt.date.today(); s = str(s or '').strip()
    y = mo = d = None
    m = re.search(r'(\d{4})-(\d{1,2})-(\d{1,2})', s)
    if m: y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    else:
        m = re.search(r'(\d{1,2})[/.-](\d{1,2})(?:[/.-](\d{2,4}))?', s)
        if m:
            mo, d = int(m.group(1)), int(m.group(2))
            if m.group(3): y = int(m.group(3)); y = y + 2000 if y < 100 else y
        else:
            mons = ['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec']
            m = re.search(r'([a-z]{3})[a-z]*\.?\s+(\d{1,2})', s.lower())
            if m and m.group(1) in mons: mo, d = mons.index(m.group(1)) + 1, int(m.group(2))
    if not mo or not d: return ''
    if y and abs(y - today.year) <= 1:
        try: return _dt.date(y, mo, d).isoformat()
        except ValueError: return ''
    best = None
    for yy in (today.year - 1, today.year, today.year + 1):
        try: c = _dt.date(yy, mo, d)
        except ValueError: continue
        if best is None or abs((c - today).days) < abs((best - today).days): best = c
    return best.isoformat() if best else ''
def sched_clean(items, today=None):
    """the model's list -> [{date, start, end}] sorted, one per date+start, with obvious junk dropped"""
    out, seen = [], set()
    for it in items or []:
        if not isinstance(it, dict): continue
        dt = sched_date(it.get('date'), today); st = sched_time(it.get('start')); en = sched_time(it.get('end'))
        if not dt or not st or (dt, st) in seen: continue
        seen.add((dt, st)); out.append({'date': dt, 'start': st, 'end': en})
    return sorted(out, key=lambda x: (x['date'], x['start']))

# ----------------------------------------------------------------------------- the reading itself (one at a time: the small card)
SCHED_PROMPT = '''This is a photo of a work schedule. Find the row (or the entries) for the person named "{name}". Ignore everyone else.
Today is {today} ({wd}). For every day that {name} works, give the date and the start and end time.
If the schedule shows weekdays with no dates, work out the dates from the column headers or the week shown, nearest to today.
A cell that is empty or says OFF, X, RDO, PTO, VAC or similar is a day off.
Answer with ONLY this JSON and nothing else:
{{"found_name": true, "week": "the dates the schedule covers", "shifts": [{{"date": "YYYY-MM-DD", "start": "HH:MM", "end": "HH:MM"}}], "off": ["YYYY-MM-DD"]}}
Use 24-hour times. If you cannot find {name} on the schedule, answer {{"found_name": false, "shifts": [], "off": []}}.'''
def _sched_json(txt):
    t = re.sub(r'^```(?:json)?|```$', '', (txt or '').strip(), flags=re.M).strip()
    a, b = t.find('{'), t.rfind('}')
    if a < 0 or b <= a: raise ValueError('no JSON in the answer')
    return _json.loads(t[a:b + 1])
def sched_read(path, name, today=None):
    """reads one schedule picture -> {shifts, off, found_name, week, raw}"""
    today = today or _dt.date.today()
    q = SCHED_PROMPT.format(name=name, today=today.isoformat(), wd=today.strftime('%A'))
    last = ''
    for attempt in range(2):
        r = vision_ask(path, q if not attempt else q + '\nYour last answer was not valid JSON. Reply with the JSON only.', max_tokens=900, wait=180)
        last = r.get('answer') or ''
        try: j = _sched_json(last)
        except ValueError: continue
        return {'shifts': sched_clean(j.get('shifts'), today), 'off': sorted({x for x in (sched_date(o, today) for o in (j.get('off') or [])) if x}),
                'found_name': bool(j.get('found_name', True)), 'week': str(j.get('week') or '')[:80], 'raw': last[:1500], 'seconds': r.get('seconds')}
    raise RuntimeError('The vision model did not give a usable answer: %s' % last[:200])
def _sched_job(jid, path, name):
    try:
        with SCHED_READ:
            SCHED_JOBS[jid]['state'] = 'reading'
            res = sched_read(path, name)
        SCHED_JOBS[jid].update(state='done', **res)
        plog('schedule: read %s, %d shifts for %s' % (os.path.basename(path), len(res['shifts']), 'the set name' if res['found_name'] else 'NO name match'))
    except Exception as e:
        SCHED_JOBS[jid].update(state='failed', error=str(e)[:300]); plog('schedule: reading failed: %r' % e)
def _sched_prune():
    try:
        f = sorted((x for x in os.listdir(SCHED_SCANS) if x.endswith('.jpg')), reverse=True)
        for x in f[SCHED_KEEP_SCANS:]: os.remove(J(SCHED_SCANS, x))
    except OSError: pass
    for k in [k for k, v in SCHED_JOBS.items() if v['t'] < time.time() - 3600]: SCHED_JOBS.pop(k, None)

# ----------------------------------------------------------------------------- shifts and the sleep plan
def _sched_ts(date, hhmm):
    y, mo, d = (int(x) for x in date.split('-')); h, mi = (int(x) for x in hhmm.split(':'))
    return time.mktime((y, mo, d, h, mi, 0, 0, 0, -1))
def sched_upcoming(days=8, kind=None):
    """hub calendar entries from now (or still running) to days ahead: work shifts and the owner's own events"""
    d = sched_data(); now = time.time(); out = []
    for s in d['shifts']:
        k = s.get('kind') or 'work'
        if kind and k != kind: continue
        try:
            if s.get('start'):
                b = _sched_ts(s['date'], s['start'])
                e = _sched_ts(s['date'], s['end']) if s.get('end') else b + (8 * 3600 if k == 'work' else 900 if k == 'alarm' else 3600)
                if e <= b: e += 86400                                 # overnight shift
            else: b = _sched_ts(s['date'], '00:00'); e = b + 86400   # all day
        except (ValueError, KeyError): continue
        if e < now or b > now + days * 86400: continue
        out.append({'id': s.get('id', ''), 'kind': k, 'title': s.get('title') or (d['cfg']['label'] if k == 'work' else '(no title)'),
                    'date': s['date'], 'start': s.get('start', ''), 'end': s.get('end', ''), 'all_day': not s.get('start'),
                    'begin_ms': int(b * 1000), 'end_ms': int(e * 1000), 'set': s.get('set', 0), 'night': bool(s.get('night'))})
    return sorted(out, key=lambda x: x['begin_ms'])
def sched_windows(days=3):
    """[{bed_ms, wake_ms, shift}] for the next shifts: the sleep windows (night mode and quiet hours on the panels)"""
    cfg = sched_data()['cfg']; out = []
    for s in sched_upcoming(days, 'work'):
        if s['all_day']: continue
        wake = s['begin_ms'] / 1000 - float(cfg['wake_before_min']) * 60; bed = wake - float(cfg['sleep_h']) * 3600
        out.append({'shift': s['date'] + ' ' + s['start'], 'bed_ms': int(bed * 1000), 'wake_ms': int(wake * 1000), 'id': '%s-%s' % (s['date'], s['start'])})
    for s in sched_upcoming(days, 'alarm'):                 # Dec 8: one-off alarms (kind "alarm"): ring at their own time, same trill + spoken time
        if s['all_day']: continue
        wake = s['begin_ms'] / 1000
        bed = (max(wake - float(cfg['sleep_h']) * 3600, float(s.get('set') or 0)) if s.get('night')   # a sleep alarm: night from when it was set
               else min(wake, float(s.get('set') or wake)) - 3600)    # a daytime one: no night, and a bedtime already an hour past so the board says nothing
        out.append({'shift': s['date'] + ' ' + s['start'], 'bed_ms': int(bed * 1000), 'wake_ms': int(wake * 1000), 'id': 'al-' + str(s['id']), 'kind': 'alarm', 'title': s['title'], 'night': bool(s.get('night'))})
    return sorted(out, key=lambda w: w['wake_ms'])
def sched_sleep():
    """the next wake alarm and the bedtime before it (only for a shift whose wake time is still ahead, or rang under 15 min ago)"""
    cfg = sched_data()['cfg']; now = time.time()
    live = [w for w in sched_windows(3) if w['wake_ms'] / 1000 > now - 900]
    due = [w for w in live if w['wake_ms'] / 1000 <= now]
    w = due[-1] if due else (live[0] if live else None)         # agy review: a newly due alarm beats one that rang a few minutes ago
    if not w: return None
    return dict(w, warn_min=int(cfg['warn_min']), alarm=True if w.get('kind') == 'alarm' else bool(cfg['alarm']))   # a one-off alarm always rings
def sched_asleep(now=None):
    """True while now is inside a sleep window (bedtime to wake)"""
    now = (now or time.time()) * 1000
    return any(w['bed_ms'] <= now < w['wake_ms'] for w in sched_windows(2) if w.get('kind') != 'alarm' or w.get('night'))
def sched_panel():
    cfg = sched_data()['cfg']
    sl = sched_sleep()
    return {'label': 'Alarm' if sl and sl.get('kind') == 'alarm' else cfg['label'], 'shifts': sched_upcoming(8), 'sleep': sl, 'windows': sched_windows(3), 'asleep': sched_asleep()}

# ----------------------------------------------------------------------------- phone ops
SCHED_CHANGES = ('sched_scan', 'sched_save', 'sched_add', 'sched_del', 'sched_cfg')
def sched_op(did, op, a):
    if op == 'sched_list':
        d = sched_data()
        return {'cfg': d['cfg'], 'shifts': sched_upcoming(60), 'sleep': sched_sleep(), 'vision': bool(vision_available())}
    if op == 'sched_cfg':
        with SCHED_LOCK:
            d = sched_data(); c = d['cfg']
            if 'name' in a: c['name'] = re.sub(r'[^\w .,\'-]', '', str(a.get('name') or ''))[:40].strip()
            for k, lo, hi in (('sleep_h', 4, 12), ('wake_before_min', 0, 240), ('warn_min', 0, 120)):
                if k in a:
                    try: c[k] = max(lo, min(hi, float(a[k]) if k == 'sleep_h' else int(a[k])))
                    except (TypeError, ValueError): pass
            if 'alarm' in a: c['alarm'] = bool(a['alarm'])
            sched_store(d)
        return {'cfg': c, 'sleep': sched_sleep(), 'message': 'Saved.'}
    if op == 'sched_scan':
        name = sched_data()['cfg']['name']
        if not name: return {'error': 'Set the name to look for on the schedule first.'}
        if not vision_available(): return {'error': 'No vision checker: set the vision PC on the hub (Services page).'}
        if not phone_count(did): return {'error': 'Daily limit for this phone reached.'}
        try: raw = base64.b64decode(str(a.get('img') or ''), validate=True)
        except Exception: return {'error': 'That picture did not arrive in one piece.'}
        if len(raw) < 2000 or raw[:3] != b'\xff\xd8\xff': return {'error': 'That is not a JPEG photo.'}
        os.makedirs(SCHED_SCANS, exist_ok=True)
        jid = uuid.uuid4().hex[:12]; path = J(SCHED_SCANS, time.strftime('%Y%m%d-%H%M%S-') + jid + '.jpg')
        with open(path, 'wb') as f: f.write(raw)
        _sched_prune()
        SCHED_JOBS[jid] = {'state': 'waiting', 't': time.time(), 'shifts': [], 'off': []}
        threading.Thread(target=_sched_job, args=(jid, path, name), daemon=True).start()
        return {'job': jid, 'message': 'Reading the schedule (about a minute).'}
    if op == 'sched_job':
        j = SCHED_JOBS.get(str(a.get('job') or ''))
        if not j: return {'error': 'That reading is gone (the hub restarted?). Take the photo again.'}
        return {k: v for k, v in j.items() if k != 't'}
    if op == 'sched_save':                 # replaces the shifts on the dates the photo covers (the reviewed list + its days off)
        today = _dt.date.today(); new = sched_clean(a.get('shifts'), today)
        dates = {s['date'] for s in new} | {x for x in (sched_date(o, today) for o in (a.get('cover') or [])) if x}
        with SCHED_LOCK:
            d = sched_data()
            keep = [s for s in d['shifts'] if ((s.get('kind') or 'work') != 'work' or s['date'] not in dates) and s['date'] >= (today - _dt.timedelta(days=14)).isoformat()]
            for s in new: s['id'] = uuid.uuid4().hex[:8]; s['src'] = 'photo'; s['kind'] = 'work'
            d['shifts'] = sorted(keep + new, key=lambda x: (x['date'], x.get('start', ''))); sched_store(d)
        return {'message': 'Saved %d shift%s.' % (len(new), '' if len(new) == 1 else 's'), 'shifts': sched_upcoming(60), 'sleep': sched_sleep()}
    if op == 'sched_add':                  # a manual entry: a work shift or an event of his own (all day when it has no start time)
        today = _dt.date.today(); dt = sched_date(a.get('date'), today); st = sched_time(a.get('start')); en = sched_time(a.get('end'))
        kind = a.get('kind') if a.get('kind') in ('work', 'alarm') else 'event'; title = re.sub(r'[\x00-\x1f]', '', str(a.get('title') or ''))[:80].strip()
        if not dt: return {'error': 'Pick a date.'}
        if kind == 'work' and not st: return {'error': 'A work shift needs a start time.'}
        if kind == 'alarm' and not st: return {'error': 'An alarm needs a time.'}
        if kind == 'alarm':
            title = title or 'Alarm'; en = ''; e_set = int(time.time())
            if not dt or not st or _sched_ts(dt, st) <= e_set: return {'error': 'That time has already passed. Pick a later time (or tomorrow).'}
        if kind == 'event' and not title: return {'error': 'Give the event a name.'}
        e = {'id': uuid.uuid4().hex[:8], 'date': dt, 'kind': kind, 'src': 'manual'}
        if st: e['start'] = st
        if st and en: e['end'] = en
        if title: e['title'] = title
        if kind == 'alarm':        # a sleep alarm (night mode until it rings): said so, or set in the evening / night for 2-14 h later
            gap = _sched_ts(dt, st) - e_set; hr = time.localtime(e_set).tm_hour
            e['set'] = e_set; e['night'] = bool(a['night']) if 'night' in a else ((hr >= 19 or hr < 7) and 2 * 3600 <= gap <= 14 * 3600)
        with SCHED_LOCK:
            d = sched_data(); d['shifts'] = sorted(d['shifts'] + [e], key=lambda x: (x['date'], x.get('start', ''))); sched_store(d)
        return {'message': 'Added.', 'shifts': sched_upcoming(60), 'sleep': sched_sleep()}
    if op == 'sched_del':
        sid = str(a.get('id') or '')
        with SCHED_LOCK:
            d = sched_data(); n = len(d['shifts']); d['shifts'] = [s for s in d['shifts'] if s.get('id') != sid]; sched_store(d)
        return {'message': 'Removed.' if len(d['shifts']) < n else 'Not found.', 'shifts': sched_upcoming(60), 'sleep': sched_sleep()}
    return {'error': 'unknown request'}

# ----------------------------------------------------------------------------- hook into the phone door (88_phone.py) without editing it
_SCHED_PREV_OP = phone_op
def phone_op(did, op, a):
    if op.startswith('sched_'): return sched_op(did, op, a)
    return _SCHED_PREV_OP(did, op, a)
_SCHED_PREV_POLL = panel_poll
def panel_poll(did, a):
    r = _SCHED_PREV_POLL(did, a)
    try: r['sched'] = sched_panel()
    except Exception as e: plog('schedule: panel data failed: %r' % e)
    return r
PHONE_CHANGES = tuple(PHONE_CHANGES) + SCHED_CHANGES          # look-only phones away from home can read the shifts, not change them
