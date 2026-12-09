# t_phone_room.py - phone app 2.7.6 (Dec 3): the AI Room on the phone + the "Hub, then phone" chat choice.
# Hub: phone ops "room" / "room_do" (parts\90t_room_phone.py) on the real panel parts in a temp folder, demo mode: every seat is
# a stand-in, no model, no GPU, no network. Phone: no phone here, so app.html's script is parsed, its take-over rule is run in
# node, and the screen / manifest are checked as text.
# Run: python Tools\tests\phone-room\t_phone_room.py
import os, sys, re, json, time, subprocess, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
WT = os.path.normpath(os.path.join(HERE, '..', '..', '..'))
SRC = os.path.join(WT, 'Android', 'src')
sys.path.insert(0, os.path.join(WT, 'Tools', 'tests', 'stack-fixes'))
import lbtest
lbtest.PANEL = os.path.join(WT, 'Panel')
R = []
def ok(name, cond, extra=''): R.append(bool(cond)); print(('PASS ' if cond else 'FAIL ') + name + (('  ' + str(extra)[:300]) if extra and not cond else ''))

ns = lbtest.load()
ns['ROOM_W']['mock_delay'] = 0.02
ns['phone_data'] = lambda: {'devices': {'d1': {'name': 'S20 phone'}}}
op = lambda o, **a: ns['phone_op']('d1', o, a)
def idle(rid, t=8):
    end = time.time() + t
    while time.time() < end:
        Rm = ns['room_get'](rid)
        if not Rm['busy'] and not Rm['waiting'] and ns['ROOM_Q'].empty():
            time.sleep(0.08)
            if not Rm['busy'] and not Rm['waiting'] and ns['ROOM_Q'].empty(): return True
        time.sleep(0.02)
    return False

# ---- read
v = op('room', room='pr1')
ok('op room: an empty room comes back with its seats', v.get('room') == 'pr1' and v['lines'] == [] and v['last'] == 0 and any(s['id'] == 'minerva' and s['checked'] for s in v['seats']), v)
ok('seat rows carry only what the phone shows', set(v['seats'][0]) == {'id', 'name', 'paid', 'plan', 'checked', 'on', 'why'})
ok('paid answers are off for phones by default', v['paid_ok'] is False)

# ---- say
r = op('room_do', action='say', room='pr1', text='hello from the phone')
ok('room_do say: the line is in the answer, from the owner', not r.get('error') and [x['text'] for x in r['lines'] if x['from'] == ns['OWNER_ID']] == ['hello from the phone'], r)
ok('the room went quiet again', idle('pr1'))
v = op('room', room='pr1')
ans = [x for x in v['lines'] if x['from'] == 'minerva']
ok('the ticked free seat answered, with its name for the phone', ans and ans[0]['name'] == 'Minerva' and ans[0]['text'], v['lines'])
ok('the same line is in the hub room log', os.path.isfile(ns['room_log_path']('pr1')) and 'hello from the phone' in open(ns['room_log_path']('pr1'), encoding='utf-8').read())
last = v['last']
ok('after = last: nothing new', op('room', room='pr1', after=last)['lines'] == [])
op('room_do', action='say', room='pr1', text='second'); idle('pr1')
n = op('room', room='pr1', after=last)['lines']
ok('after = last: only the new lines', n and all(x['id'] > last for x in n) and n[0]['text'] == 'second', n)
ok('empty text is refused', 'error' in op('room_do', action='say', room='pr1', text='   '))

# ---- paid seats
before = len(ns['room_get']('pr1')['lines'])
r = op('room_do', action='say', room='pr1', text='@claude what do you think?')
ok('naming a paid seat from the phone is refused while paid is off for phones', 'paid seat' in r.get('error', '') and 'Claude' in r['error'], r)
ok('... and nothing was written to the room', len(ns['room_get']('pr1')['lines']) == before)
r = op('room_do', action='seats', room='pr1', checked=['minerva', 'thoth', 'claude'])
ck = [s['id'] for s in r['seats'] if s['checked']]
ok('ticking: free seats yes, a paid seat not from the phone', ck == ['minerva', 'thoth'], ck)
ok('the ticks are saved for the hub page too', json.load(open(ns['room_meta_path']('pr1'), encoding='utf-8'))['checked'] == ['minerva', 'thoth'])
with ns['ROOM_LOCK']: ns['room_get']('pr1')['checked'] = ['minerva', 'claude']          # ticked on the hub
r = op('room_do', action='say', room='pr1', text='@all quick one')
ok('@all with a paid seat ticked on the hub is refused too', 'paid seat' in r.get('error', ''), r)
r = op('room_do', action='seats', room='pr1', checked=['minerva', 'claude'])
ok('a paid seat ticked on the hub stays ticked when the phone saves the ticks', [s['id'] for s in r['seats'] if s['checked']] == ['minerva', 'claude'])
ns['CFG']['remote_paid'] = True; ns['CFG']['mode'] = 'hybrid'
r = op('room_do', action='say', room='pr1', text='@claude now you may')
ok('with paid allowed for phones (and Hybrid) the paid seat may be named', not r.get('error') and r['paid_ok'] is True, r)
idle('pr1'); ns['CFG']['remote_paid'] = False

