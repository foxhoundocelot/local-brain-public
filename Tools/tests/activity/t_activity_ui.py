# t_activity_ui.py - what the owner looks at (Dec 8 2026): Neuron 2.16.0's side of "everything that runs" and the two screens
# that draw it, with made-up activity. Never touches the install, a hub, a Neuron or a phone.
#   1. neuron.py (a temp copy, its scan faked): the heartbeat's 'work' / 'work_also' / 'work_services', helpers folded into a
#      job are not also sent as watched apps, neuron.ini activity_scan / activity_ignore, the registry folder next to Neuron.
#   2. the status the hub sends (built by the real panel parts from fake heartbeats and a fake process table) drawn by
#      - the Neuron window's Cluster tab ("Cluster activity"): every running item with who started it and elapsed time;
#      - the wall panel's PC tiles (Android\src\assets\app.html with the stand-in bridge from t_kiosk_app.py): the same,
#        at most 6 rows per PC then "+N more", the "also" line, and the dashboard still fits one screen.
#   Screenshots land next to this file: neuron-cluster-activity.png, kiosk-activity-1920x1080.png, kiosk-activity-1280x800.png.
# Run: python Tools\tests\activity\t_activity_ui.py
import contextlib, http.server, importlib.util, io, json, os, pathlib, re, shutil, sys, tempfile, threading, time
HERE = os.path.dirname(os.path.abspath(__file__))
WT = os.path.normpath(os.path.join(HERE, '..', '..', '..'))
NN = os.path.join(WT, 'Neuron', 'Neuron')
os.environ['LB_ACT_TEST'] = '1'
os.environ.pop('LB_ACTIVITY_DIR', None)
R = []
try: sys.stdout.reconfigure(errors='replace')
except Exception: pass
def ok(name, cond, extra=''): R.append(bool(cond)); print(('PASS ' if cond else 'FAIL ') + name + (('  ' + str(extra)[:900]) if extra and not cond else ''))
NOW = time.time(); H = 3600.0
def P(pid, ppid, name, cmd='', age=600): return {'pid': pid, 'ppid': ppid, 'name': name, 'cmd': cmd, 'since': NOW - age}

# ---------------------------------------------------------------- 1. Neuron 2.16.0
def neuron_with(ini_text):
    d = tempfile.mkdtemp(prefix='nact_')
    for f in ('neuron.py', 'activity.py'): shutil.copy(os.path.join(NN, f), d)
    open(os.path.join(d, 'neuron.ini'), 'w', encoding='utf-8').write(ini_text)
    sys.path.insert(0, d)
    for k in [k for k in sys.modules if k == 'activity']: del sys.modules[k]
    spec = importlib.util.spec_from_file_location('neuron_a%d' % int(time.time() * 1e6), os.path.join(d, 'neuron.py'))
    m = importlib.util.module_from_spec(spec)
    with contextlib.redirect_stdout(io.StringIO()): spec.loader.exec_module(m)
    sys.path.remove(d)
    return d, m

d, m = neuron_with('[neuron]\nname = TESTPC\nid = abc123\n')
ok('Neuron is 2.16.0', m.VERSION == '2.16.0', m.VERSION)
ok('Neuron loads activity.py from its own folder', m.ACTM is not None and os.path.normcase(os.path.dirname(m.ACTM.__file__)) == os.path.normcase(d), getattr(m.ACTM, '__file__', None))
ok('its registry folder is next to Neuron (not the hub\'s)', os.path.normcase(m.ACT_DIR) == os.path.normcase(os.path.join(d, 'Activity')), m.ACT_DIR)
ME = os.getpid()
NPROCS = [P(4, 0, 'System', age=9e5), P(100, 4, 'svchost.exe', age=9e5), P(200, 4, 'explorer.exe', age=9e5),
          P(ME, 200, 'pythonw.exe', r'pythonw.exe C:\Neuron\neuron.py', 30 * H), P(210, ME, 'powershell.exe', 'powershell -NoProfile -Command "Get-CimInstance Win32_PageFileUsage"', 15),
          P(300, 200, 'claude.exe', '', 5 * H),
          P(341, 300, 'python.exe', r'python.exe C:\Temp\scratch\msi.py vc-t18 C:\Temp\scratch\run.ps1 1500', 300),
          P(342, 341, 'ffmpeg.exe', r'ffmpeg.exe -i in.mp4 out.mp4', 100),
          P(350, 300, 'bash.exe', 'bash.exe -c "source /c/x.sh && eval \'until [ -f x ]; do sleep 30; done\'"', 900),
          P(400, 200, 'Unity.exe', r'Unity.exe -batchmode -projectPath D:\Unity\KC -executeMethod Build.Run', 500),
          P(410, 200, 'Unity.exe', r'Unity.exe -projectPath D:\Unity\KC', 2 * H),
          P(505, 500, 'Robocopy.exe', '', 390), P(500, 100, 'cmd.exe', r'cmd /c C:\Tools\nightly.bat', 400), P(600, 300, 'python.exe', r'python.exe C:\x\Tools\localbrain_mcp.py', 5 * H),
          P(700, 200, 'python.exe', r'python.exe my_long_tool.py', 300)]
