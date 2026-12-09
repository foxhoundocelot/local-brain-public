# t_room_tools.py - Board Room tools (parts\90x_room_tools.py, Dec 4 2026): the asks (once / session / deny), the permission door
# for the claude command (the real Tools\room_perm_mcp.py over a real local HTTP server), ACP seats (a stand-in agent), Stop,
# side-by-side answers and the page data. Demo panel parts in a temp folder: no model, no network, no GPU.
import os, sys, json, time, threading, glob
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'stack-fixes'))
from lbtest import load
ok = bad = 0
def check(name, cond):
    global ok, bad
    if cond: ok += 1
    else: bad += 1; print('FAIL', name)

ns = load()
ME = ns['OWNER_ID']          # Dec 4 (modular-core): the owner's id comes from the install, not the code
ROOT = ns['_ROOT']; C = ns['CFG']
ns['ROOM_W']['mock_delay'] = 0.01
ns['is_owner'] = lambda: True
ns['user_may_pay'] = lambda uid=None: True
ns['may_go_online'] = lambda *a, **k: None
C['room_tools_root'] = os.path.join(ROOT, 'Workspace', 'rooms')
C['room_ask_wait'] = 20
post = lambda **b: ns['room_api_post'](None, b)
view = lambda rid: ns['room_api_get'](None, {'room': [rid]})

def answer_next(rid, ans, t=10):
    """wait for the room's next ask and answer it; returns the ask"""
    end = time.time() + t
    while time.time() < end:
        A = view(rid).get('asks') or []
        if A: post(action='ask_answer', room=rid, ask=A[0]['id'], answer=ans); return A[0]
        time.sleep(0.05)
    return None

def bg(fn, *a):
    box = {}
    def go():
        try: box['r'] = fn(*a)
        except Exception as e: box['e'] = e
    t = threading.Thread(target=go, daemon=True); t.start(); box['t'] = t
    return box

print('== loading the room parts leaves other parts alone')
check('70_nodes.py _s() is still a function (the Dec 4 node door break)', callable(ns.get('_s')) and ns['_s']('a\x01b', 5) == 'ab')

print('== seats and settings')
check('new seats @gempro and @gpt exist', 'gempro' in ns['ROOM_SEATS'] and 'gpt' in ns['ROOM_ORDER'])
check('@codex / @openai / @gemini-pro point to them', ns['room_mentions']('@codex and @gemini-pro, also @openai')[0] == ['gpt', 'gempro'])
check('@gemini still means the agy Gemini seat', ns['room_mentions']('@gemini hi')[0] == ['gemini'])
check('the new seats only answer when named (paid)', ns['room_paid']('gempro') and ns['room_paid']('gpt'))
post(action='new', new='build-room', preset='coding')
R = ns['room_get']('build-room')
check('tools are off in a new room', R['tools'] is False and view('build-room')['tools'] is False)
post(action='tools', room='build-room', on=True)
check('Tools on is saved in the room file', json.load(open(ns['room_meta_path']('build-room')))['tools'] is True)
check('the room says tools are on', 'Tools are ON' in R['lines'][-1]['text'])
try: post(action='tools', room='build-room', workdir=os.path.join(ROOT, 'Keys')); check('Keys refused as a project folder', False)
except ValueError: check('Keys refused as a project folder', True)
try: post(action='tools', room='build-room', workdir=os.path.join(ROOT, 'nope')); check('a missing folder is refused', False)
except ValueError: check('a missing folder is refused', True)
proj = os.path.join(ROOT, 'Projects', 'Game1'); os.makedirs(proj)
post(action='tools', room='build-room', workdir=proj)
check('project folder saved', json.load(open(ns['room_meta_path']('build-room')))['workdir'] == proj and ns['rt_workdir'](R) == proj)
ns['ROOMS'].pop('build-room')                                   # read again from disk, as after a restart
R = ns['room_get']('build-room')
check('tools and folder come back after a restart', R['tools'] is True and R['workdir'] == proj)

