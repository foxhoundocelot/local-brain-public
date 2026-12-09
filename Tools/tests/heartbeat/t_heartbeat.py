# Service heartbeat (Dec 8): Panel\parts\94j_heartbeat.py on the real panel functions in a temp folder, and Tools\heartbeat.ps1
# for real. Quiet detection, the margin, no flapping (one alert per quiet stretch, also across a panel restart), off on purpose
# (the Services page and site.json), a missing file (process scan), an unreadable file, a clock in the future, the Services
# page note, the route and the runner tool.
# Run: python Tools\tests\heartbeat\t_heartbeat.py
import os, sys, time, json, subprocess, shutil
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'stack-fixes'))
from lbtest import load
R = []
def ok(name, cond, extra=''): R.append(bool(cond)); print(('PASS ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra else ''))

ns = load(); root = ns['_ROOT']
ns['DEMO'] = False
HB, SCAN, SITE, CFG = ns['HB'], ns['SCAN'], ns['SITE'], ns['CFG']
d = ns['HB_DIR']; os.makedirs(d, exist_ok=True)
SITE['heartbeat'] = {'watch': ['gpuwatch', 'assetsync']}
SCAN.update(scanned=True, pids={'gpuwatch': [], 'assetsync': []})

def beat(name, age=0, every=10, quiet_after=0, t=None, raw=None, mtime_age=None):
    p = os.path.join(d, name + '.json'); now = time.time()
    with open(p, 'w', encoding='utf-8') as f:
        f.write(raw if raw is not None else json.dumps({'name': name, 'time': t if t is not None else now - age, 'pid': 1234,
                                                         'status': 'logging', 'every': every, 'quiet_after': quiet_after}))
    m = now - (mtime_age if mtime_age is not None else age)
    os.utime(p, (m, m))
def alerts(): return [a['text'] for a in HB['alerts']]
def st(name): return ns['hb_check_one'](name)

print('== quiet detection')
beat('gpuwatch', age=5, quiet_after=120)
ok('fresh heartbeat = ok', st('gpuwatch')['status'] == 'ok', st('gpuwatch'))
beat('gpuwatch', age=500, quiet_after=120)
r = st('gpuwatch')
ok('old heartbeat = quiet', r['status'] == 'quiet', r)
ok('quiet note in plain words', 'no sign of life for 8 min' in r['note'] and '2 min' in r['note'], r['note'])
beat('gpuwatch', age=100, every=10, quiet_after=0)
ok('no quiet_after: every x 3 but at least a minute -> 100 s old is quiet', st('gpuwatch')['status'] == 'quiet' and st('gpuwatch')['quiet_after'] == 60)
beat('gpuwatch', age=100, every=60, quiet_after=0)
ok('every 60 s: quiet after 180 s, 100 s old is ok', st('gpuwatch')['status'] == 'ok' and st('gpuwatch')['quiet_after'] == 180)
SITE['heartbeat']['quiet_after'] = {'gpuwatch': 50}
ok('site.json quiet_after wins', st('gpuwatch')['status'] == 'quiet' and st('gpuwatch')['quiet_after'] == 50)
del SITE['heartbeat']['quiet_after']

print('== no flapping')
beat('assetsync', age=5, quiet_after=1200)
beat('gpuwatch', age=500, quiet_after=120)
HB['alerts'] = []
for _ in range(4): ns['hb_tick']()
ok('quiet for 4 checks = one alert', len(alerts()) == 1 and 'Service ALERT: GPU-Watch log has gone quiet' in alerts()[0], alerts())
ok('stretch saved', 'gpuwatch' in json.load(open(os.path.join(d, '_episodes.json'))))
HB['episodes'] = None                     # a panel restart: the stretch comes back from the file
ns['hb_tick']()
ok('after a panel restart: no second alert', len(alerts()) == 1, alerts())
beat('gpuwatch', age=1, quiet_after=120)
for _ in range(3): ns['hb_tick']()
ok('back = one line', len(alerts()) == 2 and alerts()[1].startswith('Service back: GPU-Watch log is alive again'), alerts())
beat('gpuwatch', age=500, quiet_after=120); ns['hb_tick']()
ok('quiet again later = a new alert', len(alerts()) == 3, alerts())
SCAN['scanned'] = False; os.remove(os.path.join(d, 'gpuwatch.json'))
ns['hb_tick']()
ok('not known for a moment (no file, not scanned yet): the stretch stays open, nothing said', len(alerts()) == 3 and 'gpuwatch' in ns['_hb_episodes']())
SCAN['scanned'] = True

print('== off on purpose')
HB['alerts'] = []
ns['hb_mark_off']('gpuwatch', True)
ok('marked off: saved in the panel settings', 'gpuwatch' in CFG.get('heartbeat_off', []))
r = st('gpuwatch')
ok('off service = off, no note of trouble', r['status'] == 'off', r)
ns['hb_tick']()
ok('switching off closes the stretch with one line', len(alerts()) == 1 and 'switched off on purpose' in alerts()[0], alerts())
for _ in range(3): ns['hb_tick']()
ok('off: never alerts', len(alerts()) == 1)
ns['hb_mark_off']('gpuwatch', False)
ok('back on: watched again', 'gpuwatch' not in CFG.get('heartbeat_off', []))
SITE['heartbeat']['off'] = ['assetsync']
ok('site.json heartbeat.off', st('assetsync')['status'] == 'off')
del SITE['heartbeat']['off']
# the Services page: stop marks off, start clears (the real svc_stop / svc_start, nothing running in the temp folder)
ns['run'] = lambda args, timeout=20: ''
ns['svc_stop']('gpuwatch')
ok('stop on the Services page = off on purpose', 'gpuwatch' in CFG.get('heartbeat_off', []))
started = []
ns['_hb_svc_start'] = lambda name: started.append(name) or 'Starting.'
ns['svc_start']('gpuwatch')
ok('start on the Services page = watched again', 'gpuwatch' not in CFG.get('heartbeat_off', []) and started == ['gpuwatch'])

print('== missing file')
r = st('gpuwatch')
ok('no file, no process = quiet (not running)', r['status'] == 'quiet' and r['how'] == 'process' and 'Not running' in r['note'], r)
SCAN['pids']['gpuwatch'] = [4321]
ok('no file, process running = ok', st('gpuwatch')['status'] == 'ok')
SCAN['pids']['gpuwatch'] = []; SCAN['scanned'] = False
ok('no file, process scan not done yet = not known', st('gpuwatch')['status'] == 'unknown')
SCAN['scanned'] = True
SITE['heartbeat']['watch'] = ['gpuwatch', 'assetsync', 'mystery']
ok('a name with no file and no process to look for = not known (never alerts)', st('mystery')['status'] == 'unknown')
HB['alerts'] = []; ns['hb_tick']()
ok('... and no alert for it', not any('mystery' in a for a in alerts()), alerts())
SITE['heartbeat']['watch'] = ['gpuwatch', 'assetsync']
beat('newsvc', age=3, quiet_after=60)
ok('any service with a heartbeat file is watched', 'newsvc' in ns['hb_names']())
os.remove(os.path.join(d, 'newsvc.json'))
beat('gpuwatch', raw='{not json', age=3)
ok('unreadable file: its write time counts (fresh = ok)', st('gpuwatch')['status'] == 'ok')
beat('gpuwatch', raw='{not json', age=900)
ok('unreadable file: old write time = quiet', st('gpuwatch')['status'] == 'quiet')

print('== clock in the future')
now = time.time()
beat('gpuwatch', t=now + 3600, mtime_age=900, quiet_after=120)
r = st('gpuwatch')
ok('time an hour ahead + old file = quiet (the file time is used)', r['status'] == 'quiet' and 'ahead' in r['how'], r)
beat('gpuwatch', t=now + 3600, mtime_age=2, quiet_after=120)
ok('time an hour ahead + fresh file = ok', st('gpuwatch')['status'] == 'ok')
beat('gpuwatch', t=now + 30, mtime_age=2, quiet_after=120)
r = st('gpuwatch')
ok('a few seconds ahead counts as now (age 0)', r['status'] == 'ok' and r['age'] == 0, r)

print('== Services page, route, runner tool')
beat('gpuwatch', age=500, quiet_after=120); ns['hb_tick']()
rows = {s['name']: s for s in ns['svc_state_ext']()}
ok('Services page: beat on watched rows', rows['gpuwatch'].get('beat', {}).get('status') == 'quiet' and 'beat' not in rows['comfy'])
ok('Services page: quiet note shown', 'Quiet: no sign of life' in rows['gpuwatch']['note'], rows['gpuwatch']['note'])
fn = ns['EXT']['routes'][('GET', '/api/x/heartbeat')]
s = fn(None, {})
ok('GET /api/x/heartbeat lists services and the quiet ones', s['quiet'] == ['gpuwatch'] and len(s['services']) == 2, s['quiet'])
p = ns['EXT']['routes'][('POST', '/api/x/heartbeat')]
ok('POST marks off', p(None, {'name': 'gpuwatch', 'off': True})['off'] is True and st('gpuwatch')['status'] == 'off')
p(None, {'name': 'gpuwatch', 'off': False})
try: p(None, {'name': '..\\x'}); bad = False
except RuntimeError: bad = True
ok('POST refuses a path as a name', bad)
t = ns['EXT']['runner']['heartbeat']({})
ok('runner tool text', 'GPU-Watch log: Quiet' in t['text'] and 'Asset sync: OK' in t['text'], t['text'])
ok('no PC names or fixed paths in the part', not any(w in open(os.path.join(HERE, '..', '..', '..', 'Panel', 'parts', '94j_heartbeat.py'), encoding='utf-8').read()
                                                      for w in ('C:\\LocalAI', 'DESKTOP-', 'P40', 'M40')))

print('== Tools\\heartbeat.ps1 for real')
ps = shutil.which('powershell')
if ps:
    hbps = os.path.abspath(os.path.join(HERE, '..', '..', 'heartbeat.ps1'))
    tmp = os.path.join(root, 'psroot')
    script = ". '%s'; Write-Heartbeat 'pstest' 'busy' -EveryS 60 -QuietAfter 90; $a = (Get-Item '%s').LastWriteTime; Start-Sleep -Milliseconds 1100; " \
             "Write-Heartbeat 'pstest' 'again' -EveryS 60; if ((Get-Item '%s').LastWriteTime -eq $a) { 'throttled' }" % (
             hbps, os.path.join(tmp, 'Logs', 'heartbeat', 'pstest.json'), os.path.join(tmp, 'Logs', 'heartbeat', 'pstest.json'))
    out = subprocess.run([ps, '-NoProfile', '-ExecutionPolicy', 'Bypass', '-Command', script], capture_output=True, text=True,
                         env=dict(os.environ, LOCALAI_ROOT=tmp), timeout=60)
    f = os.path.join(tmp, 'Logs', 'heartbeat', 'pstest.json')
    try: b = json.load(open(f, encoding='utf-8-sig'))
    except Exception as e: b = {'error': repr(e), 'out': out.stdout + out.stderr}
    ok('heartbeat.ps1 writes name, time, pid, status, every, quiet_after', b.get('name') == 'pstest' and b.get('status') == 'busy' and b.get('pid')
       and abs(b.get('time', 0) - time.time()) < 30 and b.get('every') == 60 and b.get('quiet_after') == 90, b)
    ok('-EveryS limits how often it writes', 'throttled' in out.stdout, out.stdout.strip())
    ok('no temp file left', not [x for x in os.listdir(os.path.dirname(f)) if x.endswith('.tmp')])
else:
    print('skip: no powershell')

print('\n%d/%d passed' % (sum(R), len(R)))
sys.exit(0 if all(R) else 1)