# ---- pause / continue, bad input, other ops
r = op('room_do', action='pause', room='pr1')
ok('pause: paused, with a note that names the phone', r['paused'] and any('Paused by you (phone)' in x['text'] for x in ns['room_get']('pr1')['lines']))
r = op('room_do', action='continue', room='pr1')
ok('continue: running again', r['paused'] is False)
ok('an unknown action is refused', 'error' in op('room_do', action='new', room='pr1'))
ok('a first read sends at most %d lines' % ns['ROOM_PHONE_LINES'], len(op('room', room='pr1')['lines']) <= ns['ROOM_PHONE_LINES'])
Rm = ns['room_get']('pr2')
for i in range(ns['ROOM_PHONE_LINES'] + 15): ns['room_add'](Rm, 'room', 'x' * 7000 if i == ns['ROOM_PHONE_LINES'] + 14 else 'n%d' % i)
v = op('room', room='pr2')
ok('a long room: the newest lines, long text cut', len(v['lines']) == ns['ROOM_PHONE_LINES'] and v['lines'][-1]['id'] == v['last'] and len(v['lines'][-1]['text']) == ns['ROOM_PHONE_TEXT'])
ok('"room_do" is a change op (look-only phone away cannot post), "room" is not', 'room_do' in ns['PHONE_CHANGES'] and 'room' not in ns['PHONE_CHANGES'])
ok('other phone ops still pass through (glia, house)', 'jobs' in op('glia') and op('house', watch={'on': False}).get('ok'))
ok('the hub page route is untouched', ('POST', '/api/x/room') in ns['EXT']['routes'])

# ---- the phone side
html = open(os.path.join(SRC, 'assets', 'app.html'), encoding='utf-8').read()
js = '\n'.join(re.findall(r'<script>(.*?)</script>', html, re.S))
f = tempfile.NamedTemporaryFile('w', suffix='.js', delete=False, encoding='utf-8'); f.write(js); f.close()
p = subprocess.run(['node', '--check', f.name], capture_output=True, text=True)
ok('app.html script parses (node --check)', p.returncode == 0, p.stderr[-400:])
ok('nav has the Room tab and show() knows it', '<button data-t="room">Room</button>' in html and 'room: drawRoom' in html)
ok('the Room screen reads with op room and posts with room_do', "req('room'," in html and "req('room_do'," in html)
ok('chat menu has "Hub, then phone", sent to the hub as auto', '<option value="hubfirst">Hub, then phone</option>' in html and "W === 'hubfirst' ? 'auto' : W" in html)
m = re.search(r'function phoneTakesOver\(.*?\n}', js, re.S)
ok('the take-over rule is one function', bool(m))
cases = [('hubfirst', {'error': 'Daily limit for this phone reached.'}, True, True), ('hubfirst', {'answer': '  '}, True, True),
         ('hubfirst', {'answer': 'hi'}, True, False), ('hubfirst', {'error': 'timed out'}, False, False),
         ('auto', {'error': 'Daily limit for this phone reached.'}, True, False), ('auto', {'error': 'The hub did not answer'}, True, True),
         ('auto', {'answer': ''}, True, False), ('local', {'error': 'connect failed'}, True, True)]
node = (m.group(0) if m else '') + '\nconsole.log(JSON.stringify(%s.map(c => phoneTakesOver(c[0], c[1], c[2]))));' % json.dumps([c[:3] for c in cases])
p = subprocess.run(['node', '-e', node], capture_output=True, text=True)
got = json.loads(p.stdout) if p.returncode == 0 and p.stdout.strip() else None
ok('take-over rule: hub-then-phone on any missing answer, the other choices only when the hub is out of reach, never without a model', got == [c[3] for c in cases], (got, p.stderr[-200:]))
man = open(os.path.join(SRC, 'AndroidManifest.xml'), encoding='utf-8').read()
ok('manifest: 2.7.6 / code 17', 'versionCode="17"' in man and 'versionName="2.7.6"' in man)

print('%d/%d passed' % (sum(R), len(R)))
sys.exit(0 if all(R) else 1)