print('== asks')
rt_ask = ns['rt_ask']
b = bg(rt_ask, R, 'opus', 'Bash', 'git push origin main', 'cmd', proj)
A = answer_next('build-room', 'once')
b['t'].join(5)
check('the ask shows seat, tool, command and folder', A and A['name'] == 'Opus' and A['tool'] == 'Bash' and A['what'] == 'git push origin main' and A['where'] == proj)
check('Allow once -> allowed', b.get('r') == (True, 'once'))
check('the ask is gone after the answer', view('build-room')['asks'] == [])
b = bg(rt_ask, R, 'opus', 'Bash', 'git status', 'cmd'); A = answer_next('build-room', 'session'); b['t'].join(5)
check('Allow for this session -> allowed', b.get('r') == (True, 'session'))
t0 = time.time(); r = rt_ask(R, 'opus', 'Bash', 'git log -5', 'cmd')
check('same program again: no ask, allowed at once', r == (True, 'session') and time.time() - t0 < 1)
check('the session permission is shown on the page', view('build-room')['grants'].get('opus') == ['Bash:git'])
b = bg(rt_ask, R, 'opus', 'Bash', 'npm install', 'cmd'); A = answer_next('build-room', 'deny'); b['t'].join(5)
check('another program still asks; Deny -> refused', A is not None and b.get('r', (None,))[0] is False and 'said no' in b['r'][1])
check('a "no" is written in the room', 'you said no to Bash' in R['lines'][-1]['text'])
b = bg(rt_ask, R, 'sonnet', 'Bash', 'git status', 'cmd'); A = answer_next('build-room', 'once'); b['t'].join(5)
check('a session permission is per seat (Sonnet still asked)', A is not None and A['seat'] == 'sonnet')
b = bg(rt_ask, R, 'opus', 'Write', os.path.join(proj, 'a', 'x.cs'), 'file'); answer_next('build-room', 'session'); b['t'].join(5)
check('files: session covers the same folder', rt_ask(R, 'opus', 'Write', os.path.join(proj, 'a', 'y.cs'), 'file')[0] is True)
b = bg(rt_ask, R, 'opus', 'Write', os.path.join(proj, 'b', 'z.cs'), 'file'); A = answer_next('build-room', 'once'); b['t'].join(5)
check('files: another folder asks again', A is not None)
try: post(action='ask_answer', room='build-room', ask='a999', answer='once'); check('an old ask cannot be answered', False)
except ValueError: check('an old ask cannot be answered', True)
try: post(action='ask_answer', room='build-room', ask='a1', answer='always'); check('only once / session / deny', False)
except ValueError: check('only once / session / deny', True)
C['room_ask_wait'] = 0.5
r = rt_ask(R, 'gpt', 'shell', 'rm -rf build', 'cmd')
check('no click in time = no', r[0] is False and 'did not answer' in r[1])
C['room_ask_wait'] = 20
post(action='new', new='talk-room'); R2 = ns['room_get']('talk-room')
t0 = time.time(); r = rt_ask(R2, 'gpt', 'shell', 'dir', 'cmd')
check('Tools off: refused at once, no ask', r[0] is False and 'Tools are off' in r[1] and time.time() - t0 < 1 and view('talk-room')['asks'] == [])
b = bg(rt_ask, R, 'opus', 'Bash', 'cargo build', 'cmd')
time.sleep(0.3); post(action='pause', room='build-room'); b['t'].join(5)
check('Pause answers waiting asks with no and forgets session permissions', b.get('r', (None,))[0] is False and R['grants'] == {})

print('== the permission door (real room_perm_mcp.py, real HTTP)')
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_POST(self):
        b = json.loads(self.rfile.read(int(self.headers.get('Content-Length') or 0)) or b'{}')
        try: r, code = ns['rt_perm_api'](self, b), 200
        except PermissionError as e: r, code = {'error': str(e)}, 403
        body = json.dumps(r).encode(); self.send_response(code); self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body))); self.end_headers(); self.wfile.write(body)
