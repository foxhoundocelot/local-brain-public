# t_board.py - Board Rooms (parts\90s_room.py + parts\90u_board.py + ui\x_room.js, Dec 3 2026).
# Demo panel parts in a temp folder: every seat is a stand-in, no model, no GPU, no network. agy and claude are stand-in programs.
import os, sys, json, time, base64, subprocess, glob
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'stack-fixes'))
from lbtest import load
ok = bad = 0
def check(name, cond):
    global ok, bad
    if cond: ok += 1
    else: bad += 1; print('FAIL', name)
ns = load()
ME, MEN = ns['OWNER_ID'], ns['owner_name']()          # Dec 4 (modular-core): the owner's id comes from the install, not the code
ROOT = ns['_ROOT']; C = ns['CFG']
ns['ROOM_W']['mock_delay'] = 0.01
ns['is_owner'] = lambda: True
ns['user_may_pay'] = lambda uid=None: True
post = lambda **b: ns['room_api_post'](None, b)
def idle(rid, t=10):
    end = time.time() + t
    while time.time() < end:
        R = ns['room_get'](rid)
        if not R['busy'] and not R['waiting'] and ns['ROOM_Q'].empty():
            time.sleep(0.1)
            if not R['busy'] and not R['waiting'] and ns['ROOM_Q'].empty(): return True
        time.sleep(0.02)
    return False
def said(rid, since=0): return [(x['from'], x['text']) for x in ns['room_get'](rid)['lines'] if x['id'] > since]
def froms(rid, since=0): return [f for f, _ in said(rid, since) if f != 'room']
def notes(rid, since=0): return [t for f, t in said(rid, since) if f == 'room']
def mark(rid): L = ns['room_get'](rid)['lines']; return L[-1]['id'] if L else 0
def raises(kind, fn):
    try: fn(); return False
    except kind: return True

print('== handles with a dash, the new seats')
m = lambda t: ns['room_mentions'](t)[0]
check('@agy-opus is its own seat, not @agy', m('@agy-opus what now') == ['agy-opus'] and m('ask @agy-claude') == ['agy-opus'] and m('@agy-sonnet') == ['agy-sonnet'])
check('@agy and @gemini are still Gemini', m('@agy hi') == ['gemini'] and m('@gemini hi') == ['gemini'])
check('@opus, @sonnet, @fable, @claude are the Claude-plan seats', m('@opus @sonnet @fable @claude') == ['opus', 'sonnet', 'fable', 'claude'])
check('a dash after a name is not part of it', m('@minerva-what do you think') == ['minerva'] and m('me@agy-opus.com') == [])
st = {s['id']: s for s in ns['room_view'](ns['room_get']('b0'))['seats']}
check('agy seats and Claude-plan seats are paid + plan (named-only)', all(st[s]['paid'] and st[s]['plan'] for s in ('agy-opus', 'agy-sonnet', 'claude', 'fable', 'opus', 'sonnet')))
check('the free seats are as before', not st['minerva']['paid'] and not st['thoth']['paid'] and not st['groq']['paid'])
check('a plain message never goes to a plan seat', (post(action='seats', room='b0', checked=['agy-opus', 'opus', 'minerva']) or 1) and ns['room_plain_to'](ns['room_get']('b0')) == ['minerva'])

print('== presets and custom rooms')
v = post(action='new', new='War Room', preset='coding')
check('new room from a preset: id from the name, seats, cap, name', v['room'] == 'war-room' and v['name'] == 'War Room' and v['preset'] == 'coding' and v['cap'] == 5
      and [s['id'] for s in v['seats'] if s['checked']] == ['minerva', 'gemini', 'agy-opus'])
check('the preset brings libraries, roles and a brief', v['libs'] == ['Project-Notes', 'Archive', 'Claude-History'] and 'architect' in v['roles']['agy-opus'] and v['brief'])
check('Debate is OFF in a new room, also in the presets', v['debate'] is False)
check('the presets are offered (Bug Fix added Dec 4, 90w_room_pull.py)', [p['id'] for p in v['presets']] == ['coding', 'studio', 'lore', 'bench', 'bugfix'])
check('an empty new room is in the room list at once', any(r['id'] == 'war-room' and r['name'] == 'War Room' for r in v['room_list']) and 'war-room' in v['rooms'])
ns['ROOMS'].pop('war-room')
R = ns['room_get']('war-room')
check('the room is a saved thing: read back from its file', R['name'] == 'War Room' and R['preset'] == 'coding' and R['cap'] == 5 and R['libs'] == ['Project-Notes', 'Archive', 'Claude-History']
      and R['checked'] == ['minerva', 'gemini', 'agy-opus'] and R['debate'] is False)
