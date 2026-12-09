"""Silent kiosk updates over ADB (Panel\\parts\\88q_kiosk_push.py), with a fake adb. python t_kiosk_push.py
--live <device id>: the real thing against the live board (a no-op reinstall of the hub's current kiosk APK; the app restarts)."""
import json, os, re, sys, time, threading, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.normpath(os.path.join(HERE, '..', '..', '..'))
PART = os.path.join(ROOT, 'Panel', 'parts', '88q_kiosk_push.py')
LIVE = '--live' in sys.argv
logs, queued = [], []
DEV = {'k1': {'name': 'Kiosk', 'view_only': True, 'last_ip': '192.168.1.28'}, 'p1': {'name': 'S20', 'view_only': False, 'last_ip': '192.168.1.34'},
       'k2': {'name': 'Away kiosk', 'view_only': True, 'last_ip': '100.64.0.16'}}
class Seen(dict):
    def get(self, k, d=None):
        if not LIVE: return dict.get(self, k, d)
        st = json.load(urllib.request.urlopen('http://127.0.0.1:8190/api/e/phone', timeout=10))
        for x in st['devices']:
            if x['id'] == k: return dict(x.get('panel') or {}, t=time.time())       # its poll is live: the hub keeps the time
        return d
meta = json.load(open(os.path.join(ROOT, '..', '..', '..', 'Android', 'app-lite.json') if False else r'C:\LocalAI\Android\app-lite.json'))
ns = {'os': os, 're': re, 'time': time, 'CFG': {}, 'NOWIN': 0x08000000, 'plog': logs.append, 'rlog_remote': logs.append,
      'save_json': lambda *a: None, 'CFG_FILE': '', 'PANEL': {'seen': Seen(), 'cmds': {}},
      'phone_data': lambda: {'devices': DEV}, 'ext_route': lambda *a, **k: None,
      'phone_app_info': lambda lite=False: {'code': meta['code'], 'name': meta['name'], 'path': r'C:\LocalAI\Android\Local-Brain-lite.apk'},
      'panel_cmd': lambda did, cmd, args: queued.append((did, cmd)) or {'message': 'queued'}}
exec(compile(open(PART, encoding='utf-8').read(), PART, 'exec'), ns)
fails = 0
def ok(c, m):
    global fails
    print(('PASS ' if c else 'FAIL ') + m); fails += 0 if c else 1
def wait_job(did, s=400):
    t0 = time.time()
    while time.time() - t0 < s:
        j = ns['KP']['jobs'].get(did)
        if j and j['state'] != 'running': return j
        time.sleep(0.5)
    return ns['KP']['jobs'].get(did)
if LIVE:
    did = sys.argv[sys.argv.index('--live') + 1]; DEV[did] = DEV.pop('k1'); ns['CFG']['kiosk_adb'] = True
    print(ns['panel_cmd'](did, 'update', {})['message'])
    j = wait_job(did); print('\n'.join(j['log']))
    ok(j['state'] == 'done' and not queued, 'live: silent update done, no Install button needed')
    print('%d failed' % fails); sys.exit(1 if fails else 0)
# ---- fake adb
FAKE = {'code': meta['code'] - 1, 'install': 'Performing Streamed Install\nSuccess', 'connect': 'connected to 192.168.1.28:5555', 'calls': []}
def fake_run(args, timeout=60):
    FAKE['calls'].append(args)
    if args[0] == 'connect': return 0, FAKE['connect']
    if 'install' in args:
        if 'Success' in FAKE['install']: FAKE['code'] = meta['code']; ns['PANEL']['seen']['k1'] = {'app': meta['name'], 't': time.time() + 1}
        return (0 if 'Success' in FAKE['install'] else 1), FAKE['install']
    if 'dumpsys' in ' '.join(args): return 0, '    versionCode=%d minSdk=21 targetSdk=29' % FAKE['code']
    return 0, ''
