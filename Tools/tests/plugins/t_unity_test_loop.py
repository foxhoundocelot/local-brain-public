# t_unity_test_loop.py - the Game test loop (Panel\plugins\unity-test-loop) with a fake api, a fake task runner (a thread that
# answers Claude-Tasks\in jobs), a fake Callosum board script and a fake filmed run. No panel, no PCs, no games, no network.
import os, sys, json, time, tempfile, threading, shutil
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from fakeapi import load_plugin, Checker
check = Checker()
PLUG = os.path.join(HERE, '..', '..', '..', 'Panel', 'plugins', 'unity-test-loop')

root = tempfile.mkdtemp(prefix='utl_')
for d in ('Panel', 'Tools', 'Claude-Tasks/in', 'Claude-Tasks/out', 'Plugins/my-games/test-profiles', 'share'): os.makedirs(os.path.join(root, d), exist_ok=True)

# fake Callosum: 'claim' is refused the first time while "other-chat" holds the part, then works; everything is written to a log
open(os.path.join(root, 'Tools', 'callosum.py'), 'w').write(r'''
import sys, os
log = os.path.join(os.path.dirname(__file__), 'board.log'); open(log, 'a').write(' '.join(sys.argv[1:]) + '\n')
flag = os.path.join(os.path.dirname(__file__), 'taken')
if sys.argv[1] == 'claim' and os.path.exists(flag):
    os.remove(flag); print('TAKEN pc9:unity: other-chat holds it (a build) until 05:30'); print('Nothing claimed.'); sys.exit(2)
print('ok')
''')
open(os.path.join(root, 'Tools', 'taken'), 'w').write('1')

# fake filmed run the "game" leaves on the share
RUNS = os.path.join(root, 'share')
def make_results(folder):
    os.makedirs(os.path.join(folder, 'video', 'frames'), exist_ok=True)
    open(os.path.join(folder, 'selftest_result.txt'), 'w').write('PASS  start civilians  - 6 ok\nFAIL  gate opens  - stuck at 40%\nPASS  victory screen\nRESULT: FAIL - 1 of 3 failed\n')
    open(os.path.join(folder, 'perf_log.csv'), 'w').write('time_s,fps,avg_ms\n' + ''.join('%d,%d,16\n' % (t, 50 - (t % 7)) for t in range(0, 60, 2)))
    open(os.path.join(folder, 'video', 'frames.csv'), 'w').write('frame,real,game,worst_dt,drawn,px,py,pz,ground,scene\n' + ''.join('%d,%.1f,0,0.02,1,1,2,3,0,Skirmish\n' % (i, i * 0.1) for i in range(1, 1200)))
    for i in (987, 988): open(os.path.join(folder, 'video', 'frames', 'f_%06d.jpg' % i), 'wb').write(b'\xff\xd8jpg')
    open(os.path.join(folder, 'video', 'bug_report.md'), 'w').write('# Bug report\n## Found by the local checks\n| Run time | Log | What | Note |\n|---|---|---|---|\n| 0:12.0 | 12.0 | hitch 0.9 s | loading |\n'
                                                                  '## Seen by Gemini\n| Run time | Log | Where | What | How sure | Seen in | Clip |\n|---|---|---|---|---|---|---|\n| 1:35.0 | 98.8 | 2C | dark ruins look like holes | medium | 1 | clips\\clip_003.mp4 |\n')
    open(os.path.join(folder, 'shot_01.jpg'), 'wb').write(b'\xff\xd8jpg')
    open(os.path.join(folder, 'road_walk.csv'), 'w').write('id,type,severity,town,x,z,y,size,what,detail,shot\n1,"road break",3,"Rutherford",1,2,3,4,"Main St","gap 2 m","shot_01.jpg"\n2,"ledge",1,"country",1,2,3,4,"Trail","small","shot_01.jpg"\n')
    open(os.path.join(folder, 'build.log'), 'w').write('ok\nShader error in \'Foliage\': too many lights\n')