post(action='say', room='war-room', text='hello'); idle('war-room')
v = post(action='new', new='War Room', preset='lore')
check('opening an existing room never sets it up again', v['preset'] == 'coding' and v['cap'] == 5)
v = post(action='new', new='My Own Room', preset='', brief='Talk about the garden.')
check('custom room: only Minerva, the global libraries, his brief', v['room'] == 'my-own-room' and [s['id'] for s in v['seats'] if s['checked']] == ['minerva']
      and v['libs'] == list(C['room_libs']) and v['brief'] == 'Talk about the garden.' and v['preset'] == '')
os.makedirs(os.path.join(ROOT, 'Library', 'Pinouts'), exist_ok=True); os.makedirs(os.path.join(ROOT, 'Library', 'Archive'), exist_ok=True)
v = post(action='room_set', room='my-own-room', name='Garden', brief='Plants only.', libs=['Pinouts', 'Nope'], roles={'minerva': 'gardener', 'nobody': 'x', 'thoth': ''}, gem='medium')
check('room settings: name, brief, libraries (real ones only), roles (real seats only), Gemini level', v['name'] == 'Garden' and v['brief'] == 'Plants only.' and v['libs'] == ['Pinouts']
      and v['roles'] == {'minerva': 'gardener'} and v['gem'] == 'medium')
pm = ns['room_prompt'](ns['room_get']('my-own-room'), 'minerva')[0]['content']
check('the brief and the seat role are in the seat prompt', 'This room is "Garden": Plants only.' in pm and 'Your role in this room: gardener.' in pm)
check('another seat does not get that role', 'gardener' not in ns['room_prompt'](ns['room_get']('my-own-room'), 'thoth')[0]['content'])
seen = []
LOOK0 = ns['room_look_search']
ns['room_look_search'] = lambda q, older=(), libs=None: (seen.append(libs) or ('', [], ''))
post(action='say', room='my-own-room', text='where is the pinout of the big board please'); idle('my-own-room')
post(action='say', room='b0', text='@minerva where is the pinout of the big board please'); idle('b0')
check('the look-up uses the room\'s own libraries; a room without a list uses the global one', seen[:1] == [['Pinouts']] and seen[-1] is None)
ns['room_look_search'] = LOOK0
check('the Thoth direct-line room is untouched', ns['room_get']('thoth')['name'] == '' and ns['room_get']('thoth')['debate'] is False)

print('== Debate')
script = {'minerva': '@agy-opus your view?', 'agy-opus': '@gemini and yours? @claude too', 'gemini': '@agy-opus once more'}
MOCK0 = ns['room_mock']
ns['room_mock'] = lambda R, seat, msgs: script.get(seat, 'ok')
post(action='new', new='deb', preset='coding'); post(action='seats', room='deb', checked=['minerva', 'gemini', 'agy-opus', 'claude'])
k = mark('deb'); post(action='say', room='deb', text='plan it'); idle('deb')
check('Debate off: an AI cannot wake a plan seat', froms('deb', k) == [ME, 'minerva'] and any('Only you can wake a paid seat' in t for t in notes('deb', k)))
v = post(action='debate', room='deb', on=True)
check('Debate on is saved and said in the room', v['debate'] is True and any('Debate is ON' in t for t in notes('deb')))
k = mark('deb'); post(action='say', room='deb', text='plan it again'); idle('deb')
f = froms('deb', k)
check('Debate on: the plan seats answer each other up to the cap (5), then the room waits', f == [ME, 'minerva', 'agy-opus', 'gemini', 'agy-opus', 'gemini', 'agy-opus'] and ns['room_get']('deb')['paused'] and ns['room_get']('deb')['why'] == 'hop cap')
check('Debate never wakes the Claude-plan seat', 'claude' not in f and any('asked for @claude. Only you can wake' in t for t in notes('deb', k)))
check('the pause says how many paid / plan answers were used', any('Paid / plan answers since your last message: 5.' in t for t in notes('deb', k)) and ns['room_view'](ns['room_get']('deb'))['plan_calls'] == 5)
k = mark('deb'); post(action='continue', room='deb'); idle('deb')
check('Continue: the waiting turn runs, then up to 5 more turns, then it waits again', len(froms('deb', k)) == 6 and ns['room_get']('deb')['paused'])
k = mark('deb'); v = post(action='hold', room='deb'); idle('deb')
L = ns['room_get']('deb')['lines'][-1]
check('Do not continue: his hold line is added and nobody answers', said('deb', k) == [(ME, 'Hold off for a sec while I review.')] and not v['paused'] and v['held'] == [] and v['waiting'] == 0 and v['hold_text'] == L['text'])
check('the hold line keeps who he was talking to', ns['room_plain_to'](ns['room_get']('deb')) == ['minerva'])
ns['ROOMS'].pop('deb'); check('Debate is remembered for that room only', ns['room_get']('deb')['debate'] is True and ns['room_get']('war-room')['debate'] is False)
post(action='new', new='deb2'); post(action='cap', room='deb2', cap=0); v = post(action='debate', room='deb2', on=True)
check('turning Debate on gives the room 5 turns when the cap was off', v['cap'] == 5)
v = post(action='debate', room='deb2', on='yes'); check('Debate only turns on with a real yes', v['debate'] is False)
ns['room_mock'] = MOCK0

