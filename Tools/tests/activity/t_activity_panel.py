# t_activity_panel.py - parts\89zzzzzza_activity.py on the real panel functions (Dec 8 2026): temp folders, a made-up process
# table (LB_ACT_TEST: the scan reads <ROOT>\act-test-procs.json instead of this PC), fake heartbeats. Never touches the install.
#   the hub's Status jobs now hold: a chat's script with who started it and how long, its helpers folded in, a registered job,
#   the panel's own background work, a runner lane that is no PC's own; wait loops / things left running on the "also" line;
#   always-on programs on their own line; the queue's helpers hidden while the queue's own row is shown;
#   a Neuron's heartbeat 'work' (2.16.0) drawn as jobs, an older Neuron unchanged; heartbeat cleaning; the compact view for the
#   Neurons, the text for the runner / MCP, the wall panel's copy; the update gate waits for hub work (as a hold: no drain),
#   not for old / queue-owned / weak work, not when switched off or skipped for this update.
# Run: python Tools\tests\activity\t_activity_panel.py
import json, os, subprocess, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'stack-fixes'))
os.environ['LB_ACT_TEST'] = '1'
os.environ.pop('LB_ACTIVITY_DIR', None)
from lbtest import load
R = []
def ok(name, cond, extra=''): R.append(bool(cond)); print(('PASS ' if cond else 'FAIL ') + name + (('  ' + str(extra)[:900]) if extra and not cond else ''))
ns = load(); root = ns['_ROOT']
ns['DEMO'] = False
ns['port_open'] = lambda port: False
ns['queue_now'] = lambda: None
CFG, ACT, NODES = ns['CFG'], ns['ACT'], ns['NODES']
A = ns['act_mod']()
ok('the part found Tools\\activity.py', A is not None and hasattr(A, 'view'))
ok('the registry folder is inside this install (the temp root here)', os.path.normcase(ns['ACT_DIR']) == os.path.normcase(os.path.join(root, 'Activity')), ns['ACT_DIR'])
ok('settings have their defaults', CFG.get('activity_scan') is True and CFG.get('update_wait_activity') is True and CFG.get('update_wait_activity_max_h') == 2 and CFG.get('activity_old_h') == 12)

NOW = time.time(); H = 3600.0; ME = os.getpid()
sleeper = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)'], creationflags=0x08000000 if os.name == 'nt' else 0)
def P(pid, ppid, name, cmd='', age=600): return {'pid': pid, 'ppid': ppid, 'name': name, 'cmd': cmd, 'since': NOW - age}
BASH = 'bash.exe -c "source /c/x/snapshot.sh && eval \''
PROCS = [
    P(4, 0, 'System', age=9e5), P(100, 4, 'svchost.exe', age=9e5), P(200, 4, 'explorer.exe', age=9e5),
    P(ME, 200, 'pythonw.exe', r'pythonw.exe C:\Install\Panel\panel.py', 30 * H),
    P(300, 200, 'claude.exe', '', 5 * H),
    P(320, 300, 'python.exe', r'python.exe Tools\Unity\KCVideo\kc_video_check.py "D:\clips\kzm6"', 2520),
    P(321, 320, 'ffmpeg.exe', r'ffmpeg.exe -i a.mp4 clip_03.mp4', 20), P(322, 320, 'agy.EXE', 'agy.EXE --print x', 15),
    P(331, 300, 'python.exe', r'python.exe -u feed.py round1b.json', 2700),
    P(350, 300, 'bash.exe', BASH + "until [ -f x ]; do sleep 30; done'\"", 3000),
    P(501, 200, 'powershell.exe', r'powershell -File C:\Install\Tools\Run-Queue.ps1 -Watch', 50 * H),
    P(502, 501, 'python.exe', r'python.exe C:\Install\Tools\relief_run.py walls townhall plan.json', 200),
    P(600, 300, 'python.exe', r'python.exe C:\Install\Tools\localbrain_mcp.py', 5 * H),
    P(606, 4444, 'python.exe', r'python C:\Temp\scratch\cors_serve.py 8777', 70 * H),
    P(640, 100, 'cmd.exe', r'cmd.exe /c "C:\Install\Tools\Archive\nightly.bat"', 400),
    P(641, 640, 'Robocopy.exe', '', 395),
    P(645, 200, 'cmd.exe', r'cmd.exe /c "C:\Install\Merge-Popup-Fix.bat"', 300), P(646, 645, 'python.exe', r'python.exe C:\Install\Tools\smoke.py Panel --quick', 200),
    P(660, 200, 'node.exe', r'node.exe C:\apps\thing\js\main.js', 190 * H),
    P(670, 200, 'Unity.exe', r'Unity.exe -projectPath D:\Unity\KC', 2 * H),
    P(sleeper.pid, 300, 'python.exe', 'python.exe -c "import time; time.sleep(120)"', 900),
]
json.dump(PROCS, open(os.path.join(root, 'act-test-procs.json'), 'w'))
rid = A.start('night render', kind='render', by='render chat', detail='all scenes', pid=sleeper.pid, progress=30, dir=ns['ACT_DIR'])
e = json.load(open(os.path.join(ns['ACT_DIR'], rid + '.json'))); e['started'] = NOW - 900; json.dump(e, open(os.path.join(ns['ACT_DIR'], rid + '.json'), 'w'))
ns['act_scan_once']()
def fresh():
    ACT['view'] = None; ns['_ST']['data'] = None

