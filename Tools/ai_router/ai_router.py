"""ai_router.py - Dec 8 2026. Local-Brain's AI usage monitor + failover runner.

Keeps track of how much of each AI tool is used and how much is left, sends each job to the best tool that still has room,
and moves down a best-to-worst list when a tool is out, low, down or answers 'too many requests'. It writes a status file
that Local-Brain (or anything else) can read to warn and suggest switches.

    python ai_router.py status [--json] [--no-agy]     every lane: what is left, alerts, which lane each job goes to
    python ai_router.py pick <job> [--allow-gpu]       which lane would get this job now, and why
    python ai_router.py ask <job> "question" [--image a.jpg ...] [--video clip.mp4] [--allow-gpu] [--max-tokens N]
    python ai_router.py jobs | lanes                   the job types / lanes it knows
    python ai_router.py unblock <lane>                 forget a lane's cool-down (after you fixed its key, etc.)

From Python:
    import ai_router
    r = ai_router.ask('vision-stills', prompt, images=[path])   # -> {'text', 'lane', 'lane_name', 'tried', 'secs'}
    (raises ai_router.NoLane with the reasons when nothing could answer)

Lanes and job orders live in lanes.json next to this file. Files it writes (never in git):
    C:\\LocalAI\\Logs\\ai-router-status.json   the status Local-Brain reads
    C:\\LocalAI\\Logs\\ai-router\\state.json    counters, cool-downs, rate-limit hints (shared by every caller, locked)
    C:\\LocalAI\\Logs\\ai-router\\usage.json    per day, per lane: requests, seconds, tokens - the same shape as Panel\\usage.json
Keys: only from an environment variable or the first line of a file in C:\\LocalAI\\Keys (named in lanes.json). A key is never
printed, logged or written to any of these files. GPU lanes (the video eye on the P40) are only used with --allow-gpu /
allow_gpu=True, and then only when the Callosum board shows the card free or already held by the video eye itself.
Plain Python 3, no extra packages.
"""
import argparse, base64, datetime, json, os, re, shutil, subprocess, sys, tempfile, time, urllib.error, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get('LOCALAI_ROOT') or os.path.dirname(os.path.dirname(HERE))
LANES_FILE = os.environ.get('AI_ROUTER_LANES') or os.path.join(HERE, 'lanes.json')
KEYS_DIR = os.path.join(ROOT, 'Keys')
STATE_DIR = os.path.join(ROOT, 'Logs', 'ai-router')
STATE_FILE = os.path.join(STATE_DIR, 'state.json')
LEDGER_FILE = os.path.join(STATE_DIR, 'usage.json')
STATUS_FILE = os.path.join(ROOT, 'Logs', 'ai-router-status.json')
PANEL_USAGE = os.path.join(ROOT, 'Panel', 'usage.json')
PANEL_MODELS = os.path.join(ROOT, 'Panel', 'usage-models.json')
CALLOSUM = os.path.join(ROOT, 'Tools', 'callosum.py')
VIDEO_EYE = os.path.join(ROOT, 'Tools', 'video_eye.py')
WIN = os.name == 'nt'
NOWIN = 0x08000000 if WIN else 0
AGY_TTL = 300                     # agy usage is asked at most every 5 minutes (same as the wall board)
HEALTH_TTL = 30
MAX_PACE_WAIT = 20                # seconds it will wait for a per-minute slot before trying the next lane
GEM_PRICES = {                    # USD per 1M tokens (in, out), a copy of Panel\parts\94k_gemini_api.py for the status page only
    'gemini-3.8-flash': (0.75, 3.75), 'gemini-3.6-flash': (0.75, 3.75), 'gemini-3.5-flash-lite': (0.30, 2.50),
    'gemini-3.1-flash-lite': (0.25, 1.50), 'gemini-4-hydrogen': (1.50, 7.50), 'gemini-4-neon': (3.00, 15.00),
    'gemini-4-carbon': (4.00, 20.00)}

_HEALTH = {}


class NoLane(Exception):
    """nothing could do the job; .tried = [(lane id, reason), ...]"""
    def __init__(self, job, tried):
        self.job, self.tried = job, tried
        super().__init__('No AI tool could do "%s": ' % job + '; '.join('%s: %s' % t for t in tried) if tried else 'No lanes for "%s".' % job)


class LaneError(Exception):
    """one lane failed. cool = seconds to leave it alone (0 = only skip it this time), why = plain words"""
    def __init__(self, why, cool=0, until=None):
        self.why, self.cool, self.until = why, cool, until
        super().__init__(why)


# ----------------------------------------------------------------------------- files
def load_json(path, default):
    try:
        with open(path, encoding='utf-8-sig') as f: return json.load(f)
    except (OSError, ValueError): return default


def save_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.tmp%d' % os.getpid()
    with open(tmp, 'w', encoding='utf-8', newline='\n') as f: json.dump(data, f, indent=1, ensure_ascii=False)
    for i in range(20):
        try: os.replace(tmp, path); return
        except PermissionError: time.sleep(0.1)       # Windows: a reader has it open for a moment
    os.replace(tmp, path)


