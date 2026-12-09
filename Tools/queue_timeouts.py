"""Queue time estimates and timeouts, learned from this install's own queue history (Dec 5 2026).

Reads Queue\\Queue-Log.txt and Logs\\panel\\panel.log, measures how long each step took on each machine
(and with which model where the log says), and writes:
  Queue\\estimates.json  - per step x machine x model: runs, median, p90, p95, ETA and timeout (minutes)
  Queue\\timeouts.json   - the limits Run-Queue.ps1 reads (picture, cut-out, 3D shape, views, concept)

Rule: use the last 21 days when there are at least 10 runs, otherwise all history.
ETA = median. Timeout = larger of p95 x 1.5 and p95 + 5, rounded up, at least 5, at most 120.
Fewer than 5 runs: no number of its own. A new install with no history uses the FALLBACK limits.
The limits in timeouts.json are never below FALLBACK: runs that timed out leave no "done in" line, so the history only
shows the fast ones and a learned limit alone could only ever go down (estimates.json keeps the learned numbers as they are).
timeouts.json is rewritten on every run - do not edit it. Your own limits go in Queue\\timeouts.user.json (same keys);
this script never reads or writes that file, Run-Queue.ps1 applies it after timeouts.json.
Nothing is shipped with the data: every install learns from its own logs.
The PC this runs on is named by LOCALAI_HUB_NAME if set, else its computer name, else "hub".

Run:  python queue_timeouts.py [C:\\LocalAI]      (Run-Queue.ps1 runs it once a day by itself)
"""
import collections, datetime, json, math, os, re, socket, sys, time

ROOT = sys.argv[1] if len(sys.argv) > 1 else r'C:\LocalAI'
QLOG = os.path.join(ROOT, 'Queue', 'Queue-Log.txt')
PLOG = os.path.join(ROOT, 'Logs', 'panel', 'panel.log')
OUT_EST = os.path.join(ROOT, 'Queue', 'estimates.json')
OUT_TO = os.path.join(ROOT, 'Queue', 'timeouts.json')

RECENT_DAYS, MIN_RECENT, MIN_OWN = 21, 10, 5
FALLBACK = {'picture': 15, 'cut-out': 15, '3D shape': 25, 'views': 45, 'concept': 60}
try:
    HUB = os.environ.get('LOCALAI_HUB_NAME') or os.environ.get('COMPUTERNAME') or socket.gethostname() or 'hub'
except OSError:
    HUB = 'hub'

TS = re.compile(r'^(\d\d)-(\d\d) (\d\d):(\d\d):(\d\d)  (.*)')
now = datetime.datetime.now()


def when(m):
    mo, d, h, mi, s = (int(x) for x in m.groups()[:5])
    try:
        t = datetime.datetime(now.year, mo, d, h, mi, s)
    except ValueError:                      # Feb 29 read in a year without one, or a damaged line: skip it
        return None
    return t.replace(year=now.year - 1) if t > now + datetime.timedelta(days=1) else t   # Dec log read in January


def lines(path):
    try:
        with open(path, encoding='utf-8', errors='replace') as f:
            for l in f:
                m = TS.match(l)
                t = when(m) if m else None
                if t:
                    yield t, m.group(6)
    except OSError:
        return


S = collections.defaultdict(list)          # (step, machine, model) -> [(time, minutes)]


def add(step, machine, model, t, v):
    if v is not None and 0 <= v < 600:
        S[(step, machine, model)].append((t, v))


def pc(name):
    # a PC name from the log; the hub's own name in any spelling is the hub
    return HUB if name.upper() == HUB.upper() else name


p40_model, fp_start = 'full', None
for t, msg in lines(QLOG):
    m = re.match(r'\s*P40 workflow: (fast|full)', msg)
    if m:
        p40_model = 'fast' if m.group(1) == 'fast' else 'full'
        continue
    m = re.match(r'\s*(picture|cut-out|views|3D shape) done in ([\d.]+) min(?: \((.*)\))?', msg)
    if m:
        step, v, who = m.group(1), float(m.group(2)), (m.group(3) or '').split(',')[0].strip()
        if step == 'picture':
            add('picture', HUB, p40_model, t, v)
        elif step == 'cut-out':
            add('cut-out', HUB, 'birefnet', t, v)
        elif step == '3D shape':
            add('3D shape', HUB, 'hunyuan', t, v)
        else:
            host = who.split(' ')[0] if who else '?'
            if host == 'views':                 # "views model on this PC"
                add('views', HUB, 'qwen-image-edit', t, v)
            elif host == 'Gemini':
                add('views', 'Gemini', 'gemini', t, v)
            elif host != '?':                   # any other PC, whatever its name looks like
                add('views', pc(host), 'qwen-image-edit', t, v)
        continue
    m = re.match(r'(\S+): done in ([\d.]+) min on (\S+)', msg)
    if m:
        add('build', pc(m.group(3)), 'blender', t, float(m.group(2)))
        continue
    if re.match(r'\S+: front picture from concept art', msg):
        fp_start = t
        continue
    m = re.match(r'\s*front picture ready \(([^ )]+)', msg)
    if m and fp_start:
        who = m.group(1)
        # "Gemini", or a PC name; a plain lower-case word (views, cut-out ...) is a model on this PC
        add('concept', HUB if who[:1].islower() else pc(who), 'concept', t, (t - fp_start).total_seconds() / 60)
        fp_start = None