m.WIN = True
m.ACTM.scan = lambda state, registered=(), **kw: NPROCS
m.APPS['list'] = [{'name': 'Unity.exe', 'kind': 'Unity build', 'detail': 'KC Run', 'since': int(NOW - 500), 'pid': 400, 'ours': False},
                  {'name': 'ffmpeg.exe', 'kind': 'ffmpeg encode', 'detail': 'out.mp4', 'since': int(NOW - 100), 'pid': 342, 'ours': False}]
rid = m.ACTM.start('night bake', kind='bake', by='bake chat', detail='lightmaps', pid=ME, progress=50, dir=m.ACT_DIR)
w = m.work_scan(); W = {j['label']: j for j in w['jobs']}
ok('work: a chat\'s script with who started it, since when and its helper counted', W.get('Claude chat script', {}).get('detail') == 'msi.py run.ps1' and W['Claude chat script']['by'] == 'a Claude chat'
   and W['Claude chat script']['n'] == 1 and abs(W['Claude chat script']['since'] - (NOW - 300)) < 2, w['jobs'])
ok('work: a scheduled task\'s .bat, a script started by hand', W.get('batch file', {}).get('by') == 'a scheduled task' and W.get('Python script', {}).get('by') == 'you (by hand)', w['jobs'])
ok('work: a registered job (Activity\\*.json next to Neuron) with its progress', W.get('night bake', {}).get('source') == 'registry' and W['night bake']['progress'] == 50 and W['night bake']['by'] == 'bake chat', w['jobs'])
ok('work: the Unity build is left to the watched apps (not sent twice)', 'Unity build' not in W)
ok('work: Neuron itself, its helper commands and MCP servers are not jobs', not any(x in json.dumps(w['jobs']) for x in ('neuron.py', 'PageFile', 'localbrain_mcp')) and 'Neuron' in w['services'] and 'an MCP server' in w['services'], w['services'])
ok('work_also: the wait loop; the open editor is left to the watched apps', w['also'] == ['1 shell command started by a Claude chat (wait loop)'], w['also'])
ok('a helper folded into a job is noted', 342 in w['folded'] and 400 not in w['folded'], w['folded'])
m.WORK.update(w, at=time.time()); m.pagefile_gb = lambda: 0
with contextlib.redirect_stdout(io.StringIO()): b = m.beat_body()
ok('heartbeat: work, work_also, work_services are sent', [j['label'] for j in b['work']] == [j['label'] for j in w['jobs']] and b['work_also'] == w['also'] and b['work_services'] == w['services'], sorted(b))
ok('heartbeat: the folded ffmpeg is not also a watched app; the Unity build still is', [a['kind'] for a in b['apps']] == ['Unity build'], b['apps'])
ok('heartbeat: it still fits JSON and is small', len(json.dumps(b['work'])) < 4000 and json.dumps(b))
# review (Dec 8): elapsed seconds by this PC's own count, Neuron's own ComfyUI, and a failing check never leaves old work on the tiles
ok('review 8: every job in the heartbeat carries its elapsed seconds (the hub does not trust the clock of this PC)',
   all(isinstance(j.get('secs'), int) and abs(j['secs'] - (time.time() - j['since'])) < 3 for j in b['work']) and len(b['work']) >= 3, b['work'])