class Locked:
    """a lock file around read-change-write of the shared state (several callers at once: the video checker, the status .bat)"""
    def __init__(self, name='state'):
        self.path = os.path.join(STATE_DIR, name + '.lock'); self.owned = False

    def __enter__(self):
        os.makedirs(STATE_DIR, exist_ok=True)
        t0 = time.time()
        while True:
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY); os.write(fd, str(os.getpid()).encode()); os.close(fd)
                self.owned = True; return self
            except FileExistsError:
                try:
                    if time.time() - os.path.getmtime(self.path) > 30: os.remove(self.path); continue   # left by a crashed caller
                except OSError: pass
                if time.time() - t0 > 15: return self          # never hang a job on the lock; worst case one count is lost
                time.sleep(0.05)
            except OSError:                                     # Windows: the file is being deleted right now
                if time.time() - t0 > 15: return self
                time.sleep(0.05)

    def __exit__(self, *a):
        if not self.owned: return                          # review fix: never delete another caller's lock
        try: os.remove(self.path)
        except OSError: pass


def config():
    c = load_json(LANES_FILE, None)
    if not c or 'lanes' not in c: raise SystemExit('Could not read %s' % LANES_FILE)
    c['by_id'] = {l['id']: l for l in c['lanes']}
    return c


# ----------------------------------------------------------------------------- days and resets
def _pacific_now():
    try:
        from zoneinfo import ZoneInfo
        return datetime.datetime.now(ZoneInfo('America/Los_Angeles'))
    except Exception:          # no tz data on this PC: US daylight time roughly Mar-Oct
        u = datetime.datetime.now(datetime.timezone.utc)
        return u.astimezone(datetime.timezone(datetime.timedelta(hours=-7 if 3 <= u.month <= 10 else -8)))


def lane_day(lane):
    """the quota day of a lane: Google resets at midnight Pacific, most others at midnight UTC"""
    r = lane.get('reset')
    if r == 'pacific': return _pacific_now().strftime('%Y-%m-%d')
    if r == 'utc': return datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%d')
    return time.strftime('%Y-%m-%d')


def next_reset(lane):
    """epoch seconds of the lane's next daily reset"""
    r = lane.get('reset')
    if r == 'pacific': now = _pacific_now()
    elif r == 'utc': now = datetime.datetime.now(datetime.timezone.utc)
    else: now = datetime.datetime.now().astimezone()
    # review fix: build the next midnight in the lane's own time zone (right across daylight-saving changes)
    nxt = datetime.datetime.combine(now.date() + datetime.timedelta(days=1), datetime.time(0, 0, 5), tzinfo=now.tzinfo)
    return nxt.timestamp()


def hhmm(ts):
    if not ts: return ''
    t = time.localtime(ts)
    s = time.strftime('%I:%M %p', t).lstrip('0')
    return s if time.strftime('%Y-%m-%d', t) == time.strftime('%Y-%m-%d') else time.strftime('%a ', t) + s


# ----------------------------------------------------------------------------- keys (never printed)
def lane_key(lane):
    k = lane.get('key') or {}
    if k.get('env') and os.environ.get(k['env'], '').strip(): return os.environ[k['env']].strip()
    if k.get('file'):
        try:
            with open(os.path.join(KEYS_DIR, k['file']), encoding='utf-8-sig') as f: return f.readline().strip()
        except OSError: pass
    return ''


def lane_base(lane):
    if lane.get('base_env'): return os.environ.get(lane['base_env'], '').strip()
    return lane.get('base', '')


def chat_url(base):
    base = base.rstrip('/')
    return base if base.endswith('/chat/completions') else base + '/chat/completions'


# ----------------------------------------------------------------------------- state
def lane_rec(st, lane):
    r = st.setdefault('lanes', {}).setdefault(lane['id'], {})
    day = lane_day(lane)
    if r.get('day') != day: r.update({'day': day, 'n': 0, 'tin': 0, 'tout': 0})
    r.setdefault('minute', [])
    r['minute'] = [t for t in r['minute'] if time.time() - t < 60]
    return r


def record(lane, job, ok, secs, tin=0, tout=0, err=None, cool=0, until=None, hint=None):
    """counts one call (ok or not) in the shared state and the per-day ledger"""
    with Locked():
        st = load_json(STATE_FILE, {})
        r = lane_rec(st, lane)
        r['minute'].append(time.time())
        if ok:
            r['n'] += 1; r['tin'] += int(tin or 0); r['tout'] += int(tout or 0)
            r['last_ok'] = time.time(); r['fails'] = 0; r.pop('last_err', None)
            if r.get('cool_until', 0) <= time.time(): r.pop('cool_until', None); r.pop('cool_why', None)
        else:
            r['fails'] = int(r.get('fails', 0)) + 1; r['last_err'] = (err or '')[:200]; r['last_err_at'] = time.time()
            if cool or until:
                r['cool_until'] = until or (time.time() + cool); r['cool_why'] = (err or '')[:160]
        if hint: r['hint'] = dict(hint, at=time.time())
        save_json(STATE_FILE, st)
        if ok:
            led = load_json(LEDGER_FILE, {})
            d = led.setdefault(time.strftime('%Y-%m-%d'), {}).setdefault(lane['id'], {})
            d['requests'] = d.get('requests', 0) + 1
            d['seconds'] = round(d.get('seconds', 0) + secs, 1)
            if tin: d['tokens_in'] = d.get('tokens_in', 0) + int(tin)
            if tout: d['tokens_out'] = d.get('tokens_out', 0) + int(tout)
            d['job_' + job.replace('-', '_')] = d.get('job_' + job.replace('-', '_'), 0) + 1
            save_json(LEDGER_FILE, led)


def unblock(lane_id):
    with Locked():
        st = load_json(STATE_FILE, {})
        r = st.get('lanes', {}).get(lane_id)
        if r: r.pop('cool_until', None); r.pop('cool_why', None); r['fails'] = 0; save_json(STATE_FILE, st)
    return bool(r)