print('== pictures')
PNG = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==')
os.makedirs(os.path.join(ROOT, 'Keys'), exist_ok=True); os.makedirs(os.path.join(ROOT, 'Transfers'), exist_ok=True)
for rel in ('Keys/shot.png', 'Panel/panel-config.json', 'Panel/remote.json', 'Panel/nodes.json', 'Transfers/shot.png', 'Transfers/notes.txt', 'Transfers/api_key.png'):
    with open(os.path.join(ROOT, rel), 'wb') as fh: fh.write(PNG)
att = lambda **b: post(action='attach', room='pic', **b)
check('nothing from Keys\\ can be attached', raises(PermissionError, lambda: att(path=os.path.join(ROOT, 'Keys', 'shot.png'))))
check('the private settings files cannot be attached', all(raises(PermissionError, lambda n=n: att(path=os.path.join(ROOT, 'Panel', n))) for n in ('panel-config.json', 'remote.json', 'nodes.json')))
check('a file with "key" in its name cannot be attached', raises(PermissionError, lambda: att(path=os.path.join(ROOT, 'Transfers', 'api_key.png'))))
check('pictures only', raises(ValueError, lambda: att(path=os.path.join(ROOT, 'Transfers', 'notes.txt'))) and raises(ValueError, lambda: att(name='run.bat', data='QUJD')))
check('only files inside the LocalAI folder', raises((ValueError, PermissionError), lambda: att(path=os.path.join(os.path.dirname(ROOT), 'elsewhere.png'))))
check('nothing was kept from the refused tries', ns['room_get']('pic')['pending'] == [] and not glob.glob(os.path.join(ns['room_att_dir']('pic'), '*')))
v = att(path=os.path.join(ROOT, 'Transfers', 'shot.png'))
v = att(name='..\\..\\my shot (1).png', data='data:image/png;base64,' + base64.b64encode(PNG).decode())
check('a path and an upload both wait for the next message, with safe names', len(v['pending']) == 2 and all(os.path.isfile(os.path.join(ns['room_att_dir']('pic'), f)) for f in v['pending'])
      and all('..' not in f and '\\' not in f and ' ' not in f for f in v['pending']))
v = post(action='unattach', room='pic', f=v['pending'][0]); check('one can be taken off again', len(v['pending']) == 1)
pend = v['pending'][0]
att(name='a.png', data=base64.b64encode(PNG).decode()); att(name='b.png', data=base64.b64encode(PNG).decode()); att(name='c.png', data=base64.b64encode(PNG).decode())
check('four pictures at most per message', raises(ValueError, lambda: att(name='e.png', data=base64.b64encode(PNG).decode())))
k = mark('pic'); v = post(action='say', room='pic', text='what is wrong in these?'); idle('pic')
mine = [x for x in ns['room_get']('pic')['lines'] if x['from'] == ME][-1]
check('the message carries its pictures and nothing is left waiting', len(mine['files']) == 4 and mine['files'][0] == pend and ns['room_get']('pic')['pending'] == [])
pics = [x for x in ns['room_get']('pic')['lines'] if x.get('pic')]
check('each picture gets a local description line before the seat answers', len(pics) == 4 and all(x['from'] == 'room' for x in pics)
      and [x['from'] for x in ns['room_get']('pic')['lines'] if x['id'] > k][:6] == [ME, 'room', 'room', 'room', 'room', 'minerva'])
pm = ns['room_prompt'](ns['room_get']('pic'), 'minerva')[1]['content']
check('the seats get the description and the file names (other room notes still stay out)', '[Room] Picture ' + pend in pm and '(attached: ' + pend in pm)
check('the picture is served to the owner, and only from that room\'s folder', ns['room_file_get'](None, {'room': ['pic'], 'f': [pend]})[0] == 'FILE'
      and raises(ValueError, lambda: ns['room_file_get'](None, {'room': ['pic'], 'f': ['..\\..\\..\\Panel\\panel-config.json']})))