JOBS = []
stop_runner = []
def fake_runner():
    d_in, d_out = os.path.join(root, 'Claude-Tasks', 'in'), os.path.join(root, 'Claude-Tasks', 'out')
    polls = {}
    while not stop_runner:
        for f in os.listdir(d_in):
            if not f.endswith('.json'): continue
            p = os.path.join(d_in, f); job = json.load(open(p, encoding='utf-8')); os.remove(p); JOBS.append((f, job))
            name = f[:-5]; code, out = 0, 'STARTED pid 42'
            if '-wait-' in name:
                polls[name.rsplit('-', 1)[0]] = polls.get(name.rsplit('-', 1)[0], 0) + 1
                if polls[name.rsplit('-', 1)[0]] < 2: code, out = 3, 'still playing'
                else: out = 'finished'; make_results(os.path.join(RUNS, name.split('utl-')[1].rsplit('-wait-', 1)[0]))
            json.dump({'ok': code == 0, 'code': code, 'out': out}, open(os.path.join(d_out, f), 'w'))
        time.sleep(0.2)
threading.Thread(target=fake_runner, daemon=True).start()

prof = {'id': 'pong', 'name': 'Pong test', 'game': 'Pong', 'what': 'Pong plays itself.', 'pc': 'PC9', 'holds': ['pc9:unity'], 'minutes': 20,
        'vars': {'exe': "C:\\Games\\Pong's\\Pong.exe", 'out': '{share}\\{run}', 'share': RUNS},
        'inputs': [{'id': 'speed', 'label': 'Speed', 'default': '2'}],
        'steps': [{'id': 'play', 'title': 'Play', 'kind': 'node', 'script': "Start-Process '{exe}' -ArgumentList '-selftest','{out}','{speed}'"},
                  {'id': 'wait', 'title': 'Wait', 'kind': 'node', 'every': 1, 'max_minutes': 1, 'script': 'if (Get-Process Pong) { exit 3 }'},
                  {'id': 'buildcheck', 'title': 'Build log', 'kind': 'hub', 'cmd': ['{python}', '-c', 'print(open(r"{out}\\build.log").read())'], 'fail_if': 'Shader error', 'stop_on_fail': False},
                  {'id': 'risky', 'title': 'Change the real project', 'kind': 'node', 'default': False, 'warn': 'writes into the real project', 'script': 'x'}],
        'results': {'folder': '{out}', 'checks': ['selftest_result.txt'], 'logs': ['build.log']}}
json.dump(prof, open(os.path.join(root, 'Plugins', 'my-games', 'test-profiles', 'pong.json'), 'w'))
open(os.path.join(root, 'Plugins', 'my-games', 'test-profiles', 'broken.json'), 'w').write('{nope')

api, meta, ns = load_plugin(PLUG, cfg={'root': root, 'wait_minutes': 5})
U = api._utl

print('== setup')
check('public api 2 plugin', meta['public'] is True and meta['api'] == 2)
check('routes', all(('GET', '/api/p/unity-test-loop/' + r) in api.routes for r in ('state', 'run', 'file', 'frame')) and ('POST', '/api/p/unity-test-loop/do') in api.routes)
check('runner + agent tools, busy check, tab', 'p_unity-test-loop_run' in api.runner and len(api.agent) == 3 and api.pages[0]['id'] == 'testloop' and api.is_busy() == [])
st = api.call('GET', '/api/p/unity-test-loop/state')
ids = [p['id'] for p in st['profiles']]
check('profiles: two examples + the pack one; a broken file is skipped', sorted(ids) == ['comment-check', 'pong', 'unity-backup', 'unity-compile-check', 'unity-copy-in', 'video-check'], ids)
check('pack profile marked with its pack', next(p for p in st['profiles'] if p['id'] == 'pong')['source'] == 'my-games')
check('risky step off by default and warned', [s for s in next(p for p in st['profiles'] if p['id'] == 'pong')['steps'] if s['id'] == 'risky'][0]['default'] is False)
check('no video checker here: said, not crashed', st['video_check'] is False)
check('ps quoting', U['fill']("'{x}'", {'x': "it's"}, ps=True) == "'it''s'")

print('== bad starts')
for b, why in (({'profile': 'nope'}, 'unknown profile'), ({'profile': 'pong', 'inputs': {'speed': '2; rm -rf'}}, 'unsafe input'), ({'profile': 'pong', 'steps': []}, 'no steps')):
    try: api.call('POST', '/api/p/unity-test-loop/do', dict(b, action='start')); check(why + ' refused', False)
    except ValueError: check(why + ' refused', True)