class _Proc(object):
    def __init__(self, pid, alive=True): self.pid = pid; self.alive = alive
    def poll(self): return None if self.alive else 0
NPROCS.append(P(710, 200, 'python.exe', 'python main.py --listen 127.0.0.1 --port 8188', 5000))
w0 = m.work_scan()
m.DRAW['proc'] = _Proc(710); w1 = m.work_scan()
m.DRAW['proc'] = _Proc(710, alive=False); w2 = m.work_scan(); m.DRAW['proc'] = None
ok('review 8: the ComfyUI this Neuron started as plain "python main.py" is always-on, not a job (only while it is that process)',
   any(j['detail'] == 'main.py' for j in w0['jobs']) and not any(j['detail'] == 'main.py' for j in w1['jobs']) and 'ComfyUI' in w1['services'] and any(j['detail'] == 'main.py' for j in w2['jobs']), (w1['jobs'], w1['services']))
NPROCS.pop()
logs = []; real_log = m.log; m.log = logs.append
m.WORK.update(w, at=time.time(), err='')
open(os.path.join(m.ACT_DIR, 'bad.json'), 'w').write('{"id": "bad", "pid": "abc"}'); open(os.path.join(m.ACT_DIR, 'bad2.json'), 'w').write('{"pid": %d}' % ME)
m.work_tick()
ok('review 4: a malformed file in the Activity folder of a Neuron does not break its work list', m.WORK['err'] == '' and len(m.WORK['jobs']) >= 3 and logs == [], (m.WORK['err'], logs))
for nm in ('bad.json', 'bad2.json'): os.remove(os.path.join(m.ACT_DIR, nm))
real_view = m.ACTM.view
def boom(*a, **k): raise RuntimeError('view broke')
m.ACTM.view = boom; m.work_tick(); m.work_tick()
ok('review 4: when the work check fails the old list is cleared (no phantom jobs for ever) and it is logged once',
   m.WORK['jobs'] == [] and m.WORK['also'] == [] and m.WORK['services'] == [] and m.WORK['folded'] == set() and logs == ['work check failed: view broke'], (m.WORK['jobs'], logs))
m.ACTM.view = real_view; m.work_tick()
ok('review 4: ... and it comes back by itself', len(m.WORK['jobs']) >= 3 and m.WORK['err'] == '')
logs[:] = []; m.WORK['state']['err'] = 'TimeoutExpired: timed out'; m.work_tick(); m.work_tick(); m.WORK['state']['err'] = ''; m.work_tick()
ok('review 3: a failed command-line query is in the Neuron log, once when it starts and once when it is over', len(logs) == 2 and 'timed out' in logs[0] and 'again' in logs[1], logs)
m.log = real_log; m.WORK.update(w, at=time.time())
ok('review 1: Neuron loaded activity.py by its path', m.ACTM is not None and m.ACTM.__name__ == 'lb_activity' and os.path.normcase(os.path.dirname(m.ACTM.__file__)) == os.path.normcase(m.HERE))
m.ACTM.end(rid, dir=m.ACT_DIR)
d2, m2 = neuron_with('[neuron]\nname = TESTPC2\nid = abc124\nactivity_scan = no\n')
m2.WIN = True; m2.ACTM.scan = lambda *a, **k: NPROCS
ok('neuron.ini activity_scan = no: nothing is scanned or sent', m2.work_scan()['jobs'] == [] and m2.work_scan()['services'] == [])
d3, m3 = neuron_with('[neuron]\nname = TESTPC3\nid = abc125\nactivity_ignore = my_long_tool ; nightly\\.bat\n')
m3.WIN = True; m3.ACTM.scan = lambda *a, **k: NPROCS
w3 = m3.work_scan()
ok('neuron.ini activity_ignore: those programs become always-on, not jobs', not any(j['label'] in ('batch file', 'Python script') for j in w3['jobs']) and 'my_long_tool.py' in w3['services'], (w3['jobs'], w3['services']))
m3.ACTM = None
ok('without activity.py Neuron still runs and sends empty lists', m3.work_scan()['jobs'] == [])