# ----------------------------------------------------------------------------- outside facts: agy plan, Callosum board, health
def find_agy():
    c = shutil.which('agy') or shutil.which('agy.exe') or shutil.which('agy.cmd')
    if c: return c
    for p in (os.path.join(os.environ.get('LOCALAPPDATA', ''), 'agy', 'bin', 'agy.exe'),
              os.path.join(os.environ.get('LOCALAPPDATA', ''), 'Programs', 'Antigravity', 'bin', 'agy.cmd'),
              os.path.join(os.environ.get('USERPROFILE', ''), '.antigravity', 'bin', 'agy.exe')):
        if os.path.isfile(p): return p
    return None


def parse_agy_usage(d):
    """agy usage --json -> {'pct': lowest % left of the Gemini buckets, 'reset': epoch of that bucket's reset, 'buckets': {...}} or None
    (the same reading as the wall board, Panel\\parts\\94g_panel_usage.py)"""
    if not isinstance(d, dict) or d.get('status') != 'SUCCESS': return None
    groups = ((d.get('command') or {}).get('data') or {}).get('groups') or []
    out = {}
    for g in groups:
        if 'gemini' not in str((g or {}).get('name') or '').lower(): continue
        for b in (g.get('buckets') or []):
            if not isinstance(b, dict) or b.get('disabled'): continue
            try: pct = max(0, min(100, int(round(float(b.get('remaining_fraction')) * 100))))
            except (TypeError, ValueError): continue
            reset = 0
            try: reset = datetime.datetime.fromisoformat(str(b.get('reset_time') or '').replace('Z', '+00:00')).timestamp()
            except ValueError: pass
            out[str(b.get('window') or '?')] = {'pct': pct, 'reset': reset}
    if not out: return None
    low = min(out.values(), key=lambda v: v['pct'])
    return {'pct': low['pct'], 'reset': low['reset'], 'buckets': out}


def agy_usage(fresh=False, skip=False):
    """cached for 5 minutes in the shared state, so many callers ask agy once"""
    st = load_json(STATE_FILE, {})
    hit = st.get('agy') or {}
    if skip or (not fresh and time.time() - hit.get('at', 0) < AGY_TTL): return hit.get('v'), hit.get('why', '')
    exe = find_agy(); v = None; why = ''
    if not exe: why = 'agy is not installed on this PC'
    else:
        try:
            p = subprocess.run([exe, 'usage', '--json'], capture_output=True, text=True, encoding='utf-8', errors='replace',
                               timeout=20, creationflags=NOWIN, stdin=subprocess.DEVNULL)
            v = parse_agy_usage(json.loads((p.stdout or '').strip() or '{}'))
            if not v: why = 'agy did not report its usage (signed out?)'
        except (OSError, ValueError, subprocess.SubprocessError) as e: why = 'agy usage failed: %s' % e
    with Locked():
        st = load_json(STATE_FILE, {}); st['agy'] = {'at': time.time(), 'v': v, 'why': why}; save_json(STATE_FILE, st)
    return v, why


def board_holder(resource):
    """who holds a resource such as dell:p40 on the Callosum board right now (None = free, '?' = could not read the board).
    Review fix: an unreadable board counts as busy, never as free."""
    if not os.path.isfile(CALLOSUM): return '?'
    try:
        p = subprocess.run([sys.executable, CALLOSUM, 'list'], capture_output=True, text=True, encoding='utf-8', errors='replace',
                           timeout=20, creationflags=NOWIN)
    except (OSError, subprocess.SubprocessError): return '?'
    if p.returncode != 0 or 'CALLOSUM' not in (p.stdout or '').upper(): return '?'
    for line in (p.stdout or '').splitlines():
        bits = line.split()
        if len(bits) >= 3 and bits[0] == 'LIVE' and resource in [x.strip(',') for x in bits[2:]]: return bits[1]
    return None


def healthy(lane, base):
    """is a local server answering? (cached 30 s)"""
    hit = _HEALTH.get(base)
    if hit and time.time() - hit[0] < HEALTH_TTL: return hit[1]
    root = re.sub(r'/(v1/)?chat/completions/?$', '', base.rstrip('/'))
    root = re.sub(r'/v1$', '', root)
    ok = False
    for path in ('/health', '/v1/models'):
        try:
            with urllib.request.urlopen(root + path, timeout=3) as r: ok = r.status == 200
        except (urllib.error.URLError, OSError, ValueError): ok = False
        if ok: break
    _HEALTH[base] = (time.time(), ok)
    return ok


# ----------------------------------------------------------------------------- how much is left
def pct_left(lane, r, agy=None):
    """% left of the tightest known cap (None = no known cap), and the words for it"""
    caps = lane.get('caps') or {}; left = []; words = []
    if lane.get('style') == 'agy':
        if agy: left.append(agy['pct']); words.append('%d%% of the plan left' % agy['pct'])
        return (min(left) if left else None), ', '.join(words)
    if caps.get('rpd'):
        left.append(100.0 * max(0, caps['rpd'] - r.get('n', 0)) / caps['rpd']); words.append('%d of %d requests today' % (r.get('n', 0), caps['rpd']))
    if caps.get('tpd'):
        used = r.get('tin', 0) + r.get('tout', 0)
        left.append(100.0 * max(0, caps['tpd'] - used) / caps['tpd']); words.append('%s of %s tokens today' % (fmt_n(used), fmt_n(caps['tpd'])))
    h = r.get('hint') or {}
    if h.get('limit') and h.get('remaining') is not None and h.get('day') == r.get('day'):
        left.append(100.0 * h['remaining'] / h['limit']); words.append('provider says %d of %d left' % (h['remaining'], h['limit']))
    return (round(min(left), 1) if left else None), ', '.join(words)