srv = ThreadingHTTPServer(('127.0.0.1', 0), H); srv.daemon_threads = True
threading.Thread(target=srv.serve_forever, daemon=True).start()
ns['PORT'] = srv.server_address[1]
fake_cmd = os.path.join(ROOT, 'fake_claude.cmd')
open(fake_cmd, 'w').write('@"%s" "%s" %%*\n' % (sys.executable, os.path.join(HERE, 'fake_claude.py')))
ns['claude_code_exe'] = lambda: fake_cmd
clog = os.path.join(ROOT, 'claude.log'); os.environ['FAKE_CLAUDE_LOG'] = clog
with ns['ROOM_LOCK']: R['paused'] = False
ns['room_add'](R, ME, '@opus build the game please')
b = bg(ns['rt_claude_turn'], R, 'opus')
A = answer_next('build-room', 'once', 30); b['t'].join(30)
check('claude asked through the door: Bash npm run build in the project folder', A and A['tool'] == 'Bash' and A['what'] == 'npm run build' and A['where'] == proj)
check('allowed -> the seat finished', b.get('r', ('',))[0] == 'Built it.')
L = [json.loads(x) for x in open(clog)]
check('claude ran in the project folder with the room prompt and the permission tool', L[0]['cwd'] == proj and L[0]['sys'] and L[0]['tool'] == 'mcp__lbperm__ask' and not L[0]['resume'])
check('its conversation is kept for the next turn', R['tool_sids'].get('opus') == 'cs-1' and json.load(open(ns['room_meta_path']('build-room')))['tool_sids']['opus'] == 'cs-1')
check('its steps are on the page', any('npm run build' in s['text'] for s in view('build-room')['steps']['opus']))
check('the run is finished (no process left)', 'opus' not in R['procs'])
b = bg(ns['rt_claude_turn'], R, 'opus'); answer_next('build-room', 'deny', 30); b['t'].join(30)
L = [json.loads(x) for x in open(clog)]
check('second turn resumes the same conversation', L[-1]['resume'] == 'cs-1')
check('denied -> the seat is told no', 'Not allowed' in b.get('r', ('',))[0] and 'said no' in b['r'][0])
import urllib.request
def raw(body, headers=None):
    req = urllib.request.Request('http://127.0.0.1:%d/api/x/room_perm' % ns['PORT'], data=json.dumps(body).encode(), headers=dict({'Content-Type': 'application/json'}, **(headers or {})))
    try:
        with urllib.request.urlopen(req, timeout=10) as r: return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e: return e.code, {}
check('wrong token -> refused', raw({'token': 'x', 'room': 'build-room', 'seat': 'opus'})[0] == 403)
check('a web page (Origin header) -> refused', raw({'token': ns['RT']['token'], 'room': 'build-room', 'seat': 'opus'}, {'Origin': 'http://evil.example'})[0] == 403)
st, r = raw({'token': ns['RT']['token'], 'room': 'build-room', 'seat': 'opus', 'run': 'old', 'tool_name': 'Bash', 'input': {'command': 'x'}})
check('a stopped / old run -> no', st == 200 and r['behavior'] == 'deny')

print('== ACP seats (stand-in agent)')
alog = os.path.join(ROOT, 'acp.log')
ns['_rt_acp_cmd_real'] = ns['rt_acp_cmd']
ns['rt_acp_cmd'] = lambda R_, seat, tools_on: [sys.executable, os.path.join(HERE, 'fake_acp.py'), alog]
ns['room_add'](R, ME, '@gpt check git')
b = bg(ns['rt_acp_turn'], R, 'gpt'); A = answer_next('build-room', 'session', 30); b['t'].join(30)
check('the agent\'s permission question became an ask (command git status)', A and A['what'] == 'git status' and A['kind'] == 'cmd')
check('allowed -> it ran in the project folder and answered', b.get('r') == ('I ran it.', 42) and os.path.isfile(os.path.join(proj, 'ran.txt')))
check('its session is kept', R['tool_sids'].get('gpt') == 'fake-1')
b = bg(ns['rt_acp_turn'], R, 'gpt'); b['t'].join(30)
log = open(alog).read()
check('next turn: the old session is loaded, its played-back talk is not repeated, and the session permission answered by itself',
      'load fake-1' in log and b.get('r') == ('I ran it.', 42) and view('build-room')['asks'] == [])