ns['is_owner'] = lambda: False
check('pictures and attaching are owner only', raises(PermissionError, lambda: ns['room_file_get'](None, {'room': ['pic'], 'f': [pend]})) and raises(PermissionError, lambda: att(name='z.png', data='QUJD')))
ns['is_owner'] = lambda: True

print('== the plan seats: agy and the claude command (stand-in programs, nothing run)')
ns['DEMO'] = False
ns['agy_path'] = lambda: 'C:/fake/agy.exe'; ns['claude_code_exe'] = lambda: 'C:/fake/claude.exe'; C['online'] = True; C['mode'] = 'hybrid'
ns['may_go_online'] = lambda what: None
class FakeRun:
    def __init__(self, out): self.stdout, self.stderr, self.returncode = out, '', 0
runs = []; out = ['']
_run0 = subprocess.run
subprocess.run = lambda args, **kw: (runs.append((args, kw)) or FakeRun(out[0]))
out[0] = json.dumps({'status': 'SUCCESS', 'response': 'opus via agy', 'usage': {'total_tokens': 77}})
Rp = ns['room_get']('pic')
a = ns['room_ask'](Rp, 'agy-opus'); ar, kw = runs[-1]
check('@agy-opus runs agy with the Claude Opus model of the Google AI plan', a == ('opus via agy', 77, 0.0) and ar[ar.index('--model') + 1] == 'claude-opus-5-5-medium')
check('agy stays held tight (plan mode, sandbox, no auto-approve) and gets ONLY the room\'s pictures folder', ar[ar.index('--mode') + 1] == 'plan' and '--sandbox' in ar
      and '--dangerously-skip-permissions' not in ar and ar.count('--add-dir') == 1 and ar[ar.index('--add-dir') + 1] == ns['room_att_dir']('pic') and pend in ar[ar.index('--print') + 1])
ns['room_ask'](ns['room_get']('war-room'), 'agy-sonnet'); ar, kw = runs[-1]
check('no pictures in the room: agy gets no folder at all', '--add-dir' not in ar and ar[ar.index('--model') + 1] == 'claude-sonnet-5-5-medium' and 'do not read or change files' in ar[ar.index('--print') + 1])
ns['room_ask'](ns['room_get']('war-room'), 'gemini'); ar, kw = runs[-1]
check('Gemini: Neon high by default', ar[ar.index('--model') + 1] == 'gemini-4-neon-high')
ns['room_ask'](ns['room_get']('my-own-room'), 'gemini'); ar, kw = runs[-1]
check('Gemini: medium in the room where he switched it', ar[ar.index('--model') + 1] == 'gemini-4-neon-medium')
out[0] = 'some warning\n' + json.dumps({'type': 'result', 'is_error': False, 'result': '[Opus] hello from the plan', 'usage': {'input_tokens': 300, 'output_tokens': 20}})
a = ns['room_ask'](ns['room_get']('war-room'), 'opus'); ar, kw = runs[-1]
check('@opus runs the claude command: answer and tokens read from its JSON, no dollars', a == ('hello from the plan', 320, 0.0) and ar[0] == 'C:/fake/claude.exe' and '-p' in ar and ar[ar.index('--model') + 1] == 'claude-opus-5-5')
check('claude is chat only: no tools, no connectors, an empty temp folder, the talk typed in', ar[ar.index('--tools') + 1] == '' and '--strict-mcp-config' in ar and '--add-dir' not in ar
      and 'lb-room-claude' in kw['cwd'] and '[' + MEN + '] hello' in kw['input'] and '--dangerously-skip-permissions' not in ar)
ns['room_ask'](ns['room_get']('war-room'), 'claude'); ar, kw = runs[-1]; check('@claude uses the command\'s own default model', '--model' not in ar)
ns['room_ask'](ns['room_get']('war-room'), 'fable'); ar, kw = runs[-1]; check('@fable asks for Fable', ar[ar.index('--model') + 1] == 'claude-fable-5-2')
ns['room_ask'](Rp, 'sonnet'); ar, kw = runs[-1]
check('with pictures claude gets the Read tool and only the room\'s pictures folder', ar[ar.index('--tools') + 1] == 'Read' and ar[ar.index('--add-dir') + 1] == ns['room_att_dir']('pic'))
out[0] = json.dumps({'type': 'result', 'is_error': True, 'result': 'usage limit reached'})
try: ns['room_ask'](ns['room_get']('war-room'), 'opus'); check('a claude error is reported with its reason', False)
except RuntimeError as e: check('a claude error is reported with its reason', 'usage limit reached' in str(e))
called = []; ns['claude_once'] = lambda *a, **k: called.append(1) or 'x'
out[0] = json.dumps({'type': 'result', 'result': 'hi', 'usage': {}}); ns['room_ask'](ns['room_get']('war-room'), 'claude')
check('the room never uses the Claude API key any more', called == [])
C['mode'] = 'local'; check('plan seats need Hybrid mode', not ns['room_seat_state']('opus')[0] and not ns['room_seat_state']('agy-opus')[0]); C['mode'] = 'hybrid'
ns['claude_code_exe'] = lambda: None; ns['agy_path'] = lambda: None
check('no claude / agy on the PC: the seats are off with a reason, still never free', not ns['room_seat_state']('opus')[0] and not ns['room_seat_state']('agy-opus')[0]
      and ns['room_paid']('agy-opus') and ns['room_paid']('opus') and 'not' in ns['room_seat_state']('agy-opus')[1])