def fmt_n(n):
    n = int(n or 0)
    return '%.1fM' % (n / 1e6) if n >= 1e6 else '%dk' % (n // 1000) if n >= 10000 else str(n)


def lane_state(cfg, lane, st, allow_gpu=False, agy=None, agy_why='', for_job=None):
    """-> dict(state, usable, why, pct, words). state: ok | low | very-low | out | cooling | no-key | down | off | gpu-off | busy | watch"""
    r = lane_rec(st, lane); reserve = float(cfg.get('reserve_pct', 3))
    lv = cfg.get('alert_levels', [75, 90])
    o = {'id': lane['id'], 'name': lane.get('name', lane['id']), 'kind': lane.get('kind'), 'leaves_house': bool(lane.get('leaves_house')),
         'pct': None, 'words': '', 'usable': False, 'today': {'requests': r.get('n', 0), 'tokens': r.get('tin', 0) + r.get('tout', 0)}}
    if lane.get('kind') == 'watch':
        o.update(watch_state(lane)); o['state'] = o.get('state', 'watch'); return o
    if lane.get('style') == 'agy':
        pct, words = pct_left(lane, r, agy)
        o.update(pct=pct, words=words or ('plan use unknown: %s' % agy_why if agy_why else ''))
        if agy is None and not find_agy(): return dict(o, state='off', why='agy is not installed on this PC')
        if pct is not None and pct <= 0:
            return dict(o, state='out', why='the plan is used up until %s' % hhmm(agy.get('reset')), until=agy.get('reset'))
    elif lane.get('kind') == 'api':
        if not lane_key(lane): return dict(o, state='no-key', why='no key (env %s or Keys\\%s)' % ((lane.get('key') or {}).get('env', '-'), (lane.get('key') or {}).get('file', '-')))
        pct, words = pct_left(lane, r); o.update(pct=pct, words=words)
        if pct is not None and pct <= 0: return dict(o, state='out', why='daily cap used up, back at %s' % hhmm(next_reset(lane)), until=next_reset(lane))
    else:   # local
        base = lane_base(lane)
        if not base: return dict(o, state='off', why='no address set (%s)' % (lane.get('base_env') or 'base'))
        if lane.get('gpu') and not allow_gpu: return dict(o, state='gpu-off', why='uses %s: only with --allow-gpu' % lane['gpu'])
        if not healthy(lane, base):
            if lane.get('style') == 'video-eye' and os.path.isfile(VIDEO_EYE):
                h = board_holder(lane.get('gpu', ''))
                if h == '?': return dict(o, state='busy', why='could not read the Callosum board, so %s counts as busy' % lane['gpu'])
                if h and h != 'video-eye': return dict(o, state='busy', why='%s is held by %s on the Callosum board' % (lane['gpu'], h))
                if h == 'video-eye': return dict(o, state='busy', why='the video eye is starting or held')
                return dict(o, state='ok', usable=True, why='not running; will be started (card is free)', start=True)
            return dict(o, state='down', why='not answering at %s' % base)
        if lane.get('gpu'):
            h = board_holder(lane['gpu'])
            if h == '?': return dict(o, state='busy', why='could not read the Callosum board, so %s counts as busy' % lane['gpu'])
            if h and h not in ('video-eye',): return dict(o, state='busy', why='%s is held by %s on the Callosum board' % (lane['gpu'], h))
    if r.get('cool_until', 0) > time.time():
        return dict(o, state='cooling', why='%s - resting until %s' % (r.get('cool_why', 'failed'), hhmm(r['cool_until'])), until=r['cool_until'])
    pct = o['pct']
    if pct is not None and pct <= reserve: return dict(o, state='very-low', why='almost out (%s), last %g%% kept spare' % (o['words'], reserve))
    state = 'ok'
    if pct is not None and pct <= 100 - lv[1]: state = 'very-low'
    elif pct is not None and pct <= 100 - lv[0]: state = 'low'
    return dict(o, state=state, usable=True, why=o['words'] or 'ready')


def watch_state(lane):
    """paid lanes the router never calls: show their use from Local-Brain's own files"""
    w = lane.get('watch', '')
    if w == 'gemini_api_spend':
        month = time.strftime('%Y-%m'); spent = 0.0
        for day, rows in (load_json(PANEL_MODELS, {}) or {}).items():
            if not str(day).startswith(month) or not isinstance(rows, dict): continue
            for k, v in rows.items():
                who, _, model = str(k).partition('|')
                if who != 'gemini_api' or not isinstance(v, dict): continue
                m = model.lower().replace('models/', '')
                p = GEM_PRICES.get(m) or next((GEM_PRICES[x] for x in sorted(GEM_PRICES, key=len, reverse=True) if m.startswith(x)), None) \
                    or max(GEM_PRICES.values(), key=lambda q: q[1])
                spent += int(v.get('in', 0) or 0) / 1e6 * p[0] + (int(v.get('out', 0) or 0) + 2 * int(v.get('guessed', 0) or 0)) / 1e6 * p[1]
        b = float(lane.get('budget_usd') or 9.5)
        pct = max(0.0, round(100.0 * (b - spent) / b, 1)) if b else None
        st = 'out' if pct is not None and pct <= 0 else 'watch'
        return {'state': st, 'pct': pct, 'words': 'about $%.2f of $%.2f this month (estimate)' % (spent, b), 'why': lane.get('note', '')}
    if w.startswith('panel_provider:'):
        pid = w.split(':', 1)[1]
        d = (load_json(PANEL_USAGE, {}) or {}).get(time.strftime('%Y-%m-%d'), {}).get(pid, {})
        return {'state': 'watch', 'pct': None, 'words': '%d requests, %s tokens today (Local-Brain)' % (d.get('requests', 0), fmt_n(d.get('tokens_in', 0) + d.get('tokens_out', 0))),
                'why': lane.get('note', '')}
    return {'state': 'watch', 'why': lane.get('note', '')}


# ----------------------------------------------------------------------------- picking
def job_order(cfg, job):
    j = cfg.get('jobs', {}).get(job)
    if not j: raise SystemExit('Unknown job "%s". Jobs: %s' % (job, ', '.join(cfg.get('jobs', {}))))
    return j


def fits(lane, need, images, video):
    if (need == 'video' or video) and not lane.get('video'): return 'cannot watch video'
    if (need == 'vision' or images) and not lane.get('vision'): return 'cannot see pictures'
    return ''


def plan(job, allow_gpu=False, images=None, video=None, no_agy=False, exclude=()):
    """every lane in the job's order with its state, best first -> (cfg, [(lane, state dict)])"""
    cfg = config(); j = job_order(cfg, job)
    st = load_json(STATE_FILE, {})
    agy, agy_why = (None, '')
    if 'agy' in j['order'] and not no_agy: agy, agy_why = agy_usage()
    out = []
    for lid in j['order']:
        lane = cfg['by_id'].get(lid)
        if not lane: continue
        s = lane_state(cfg, lane, st, allow_gpu, agy, agy_why)
        bad = fits(lane, j.get('needs'), images, video)
        if bad: s = dict(s, usable=False, state='off', why=bad)
        if lid in exclude: s = dict(s, usable=False, why='left out by the caller')
        out.append((lane, s))
    return cfg, out


def pick(job, **kw):
    cfg, rows = plan(job, **kw)
    for lane, s in rows:
        if s['usable']: return lane, s, rows
    return None, None, rows


# ----------------------------------------------------------------------------- calling
def _post(url, body, headers, timeout):
    req = urllib.request.Request(url, data=json.dumps(body).encode('utf-8'), headers=dict(headers, **{'Content-Type': 'application/json', 'User-Agent': 'Local-Brain-router'}))
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode('utf-8', 'replace')), dict(r.headers.items())


