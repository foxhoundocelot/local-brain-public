# t_unity_stop.py - Dec 1. Tests Panel/parts/90q_unitystop.py (Stop Unity build) without a real Unity:
#   - command-line words, the stop script's JSON, Callosum release (throw-away board), talk-file release (throw-away
#     talk files), the per-PC report, the Status rows (Stop button data), the /stopbuild chat command - all with stubs;
#   --dell: also runs the real stop script on this PC against dummy processes. They are copies of cmd.exe named
#     LBUnityFake.exe (never Unity.exe, so a real Unity build or editor on this PC can not be hit): two "builds"
#     (-batchmode in the command line, each with a ping child) and one "editor" (no -batchmode, with a ping child).
#     Stop by pid must stop one build + its child only; stop all must stop the other build + child and leave the editor
#     and its child running. Everything left is cleaned up at the end.
import json, os, re, shutil, socket, subprocess, sys, tempfile, threading, time
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
PART = os.path.join(ROOT, 'Panel', 'plugins', 'game-playtest', 'parts', '90q_unitystop.py')
ok = bad = 0
def check(name, cond, extra=''):
    global ok, bad
    if cond: ok += 1; print('  ok   ' + name)
    else: bad += 1; print('  FAIL ' + name + ('  (' + str(extra) + ')' if extra else ''))

import importlib.util
spec = importlib.util.spec_from_file_location('callosum', os.path.join(ROOT, 'Tools', 'callosum.py'))
CBM = importlib.util.module_from_spec(spec); spec.loader.exec_module(CBM)
TMP = tempfile.mkdtemp(prefix='us_')
CB_DIR = os.path.join(TMP, 'Callosum'); CBM.ensure(CB_DIR)
TALK = os.path.join(TMP, 'talk'); os.makedirs(TALK)

class FakeHandler:
    def chat(self, b): return 'passed on'
LOG = []
HUBJOBS = []
G = {'__name__': 'us', 're': re, 'os': os, 'time': time, 'json': json, 'socket': socket, 'threading': threading, 'subprocess': subprocess,
     'J': os.path.join, 'ROOT': TMP, 'DEMO': False, 'WIN': os.name == 'nt', 'plog': LOG.append, 'NODES': {}, 'NODE_LOCK': threading.Lock(),
     'node_online': lambda l: True, 'node_is_phone': lambda n: False, 'node_label': lambda n: n,
     'node_find': lambda w: (_ for _ in ()).throw(RuntimeError('No Neuron called "%s".' % w)),
     'node_run': lambda *a: {'ok': True, 'out': ''}, 'ext_route': lambda *a, **k: None, 'owner_name': lambda: 'the owner',
     'is_owner': lambda: True, '_f_bind': lambda *a: None, 'Handler': FakeHandler, 'CBM': CBM, 'CB_DIR': CB_DIR,
     'cb_pc': lambda pc: {'STORAGE-PC': 'z440'}.get(pc, pc.lower()),
     'st_job': lambda kind, name, model='', card=None, step='', start=None, pct=None, est=False, left_min=None, usual_min=None, source='', extra='':
         {'kind': kind, 'name': str(name or '')[:80], 'source': source},
     'st_hub': lambda: {'id': 'hub', 'jobs': list(HUBJOBS)},
     'st_apps': lambda pc, beat: [{'kind': a['kind'], 'name': (a.get('detail') or a.get('name'))[:80], 'source': 'app'} for a in beat.get('apps') or []],
     '_ST': {'at': 0, 'lock': threading.Lock()}}
exec(compile(open(PART, encoding='utf-8').read(), PART, 'exec'), G)
G['US_TALK_DIR'] = TALK

print('== command-line words')
k = G['us_kind']
check('build with -executeMethod', k(r'"C:\Unity\Unity.exe" -batchmode -quit -projectPath "D:\Proj\KCGame" -executeMethod LocalAIBuildKit.BuildWin') == ('Unity build', 'KCGame BuildWin'))
check('batch job (compile only)', k(r'Unity.exe -batchmode -nographics -quit -projectPath C:\LocalAI\UnityTest') == ('Unity batch job', 'UnityTest'))
check('editor', k(r'Unity.exe -projectPath "D:\Proj\KCGame" -useHub -hubIPC') == ('Unity editor open', 'KCGame'))
check('-batchmodeX is not batch mode', k('Unity.exe -batchmodeX')[0] == 'Unity editor open')