# ---------------------------------------------------------------- 2. the status the hub sends, from the real panel parts
sys.path.insert(0, os.path.join(HERE, '..', 'stack-fixes'))
from lbtest import load
ns = load(); root = ns['_ROOT']
ns['DEMO'] = False; ns['port_open'] = lambda port: False; ns['queue_now'] = lambda: None
HP = os.getpid()
HUBP = [P(4, 0, 'System', age=9e5), P(100, 4, 'svchost.exe', age=9e5), P(200, 4, 'explorer.exe', age=9e5), P(HP, 200, 'pythonw.exe', r'pythonw.exe C:\Install\Panel\panel.py', 30 * H),
        P(300, 200, 'claude.exe', '', 5 * H),
        P(320, 300, 'python.exe', r'python.exe Tools\Unity\KCVideo\kc_video_check.py "D:\clips\kzm6"', 2520), P(321, 320, 'ffmpeg.exe', 'ffmpeg -i a.mp4 clip.mp4', 20), P(322, 320, 'agy.EXE', 'agy --print x', 15),
        P(331, 300, 'python.exe', r'python.exe -u feed.py round1b.json', 2700),
        P(341, 300, 'python.exe', r'python.exe C:\Temp\scratch\msi.py vc-t18 run.ps1 1500', 300),
        P(350, 300, 'bash.exe', 'bash.exe -c "source /c/x.sh && eval \'until [ -f x ]; do sleep 30; done\'"', 3000),
        P(351, 300, 'bash.exe', 'bash.exe -c "source /c/x.sh && eval \'for i in 1 2 3; do sleep 30; done\'"', 600),
        P(501, 200, 'powershell.exe', r'powershell -File C:\Install\Tools\Run-Queue.ps1 -Watch', 50 * H),
        P(502, 501, 'python.exe', r'python.exe C:\Install\Tools\relief_run.py walls townhall plan.json', 200),
        P(600, 300, 'python.exe', r'python.exe C:\Install\Tools\localbrain_mcp.py', 5 * H), P(606, 4444, 'python.exe', r'python C:\Temp\scratch\cors_serve.py 8777', 70 * H),
        P(630, 100, 'wscript.exe', r'wscript.exe "C:\Install\Tools\Run-Hidden.vbs" "C:\Install\Tools\KC-Sync-Z440.bat"', 45),
        P(640, 100, 'cmd.exe', r'cmd.exe /c "C:\Install\Tools\Archive\nightly.bat"', 400),
        P(641, 640, 'Robocopy.exe', '', 390),
        P(660, 200, 'node.exe', r'node.exe C:\apps\thing\js\main.js', 190 * H), P(671, 300, 'Unity.exe', r'Unity.exe -batchmode -projectPath D:\Unity\KC -executeMethod KCBuild.Run', 500),
        P(680, 200, 'blender.exe', r'blender.exe -b D:\scenes\rift.blend --python h3d_turntable.py', 700)]
json.dump(HUBP, open(os.path.join(root, 'act-test-procs.json'), 'w')); ns['act_scan_once']()
A = ns['act_mod']()
A.start('copying the KC build to the share', kind='copy', by='kc chat', detail='kzm6, 4.1 GB', pid=0, max_min=60, progress=62, dir=ns['ACT_DIR'])
def beat(name, ver, **kw):
    return dict({'name': name, 'id': name, 'neuron': ver, 'hw': {'cpu': 20, 'cpu_temp': 55, 'on_battery': False, 'ram_total': 32, 'ram_used': 8, 'gpus': []}, 'roles': [], 'pic': None, 'actions': []}, **kw)