# ---------------------------------------------------------------- the hub
hub = ns['st_hub'](); jobs = hub['jobs']
def find(kind, name=None): return next((j for j in jobs if j['kind'] == kind and (name is None or j['name'] == name)), None)
vc = find('video checker')
ok('hub: the video checker is a job, named by the folder it checks', vc and vc['name'] == 'kzm6', [(j['kind'], j['name']) for j in jobs])
ok('hub: with who started it and its helpers, as the step every view draws', vc and vc['step'] == 'started by a Claude chat · 2 helper processes' and vc['by'] == 'a Claude chat', vc)
ok('hub: with its elapsed time (42 min)', vc and abs(vc['mins'] - 42.0) < 0.2 and vc['pct'] is None and vc['source'] == 'activity', vc)
fd = find('Claude chat script')
ok('hub: a chat\'s script shows with its arguments and elapsed time', fd and fd['name'] == 'feed.py round1b.json' and abs(fd['mins'] - 45.0) < 0.2, fd)
rg = find('night render')
ok('hub: a registered job wins over the scan (name, who, progress as a real %)', rg and rg['name'] == 'all scenes' and rg['step'].startswith('started by render chat') and rg['pct'] == 30 and rg['est'] is False and rg['reg'], rg)
ok('hub: ... with time left worked out from its progress', rg and rg['left_min'] is not None and 30 < rg['left_min'] < 40, rg)
st = find('batch file', 'nightly.bat')
ok('hub: a scheduled task\'s .bat', st and st['name'] == 'nightly.bat' and 'a scheduled task' in st['step'], st)
wp = find('walls / relief pass')
ok('hub: the queue\'s walls pass shows while the queue has no row of its own', wp and 'the asset queue' in wp['step'], wp)
ok('hub: the panel itself, MCP servers, left-behind servers, the queue watcher are not jobs', not any(w in json.dumps(jobs) for w in ('panel.py', 'localbrain_mcp', 'cors_serve', 'Run-Queue')), jobs)
ok('hub: always-on programs on their own line', 'an MCP server' in hub['services'] and 'the asset queue' in hub['services'] and 'Local-Brain' in hub['services'] and 'a small web server' in hub['services'], hub['services'])
ok('hub: a wait loop, an open editor, a thing left running for days: "also", not jobs', len(hub['also']) == 3 and any('1 shell command started by a Claude chat (wait loop)' == x for x in hub['also'])
   and 'Unity editor open: KC' in hub['also'] and any(x.startswith('left running 7 days: node script: js/main.js') for x in hub['also']), hub['also'])