check('tools-on prompt was sent', 'True' in log.splitlines()[1])
os.remove(os.path.join(proj, 'ran.txt'))
ns['room_add'](R2, ME, '@gpt check git')
b = bg(ns['rt_acp_turn'], R2, 'gpt'); b['t'].join(30)
check('Tools off: chat only, the agent is told no without asking, not in the project folder', b.get('r') == ('I was told no.', 42) and not os.path.isfile(os.path.join(proj, 'ran.txt')) and view('talk-room')['asks'] == [])
check('Tools off: no session kept', 'gpt' not in R2['tool_sids'])
ns['room_add'](R, ME, '@gpt slow please')
b = bg(ns['rt_acp_turn'], R, 'gpt')
end = time.time() + 15
while 'gpt' not in R['procs'] and time.time() < end: time.sleep(0.05)
time.sleep(0.5)
check('a working seat shows in procs (busy check lists it)', 'gpt' in view('build-room')['procs'] and any('GPT' in x for x in ns['ext_busy']()))
post(action='stop_seat', room='build-room', seat='gpt'); b['t'].join(20)
check('Stop ends the program and the turn says stopped', 'stopped by you' in str(b.get('e')) and 'gpt' not in R['procs'])
post(action='tool_reset', room='build-room', seat='gpt')
check('New conversation forgets the seat\'s session', 'gpt' not in R['tool_sids'])

print('== @gpt on codex app-server (stand-in)')
clog = os.path.join(ROOT, 'codex.log')
ns['rt_acp_cmd'] = lambda R_, seat, tools_on: [sys.executable, os.path.join(HERE, 'fake_codex.py'), clog]
R['tool_sids'].pop('gpt', None)
ns['room_add'](R, ME, '@gpt run the tests')
b = bg(ns['rt_codex_turn'], R, 'gpt'); A = answer_next('build-room', 'once', 30); b['t'].join(30)
L = open(clog).read().splitlines()
check('codex: the command approval became an ask (npm test, project folder)', A and A['what'] == 'npm test' and A['kind'] == 'cmd' and A['where'] == proj)
check('codex: accepted -> it ran, answer from the deltas, tokens counted', b.get('r') == ('Tests ran.', 77) and os.path.isfile(os.path.join(proj, 'ran.txt')))
check('codex: Tools on = read-only sandbox, approval "untrusted", room words, the room\'s GPT model', L[0] == 'start gpt-6-luna on-request read-only True')
check('codex: thread kept', R['tool_sids'].get('gpt') == 'th-1')
b = bg(ns['rt_codex_turn'], R, 'gpt'); answer_next('build-room', 'deny', 30); b['t'].join(30)
check('codex: next turn resumes the thread; Deny -> declined', 'resume th-1' in open(clog).read() and b.get('r', ('',))[0] == 'Tests were refused.' and 'decision decline' in open(clog).read())
post(action='agy_model', room='talk-room', seat='gpt', model='gpt-5.6-luna')
ns['room_add'](R2, ME, '@gpt fail please')
b = bg(ns['rt_codex_turn'], R2, 'gpt'); b['t'].join(30)
check('codex: Tools off = approval "never", the picked model; a failed turn shows OpenAI\'s own reason',
      'start gpt-5.6-luna never read-only False' in open(clog).read() and 'not supported' in str(b.get('e')))