wn = [dict(j) for j in w['jobs']]
ns['NODES']['n3'] = {'beat': ns['node_clean'](dict(beat('MSI-GE76', '2.16.0', work=wn, work_also=w['also'], work_services=w['services'], apps=b['apps']), v=1, key='k')), 't': NOW, 'ip': '10.0.0.2'}
ns['NODES']['n1'] = {'beat': ns['node_clean'](dict(beat('Z440', '2.15.0'), v=1, key='k')), 't': NOW, 'ip': '10.0.0.3'}
ns['NODES']['n2'] = {'beat': ns['node_clean'](dict(beat('AM5', '2.16.0', work=[], work_also=[], work_services=['an MCP server x2']), v=1, key='k')), 't': NOW, 'ip': '10.0.0.4'}
ns['nodes_saved'] = lambda: {k: {'approved': True} for k in ('n1', 'n2', 'n3')}
ns['node_is_phone'] = lambda nid: False
ns['node_label'] = lambda nid: {'n1': 'Z440 Cortex (Neuron 2.15)', 'n2': 'AM5', 'n3': 'MSI GE76'}[nid]
ST = ns['st_compact'](); XS = ns['phone_xstatus']()
hubc = ST['pcs'][0]
ok('the hub sends 9 hub jobs to the Neurons, each with a step and minutes', len(hubc['jobs']) == 9 and all(j['mins'] is not None for j in hubc['jobs']), [(j['kind'], j['name'], j['mins']) for j in hubc['jobs']])

from playwright.sync_api import sync_playwright
# -- the Neuron window, Cluster tab
m.HUB.update(state='linked', name='HUB-PC', addr='10.0.0.1:8191', cluster_at=time.time(), last_ok=time.time(),
             cluster={'at': time.strftime('%H:%M:%S'), 'hub': {'name': 'HUB-PC', 'cpu': 31, 'gpus': []}, 'queue': {'jobs': [], 'left': 0}, 'pictures': {}, 'nodes': [], 'status': ST})
with contextlib.redirect_stdout(io.StringIO()): STATE = json.dumps(m.state())
class Hd(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **k): super().__init__(*a, directory=NN, **k)
    def log_message(self, *a): pass
    def do_GET(self):
        if self.path.startswith('/api/state'):
            body = STATE.encode(); self.send_response(200); self.send_header('Content-Type', 'application/json'); self.send_header('Content-Length', str(len(body))); self.end_headers(); self.wfile.write(body); return
        if self.path in ('/', '/index.html'): self.path = '/neuron.html'
        if self.path.startswith(('/api/', '/page/')): self.send_response(404); self.end_headers(); return
        return super().do_GET()
srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Hd); threading.Thread(target=srv.serve_forever, daemon=True).start()
errs = []
with sync_playwright() as p:
    try: br = p.chromium.launch(channel='msedge')
    except Exception: br = p.chromium.launch()
    c = br.new_context(viewport={'width': 1500, 'height': 1250}); pg = c.new_page(); pg.on('pageerror', lambda e: errs.append('neuron: ' + str(e)))
    pg.goto('http://127.0.0.1:%d/' % srv.server_address[1]); pg.wait_for_timeout(1500); pg.evaluate("showTab('cluster')"); pg.wait_for_timeout(700)
    t = pg.inner_text('#clBody')
    ok('Neuron Cluster tab: "Cluster activity" with the totals', 'Cluster activity' in t and re.search(r'2 of 4 PCs working', t) and '14 jobs' in t, t[:300])
    ok('Neuron Cluster tab: the video checker with who started it, its helpers and elapsed time', 'video checker kzm6' in t and 'started by a Claude chat · 2 helper processes · 42 min so far' in t, t[:1500])
    for want in ('Claude chat script feed.py round1b.json', 'Claude chat script msi.py run.ps1', 'script KC-Sync-Z440.bat', 'batch file nightly.bat', 'walls / relief pass plan.json',
                 'Unity build KC Run', 'Blender background job rift.blend h3d_turntable.py', 'copying the KC build to the share kzm6, 4.1 GB'):
        ok('Neuron Cluster tab lists: %s' % want, want in t, t[:2500])
    ok('Neuron Cluster tab: a registered job shows its real %', '62%' in t)
    ok('Neuron Cluster tab: the also line (wait loops, things left running)', 'also running: 2 shell commands started by a Claude chat (wait loop)' in t and 'left running 7 days: node script: js/main.js' in t, t[-900:])
    ok('Neuron Cluster tab: another PC\'s work (sent by its Neuron 2.16) and an older Neuron as before', 'night bake lightmaps' in t and 'Z440 Cortex (Neuron 2.15)' in t and 'Nothing running.' in t, t[-1200:])
    ok('Neuron Cluster tab: always-on programs are not rows', 'localbrain_mcp' not in t and 'cors_serve' not in t and 'Run-Queue' not in t)
    pg.locator('#clBody').screenshot(path=os.path.join(HERE, 'neuron-cluster-activity.png')); c.close()

    # -- the wall panel
    kt = open(os.path.join(HERE, '..', 'kiosk-panel', 't_kiosk_app.py'), encoding='utf-8').read()
    MOCK = re.search(r"MOCK = r'''(.*?)'''", kt, re.S).group(1)
    APP = pathlib.Path(WT) / 'Android' / 'src' / 'assets' / 'app.html'
    tmp = pathlib.Path(tempfile.mkdtemp(prefix='lb_actkiosk_')); html = APP.read_text(encoding='utf-8'); i = html.index('<script>')
    (tmp / 'app.html').write_text(html[:i] + MOCK + html[i:], encoding='utf-8'); url = (tmp / 'app.html').as_uri()
    FIT = """(() => { const pcs = [...document.querySelectorAll('#dPcs > .pc:not(.drv):not(.use):not(.sav)')], side = document.getElementById('dSide');
      return {scroll: document.scrollingElement.scrollHeight - innerHeight, wscroll: document.scrollingElement.scrollWidth - innerWidth,
        over: pcs.filter(e => e.scrollHeight > e.clientHeight + 1 || e.scrollWidth > e.clientWidth + 1).length, f: parseFloat(getComputedStyle(document.getElementById('dash')).fontSize),
        bottom: Math.max(...pcs.map(e => e.getBoundingClientRect().bottom), side.getBoundingClientRect().bottom) - innerHeight, rows: pcs.map(e => e.querySelectorAll('.job').length),
        hub: pcs[0].innerText, ge76: pcs[3].innerText, z440: pcs[1].innerText}; })()"""
    for (wd, hg) in ((1920, 1080), (1280, 800)):
        c = br.new_context(viewport={'width': wd, 'height': hg}); pg = c.new_page(); pg.on('pageerror', lambda e: errs.append('kiosk: ' + str(e)))
        pg.add_init_script('localStorage.setItem("mockXs", %s)' % json.dumps(json.dumps(XS)))
        pg.goto(url + '?kc=1'); pg.wait_for_timeout(2600)
        r = pg.evaluate(FIT); n = '%dx%d' % (wd, hg); hub = r['hub']
        if wd == 1920:
            ok('kiosk hub tile: the video checker with who started it, its helpers and elapsed time', 'video checker kzm6' in hub and 'started by a Claude chat · 2 helper processes · 42 min so far' in hub, hub)
            ok('kiosk hub tile: a chat\'s script, a registered job with its real % and time left', 'Claude chat script feed.py round1b.json' in hub and 'copying the KC build to the share' in hub and '62%' in hub, hub)
            ok('kiosk hub tile: at most 6 rows, the rest named on "+3 more"', r['rows'][0] == 6 and '+3 more:' in hub and 'walls / relief pass' in hub.split('+3 more:')[1], (r['rows'], hub[-500:]))
            ok('kiosk hub tile: the also line', 'also: 2 shell commands started by a Claude chat (wait loop)' in hub, hub[-400:])
            ok('kiosk hub tile: always-on programs are not shown as work', 'localbrain_mcp' not in hub and 'cors_serve' not in hub)
            ok('kiosk: another PC\'s tile lists its own work (Neuron 2.16)', 'Claude chat script msi.py run.ps1' in r['ge76'] and 'night bake lightmaps' in r['ge76'] and 'Unity build' in r['ge76'], r['ge76'])
            ok('kiosk: a PC on an older Neuron shows idle as before', 'idle' in r['z440'], r['z440'])
        ok('kiosk %s: still one screen, no scrolling, no tile overflowing (text %.1f px)' % (n, r['f']), r['scroll'] <= 0 and r['wscroll'] <= 0 and r['over'] == 0 and r['bottom'] <= 1, r)
        pg.screenshot(path=os.path.join(HERE, 'kiosk-activity-%s.png' % n)); c.close()
    br.close()
srv.shutdown()
ok('no script errors on either page', not errs, errs)
print('\n%d passed, %d failed' % (sum(R), len(R) - sum(R)))
sys.exit(0 if all(R) else 1)