print('== the stop script answer')
p = G['us_parse']('{"editors":1,"stopped":{"pid":42,"cmd":"Unity.exe -batchmode -projectPath C:\\\\x\\\\KC -executeMethod A.B C:\\\\LocalAI-Glia\\\\j","ok":true,"err":"","kids":"bee_backend.exe","kids_failed":null}}')
check('one stopped item as a dict', len(p['stopped']) == 1 and p['editors'] == 1, p)
check('kids string -> list', p['stopped'][0]['kids'] == ['bee_backend.exe'] and p['stopped'][0]['kids_failed'] == [])
check('kind/detail/glia added', p['stopped'][0]['kind'] == 'Unity build' and p['stopped'][0]['detail'] == 'KC B' and p['stopped'][0]['glia'])
check('rubbish -> error', 'error' in G['us_parse']('Access denied'))
check('pid goes into the script as a number', '$only = 1234' in G['us_stop_ps'](1234) and "$exe = 'Unity.exe'" in G['us_stop_ps']())
check('exe name is cleaned (no quote gets into PowerShell)', "$exe = 'Unity.exe'" in G['us_stop_ps'](0, "Uni'ty.exe;"))

print('== Callosum release')
CBM.claim('kc-chat', ['z440:unity', 'am5:5060'], doing='kz40 build', mins=30, root=CB_DIR)
CBM.claim('wild-chat', ['z440:*'], doing='everything on z440', mins=30, root=CB_DIR, force=True)
CBM.claim('only-unity', ['dell:unity'], doing='dell build', mins=30, root=CB_DIR, force=True)
r = G['us_release_board']('z440')
check('kc-chat lets go of z440:unity', ('kc-chat', 'released z440:unity') in r, r)
e = CBM.read_chat('kc-chat', CB_DIR)
check('kc-chat keeps am5:5060 and is still busy', e['holds'] == ['am5:5060'] and e['doing'] == 'kz40 build', e)
check('a note says why', 'Unity build stopped from Local-Brain' in (e.get('note') or ''))
check('the z440:* wildcard is left alone and named', CBM.read_chat('wild-chat', CB_DIR)['holds'] == ['z440:*'] and any(c == 'wild-chat' and 'left alone' in n for c, n in r), r)
r2 = G['us_release_board']('dell')
e2 = CBM.read_chat('only-unity', CB_DIR)
check('a chat with only that hold goes idle', e2['holds'] == [] and e2['doing'] == 'idle', e2)

print('== talk files')
open(os.path.join(TALK, 'talk-game.txt'), 'w', newline='').write('STATUS: BUILDING\r\nETA_DONE: 03:00\r\nUNITY_BUILD: running kz40 since 01:50\r\nNOW: x\r\nUPDATED: 01:50\r\n---\r\n01:50  BUILD: kz40 started\r\n')
open(os.path.join(TALK, 'talk-creator.txt'), 'w', newline='').write('STATUS: WORKING\nUNITY_BUILD: claimed walk 01:55\nUPDATED: 01:55\n---\n01:55  MSG: hi')
open(os.path.join(TALK, 'talk-code.txt'), 'w', newline='').write('STATUS: DONE\nUNITY_BUILD: none\n---\n00:10  BUILD: claimed old (log text, not the top)\n')
done = G['us_release_talk']('KCGame BuildWin')
check('the two claimed / running files are changed, not the idle one', sorted(done) == ['talk-creator.txt', 'talk-game.txt'], done)
g = open(os.path.join(TALK, 'talk-game.txt'), newline='').read()
check('running -> none (stopped from Local-Brain HH:MM), CRLF kept', re.search(r'UNITY_BUILD: none \(stopped from Local-Brain \d\d:\d\d\)\r\n', g) and '\n' not in g.replace('\r\n', ''), g)
check('a BUILD line is added at the end, old log kept', g.rstrip().splitlines()[-1].split('  ', 1)[1].startswith('BUILD: Unity build stopped from Local-Brain') and '01:50  BUILD: kz40 started' in g)
c = open(os.path.join(TALK, 'talk-creator.txt'), newline='').read()
check('LF file without a last newline gets one line added on its own line', c.splitlines()[-2] == '01:55  MSG: hi' and 'UNITY_BUILD: none (stopped' in c, c)
check('the idle file is untouched', open(os.path.join(TALK, 'talk-code.txt')).read().count('UNITY_BUILD: none\n') == 1)

print('== per-PC report')
ANS = json.dumps({'editors': 1, 'stopped': [{'pid': 77, 'cmd': r'Unity.exe -batchmode -projectPath D:\KCGame -executeMethod Kit.Build', 'ok': True, 'err': '',
                                             'kids': ['bee_backend.exe', 'Unity.ILPP.Runner.exe', 'bee_backend.exe'], 'kids_failed': []}]})