subprocess.run = _run0; ns['DEMO'] = True

print('== Dispatch: the work order as a checked hand-off file')
k = mark('war-room'); v = post(action='draft', room='war-room'); idle('war-room')
d = ns['room_view'](ns['room_get']('war-room'))['draft']
check('a seat writes the draft; it comes back ready, as YAML built by the panel', d and d['state'] == 'ready' and d['by'] == 'Minerva' and d['yaml'].startswith('topic: "demo-work-order"') and isinstance(d['holds'], list))
import yaml as _yaml
y = _yaml.safe_load(d['yaml'])
check('the YAML loads and has every hand-off field', all(kk in y for kk in ('topic', 'written', 'session', 'goal', 'status', 'branch', 'last_commit', 'done', 'running_now', 'next_steps', 'files_touched',
                                                                         'dont_touch', 'waiting_on_owner', 'open_questions', 'notes')) and y['status'] == 'in_progress')
nasty = ns['room_yaml']({'topic': 'Fix: the "thing" & more!', 'goal': 'a: b\n- c #d {e} [f] `g` %h @i', 'next_steps': ['one: two', '* three', '', {'x': 1}], 'done': 'just one'}, ns['room_get']('war-room'))
yn = _yaml.safe_load(nasty)
check('awkward text cannot break the YAML', yn['topic'] == 'fix-the-thing-more' and yn['goal'] == 'a: b - c #d {e} [f] `g` %h @i' and yn['next_steps'][:2] == ['one: two', '* three'] and yn['done'] == ['just one'])
check('nothing is saved before his click', not glob.glob(os.path.join(ROOT, 'Handoff', '*.yaml')))
check('a hand-off that fails the check is refused and not saved', raises(ValueError, lambda: post(action='dispatch', room='war-room', yaml=d['yaml'].replace('next_steps:', 'later_steps:')))
      and not glob.glob(os.path.join(ROOT, 'Handoff', '*.yaml')) and ns['room_get']('war-room')['draft'] is not None)
v = post(action='dispatch', room='war-room', yaml=d['yaml'].replace('carry out what the room agreed on', 'step he typed in himself'))
files = glob.glob(os.path.join(ROOT, 'Handoff', 'HANDOFF-demo-work-order-*.yaml'))
check('his click saves the checked hand-off, with his own changes, and says so in the room', len(files) == 1 and 'step he typed in himself' in open(files[0], encoding='utf-8').read()
      and v['draft'] is None and any('Dispatched: the work order is saved as Handoff\\HANDOFF-demo-work-order-' in t for t in notes('war-room', k)))
check('Dispatch starts nothing: no runner request was written', not glob.glob(os.path.join(ROOT, 'Claude-Tasks', 'in', '*.json')))
post(action='draft', room='war-room'); v = post(action='draft_drop', room='war-room'); idle('war-room')
check('a draft can be thrown away', v['draft'] is None and ns['room_get']('war-room')['draft'] is None)
post(action='new', new='empty-one'); post(action='draft', room='empty-one'); idle('empty-one')
check('an empty room gives no work order, with a reason', ns['room_get']('empty-one')['draft']['state'] == 'failed' and 'Nothing was said' in ns['room_get']('empty-one')['draft']['error'])

print('== the page')
js = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', 'Panel', 'ui', 'x_room.js'), encoding='utf-8').read()
check('the page has the new controls', all(x in js for x in ('Board Rooms', 'rmDebate', 'rmAgy', 'rmNewPreset', 'rmSetBox', 'rmAttach', 'rmDisp', 'rmYaml', "data-act=\"hold\"", "action: 'dispatch'")))
print('%d ok, %d failed' % (ok, bad))
sys.exit(1 if bad else 0)