n0 = len(jobs)
ns['queue_now'] = lambda: {'name': 'crate_01', 'step': 'shape', 'since': NOW - 60}; fresh()
j2 = ns['st_hub']()['jobs']
ok('hub: while the queue\'s own row shows, its helper is not listed twice', any(j['source'] == 'queue' for j in j2) and not any(j['kind'] == 'walls / relief pass' for j in j2), [(j['kind'], j['source']) for j in j2])
ns['queue_now'] = lambda: None; fresh()

# the panel's own background work + runner lanes
ns['BK']['running'] = True; ns['BK']['step'] = 'zipping Panel'
with ns['RUNNER_LOCK']:
    ns['RUNNER_LANES']['free'] = {'busy': 'bodega-liquor1 (node_run)', 'since': NOW - 120, 'last': '', 'jobs': {}}
    ns['RUNNER_LANES']['pc:DESKTOP-OTHER'] = {'busy': 'vc-t18 (node_run)', 'since': NOW - 60, 'last': '', 'jobs': {}}
fresh(); jobs = ns['st_hub']()['jobs']
bk = find('Local-Brain', 'a backup (zipping Panel)')
ok('hub: a backup running inside the panel is a job now', bk and bk['source'] == 'panel', [(j['kind'], j['name']) for j in jobs])
rl = find('runner task', 'bodega-liquor1 (node_run)')
ok('hub: a runner task on a lane that is no PC\'s own shows on the hub, with its time', rl and 'lane free' in rl['step'] and abs(rl['mins'] - 2.0) < 0.2, rl)
ok('hub: a runner lane of another PC is not put on the hub (it shows on that PC)', not find('runner task', 'vc-t18 (node_run)'))
ok('hub: runner lanes are not repeated as panel jobs', not any(j['kind'] == 'Local-Brain' and j['name'].startswith('runner ') for j in jobs))
ns['BK']['running'] = False
with ns['RUNNER_LOCK']: ns['RUNNER_LANES'].pop('free'); ns['RUNNER_LANES'].pop('pc:DESKTOP-OTHER')
with ns['act_running']('rebuilding the search index', 'index', 'Archive') as ar:
    fresh(); jobs = ns['st_hub']()['jobs']; m = find('rebuilding the search index')
    ok('a panel thread that registers in memory is a job, started by Local-Brain', m and m['name'] == 'Archive' and m['step'] == 'started by Local-Brain', m)
    ok('... and every restart waits for it (busy_jobs)', 'Local-Brain: rebuilding the search index' in ns['busy_jobs'](), ns['busy_jobs']())
    ok('... once: it is not also listed as a panel job or a gate hold', not find('Local-Brain', 'Local-Brain: rebuilding the search index') and not any('search index' in x for x in ns['act_gate_holds']()))
with ns['act_running']('reviewing an asset with Claude', 'review', 'crate_01', busy=False):
    fresh(); jobs = ns['st_hub']()['jobs']
    ok('busy=False: shown, but a restart does not wait for it', find('reviewing an asset with Claude') and not any('reviewing' in b for b in ns['busy_jobs']()))
fresh(); jobs = ns['st_hub']()['jobs']
ok('in-memory entries go when their work ends', not find('rebuilding the search index') and not find('reviewing an asset with Claude') and len(jobs) == n0, len(jobs))
ok('the asset review is wrapped so it registers', ns['claude_review_one'].__code__.co_filename.endswith('89zzzzzza_activity.py'))