print('== a run: waits for the board, books, plays, polls, checks, releases')
os.environ.pop('X', None)
import builtins
real_sleep = time.sleep
ns_time = ns['time']
class FastTime:                       # the plug-in waits 60 s between board checks: make that quick in the test
    def __getattr__(self, k): return getattr(ns_time, k)
    def sleep(self, s): real_sleep(min(s, 0.3))
ns['time'] = FastTime()
r = api.call('POST', '/api/p/unity-test-loop/do', {'action': 'start', 'profile': 'pong', 'inputs': {'speed': '3'}})
rid = r['run']
check('busy while running', api.is_busy() == ['game test run %s' % rid])
try: api.call('POST', '/api/p/unity-test-loop/do', {'action': 'start', 'profile': 'pong'}); check('second run on the same PC refused', False)
except ValueError: check('second run on the same PC refused', True)
t0 = time.time()
while rid in U['runs'] and time.time() - t0 < 60: real_sleep(0.3)
R = api.call('GET', '/api/p/unity-test-loop/run', {'id': rid})
board = open(os.path.join(root, 'Tools', 'board.log')).read()
check('finished', R['status'] in ('done', 'failed'), R['status'])
me = 'lb-testloop-' + rid[-11:]
check('waited, left the holder one note, then booked (one board name per run)', board.count('claim %s pc9:unity' % me) == 2 and 'message %s other-chat' % me in board, board)
check('released at the end', 'release %s pc9:unity' % me in board, board)
check('booking kept alive before each step', board.count('extend %s' % me) >= 2, board)
play = [j for f, j in JOBS if '-play-' in f][0]
check('job goes to the profile PC through node_run', play['tool'] == 'node_run' and play['node'] == 'PC9')
check('only poll jobs are shared (a start keeps the PC line)', play['shared'] is False and all(j['shared'] for f, j in JOBS if '-wait-' in f))
check('vars + inputs filled, quote doubled for PowerShell', "Pong''s" in play['script'] and "'3'" in play['script'] and rid in play['script'], play['script'])
check('poll repeated until the game quit', len([f for f, j in JOBS if '-wait-' in f]) == 2)
steps = {s['id']: s for s in R['steps']}
check('steps: play + wait done, risky skipped', steps['play']['state'] == 'done' and steps['wait']['state'] == 'done' and steps['risky']['state'] == 'skipped', steps)
check('shader error flags the build step', steps['buildcheck']['state'] == 'failed' and 'Shader error' in steps['buildcheck']['out'])
rep = R['report']
check('report: checks read', len(rep['checks']) == 3 and len([c for c in rep['checks'] if not c['ok']]) == 1, rep['checks'])
check('report: verdict FAIL', rep['verdict'] == 'FAIL')
check('report: summary line', any('RESULT' in s for s in rep['summary']))
check('report: fps series', len(rep['fps']['series']) == 30)
check('report: road findings by town', rep['findings']['total'] == 2 and rep['findings']['by_town']['Rutherford'][0] == 1, rep['findings'])
check('report: video flags from both tables', len(rep['video']['flags']) == 2 and rep['video']['flags'][1]['log'] == '98.8', rep['video'])
check('report: shader line in build problems', any(b['shader'] for b in rep['buildlog']))
check('report: shots', 'shot_01.jpg' in rep['shots'])

print('== frame finder + files')
fr = api.call('GET', '/api/p/unity-test-loop/frame', {'id': rid, 't': '98.8'})
check('frame at 98.8 s is f_000988', fr['f'].endswith('f_000988.jpg') and fr['scene'] == 'Skirmish', fr)
check('file route serves a result picture', api.call('GET', '/api/p/unity-test-loop/file', {'id': rid, 'f': fr['f']})[0] == 'FILE')
for bad in ('..\\..\\Tools\\callosum.py', '../../../Panel/panel-config.json', 'selftest_result.exe'):
    try: api.call('GET', '/api/p/unity-test-loop/file', {'id': rid, 'f': bad}); check('refused ' + bad, False)
    except PermissionError: check('refused ' + bad, True)