def _http_fail(lane, e):
    """HTTPError -> LaneError with the right rest time"""
    try: body = e.read().decode('utf-8', 'replace')[:600]
    except Exception: body = ''
    short = re.sub(r'\s+', ' ', body)[:160]
    hdrs = {k.lower(): str(v) for k, v in (e.headers.items() if e.headers else [])}
    if e.code == 429 or 'RESOURCE_EXHAUSTED' in body:
        ra = 0
        try: ra = float(hdrs.get('retry-after') or 0)
        except (TypeError, ValueError): ra = 0
        m = re.search(r'retry in ([\d.]+)s|"retryDelay":\s*"(\d+)s"', body)
        if m: ra = max(ra, float(m.group(1) or m.group(2)))
        # review fix: daily caps named in the body or the headers (x-ratelimit-remaining-requests 0 on a per-day limit,
        # Groq's x-ratelimit-*-tokens per day), or a wait of an hour or more, all mean "until the next reset"
        day_words = re.search(r'per.?day|PerDay|daily|tokens per day|\bTPD\b|\bRPD\b|requests per day|free.?tier.?limit', body, re.I)
        day_hdr = hdrs.get('x-ratelimit-remaining-requests') == '0' and int(float(hdrs.get('x-ratelimit-limit-requests') or 0)) >= 100
        if day_words or day_hdr or ra >= 3600:
            return LaneError('daily limit reached (429)', until=max(next_reset(lane), time.time() + min(ra, 86400)))
        return LaneError('too many requests (429)', cool=max(30, min(900, ra or 60)))
    if e.code in (401, 403): return LaneError('key refused (%d)' % e.code, cool=6 * 3600)
    if e.code == 400 and re.search(r'API_KEY_INVALID|API key not valid|invalid api key|PERMISSION_DENIED', body, re.I):
        return LaneError('key refused (400)', cool=6 * 3600)       # review fix: Gemini answers 400 for a bad key
    if e.code >= 500: return LaneError('server error %d: %s' % (e.code, short), cool=120)
    return LaneError('refused the request (%d): %s' % (e.code, short))       # bad request: try the next lane, no rest


def _img_b64(path):
    with open(path, 'rb') as f: data = base64.b64encode(f.read()).decode('ascii')
    ext = os.path.splitext(path)[1].lower()
    return ('image/png' if ext == '.png' else 'image/webp' if ext == '.webp' else 'image/jpeg'), data


def _rate_hint(lane, headers):
    h = {k.lower(): v for k, v in (headers or {}).items()}
    try:
        lim, rem = h.get('x-ratelimit-limit-requests'), h.get('x-ratelimit-remaining-requests')
        if lim is not None and rem is not None and int(float(lim)) >= 100:     # a per-day figure (per-minute ones are small)
            return {'limit': int(float(lim)), 'remaining': int(float(rem)), 'day': lane_day(lane)}
    except (TypeError, ValueError): pass
    return None