# ---------------------------------------------------------------- Neurons: 2.16.0 sends 'work', older ones do not
def beat(name, ver, **kw):
    return dict({'name': name, 'id': name, 'neuron': ver, 'hw': {'cpu': 20, 'cpu_temp': 55, 'on_battery': False, 'ram_total': 32, 'ram_used': 8, 'gpus': []}, 'roles': [], 'pic': None, 'actions': []}, **kw)
work = [{'label': 'Claude chat script', 'detail': 'msi.py vc-t18 run.ps1 1500', 'by': 'a Claude chat', 'since': NOW - 300, 'pid': 77, 'n': 1, 'source': 'scan', 'progress': None},
        {'label': 'night bake', 'detail': 'lightmaps', 'by': 'bake chat', 'since': NOW - 1200, 'pid': 78, 'n': 0, 'source': 'registry', 'progress': 50}]
raw = beat('DESKTOP-NEW', '2.16.0', work=work + [{'label': 'x' * 300, 'detail': 5, 'by': None, 'since': 'bad', 'n': 'bad'}, 'junk'], work_also=['2 shell commands started by a Claude chat (wait loop)', 7],
           work_services=['an MCP server x3'], apps=[{'name': 'Unity.exe', 'kind': 'Unity build', 'detail': 'KC', 'since': NOW - 100, 'pid': 5}])
clean = ns['node_clean'](dict(raw, v=1, key='k'))
ok('heartbeat cleaning keeps work / work_also / work_services, trimmed and typed', isinstance(clean, dict) and len(clean['work']) == 3 and clean['work'][0]['label'] == 'Claude chat script'
   and len(clean['work'][2]['label']) == 60 and clean['work'][2]['n'] == 0 and clean['work'][2]['since'] is None and clean['work_also'][1] == '7' and clean['work_services'] == ['an MCP server x3'], clean.get('work') if isinstance(clean, dict) else clean)
old_clean = ns['node_clean'](dict(beat('DESKTOP-OLD', '2.15.0'), v=1, key='k'))
ok('an older Neuron\'s heartbeat gets no work fields', isinstance(old_clean, dict) and 'work' not in old_clean)
NODES['new'] = {'beat': dict(clean, work=clean['work'][:2]), 't': NOW, 'ip': '10.0.0.2'}
NODES['old'] = {'beat': old_clean, 't': NOW, 'ip': '10.0.0.3'}
ns['nodes_saved'] = lambda: {k: {'approved': True} for k in ('new', 'old')}
ns['node_is_phone'] = lambda nid: False
ns['node_label'] = lambda nid: {'new': 'MSI GE76', 'old': 'Shop laptop'}[nid]
fresh(); s = ns['_st_build'](); by = {p['id']: p for p in s['pcs']}
nj = {j['kind']: j for j in by['new']['jobs']}
ok('Neuron 2.16: its work shows as jobs with who started them and elapsed time', nj.get('Claude chat script', {}).get('name') == 'msi.py vc-t18 run.ps1 1500' and nj['Claude chat script']['step'] == 'started by a Claude chat · 1 helper process'
   and abs(nj['Claude chat script']['mins'] - 5.0) < 0.2, by['new']['jobs'])
ok('Neuron 2.16: a registered job with its progress; the watched apps still there', nj.get('night bake', {}).get('pct') == 50 and 'Unity build' in nj, by['new']['jobs'])
ok('Neuron 2.16: also / always-on lines come through', by['new']['also'] == ['2 shell commands started by a Claude chat (wait loop)', '7'] and by['new']['services'] == ['an MCP server x3'])
ok('an older Neuron is drawn as before: no jobs, no also, no error', by['old']['online'] and by['old']['jobs'] == [] and 'also' not in by['old'] and not by['old'].get('error'), by['old'])
ok('the totals count the new jobs', s['jobs'] == len(by['hub']['jobs']) + 3 and s['working'] == 2, (s['jobs'], s['working']))
NODES['new']['t'] = NOW - 3600; fresh()
ok('an offline Neuron shows no work', [p for p in ns['_st_build']()['pcs'] if p['id'] == 'new'][0]['jobs'] == [])
NODES['new']['t'] = time.time(); fresh()