ns['kp_run'] = fake_run; ns['kp_adb'] = lambda: r'D:\Tools\platform-tools\adb.exe'
ok(ns['kp_ready']('k1') == 'kiosk_adb is off', 'off by default')
ns['panel_cmd']('k1', 'update', {}); ok(queued == [('k1', 'update')], 'off: the normal update (Install button)'); queued.clear()
ns['CFG']['kiosk_adb'] = True
ok(ns['kp_ready']('p1') == 'not a status panel', 'phones are never pushed to')
ok(ns['kp_ready']('k2') == 'no home address for the board yet', 'Tailscale / away addresses are never used')
ns['panel_cmd']('p1', 'reload', {}); ok(queued == [('p1', 'reload')], 'other commands pass through'); queued.clear()
r = ns['panel_cmd']('k1', 'update', {}); j = wait_job('k1')
ok('silently' in r['message'] and j['state'] == 'done' and not queued, 'on: installs over ADB, no Install button')
inst = [c for c in FAKE['calls'] if 'install' in c][0]
ok(inst[-2:] == ['-r', r'C:\LocalAI\Android\Local-Brain-lite.apk'] and '-d' not in inst and '-t' not in inst, 'only the hub kiosk APK, -r, no downgrade')
ok(any('am start -n com.exampleuser.localbrain/.MainActivity' in ' '.join(c) for c in FAKE['calls']), 'starts the app again')
FAKE['install'] = 'Failure [INSTALL_FAILED_UPDATE_INCOMPATIBLE: signatures do not match]'; FAKE['code'] = meta['code'] - 1; ns['PANEL']['seen'].clear()
ns['panel_cmd']('k1', 'update', {}); j = wait_job('k1')
ok(j['state'] == 'fallback' and queued == [('k1', 'update')] and 'INCOMPATIBLE' in j['error'], 'other signing key: refused, falls back to the Install button'); queued.clear()
ok(' '.join(FAKE['calls'][-1]).endswith('am start -n com.exampleuser.localbrain/.MainActivity'), 'after a failed install the app is started again (it takes the fallback)')
DEV['k3'] = {'name': 'odd', 'view_only': True, 'last_ip': '169.254.3.4'}; ok(ns['kp_ready']('k3') == 'no home address for the board yet', 'link-local addresses are never used')
FAKE['connect'] = 'failed to connect to 192.168.1.28:5555'
ns['panel_cmd']('k1', 'update', {}); j = wait_job('k1')
ok(j['state'] == 'fallback' and queued == [('k1', 'update')], 'board not answering: falls back'); queued.clear()
ok(any(c[:1] == ['disconnect'] for c in FAKE['calls']), 'drops a stale adb session before connecting')
FAKE['connect'] = 'connected to 192.168.1.28:5555'; FAKE['code'] = meta['code'] + 5
ns['panel_cmd']('k1', 'update', {}); j = wait_job('k1')
ok(j['state'] == 'fallback' and 'newer' in j['error'], 'never downgrades a newer board'); queued.clear()
keep = ns['phone_app_info']; ns['phone_app_info'] = lambda lite=False: None; queued.clear()
j = ns['kp_push']('k1', lambda: queued.append(('k1', 'update'))); ns['phone_app_info'] = keep
ok(j['state'] == 'fallback' and queued == [('k1', 'update')], 'APK gone mid-rebuild: still falls back')
FAKE.update(code=meta['code'] - 1, install='Success', connect='connected to 192.168.1.28:5555'); slow = threading.Event()
real = ns['kp_run']; ns['kp_run'] = lambda a, timeout=60: (slow.wait(5), real(a, timeout))[1]
r1 = ns['panel_cmd']('k1', 'update', {}); r2 = ns['panel_cmd']('k1', 'update', {})
ok('silently' in r1['message'] and 'already running' in r2['message'], 'two quick clicks = one push')
st = ns['kp_state'](); ok(st['boards'][0]['last']['state'] == 'running' and st['boards'][0]['last'] is not ns['KP']['jobs']['k1'], 'state shows the running push, as a copy')
slow.set(); wait_job('k1'); ns['kp_run'] = real
FAKE.update(code=meta['code'] - 1); orig = fake_run
def am_err(a, timeout=60):
    if 'am start' in ' '.join(a): return 0, 'Error: Activity class does not exist.'
    return orig(a, timeout)
ns['kp_run'] = am_err; ns['PANEL']['seen'].clear(); t0 = time.time()
ns['panel_cmd']('k1', 'update', {}); j = wait_job('k1'); ns['kp_run'] = orig
ok(j['state'] == 'fallback' and 'did not start' in j['error'] and time.time() - t0 < 20, 'app that does not start: fails fast, falls back')
print('%d failed' % fails); sys.exit(1 if fails else 0)