CBM.claim('kc-chat', ['z440:unity'], doing='again', mins=30, root=CB_DIR, force=True)
open(os.path.join(TALK, 'talk-game.txt'), 'w', newline='').write('UNITY_BUILD: running x since 01:00\n---\n')
lines, n = G['us_stop_one']('Z440', 'STORAGE-PC', 'z440', False, run=lambda pc, ps: ANS)
check('one stopped', n == 1, lines)
check('says what and how many helpers', any('stopped Unity build KCGame Build (pid 77) and 3 helper processes (Unity.ILPP.Runner.exe, bee_backend.exe)' in l for l in lines), lines)
check('says the editor was left open', any('1 Unity editor left open' in l for l in lines))
check('Callosum z440:unity released', any('kc-chat - released z440:unity' in l for l in lines), lines)
check('talk files only for the Dell', 'running x' in open(os.path.join(TALK, 'talk-game.txt')).read())
lines, n = G['us_stop_one']('Dell', 'HUB', 'dell', True, run=lambda pc, ps: ANS)
check('Dell stop releases the talk claim', any('talk-game.txt - UNITY_BUILD set to none' in l for l in lines), lines)
lines, n = G['us_stop_one']('Dell', 'HUB', 'dell', True, run=lambda pc, ps: '{"editors":0,"stopped":[]}')
check('nothing running is said plainly', n == 0 and lines == ['Dell: no Unity build running'], lines)
lines, n = G['us_stop_one']('Z440', 'Z', 'z440', False, run=lambda pc, ps: (_ for _ in ()).throw(RuntimeError('Z440 is offline.')))
check('an offline PC is reported', n == 0 and 'could not check' in lines[0], lines)
GLC = []
G['GL'] = {'lock': threading.Lock(), 'parts': {'p1': {'job': 'g7', 'pc': 'Z', 'state': 'running'}, 'p2': {'job': 'g8', 'pc': 'Z', 'state': 'running'}}}
G['glia_part_job'] = lambda p: {'needs': ['unity'] if p['job'] == 'g7' else ['blender']}
G['glia_cancel'] = lambda j: GLC.append(j)
GANS = ANS.replace('Kit.Build', r'Kit.Build C:\\\\LocalAI-Glia\\\\g7')
lines, n = G['us_stop_one']('Z440', 'Z', 'z440', False, run=lambda pc, ps: GANS)
check('a Glia Unity job is cancelled (not the Blender one)', GLC == ['g7'] and any('Glia job g7 cancelled' in l for l in lines), (GLC, lines))

print('== unity_stop')
G['NODES'] = {'n1': {'beat': {'name': 'STORAGE-PC'}}}
seen = []
r = G['unity_stop']('all', run=lambda pc, ps: (seen.append(pc), ANS)[1])
check('all = the Dell + every online Neuron', sorted(seen) == sorted([socket.gethostname().upper(), 'STORAGE-PC']), seen)
check('message starts with the count', r['message'].startswith('Stopped 2 Unity builds.'), r['message'][:80])
try: G['unity_stop']('all', 5, run=lambda pc, ps: ANS); check('pid with all is refused', False)
except RuntimeError: check('pid with all is refused', True)
try: G['unity_stop']('nopc', run=lambda pc, ps: ANS); check('an unknown PC is refused', False)
except RuntimeError as e: check('an unknown PC is refused', 'No Neuron' in str(e))

print('== Status rows')
rows = G['st_apps']('STORAGE-PC', {'apps': [{'name': 'Unity.exe', 'kind': 'Unity editor open', 'detail': 'KCGame', 'pid': 5},
                                                 {'name': 'Unity.exe', 'kind': 'Unity build', 'detail': 'KCGame Build', 'pid': 9},
                                                 {'name': 'blender.exe', 'kind': 'Blender background job', 'detail': 'a.blend', 'pid': 3}]})
check('only the build row gets a Stop button', [r.get('stop') for r in rows] == [None, {'pc': 'STORAGE-PC', 'pid': 9}, None], rows)
G['us_dell_apps'] = lambda: [{'pid': 11, 'since': 0, 'kind': 'Unity editor open', 'detail': 'UnityTest'}, {'pid': 12, 'since': 0, 'kind': 'Unity batch job', 'detail': 'UnityTest'}]
d = G['st_hub']()
check('the Dell shows its Unity runs, batch job with Stop', [j.get('stop') for j in d['jobs']] == [{'pc': 'hub', 'pid': 12}, None], d['jobs'])