# ---------------------------------------------------------------- what the other views get
c = ns['st_compact'](); ch = c['pcs'][0]
ok('compact view (every Neuron\'s Cluster tab): the jobs with step and minutes, the also line', any(j['kind'] == 'video checker' and j['step'].startswith('started by a Claude chat') and j['mins'] for j in ch['jobs']) and len(ch['also']) == 3 and ch['more'] == 0, ch)
t = ns['st_text']()
ok('text for the runner / MCP: who started it, the also lines, the always-on line', 'video checker: kzm6' in t and 'started by a Claude chat' in t and 'also running (not counted as work): 1 shell command' in t and 'always on: ' in t, t)
x = ns['phone_xstatus'](); xh = x['pcs'][0]
ok('wall panel / phone copy (xstatus): jobs, also and services come through', any(j['kind'] == 'video checker' for j in xh['jobs']) and len(xh['also']) == 3 and 'an MCP server' in xh['services'], xh.get('also'))
a = ns['act_state']()
ok('GET /api/x/activity: jobs, also, services, what the gate waits for, the settings', len(a['jobs']) >= 5 and a['also'] and a['services'] and a['gate_waits_for'] and a['settings']['activity_scan_s'] == 15 and not a['error'], a)

# ---------------------------------------------------------------- the update gate
g = ns['act_gate_holds']()
ok('gate: waits for the chat\'s scripts and the registered job, says who and since when', any(x.startswith('hub work: video checker: kzm6 (started by a Claude chat, since ') for x in g) and any('night render' in x for x in g)
   and any('feed.py' in x for x in g) and any('nightly.bat' in x for x in g), g)
ok('gate: not for the queue\'s own work (it carries over), wait loops, open editors, things left running, always-on programs',
   not any(w in ' '.join(g) for w in ('relief', 'wait loop', 'Unity', 'main.js', 'mcp', 'MCP', 'cors', 'panel.py')), g)
own, holds = ns['ug_blockers']()
ok('gate: never for the scripts of the update itself (a Merge-*.bat and the smoke test under it), though the Status page shows them',
   not any('Merge-' in x or 'smoke' in x for x in g) and any(j['kind'] == 'batch file' and j['name'] == 'Merge-Popup-Fix.bat' for j in hub['jobs']), g)
ok('gate: they are holds (so it never drains for them), not own jobs', all(x in holds for x in g) and not any(x.startswith('hub work') for x in own), (own, holds))
ns['UG']['pending'] = {'kind': 'restart', 'what': 'Restart', 'since': 123.0, 'at': '12:00'}
ns['ug_tick']()
ok('gate: a waiting update names the hub work and does not drain', ns['UG']['state'] == 'waiting' and any(x.startswith('hub work: ') for x in ns['UG']['waiting_for']) and ns['UG']['drain'] is False, (ns['UG']['state'], ns['UG']['waiting_for'], ns['UG']['drain']))
ok('gate state for the page: waiting_for and the settings', any(x.startswith('hub work: ') for x in ns['ug_state']()['waiting_for']) and ns['ug_state']()['settings']['update_wait_activity'] is True)
ns['is_owner'] = lambda *a, **k: True
r = ns['ug_api'](None, {'action': 'skipwork'})
own, holds = ns['ug_blockers']()
ok('gate: "Don\'t wait for hub work" drops them for the update that is waiting', 'no longer waits' in r.get('message', '') and not any(x.startswith('hub work') for x in holds), (r.get('message'), holds))
ns['UG']['pending'] = {'kind': 'restart', 'what': 'Restart', 'since': 456.0, 'at': '12:05'}
ok('gate: ... but the next update waits again', any(x.startswith('hub work') for x in ns['ug_blockers']()[1]))
ns['UG']['pending'] = None; ns['UG']['state'] = 'idle'; ns['UG']['waiting_for'] = []
CFG['update_wait_activity_max_h'] = 0.5; fresh()
g2 = ns['act_gate_holds']()
ok('gate: unregistered work older than update_wait_activity_max_h no longer counts (40 min old, limit 30)', not any(w in ' '.join(g2) for w in ('video checker', 'feed.py')) and any('night render' in x for x in g2) and any('nightly.bat' in x for x in g2), g2)
CFG['update_wait_activity_max_h'] = 0.1
ok('gate: ... but a registered job holds however old it is (15 min old, limit 6): somebody said it is a job (review fix 7)', any('night render' in x for x in ns['act_gate_holds']()), ns['act_gate_holds']())
CFG['update_wait_activity_max_h'] = 2
CFG['update_wait_activity'] = False
ok('gate: switched off (update_wait_activity) it waits for none of them', ns['act_gate_holds']() == [] and not any(x.startswith('hub work') for x in ns['ug_blockers']()[1]))
r = ns['ug_api'](None, {'action': 'set', 'update_wait_activity': True, 'update_wait_activity_max_h': 6})
ok('gate: the setting is changed through the gate\'s own "set"', CFG['update_wait_activity'] is True and CFG['update_wait_activity_max_h'] == 6.0 and r['settings']['update_wait_activity_max_h'] == 6.0, r.get('settings'))
CFG['update_wait_activity_max_h'] = 2