for t, msg in lines(PLOG):
    for pat, step, model in ((r'Pictures: (\S+) drew \S+ in ([\d.]+) min', 'neuron picture', 'qwen-image'),
                             (r'Pictures: (\S+) redrew \S+ in ([\d.]+) min', 'neuron redraw', 'qwen-image-edit'),
                             (r'TripoSG: (\S+) made \S+ in ([\d.]+) min', 'shape', 'triposg'),
                             (r'Blender helper: (\S+) built \S+ in ([\d.]+) min', 'build', 'blender')):
        m = re.match(pat, msg)
        if m:
            add(step, pc(m.group(1)), model, t, float(m.group(2)))
            break


def pct(a, p):
    a = sorted(a)
    k = (len(a) - 1) * p / 100.0
    lo, hi = math.floor(k), math.ceil(k)
    return a[lo] + (a[hi] - a[lo]) * (k - lo)


def stats(samples):
    cut = now - datetime.timedelta(days=RECENT_DAYS)
    recent = [v for t, v in samples if t >= cut]
    use, window = (recent, f'last {RECENT_DAYS} days') if len(recent) >= MIN_RECENT else ([v for _, v in samples], 'all history')
    if len(use) < MIN_OWN:
        return None
    p95 = pct(use, 95)
    return {'runs': len(use), 'window': window, 'median': round(pct(use, 50), 1), 'p90': round(pct(use, 90), 1),
            'p95': round(p95, 1), 'eta_min': round(pct(use, 50), 1),
            'timeout_min': int(min(120, max(5, math.ceil(max(p95 * 1.5, p95 + 5)))))}


est = {}
for (step, mach, model), samples in sorted(S.items()):
    s = stats(samples)
    if s:
        s.update(step=step, machine=mach, model=model)
        est[f'{step}|{mach}|{model}'] = s


def pooled(step, machine=None, model=None):
    xs = [x for (st, ma, mo), v in S.items() if st == step and (machine is None or ma == machine)
          and (model is None or mo == model) for x in v]
    return stats(xs)


def slowest(step):
    # the queue waits on views / concept pictures without knowing which PC takes them: use the slowest PC's limit.
    # Only machines with at least MIN_RECENT runs count when there are any, so a few odd waits on a rarely used
    # helper (e.g. 8 runs with one 2-hour stall) can't push the limit to the 120 min cap.
    rows = [v for v in est.values() if v['step'] == step]
    solid = [v for v in rows if v['runs'] >= MIN_RECENT] or rows
    return {'timeout_min': max(v['timeout_min'] for v in solid)} if solid else None


# the limits Run-Queue.ps1 enforces: the P40 steps it runs itself, and its waits on views / concept pictures from any PC
want = {'picture': pooled('picture', HUB, 'fast') or pooled('picture', HUB),
        'cut-out': pooled('cut-out', HUB),
        '3D shape': pooled('3D shape', HUB),
        'views': slowest('views'),
        'concept': slowest('concept')}
# never below FALLBACK (see the top of the file); the learned number only ever raises a limit, up to 120
timeouts = {k: (max(FALLBACK[k], v['timeout_min']) if v else FALLBACK[k]) for k, v in want.items()}

doc = {'made': now.strftime('%Y-%m-%d %H:%M'), 'hub': HUB, 'rule': 'ETA = median; timeout = max(p95*1.5, p95+5), 5..120 min; '
       f'last {RECENT_DAYS} days if >= {MIN_RECENT} runs, else all history; queue_limits are never below the built-in limits',
       'queue_limits': timeouts, 'steps': est}
os.makedirs(os.path.dirname(OUT_TO), exist_ok=True)
for path, data in ((OUT_EST, doc), (OUT_TO, timeouts)):
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=1)
    for attempt in range(5):                # Windows: the replace fails while another program has the old file open
        try:
            os.replace(tmp, path)
            break
        except PermissionError:
            if attempt == 4:
                raise
            time.sleep(0.5)
print(f'queue_timeouts: {len(est)} step/machine/model estimates; limits {timeouts}')