rk = ns['rt_key']
check('session key looks inside powershell -Command (Codex wraps every command)',
      rk('command', '"C:\\\\Windows\\\\System32\\\\WindowsPowerShell\\\\v1.0\\\\powershell.exe" -Command "Set-Content -LiteralPath \'a.txt\' -Value x"', 'cmd') == 'command:set-content'
      and rk('command', 'powershell.exe -NoProfile -Command \'git status\'', 'cmd') == 'command:git' and rk('Bash', 'npm run build', 'cmd') == 'Bash:npm'
      and rk('command', 'cmd /c "dir & del x"', 'cmd') == 'command:dir')
check('GPT has a model picker too', any(p['seat'] == 'gpt' and [m['label'] for m in p['models']] == ['GPT-6 Luna', 'GPT-5.6 Luna'] for p in view('build-room')['agy_pick']))
os.remove(os.path.join(proj, 'ran.txt'))

print('== side by side (demo seats)')
ns['ROOM_W']['mock_delay'] = 1.0
post(action='new', new='par-room'); RP = ns['room_get']('par-room')
seen = []
def watch():
    end = time.time() + 6
    while time.time() < end: seen.append(len(RP.get('running') or [])); time.sleep(0.05)
w = threading.Thread(target=watch, daemon=True); w.start()
t0 = time.time(); post(action='say', room='par-room', text='@claude @opus @gempro hello')
end = time.time() + 10
while time.time() < end and len([x for x in RP['lines'] if x['from'] in ('claude', 'opus', 'gempro')]) < 3: time.sleep(0.05)
dt = time.time() - t0
check('three plan seats answered side by side (%.1fs for 3 x 1s)' % dt, dt < 2.5 and len([x for x in RP['lines'] if x['from'] in ('claude', 'opus', 'gempro')]) == 3)
check('the page showed them running together', max(seen or [0]) >= 2)
ns['ROOM_W']['mock_delay'] = 0.01

print('== every Antigravity model: a seat per family, the level per room')
S = ns['ROOM_SEATS']
check('seats: Neon (@gemini), Carbon, Hydrogen, Orchestrator, Agy Opus, Agy Sonnet all go through agy',
      all(ns['room_agy'](s) for s in ('gemini', 'carbon', 'hydrogen', 'gempro', 'agy-opus', 'agy-sonnet')))
check('@orchestrator / @gempro / @carbon / @hydrogen handles', ns['room_mentions']('@orchestrator @gempro @carbon @hydrogen')[0] == ['gempro', 'carbon', 'hydrogen'])
check('Tools off: agy seats keep the plan-mode chat path; Tools on: agents', not ns['rt_uses_tools'](R2, 'carbon') and ns['rt_uses_tools'](R, 'carbon') and ns['rt_uses_tools'](R2, 'gpt'))
runs = []
class _FR:
    stdout = json.dumps({'status': 'SUCCESS', 'response': 'hi', 'usage': {'total_tokens': 5}}); stderr = ''; returncode = 0
import subprocess as _sp
_r0 = _sp.run; _sp.run = lambda a, **k: (runs.append(a) or _FR())
_ap = ns['agy_path']; ns['agy_path'] = lambda: 'C:/fake/agy.exe'
R2.setdefault('agy_models', {})['hydrogen'] = 'gemini-4-hydrogen-low'
ns['room_agy_ask'](ns['room_prompt'](R2, 'hydrogen'), 'hydrogen', R2)
ns['room_agy_ask'](ns['room_prompt'](R2, 'agy-opus'), 'agy-opus', R2)
_sp.run = _r0; ns['agy_path'] = _ap
check('chat-only path uses his pick (Hydrogen low) and the seat default (Opus medium), still plan mode',
      runs[0][runs[0].index('--model') + 1] == 'gemini-4-hydrogen-low' and runs[1][runs[1].index('--model') + 1] == 'claude-opus-5-5-medium' and runs[0][runs[0].index('--mode') + 1] == 'plan')