# ---------------------------------------------------------------- review (Dec 8): the hub side of the review findings
# 7. the gate's rule: registered work + unregistered work younger than 2 h; watchers never
EXTRA = [P(680, 300, 'python.exe', r'python.exe C:\Install\Tools\popup_spy.py 14400', 2400), P(681, 300, 'python.exe', r'python.exe D:\x\gpu_monitor.py', 600),
         P(690, 300, 'python.exe', r'python.exe D:\x\long_bake.py', 3 * H), P(691, 300, 'python.exe', r'python.exe D:\x\fresh_bake.py', 1.5 * H)]
json.dump(PROCS + EXTRA, open(os.path.join(root, 'act-test-procs.json'), 'w')); ns['act_scan_once'](); fresh()
ok('review 7: the default limit for unregistered work is 2 hours', CFG['update_wait_activity_max_h'] == 2 and ns['ug_state']()['settings']['update_wait_activity_max_h'] == 2)
g7 = ns['act_gate_holds'](); hub7 = ns['st_hub']()
ok('review 7: the gate waits for unregistered work 1.5 h old, not for 3 h old', any('fresh_bake.py' in x for x in g7) and not any('long_bake.py' in x for x in g7), g7)
ok('review 7: ... the 3 h old script is still a job on the Status view (only the gate stops counting it)', any(j['name'] == 'long_bake.py' for j in hub7['jobs']), [j['name'] for j in hub7['jobs']])
ok('review 7: watchers and monitors (popup_spy, *monitor*) never hold an update', not any(w in ' '.join(g7) for w in ('popup_spy', 'gpu_monitor')), g7)
ok('review 7: ... they are on the "also" line, not among the jobs', any('popup_spy.py' in x and x.startswith('watching in the background') for x in hub7['also']) and any('gpu_monitor.py' in x for x in hub7['also'])
   and not any('popup_spy' in j['name'] or 'gpu_monitor' in j['name'] for j in hub7['jobs']), hub7['also'])
