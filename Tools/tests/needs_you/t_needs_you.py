# Needs You (Panel\parts\94n_needs_you.py, Tools\needs_you_post.py, Tools\needs_you_hooks.py), Dec 8. Worktree code, temp folders.
# python t_needs_you.py   (no hub, no kiosk, no Claude settings are touched)
import os, sys, json, time, base64, subprocess, tempfile, threading, http.server
HERE = os.path.dirname(os.path.abspath(__file__))
WT = os.environ.get('LB_WT', os.path.abspath(os.path.join(HERE, '..', '..', '..')))
sys.path.insert(0, os.path.join(WT, 'Tools', 'tests', 'stack-fixes'))
import lbtest
lbtest.PANEL = os.path.join(WT, 'Panel')
R = []
def ok(name, cond, extra=''): R.append(bool(cond)); print(('PASS ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra else ''))
def raises(fn, word=''):
    try: fn(); return False
    except Exception as e: return word.lower() in str(e).lower()
ns = lbtest.load()
ns['NY']['items'].clear(); ns['NY']['seen'].clear()
ns['NY_SETTLE'] = 0
ns['bs_items'] = lambda: []
push, lst, view = ns['ny_push'], ns['ny_list'], ns['ny_view']

# ---- pushed items
push({'action': 'add', 'src': 'Claude', 'key': 's1', 'session': 's1', 'title': 'Claude wants to run a command', 'where': 'Claude on X, folder LocalAI'})
L = lst(); ok('an added item is listed', len(L) == 1 and L[0]['src'] == 'Claude' and L[0]['title'] == 'Claude wants to run a command', L)
push({'action': 'add', 'src': 'Claude', 'key': 's1', 'session': 's1', 'title': 'Claude wants to run a command'})
ok('the same item again is one item, same age', len(lst()) == 1)
push({'action': 'clear', 'src': 'Claude', 'key': 's1'}); ok('clear takes it away', lst() == [])
ok('clearing something not there is fine', push({'action': 'clear', 'src': 'Claude', 'key': 'nope'})['cleared'] == 0)
push({'action': 'add', 'src': 'Claude', 'key': 'a', 'session': 'S9', 'title': 't'}); push({'action': 'add', 'src': 'Claude', 'key': 'b', 'session': 'S9', 'title': 't'})
push({'action': 'add', 'src': 'Claude', 'key': 'c', 'session': 'S8', 'title': 't'})
push({'action': 'clear_session', 'src': 'Claude', 'session': 'S9'}); ok('clear_session clears that session only', [x['id'] for x in lst()] == ['Claude:c'], lst())
push({'action': 'add', 'src': 'Evil', 'key': 'x', 'title': 'a\x00b\nc  d' + 'z' * 400})
x = [i for i in lst() if i['id'] == 'Local-Brain:x']
ok('unknown sources become Local-Brain, control characters gone, title cut', x and x[0]['title'].startswith('a b c d') and len(x[0]['title']) <= 120, x)
ok('add needs a key', raises(lambda: push({'action': 'add', 'title': 't'}), 'key'))
ok('unknown action refused', raises(lambda: push({'action': 'nuke'}), 'unknown'))
ns['NY_SETTLE'] = 4
push({'action': 'add', 'src': 'Claude', 'key': 'fast', 'title': 'quick'})
ok('a brand-new item waits NY_SETTLE seconds (answered at once = never shown)', not any(i['id'] == 'Claude:fast' for i in lst()))
ns['NY']['items']['Claude:fast']['since'] -= 5; ok('  ...then it shows', any(i['id'] == 'Claude:fast' for i in lst()))
ns['NY']['items']['Claude:fast']['since'] -= ns['NY_MAX_AGE']; ok('an item nobody cleared drops off after NY_MAX_AGE', not any(i['id'] == 'Claude:fast' for i in lst()))
ns['NY_SETTLE'] = 0
for k in range(80): push({'action': 'add', 'src': 'agy', 'key': 'k%d' % k, 'title': 't'})
ok('at most NY_MAX items are kept', len(ns['NY']['items']) <= ns['NY_MAX'], len(ns['NY']['items']))
ns['NY']['items'].clear()
ns['os'].environ['COMPUTERNAME'] = 'DESKTOP-TEST1'; ns['hub_name'] = lambda: 'Dell'
push({'action': 'add', 'src': 'Claude', 'key': 'w', 'title': 't', 'where': 'Claude on DESKTOP-TEST1, folder LocalAI'})
ok("the hub's own PC name reads as its friendly name", lst()[0]['where'] == 'Claude on Dell, folder LocalAI', lst()[0]['where'])
ok('saved to Logs\\needs-you.json (a restart keeps them)', 'Claude:w' in json.load(open(ns['NY_FILE'], encoding='utf-8'))['items'])
ns['NY']['items'].clear()

# ---- Local-Brain's own waits (read live)
ns['bs_items'] = lambda: [{'kind': 'room', 'id': 'a1', 'room': 'kc', 'title': 'Gemini asks to use run_command', 'by': 'Gemini'},
                          {'kind': 'room', 'id': 'a2', 'room': 'kc', 'title': 'Agy Opus asks to use read_file', 'by': 'Agy Opus'},
                          {'kind': 'room', 'id': 'a3', 'room': 'kc', 'title': 'Minerva asks to use shell', 'by': 'Minerva'},
                          {'kind': 'task', 'id': 't1', 'title': 'Coder task waits for Allow'}, {'kind': 'change', 'id': 't1/2', 'title': 'Change 2 to x.py'}]
L = {i['id']: i for i in lst()}
ok('Board Room asks are listed with the seat and tool', L.get('room:a1', {}).get('title') == 'Gemini wants to use run_command', L.get('room:a1'))
ok('  Gemini / agy seats count as agy, local seats as Local-Brain', L['room:a1']['src'] == 'agy' and L['room:a2']['src'] == 'agy' and L['room:a3']['src'] == 'Local-Brain')
ok('  ...and say where to answer', L['room:a1']['where'] == 'Local-Brain > Board Room kc')
ok('agent tasks and coder changes are listed', L['task:t1']['where'] == 'Local-Brain > Agents page' and L['change:t1/2']['title'] == 'Local Coder change waits for Apply')
since = L['task:t1']['since']; time.sleep(0.05)
ok('a waiting item keeps its first-seen time', {i['id']: i for i in lst()}['task:t1']['since'] == since)
ns['bs_items'] = lambda: [{'kind': 'task', 'id': 't1', 'title': 'x'}]
ok('an answered item goes by itself (no clear needed)', [i['id'] for i in lst()] == ['task:t1'])
ns['bs_items'] = lambda: (_ for _ in ()).throw(RuntimeError('boom'))
ok('a broken source does not break the list', lst() == [])
ns['bs_items'] = lambda: []
ns['UG']['pending'] = {'auto': False, 'at': '17:40'}; ns['UG']['state'] = 'idle'
ok('an update waiting for its Apply button is listed', [i['title'] for i in lst()] == ['An update is ready: press Apply'])
ns['UG']['pending'] = {'auto': True, 'at': '17:40'}; ok('  ...not when it applies by itself', lst() == [])
ns['UG']['pending'] = None

# ---- switch, view, sounds
push({'action': 'add', 'src': 'Claude', 'key': 'z', 'title': 'Claude wants to change a file'})
ns['CFG']['needs_you'] = False; ok('switched off: nothing is listed', lst() == [] and view()['on'] is False)
ns['CFG']['needs_you'] = True; ok('on by default and back on', view()['on'] and view()['n'] == 1)
ok('no name by default (the public build says no name)', view()['name'] == '')
snd = ns['NY_SOUND_DIR']; os.makedirs(snd, exist_ok=True)
ok('no Kiosk-Sounds folder files: no sounds (the board uses its built-in ones)', view()['sounds'] == {})
open(os.path.join(snd, 'needs_you.wav'), 'wb').write(b'RIFF1234WAVE'); open(os.path.join(snd, 'chime.mp3'), 'wb').write(b'ID3x')
open(os.path.join(snd, 'big.wav'), 'wb').write(b'x')
s = view()['sounds']; ok('slot files are found (wav, mp3), other names ignored', set(s) == {'needs_you', 'chime'} and s['chime'][0] == 'chime.mp3', s)
r = ns['ny_sound']({'slot': 'needs_you'}); ok('a slot is served base64', base64.b64decode(r['data']) == b'RIFF1234WAVE' and r['type'] == 'audio/wav')
ok('unknown or sneaky slot names are refused', 'error' in ns['ny_sound']({'slot': '../Keys/x'}) and 'error' in ns['ny_sound']({'slot': 'alert'}))
open(os.path.join(snd, 'alert.wav'), 'wb').write(b'x' * (ns['NY_SOUND_MAX'] + 5)); ok('too-big files are not offered', 'alert' not in view()['sounds'])

# ---- the routes: add / clear only from a program on this PC; the switch from the page
class Hd(dict):
    def get(self, k, d=None): return dict.get(self, k, d)
class FakeH:
    def __init__(self, ip='127.0.0.1', **hd): self.client_address = (ip, 5555); self.headers = Hd(hd)
post = ns['ny_api_post']
ok('a program on this PC can add', post(FakeH(), {'action': 'add', 'src': 'Claude', 'key': 'p', 'title': 't'})['ok'])
ok('a web page (Origin) cannot add', raises(lambda: post(FakeH(Origin='http://127.0.0.1:8190'), {'action': 'add', 'key': 'p2', 'title': 't'}), 'program'))
ok('a browser fetch (Sec-Fetch-Site) cannot add', raises(lambda: post(FakeH(**{'Sec-Fetch-Site': 'same-origin'}), {'action': 'add', 'key': 'p2'}), 'program'))
ok('another PC cannot add', raises(lambda: post(FakeH('192.168.1.50'), {'action': 'add', 'key': 'p2'}), 'program'))
r = post(FakeH(Origin='http://127.0.0.1:8190'), {'action': 'set', 'on': False, 'name': 'Owner'})
ok('the page can switch it and set the name', ns['CFG']['needs_you'] is False and ns['CFG']['needs_you_name'] == 'Owner' and 'off' in r['message'])
post(FakeH(), {'action': 'set', 'on': True, 'name': ''})
ok('routes registered (GET, POST, page script)', ('GET', '/api/x/needs-you') in ns['EXT']['routes'] and ('POST', '/api/x/needs-you') in ns['EXT']['routes'] and '/x/needs_you.js' in ns['EXT']['scripts'])

# ---- the status panel door
ok('needs_you and sound are panel ops (view-only boards may use them)', 'needs_you' in ns['PANEL_OPS'] and 'sound' in ns['PANEL_OPS'])
ok('they are not change ops', 'needs_you' not in ns['PHONE_CHANGES'] and 'sound' not in ns['PHONE_CHANGES'])
ok('phone_op needs_you answers the view', ns['phone_op']('q1', 'needs_you', {})['on'] is True)
did = 'qtest'
pr = ns['panel_poll'](did, {'status': {'app': '2.7.43'}})
ok('every panel poll carries the Needs You list', 'needs_you' in pr and pr['needs_you']['n'] >= 1 and 'sched' in pr, list(pr))

# ---- the hook script (a tiny stand-in hub on a spare port)
GOT = []
class H(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        GOT.append(json.loads(self.rfile.read(int(self.headers['Content-Length'])))); self.send_response(200); self.end_headers(); self.wfile.write(b'{}')
    def log_message(self, *a): pass
srv = http.server.HTTPServer(('127.0.0.1', 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
POST = os.path.join(WT, 'Tools', 'needs_you_post.py'); TMP = tempfile.mkdtemp(prefix='nyhook_')
env = dict(os.environ, LB_NEEDS_YOU_URL='http://127.0.0.1:%d/x' % srv.server_address[1], TEMP=TMP, TMP=TMP, COMPUTERNAME='DESKTOP-TEST1')
def hook(mode, ev, e=env):
    t = time.time(); p = subprocess.run([sys.executable, '-S', POST, mode], input=json.dumps(ev), capture_output=True, text=True, env=e, timeout=20)
    return p, time.time() - t
p, _ = hook('ask', {'session_id': 'abc-1', 'hook_event_name': 'PermissionRequest', 'tool_name': 'Bash', 'tool_input': {'command': 'echo SECRET123'}, 'cwd': r'C:\LocalAI'})
ok('ask: posts an add, prints nothing, exit 0', p.returncode == 0 and p.stdout == '' and GOT and GOT[-1]['action'] == 'add', (p.stdout, GOT))
ok('  plain words, the folder name, never the command', GOT[-1]['title'] == 'Claude wants to run a command' and 'LocalAI' in GOT[-1]['where'] and 'SECRET' not in json.dumps(GOT), GOT[-1])
n = len(GOT); p, _ = hook('clear', {'session_id': 'abc-1', 'hook_event_name': 'PostToolUse', 'tool_name': 'Bash', 'tool_input': {'command': 'echo SECRET123'}})
ok('clear after an ask: posts a clear', len(GOT) == n + 1 and GOT[-1] == {'action': 'clear', 'src': 'Claude', 'key': 'abc-1'}, GOT[-1:])
n = len(GOT); p, dt = hook('clear', {'session_id': 'abc-1', 'hook_event_name': 'PostToolUse'})
ok('clear with nothing asked: no network at all (the after-every-tool hook stays cheap)', len(GOT) == n, dt)
# review fixes: only the asked call's PostToolUse clears; a failed clear is tried again; a later Notification keeps the call
BASH = {'tool_name': 'Bash', 'tool_input': {'command': 'git push'}}
hook('ask', dict(BASH, session_id='r1', hook_event_name='PermissionRequest'))
n = len(GOT); hook('clear', {'session_id': 'r1', 'hook_event_name': 'PostToolUse', 'tool_name': 'Read', 'tool_input': {'file_path': 'x'}})
ok('review #1: another tool finishing in the same session does not clear the waiting ask', len(GOT) == n)
hook('ask', {'session_id': 'r1', 'hook_event_name': 'Notification', 'notification_type': 'permission_prompt', 'message': 'm'})
n = len(GOT); hook('clear', {'session_id': 'r1', 'hook_event_name': 'PostToolUse', 'tool_name': 'Read', 'tool_input': {'file_path': 'x'}})
ok('review #1: ...also after the permission notification for the same prompt', len(GOT) == n + 1 - 1, GOT[-1:])
hook('clear', dict(BASH, session_id='r1', hook_event_name='PostToolUse', tool_use_id='toolu_1'))
ok('review #1: the asked call itself clears it', GOT[-1] == {'action': 'clear', 'src': 'Claude', 'key': 'r1'})
hook('ask', dict(BASH, session_id='r2', hook_event_name='PermissionRequest'))
bad = dict(env, LB_NEEDS_YOU_URL='http://127.0.0.1:9/x'); hook('clear', {'session_id': 'r2', 'hook_event_name': 'Stop'}, bad)
n = len(GOT); hook('clear', {'session_id': 'r2', 'hook_event_name': 'Stop'})
ok('review #2: a clear that failed (hub restarting) is sent again by the next hook', len(GOT) == n + 1 and GOT[-1]['key'] == 'r2')
hook('ask', {'session_id': 's2', 'hook_event_name': 'PreToolUse', 'tool_name': 'AskUserQuestion'}); ok('AskUserQuestion = "Claude has a question for you"', GOT[-1]['title'] == 'Claude has a question for you')
hook('ask', {'session_id': 's3', 'hook_event_name': 'PermissionRequest', 'tool_name': 'mcp__local-brain__glia_submit'}); ok('MCP tools named by their server', GOT[-1]['title'] == 'Claude wants to use the local-brain tool', GOT[-1]['title'])
n = len(GOT); hook('ask', {'session_id': 's4', 'hook_event_name': 'Notification', 'notification_type': 'idle_prompt', 'message': 'waiting'})
ok('idle prompts are not alerts (Claude finished, nothing to click)', len(GOT) == n)
hook('ask', {'session_id': 's5', 'hook_event_name': 'Notification', 'notification_type': 'permission_prompt', 'message': 'Claude needs your permission to use Bash'})
ok('a permission notification is an alert', GOT[-1]['title'] == 'Claude needs your permission')
p, _ = hook('ask', {'bad': 1}, env); p2, _ = subprocess.run([sys.executable, '-S', POST, 'ask'], input='not json', capture_output=True, text=True, env=env), 0
ok('bad input: still exit 0, silent', p.returncode == 0 and p.stdout == '' and p2.returncode == 0 and p2.stdout == '')
srv.shutdown(); srv.server_close()
dead = dict(env, LB_NEEDS_YOU_URL='http://127.0.0.1:9/x')
p, dt = hook('ask', {'session_id': 'z9', 'hook_event_name': 'PermissionRequest', 'tool_name': 'Edit'}, dead)
ok('hub down: exit 0, silent, gives up fast (%.2f s)' % dt, p.returncode == 0 and p.stdout == '' and p.stderr == '' and dt < 3, dt)

# ---- the settings installer (a temp settings file with a BOM and hooks of its own)
SET = os.path.join(TMP, 'settings.json')
orig = {'theme': 'dark', 'hooks': {'SessionEnd': [{'hooks': [{'type': 'command', 'command': 'python archive_dump.py', 'timeout': 60}]}]}}
open(SET, 'w', encoding='utf-8-sig').write(json.dumps(orig))
INS = os.path.join(WT, 'Tools', 'needs_you_hooks.py'); e2 = dict(os.environ, NY_SETTINGS=SET)
run = lambda *a: subprocess.run([sys.executable, INS] + list(a), capture_output=True, text=True, env=e2, timeout=30)
p = run(); d = json.load(open(SET, encoding='utf-8-sig'))
evs = set(d['hooks']); mine = [h for g in sum(d['hooks'].values(), []) for h in g['hooks'] if 'needs_you_post.py' in h['command']]
ok('on: hooks added for ask + clear events', {'PermissionRequest', 'Notification', 'PreToolUse', 'PostToolUse', 'UserPromptSubmit', 'Stop', 'SessionEnd'} <= evs and len(mine) == 7, p.stdout + p.stderr)
ok('  the existing hooks and settings stay', d['theme'] == 'dark' and any('archive_dump' in h['command'] for g in d['hooks']['SessionEnd'] for h in g['hooks']))
ok('  a backup was made, BOM kept', any(f.startswith('settings.json.needs-you-') for f in os.listdir(TMP)) and open(SET, 'rb').read(3) == b'\xef\xbb\xbf')
ok('  short timeouts, -S python', all(h['timeout'] <= 5 and ' -S ' in h['command'] for h in mine))
p = run(); ok('on twice: no change', 'No change' in p.stdout and len([h for g in sum(json.load(open(SET, encoding='utf-8-sig'))['hooks'].values(), []) for h in g['hooks'] if 'needs_you_post' in h['command']]) == 7)
p = run('--off'); ok('off: back to the original hooks exactly', json.load(open(SET, encoding='utf-8-sig')) == orig, p.stdout + p.stderr)
print('%d passed, %d failed' % (sum(R), len(R) - sum(R))); sys.exit(0 if all(R) else 1)