print('== chat command')
RX = G['US_RE']
for s, want in (('/stopbuild', ''), ('/stopbuild z440', 'z440'), ('/stop unity build on z440', 'on z440'), ('/stopunity', ''), ('/stop build dell', 'dell'),
                ('/stop-builds', ''), ('/stopwatch', None), ('please /stopbuild', None), ('/stopbuilding', None)):
    m = RX.match(s)
    check('%-28s -> %r' % (s, want), (m.group(1).strip() if m else None) == want)
got = {}
class H(G['Handler']):
    def archive_reply(self, t): got['t'] = t; return 'replied'
G['unity_stop'] = lambda pc='all', pid=0, run=None: (got.update(pc=pc), {'message': 'Stopped 1 Unity build.\nZ440: stopped x', 'lines': ['Z440: stopped x'], 'stopped': 1})[1]
check('/stopbuild on z440 stops z440', H().chat({'messages': [{'role': 'user', 'content': '/stopbuild on z440'}]}) == 'replied' and got['pc'] == 'z440', got)
check('the reply is a short list', got['t'] == 'Stopped 1 Unity build.\n\n- Z440: stopped x', got['t'])
check('other messages pass on', H().chat({'messages': [{'role': 'user', 'content': 'how do I stop a build?'}]}) == 'passed on')
G['is_owner'] = lambda: False
check('not the owner: passes on (no stop)', H().chat({'messages': [{'role': 'user', 'content': '/stopbuild'}]}) == 'passed on')

# ---------------------------------------------------------------- real processes (this PC), dummy names only
if '--dell' in sys.argv and os.name == 'nt':
    print('== real stop on this PC (dummy LBUnityFake.exe processes)')
    D = os.path.join(TMP, 'fake'); os.makedirs(D)
    exe = os.path.join(D, 'LBUnityFake.exe'); shutil.copy(os.path.join(os.environ['SystemRoot'], 'System32', 'cmd.exe'), exe)
    NW = 0x08000000
    def start(args): return subprocess.Popen('"%s" /c ping -n 300 127.0.0.1 >nul & rem %s' % (exe, args), creationflags=NW)
    b1 = start(r'-batchmode -quit -projectPath C:\fake\KCGame -executeMethod Kit.Build')
    b2 = start(r'-batchmode -nographics -quit -projectPath C:\fake\UnityTest')
    ed = start(r'-projectPath C:\fake\KCGame -useHub')
    time.sleep(2.5)
    def kids(pid):
        o = subprocess.run(['powershell', '-NoProfile', '-Command', "@(Get-CimInstance Win32_Process -Filter 'ParentProcessId=%d' | ForEach-Object { $_.ProcessId }) -join ','" % pid],
                           capture_output=True, text=True).stdout.strip()
        return [int(x) for x in o.split(',') if x.strip()]
    def alive(pid):
        o = subprocess.run(['tasklist', '/FI', 'PID eq %d' % pid, '/NH'], capture_output=True, text=True).stdout
        return str(pid) in o
    k1, k2, ke = kids(b1.pid), kids(b2.pid), kids(ed.pid)
    check('each dummy has its ping child', k1 and k2 and ke, (k1, k2, ke))
    run = lambda ps: subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-Command', ps], capture_output=True, text=True, timeout=90).stdout
    a = G['us_parse'](run(G['us_stop_ps'](b1.pid, 'LBUnityFake.exe')))
    time.sleep(1)
    check('stop by pid: one build stopped, editor counted', len(a.get('stopped') or []) == 1 and a['stopped'][0]['ok'] and a['editors'] == 1, a)
    check('its child was stopped too', a['stopped'][0]['kids'] and not any(alive(x) for x in k1), (a, k1))
    check('build 1 is gone, build 2 and the editor live', not alive(b1.pid) and alive(b2.pid) and alive(ed.pid))
    a = G['us_parse'](run(G['us_stop_ps'](0, 'LBUnityFake.exe')))
    time.sleep(1)
    check('stop all: the other build stopped', len(a.get('stopped') or []) == 1 and a['stopped'][0]['pid'] == b2.pid and a['stopped'][0]['detail'] == 'UnityTest', a)
    check('build 2 and its child gone', not alive(b2.pid) and not any(alive(x) for x in k2))
    check('the editor and its child are still running', alive(ed.pid) and all(alive(x) for x in ke))
    a = G['us_parse'](run(G['us_stop_ps'](0, 'LBUnityFake.exe')))
    check('again: nothing left to stop', a.get('stopped') == [] and a['editors'] == 1, a)
    for x in ke + [ed.pid]: subprocess.run(['taskkill', '/F', '/PID', str(x)], capture_output=True)
    time.sleep(0.5)

shutil.rmtree(TMP, ignore_errors=True)
print('\n%d ok, %d failed' % (ok, bad))
sys.exit(1 if bad else 0)