e = json.load(open(os.path.join(ns['ACT_DIR'], rid + '.json'))); e['started'] = NOW - 30 * H; json.dump(e, open(os.path.join(ns['ACT_DIR'], rid + '.json'), 'w')); fresh()
ok('review 7: a registered job 30 hours old still holds', any('night render' in x for x in ns['act_gate_holds']()), ns['act_gate_holds']())
e['started'] = NOW - 900; json.dump(e, open(os.path.join(ns['ACT_DIR'], rid + '.json'), 'w'))
json.dump(PROCS, open(os.path.join(root, 'act-test-procs.json'), 'w')); ns['act_scan_once'](); fresh()
# 4. broken files in the Activity folder; a fault in the view never stops the gate
for nm, body in (('bad1.json', '{"id": "bad1", "pid": "abc"}'), ('bad2.json', '{"id": "bad2", "pid": %d, "pc": "%s"}' % (ME, A.this_pc())), ('bad3.json', '[1'), ('bad4.json', '{"name": "no id", "pid": 0, "started": NaN}')):
    open(os.path.join(ns['ACT_DIR'], nm), 'w').write(body)
fresh(); h4 = ns['st_hub'](); g4 = ns['act_gate_holds']()
ok('review 4: broken files in the Activity folder: the hub still shows its work', any(j['kind'] == 'night render' for j in h4['jobs']) and any(j['kind'] == 'video checker' for j in h4['jobs']), [j['kind'] for j in h4['jobs']])
ok('review 4: ... and the gate still waits for it (it does not open because one file is bad)', any('night render' in x for x in g4) and any('video checker' in x for x in g4), g4)
for nm in ('bad1.json', 'bad2.json', 'bad3.json', 'bad4.json'):
    try: os.remove(os.path.join(ns['ACT_DIR'], nm))
    except OSError: pass
real_holds = ns['act_gate_holds']; logged = []; real_plog = ns['plog']
def bad_holds(): raise KeyError('name')
ns['act_gate_holds'] = bad_holds; ns['plog'] = lambda m: (logged.append(m), real_plog(m))[1]
try:
    try: own4, holds4 = ns['ug_blockers'](); ns['ug_blockers'](); ns['ug_tick'](); err4 = ''
    except Exception as ex: own4, holds4, err4 = [], [], repr(ex)
finally: ns['act_gate_holds'] = real_holds; ns['plog'] = real_plog
ok('review 4: a fault while listing hub work does not stop the gate (ug_blockers, ug_tick go on)', not err4 and isinstance(holds4, list) and not any(x.startswith('hub work') for x in holds4), err4)
ok('review 4: ... and it is logged once, not every 5 seconds', len([m for m in logged if 'hub work could not be listed' in m]) == 1, logged)
ok('review 4: when it works again the wait is back', any(x.startswith('hub work') for x in ns['ug_blockers']()[1]) and ns['UG'].get('act_err') == '')
# 3. a failed command-line query is on /api/x/activity and in the log (once)
ACT['state'].update(err='TimeoutExpired: timed out', retry_at=time.time() + 45); st3 = ns['act_state']()
ok('review 3: /api/x/activity says that the scan could not read command lines and when it tries again', st3.get('scan_error') == 'TimeoutExpired: timed out' and 30 <= st3.get('scan_retry_in_s', 0) <= 45, {k: st3.get(k) for k in ('scan_error', 'scan_retry_in_s')})
logged = []; ns['plog'] = lambda m: logged.append(m)
ns['act_say_once']('reading command lines', ACT['state']['err']); ns['act_say_once']('reading command lines', ACT['state']['err']); ns['act_say_once']('reading command lines', '')
ns['plog'] = real_plog; ACT['state'].update(err='', retry_at=0)
ok('review 3: ... and the panel log gets it once', len(logged) == 1 and 'timed out' in logged[0], logged)
# 8. heartbeat numbers: NaN / Infinity, and the Neuron's own elapsed seconds against clock skew
w8 = [{'label': 'nan job', 'detail': 'd', 'by': 'x', 'since': float('nan'), 'secs': float('inf'), 'n': float('nan'), 'source': 'scan', 'progress': float('inf')},
      {'label': 'ahead', 'detail': 'clock 2 h ahead', 'by': 'x', 'since': NOW + 7200 - 600, 'secs': 600, 'n': 0, 'source': 'scan', 'progress': None},
      {'label': 'behind', 'detail': 'clock 2 h behind', 'by': 'x', 'since': NOW - 7200 - 600, 'secs': 600, 'n': 0, 'source': 'scan', 'progress': None},
      {'label': 'no secs', 'detail': 'older 2.16 heartbeat, clock ahead', 'by': 'x', 'since': NOW + 7200, 'n': 0, 'source': 'scan', 'progress': None},
      {'label': 'neg', 'detail': 'negative', 'by': 'x', 'since': NOW, 'secs': -50, 'n': -3, 'source': 'scan', 'progress': None}]