try: api.call('GET', '/api/p/unity-test-loop/frame', {'id': rid, 'dir': '..\\..', 't': '1'}); check('frame dir outside refused', False)
except PermissionError: check('frame dir outside refused', True)
try: api.call('GET', '/api/p/unity-test-loop/run', {'id': '..\\x'}); check('bad run id refused', False)
except ValueError: check('bad run id refused', True)
check('past runs listed', any(x['id'] == rid for x in api.call('GET', '/api/p/unity-test-loop/state')['runs']))

print('== hub-only profile (comment check) and stop')
old, new = os.path.join(root, 'old'), os.path.join(root, 'new'); os.makedirs(old); os.makedirs(new)
open(os.path.join(old, 'a.cs'), 'w').write('int x = 1;\n'); open(os.path.join(new, 'a.cs'), 'w').write('int x = 1;\n// pos.x += push.x;\n')
r = api.call('POST', '/api/p/unity-test-loop/do', {'action': 'start', 'profile': 'comment-check', 'inputs': {'old': old, 'new': new}})
t0 = time.time()
while r['run'] in U['runs'] and time.time() - t0 < 30: real_sleep(0.2)
R2 = U['load_run'](r['run'])
check('comment check finds the hidden line (and books nothing)', R2['steps'][0]['state'] == 'failed' and 'pos.x += push.x' in R2['steps'][0]['out'], R2['steps'][0])
check('no board use for hub-only runs', open(os.path.join(root, 'Tools', 'board.log')).read() == board)

print('== add a game')
r = api.call('POST', '/api/p/unity-test-loop/do', {'action': 'add_game', 'name': 'My RTS', 'pc': 'PC5', 'exe': 'D:\\RTS\\RTS.exe', 'args': '-selftest -kcshots {out} -kcvideo',
                                                    'work': 'D:\\RTS\\tests', 'hub': '\\\\pc5\\tests', 'holds': 'pc5:unity', 'video': True})
p = U['profiles']().get('my-rts')
check('added and saved', p and api.saved >= 1 and p['holds'] == ['pc5:unity'] and p['steps'][2]['default'] is True)
check('its play script keeps {out} for the run', '__OUT__' in p['steps'][0]['script'] and '{exe}' in p['steps'][0]['script'])
try: api.call('POST', '/api/p/unity-test-loop/do', {'action': 'add_game', 'name': 'x', 'pc': 'p', 'exe': 'a"; calc', 'work': 'w', 'hub': 'h'}); check('unsafe add refused', False)
except ValueError: check('unsafe add refused', True)

print('== a restart in the middle of a run')
rf = os.path.join(root, 'Logs', 'test-loop', 'runs', 'pong-1208-010101.json')
json.dump({'id': 'pong-1208-010101', 'status': 'running', 'log': [], 'booked': ['pc9:unity'], 'me': 'lb-testloop-1208-010101', 'steps': [], 'results': root}, open(rf, 'w'))
api2, _, _ = load_plugin(PLUG, cfg={'root': root, 'wait_minutes': 5})
R2 = json.load(open(rf, encoding='utf-8'))
check('a run cut off by a restart is marked and its hold let go', R2['status'] == 'cut off by a restart' and R2['booked'] == []
      and 'release lb-testloop-1208-010101 pc9:unity' in open(os.path.join(root, 'Tools', 'board.log')).read(), R2)

print('== staff job')
j = json.load(open(os.path.join(HERE, '..', '..', '..', 'Panel', 'staff', 'jobs.d', 'unity-test-loop.json'), encoding='utf-8'))
job = j['jobs'][0]
check('job shape + tools exist', job['dept'] == 'quality' and all(t in api.agent or t == 'write_note' for t in job['tools']), job['tools'])
# report lines that end in (ok) / (FAIL), like the KC Bit Lands lands_report.txt
lr = os.path.join(root, 'lands'); os.makedirs(lr, exist_ok=True)
open(os.path.join(lr, 'lands_report.txt'), 'w').write('feud quest: all 6 steps done (ok)\nvoxel menu: 31 buddies (ok)\nlight quest: lantern never lit (FAIL)\nfps 58\n')
ck = ns['parse_checks'](lr, ['lands_report.txt'])
check('(ok)/(FAIL) report lines read', [(c['ok'], c['what']) for c in ck] == [(True, 'feud quest: all 6 steps done'), (True, 'voxel menu: 31 buddies'), (False, 'light quest: lantern never lit')], ck)
stop_runner.append(1)
check.done('t_unity_test_loop')