def call_openai(lane, prompt, images, max_tokens, timeout, base=None):
    key = lane_key(lane) if lane.get('kind') == 'api' else ''
    content = [{'type': 'text', 'text': prompt}]
    if images:
        content = []
        for p in images:
            mime, b = _img_b64(p); content.append({'type': 'image_url', 'image_url': {'url': 'data:%s;base64,%s' % (mime, b)}})
        content.append({'type': 'text', 'text': prompt})
    body = {'messages': [{'role': 'user', 'content': content}], 'max_tokens': max_tokens, 'temperature': 0.2}
    if lane.get('model'): body['model'] = lane['model']
    hdr = {'Authorization': 'Bearer ' + key} if key else {}
    try: res, headers = _post(chat_url(base or lane_base(lane)), body, hdr, timeout)
    except urllib.error.HTTPError as e: raise _http_fail(lane, e)
    except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
        raise LaneError('no answer: %s' % e, cool=60 if lane.get('kind') == 'local' else 120)
    try: text = res['choices'][0]['message']['content'] or ''
    except (KeyError, IndexError, TypeError): raise LaneError('odd answer: %s' % json.dumps(res)[:160])
    u = res.get('usage') or {}
    return text, int(u.get('prompt_tokens') or 0), int(u.get('completion_tokens') or 0), _rate_hint(lane, headers)


def call_gemini(lane, prompt, images, max_tokens, timeout):
    key = lane_key(lane)
    parts = []
    for p in images or []:
        mime, b = _img_b64(p); parts.append({'inline_data': {'mime_type': mime, 'data': b}})
    parts.append({'text': prompt})
    body = {'contents': [{'role': 'user', 'parts': parts}], 'generationConfig': {'temperature': 0.2, 'maxOutputTokens': max_tokens}}
    url = '%s/models/%s:generateContent' % (lane_base(lane).rstrip('/'), lane['model'])
    try: res, headers = _post(url, body, {'x-goog-api-key': key}, timeout)
    except urllib.error.HTTPError as e: raise _http_fail(lane, e)
    except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e: raise LaneError('no answer: %s' % e, cool=120)
    try:
        ps = res['candidates'][0]['content'].get('parts', [])
        text = '\n'.join(p.get('text', '') for p in ps if not p.get('thought'))
    except (KeyError, IndexError, TypeError): raise LaneError('odd answer: %s' % json.dumps(res)[:160])
    u = res.get('usageMetadata') or {}
    return text, int(u.get('promptTokenCount') or 0), int(u.get('candidatesTokenCount') or 0) + int(u.get('thoughtsTokenCount') or 0), None


AGY_OUT = re.compile(r'quota|limit reached|RESOURCE_EXHAUSTED|usage limit|rate limit', re.I)