c8 = ns['node_clean'](dict(beat('DESKTOP-SKEW', '2.16.0', work=w8), v=1, key='k'))
ok('review 8: NaN and Infinity in a heartbeat become "no number", never a number on a tile', isinstance(c8, dict) and c8['work'][0]['since'] is None and c8['work'][0]['secs'] is None and c8['work'][0]['n'] == 0 and c8['work'][0]['progress'] is None
   and 'NaN' not in json.dumps(c8['work']) and 'Infinity' not in json.dumps(c8['work']) and c8['work'][4]['secs'] == 0 and c8['work'][4]['n'] == 0, c8.get('work') if isinstance(c8, dict) else c8)
NODES['skew'] = {'beat': c8, 't': time.time(), 'ip': '10.0.0.4'}
ns['nodes_saved'] = lambda: {k: {'approved': True} for k in ('new', 'old', 'skew')}
lab0 = ns['node_label']; ns['node_label'] = lambda nid: 'Skewed PC' if nid == 'skew' else lab0(nid)
fresh(); j8 = {j['kind']: j for j in [p for p in ns['_st_build']()['pcs'] if p['id'] == 'skew'][0]['jobs']}
ok('review 8: elapsed time is the Neuron\'s own count (secs), whatever its clock says: 10 min with the clock 2 h ahead or behind',
   abs(j8['ahead']['mins'] - 10) < 0.3 and abs(j8['behind']['mins'] - 10) < 0.3, {k: v.get('mins') for k, v in j8.items()})
ok('review 8: an older heartbeat with only "since" in the future shows 0 minutes, not a negative time', 0 <= j8['no secs']['mins'] < 0.3 and all((v.get('mins') or 0) >= 0 for v in j8.values()), {k: v.get('mins') for k, v in j8.items()})
NODES.pop('skew', None); ns['nodes_saved'] = lambda: {k: {'approved': True} for k in ('new', 'old')}; ns['node_label'] = lab0; fresh()

# ---------------------------------------------------------------- it cleans up after itself / copes when things are missing
sleeper.kill(); sleeper.wait(); fresh()
jobs = ns['st_hub']()['jobs']
ok('a registered job whose process died is gone from the view and its file is deleted', not find('night render') and os.listdir(ns['ACT_DIR']) == [], os.listdir(ns['ACT_DIR']))
CFG['activity_ignore'] = [r'feed\.py', '(((bad regex']; fresh()
h2 = ns['st_hub']()
ok('activity_ignore moves a program to the always-on line; a broken pattern is skipped', not any(j['name'].startswith('feed.py') for j in h2['jobs']) and 'feed.py' in h2['services'], h2['services'])
CFG['activity_ignore'] = []
ACT['at'] = time.time() - 600; fresh()
ok('a scan that stopped answering is not shown as if it were now', not any(j['source'] == 'activity' for j in ns['st_hub']()['jobs']))
ACT['mod'] = None; ACT['tried'] = True; fresh()
h3 = ns['st_hub']()
ok('without Tools\\activity.py the Status view still works (nothing added)', isinstance(h3['jobs'], list) and h3.get('also') == [] and ns['act_gate_holds']() == [])

print('\n%d passed, %d failed' % (sum(R), len(R) - sum(R)))
sys.exit(0 if all(R) else 1)