check('new agy seats sit next to Gemini in the seat list', list(ns['ROOM_ORDER']).index('carbon') == list(ns['ROOM_ORDER']).index('gemini') + 1)
check('agy seats may join a Debate (not only when named)', ns['room_paid']('carbon') and not ns['room_cli']('carbon'))
v = view('build-room')
pick = {p['seat']: p for p in v['agy_pick']}
check('Room options lists all six agy seats (+ GPT) with their levels', set(pick) == {'gemini', 'carbon', 'hydrogen', 'gempro', 'agy-opus', 'agy-sonnet', 'gpt'}
      and len(pick['gemini']['models']) == 4 and len(pick['hydrogen']['models']) == 4 and len(pick['gempro']['models']) == 3 and len(pick['agy-opus']['models']) == 3)
check('names as the Antigravity app shows them', [m['label'] for m in pick['gemini']['models']] == ['Gemini 4 Neon (Low)', 'Gemini 4 Neon (Medium)', 'Gemini 4 Neon (High)', 'Gemini 4 Neon (XHigh)']
      and pick['agy-opus']['models'][2]['label'] == 'Claude Opus 5.5 (High)' and pick['gempro']['models'][0]['label'] == 'Orchestrator (Neon)')
check('defaults: Neon at the room level, Carbon / Hydrogen high, Orchestrator (Neon), Opus medium',
      pick['gemini']['cur'] == 'gemini-4-neon-high' and pick['carbon']['cur'] == 'gemini-4-carbon-high' and pick['gempro']['cur'] == 'gemini-pro-orchestrator-neon' and pick['agy-opus']['cur'] == 'claude-opus-5-5-medium')
R['tool_sids']['hydrogen'] = 'old'
post(action='agy_model', room='build-room', seat='hydrogen', model='gemini-4-hydrogen-xhigh')
check('picking a level: saved, used, and a new conversation', ns['rt_acp_model'](R, 'hydrogen') == 'gemini-4-hydrogen-xhigh'
      and json.load(open(ns['room_meta_path']('build-room')))['agy_models']['hydrogen'] == 'gemini-4-hydrogen-xhigh' and 'hydrogen' not in R['tool_sids'])
post(action='agy_model', room='build-room', seat='gemini', model='gemini-4-neon-medium')
check('Gemini pick keeps the old high / medium level in step', R['gem'] == 'medium' and ns['room_gem_model'](R) == 'gemini-4-neon-medium')
try: post(action='agy_model', room='build-room', seat='carbon', model='gemini-4-neon-high'); check('another family\'s model is refused', False)
except ValueError: check('another family\'s model is refused', True)
m = json.load(open(ns['room_meta_path']('talk-room'))); m['gempro_model'] = 'gemini-pro-orchestrator-argon'; json.dump(m, open(ns['room_meta_path']('talk-room'), 'w'))
ns['ROOMS'].pop('talk-room'); R2 = ns['room_get']('talk-room')
check('the first build\'s saved Gemini Pro pick carries over', ns['rt_acp_model'](R2, 'gempro') == 'gemini-pro-orchestrator-argon')
real = ns['agy_path']
ns['agy_path'] = lambda: r'C:\agy\agy.exe'
cmd = ns['_rt_acp_cmd_real'](R2, 'gempro', False) if '_rt_acp_cmd_real' in ns else None
check('chat-only @gempro: agy acp in the sandbox', cmd == [r'C:\agy\agy.exe', 'acp', '--sandbox'])
check('tools-on @gempro: agy acp, no sandbox', ns['_rt_acp_cmd_real'](R, 'gempro', True) == [r'C:\agy\agy.exe', 'acp'])
ns['agy_path'] = real

print('== page data')
v = view('build-room')
check('room list has headers (brief) and the tools flag', any(x['id'] == 'build-room' and x['brief'] and x['tools'] for x in v['room_list']))
check('tool seats listed', set(['claude', 'opus', 'gpt', 'gempro', 'gemini', 'agy-opus']) <= set(v['tool_seats']))
check('workdir shown', v['workdir_used'] == proj)
srv.shutdown()
print('%d ok, %d failed' % (ok, bad))
sys.exit(1 if bad else 0)