def call_agy(lane, prompt, images, video, max_tokens, timeout):
    exe = find_agy()
    if not exe: raise LaneError('agy is not installed', cool=3600)
    work = tempfile.mkdtemp(prefix='ai-router-agy-')
    try:
        names = []
        for p in list(images or []) + ([video] if video else []):
            n = os.path.basename(p); shutil.copy2(p, os.path.join(work, n)); names.append(n)
        q = prompt + ('\n\nThe file%s to look at, in this folder: %s. Do not change or create any file; answer in text only.' % ('s' if len(names) > 1 else '', ', '.join(names)) if names else '')
        mins = max(2, int(timeout // 60))
        try:
            p = subprocess.run([exe, '--print', q, '--output-format', 'text', '--mode', 'plan', '--sandbox', '--effort', 'low', '--print-timeout', '%dm' % mins],
                               cwd=work, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=timeout + 60,
                               creationflags=NOWIN, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired: raise LaneError('agy took too long', cool=300)
        text = (p.stdout or '').strip()
        if p.returncode != 0 or not text:
            msg = ((p.stderr or '') + text)[-300:].strip()
            if AGY_OUT.search(msg):
                v, _ = agy_usage(fresh=True)
                raise LaneError('the plan is out: %s' % msg[:120], until=(v or {}).get('reset') or time.time() + 3600)
            raise LaneError('agy failed (exit %s): %s' % (p.returncode, msg[:160]), cool=300)
        return text, 0, 0, None
    finally: shutil.rmtree(work, ignore_errors=True)


def call_video_eye(lane, prompt, images, video, max_tokens, timeout, start=False):
    if start:
        try:
            p = subprocess.run([sys.executable, VIDEO_EYE, 'start', '--keep'], capture_output=True, text=True, encoding='utf-8',
                               errors='replace', timeout=900, creationflags=NOWIN)
        except subprocess.TimeoutExpired: raise LaneError('the video eye did not start in 15 minutes', cool=1800)
        _HEALTH.pop(lane_base(lane), None)
        if p.returncode != 0: raise LaneError('the video eye did not start: %s' % ((p.stdout or '') + (p.stderr or ''))[-200:].strip(), cool=1800)
    if video:
        try:
            p = subprocess.run([sys.executable, VIDEO_EYE, 'ask', video, prompt, '--keep'], capture_output=True, text=True,
                               encoding='utf-8', errors='replace', timeout=timeout + 600, creationflags=NOWIN)
        except subprocess.TimeoutExpired: raise LaneError('the video eye took too long', cool=300)
        if p.returncode != 0: raise LaneError('the video eye failed: %s' % ((p.stderr or '') + (p.stdout or ''))[-200:].strip(), cool=300)
        return (p.stdout or '').strip(), 0, 0, None
    return call_openai(lane, prompt, images, max_tokens, timeout, base=lane_base(lane).rstrip('/') + '/v1')


def strip_think(text):
    return text.split('</think>', 1)[1] if '</think>' in text else text


def _pace(lane):
    """waits for a free per-minute slot (up to MAX_PACE_WAIT s); False when it would wait longer"""
    rpm = (lane.get('caps') or {}).get('rpm')
    if not rpm: return True
    while True:
        st = load_json(STATE_FILE, {})
        recent = sorted(t for t in ((st.get('lanes') or {}).get(lane['id']) or {}).get('minute', []) if time.time() - t < 60)
        if len(recent) < rpm: return True
        wait = 60 - (time.time() - recent[-rpm]) + 0.3
        if wait > MAX_PACE_WAIT: return False
        time.sleep(max(0.2, wait))


def ask(job, prompt, images=None, video=None, allow_gpu=False, max_tokens=2048, timeout=600, exclude=(), no_agy=False, say=None):
    """the job goes to the best lane with room; on failure the next one. -> {'text','lane','lane_name','tried','secs'}"""
    images = [p for p in (images or []) if p]
    cfg, rows = plan(job, allow_gpu=allow_gpu, images=images, video=video, no_agy=no_agy, exclude=exclude)
    tried = []
    for lane, s in rows:
        if not s['usable']: tried.append((lane['id'], s['why'])); continue
        if not _pace(lane): tried.append((lane['id'], 'per-minute limit, skipped')); continue
        t0 = time.time()
        try:
            style = lane.get('style')
            if style == 'gemini': text, tin, tout, hint = call_gemini(lane, prompt, images, max_tokens, timeout)
            elif style == 'agy': text, tin, tout, hint = call_agy(lane, prompt, images, video, max_tokens, timeout)
            elif style == 'video-eye': text, tin, tout, hint = call_video_eye(lane, prompt, images, video, max_tokens, timeout, start=s.get('start'))
            elif style == 'openai':
                if video: raise LaneError('cannot watch video')
                text, tin, tout, hint = call_openai(lane, prompt, images, max_tokens, timeout)
            else: raise LaneError('this lane is watch-only')
            text = strip_think(str(text or '')).strip()
            if not text: raise LaneError('empty answer', cool=0)
            tin, tout = int(tin or 0), int(tout or 0)
        except (ValueError, TypeError, AttributeError, KeyError, IndexError) as e:    # review fix: an odd answer fails over too
            e = LaneError('odd answer from the service: %s' % type(e).__name__, cool=60)
            secs = time.time() - t0
            record(lane, job, False, secs, err=e.why, cool=e.cool)
            tried.append((lane['id'], e.why))
            if say: say('%s gave an odd answer, trying the next one' % lane.get('name', lane['id']))
            continue
        except LaneError as e:
            secs = time.time() - t0
            record(lane, job, False, secs, err=e.why, cool=e.cool, until=e.until)
            tried.append((lane['id'], e.why))
            if say: say('%s could not answer (%s), trying the next one' % (lane.get('name', lane['id']), e.why))
            continue
        secs = time.time() - t0
        record(lane, job, True, secs, tin, tout, hint=hint)
        try: write_status(quiet=True, no_agy=True)
        except Exception: pass
        return {'text': text, 'lane': lane['id'], 'lane_name': lane.get('name', lane['id']), 'tried': tried, 'secs': round(secs, 1)}
    try: write_status(quiet=True, no_agy=True)
    except Exception: pass
    raise NoLane(job, tried)


# ----------------------------------------------------------------------------- status for Local-Brain
def build_status(allow_gpu=False, no_agy=False):
    cfg = config(); st = load_json(STATE_FILE, {})
    agy, agy_why = (None, '') if no_agy else agy_usage()
    if no_agy: agy, agy_why = (st.get('agy') or {}).get('v'), (st.get('agy') or {}).get('why', '')
    lanes = {}
    for lane in cfg['lanes']:
        s = lane_state(cfg, lane, st, allow_gpu, agy, agy_why)
        if s.get('until'): s['until_text'] = hhmm(s['until'])
        lanes[lane['id']] = s
    lv = cfg.get('alert_levels', [75, 90]); alerts = []; tips = []
    for lid, s in lanes.items():
        p = s.get('pct')
        if s['state'] == 'out': alerts.append({'level': 'bad', 'lane': lid, 'text': '%s is out: %s.' % (s['name'], s['why'])})
        elif s['state'] == 'cooling': alerts.append({'level': 'warn', 'lane': lid, 'text': '%s is resting: %s.' % (s['name'], s['why'])})
        elif s['state'] == 'no-key' and s['kind'] == 'api': pass
        elif p is not None and p <= 100 - lv[1]: alerts.append({'level': 'bad', 'lane': lid, 'text': '%s is %d%% used (%s).' % (s['name'], round(100 - p), s['words'])})
        elif p is not None and p <= 100 - lv[0]: alerts.append({'level': 'warn', 'lane': lid, 'text': '%s is %d%% used (%s).' % (s['name'], round(100 - p), s['words'])})
    jobs = {}
    for job, j in cfg.get('jobs', {}).items():
        order = [l for l in j['order'] if l in lanes]
        ok = [l for l in order if lanes[l]['usable'] and not fits(cfg['by_id'][l], j.get('needs'), None, None)]
        best = ok[0] if ok else None
        jobs[job] = {'best': best, 'best_name': lanes[best]['name'] if best else None, 'order': order, 'why': j.get('why', '')}
        if not best: tips.append('Nothing can do "%s" right now (%s).' % (job, '; '.join('%s: %s' % (lanes[l]['name'], lanes[l]['why']) for l in order)))
        elif order and best != order[0]:
            first = lanes[order[0]]
            if first['state'] not in ('no-key', 'off', 'gpu-off'):
                tips.append('%s: %s is %s (%s), so jobs go to %s.' % (job, first['name'], first['state'], first['why'], lanes[best]['name']))
        elif best and lanes[best]['state'] in ('low', 'very-low'):
            nxt = next((l for l in ok[1:]), None)
            tips.append('%s: %s is getting low (%s)%s.' % (job, lanes[best]['name'], lanes[best]['words'],
                                                           ('; next in line is %s' % lanes[nxt]['name']) if nxt else '; nothing after it has room'))
    return {'at': datetime.datetime.now().astimezone().isoformat(timespec='seconds'), 'at_text': hhmm(time.time()),
            'lanes': list(lanes.values()), 'jobs': jobs, 'alerts': alerts, 'tips': tips,
            'files': {'lanes': LANES_FILE, 'usage': LEDGER_FILE}}


def write_status(quiet=False, allow_gpu=False, no_agy=False):
    s = build_status(allow_gpu=allow_gpu, no_agy=no_agy)
    save_json(STATUS_FILE, s)
    return s


def status_text(s):
    icon = {'ok': 'OK  ', 'low': 'LOW ', 'very-low': 'LOW!', 'out': 'OUT ', 'cooling': 'REST', 'no-key': 'key?', 'down': 'down',
            'off': 'off ', 'gpu-off': 'gpu ', 'busy': 'busy', 'watch': 'paid'}
    L = ['AI ROUTER  %s   (status file: %s)' % (s['at_text'], STATUS_FILE), '']
    for l in s['lanes']:
        p = '' if l.get('pct') is None else '%3d%% left  ' % round(l['pct'])
        L.append('  %s %-48s %s%s' % (icon.get(l['state'], l['state']), l['name'][:48], p, l.get('why') or l.get('words') or ''))
    L += ['', 'JOBS (best lane now):']
    for job, j in s['jobs'].items(): L.append('  %-14s -> %s' % (job, j['best_name'] or 'NOTHING AVAILABLE'))
    if s['alerts']: L += ['', 'ALERTS:'] + ['  ' + ('!! ' if a['level'] == 'bad' else '!  ') + a['text'] for a in s['alerts']]
    if s['tips']: L += ['', 'SUGGESTIONS:'] + ['  - ' + t for t in s['tips']]
    return '\n'.join(L)


def _print(s):
    try: print(s)
    except UnicodeEncodeError: print(s.encode('ascii', 'replace').decode('ascii'))


def main(argv=None):
    ap = argparse.ArgumentParser(description='Local-Brain AI router: usage, caps and failover for every AI tool.')
    sub = ap.add_subparsers(dest='cmd')
    a1 = sub.add_parser('status'); a1.add_argument('--json', action='store_true'); a1.add_argument('--no-agy', action='store_true'); a1.add_argument('--allow-gpu', action='store_true')
    a2 = sub.add_parser('pick'); a2.add_argument('job'); a2.add_argument('--allow-gpu', action='store_true'); a2.add_argument('--no-agy', action='store_true')
    a3 = sub.add_parser('ask'); a3.add_argument('job'); a3.add_argument('prompt'); a3.add_argument('--image', action='append', default=[])
    a3.add_argument('--video'); a3.add_argument('--allow-gpu', action='store_true'); a3.add_argument('--max-tokens', type=int, default=2048)
    a3.add_argument('--timeout', type=int, default=600); a3.add_argument('--exclude', action='append', default=[])
    sub.add_parser('jobs'); sub.add_parser('lanes')
    a4 = sub.add_parser('unblock'); a4.add_argument('lane')
    a = ap.parse_args(argv)
    if a.cmd == 'status':
        s = write_status(allow_gpu=a.allow_gpu, no_agy=a.no_agy)
        _print(json.dumps(s, indent=1) if a.json else status_text(s)); return 0
    if a.cmd == 'pick':
        lane, s, rows = pick(a.job, allow_gpu=a.allow_gpu, no_agy=a.no_agy)
        for l, r in rows: _print('  %s %-12s %s' % ('->' if lane is l else '  ', l['id'], r['why']))
        return 0 if lane else 1
    if a.cmd == 'ask':
        try: r = ask(a.job, a.prompt, images=a.image, video=a.video, allow_gpu=a.allow_gpu, max_tokens=a.max_tokens, timeout=a.timeout,
                     exclude=a.exclude, say=lambda m: print('  ' + m, file=sys.stderr))
        except NoLane as e: _print(str(e)); return 2
        print('[%s, %.0f s]' % (r['lane_name'], r['secs']), file=sys.stderr); _print(r['text']); return 0
    if a.cmd == 'jobs':
        for job, j in config()['jobs'].items(): _print('%-14s %s\n%16s%s' % (job, ' > '.join(j['order']), '', j.get('why', '')))
        return 0
    if a.cmd == 'lanes':
        for l in config()['lanes']: _print('%-16s %-6s %s' % (l['id'], l.get('kind', ''), l.get('name', '')))
        return 0
    if a.cmd == 'unblock':
        _print('Unblocked %s.' % a.lane if unblock(a.lane) else 'Nothing to unblock for %s.' % a.lane); return 0
    ap.print_help(); return 0


if __name__ == '__main__':
    sys.exit(main())
