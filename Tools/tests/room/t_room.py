import json
# t_room.py - AI Group Room v1 (parts\90s_room.py + ui\x_room.js, Dec 1 2026).
# Demo panel parts in a temp folder: every seat is a stand-in, no model, no GPU, no network, no real service is touched.
import os, sys, json, time, subprocess
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'stack-fixes'))
from lbtest import load
ok = bad = 0
def check(name, cond):
    global ok, bad
    if cond: ok += 1
    else: bad += 1; print('FAIL', name)
ns = load()
ME, MEN = ns['OWNER_ID'], ns['owner_name']()          # Dec 4 (modular-core): the owner's id comes from the install, not the code
ns['ROOM_W']['mock_delay'] = 0.02
ns['is_owner'] = lambda: True
ns['user_may_pay'] = lambda uid=None: True
post = lambda **b: ns['room_api_post'](None, b)
def idle(rid, t=8):
    end = time.time() + t
    while time.time() < end:
        R = ns['room_get'](rid)
        if not R['busy'] and not R['waiting'] and ns['ROOM_Q'].empty():
            time.sleep(0.08)
            if not R['busy'] and not R['waiting'] and ns['ROOM_Q'].empty(): return True
        time.sleep(0.02)
    return False
def said(rid, since=0): return [(x['from'], x['text']) for x in ns['room_get'](rid)['lines'] if x['id'] > since]
def froms(rid, since=0): return [f for f, _ in said(rid, since) if f != 'room']
def mark(rid): L = ns['room_get'](rid)['lines']; return L[-1]['id'] if L else 0

print('== plumbing')
check('GET route', ('GET', '/api/x/room') in ns['EXT']['routes'])
check('POST route', ('POST', '/api/x/room') in ns['EXT']['routes'])
check('page script', '/x/room.js' in ns['EXT']['scripts'])
js = os.path.join(ns['HERE'], 'ui', 'x_room.js')
check('x_room.js exists and calls the route', os.path.isfile(js) and '/api/x/room' in open(js, encoding='utf-8').read())
check('AI Room is in the TALK group', "'chat', 'room'," in open(os.path.join(ns['HERE'], 'ui', 'h_shell.js'), encoding='utf-8').read())
jsrc = open(js, encoding='utf-8').read()
check('chat heads: ROOM and THOTH heads go into the who-answers strip', all(x in jsrc for x in ("'lbWho'", 'data-rm', "'thoth', 'THOTH'", "'room', 'ROOM'")))
check('chat heads: the room box moves into the chat column and back', "conv.appendChild(wrap)" in jsrc and "$e('room').appendChild(wrap)" in jsrc)
check('styles hang on the room box, not on the page', '#room .' not in jsrc and '#rmWrap .rmSeat' in jsrc)
# Dec 4: the Chat page is laid out like Board Rooms (conversations list | chat | who answers + settings)
csrc = open(os.path.join(ns['HERE'], 'ui', 'h_chat.js'), encoding='utf-8').read()
ccss = open(os.path.join(ns['HERE'], 'ui', 'h_chat.css'), encoding='utf-8').read()
rsrc = open(os.path.join(ns['HERE'], 'ui', 'x_resize.js'), encoding='utf-8').read()
check('chat layout: conversations list on the left, who answers in the side panel', all(x in csrc for x in ('id="lbList"', 'class="lbBlk lbWhoBlk"', 'id="lbWho"', 'id="lbConvName"')) and csrc.index('id="lbList"') < csrc.index('id="lbConv"') < csrc.index('id="lbSide"'))
check('chat layout: narrow windows put the who row back on top, list and panel are drawers', 'placeWho' in csrc and "matchMedia('(max-width: 899px)')" in csrc and 'lbListOpen' in csrc and '#lbChat.lbListOpen #lbList' in ccss)
check('chat layout: the conversations list edge drags (and its width is remembered)', "id: 'chatList'" in rsrc and '--lbChatListW' in rsrc and 'var(--lbChatListW,240px) minmax(0,1fr) var(--lbChatSideW,320px)' in rsrc)
check('chat layout: ROOM / THOTH heads carry a name for the list', "<em>${name}</em>" in jsrc and "'Thoth'" in jsrc and "'AI Room'" in jsrc)
check('room id is made safe', ns['room_id_ok']('..\\Keys/My Room!') == 'keysmy-room')
check('room logs live under the temp root', ns['room_dir']().startswith(ns['_ROOT']))

print('== names')
m = ns['room_mentions']
check('@minerva and old @m40', m('hi @minerva')[0] == ['minerva'] and m('hi @m40')[0] == ['minerva'])
check('@thoth and old @bigbrain', m('@thoth @bigbrain')[0] == ['thoth'])
check('@all', m('@all hello') == ([], True))
check('an e-mail address is not a mention', m('mail me at bob@claude.com')[0] == [])
check('unknown @name ignored', m('@nobody hi')[0] == [])

print('== routing')
v = post(action='say', room='t1', text='hello there'); idle('t1')
check('default: only Minerva is ticked', [s['id'] for s in v['seats'] if s['checked']] == ['minerva'])
check('plain message -> Minerva only', froms('t1') == [ME, 'minerva'])
post(action='seats', room='t1', checked=['minerva', 'thoth', 'claude'])
k = mark('t1'); post(action='say', room='t1', text='plain again'); idle('t1')
check('plain message never wakes Thoth or Claude, even ticked', froms('t1', k) == [ME, 'minerva'])
k = mark('t1'); post(action='say', room='t1', text='@all what now'); idle('t1')
check('@all -> every ticked seat, once each, in order', froms('t1', k) == [ME, 'minerva', 'thoth', 'claude'])
post(action='seats', room='t1', checked=['minerva'])
k = mark('t1'); post(action='say', room='t1', text='@all again'); idle('t1')
check('@all leaves out unticked seats', froms('t1', k) == [ME, 'minerva'])
k = mark('t1'); post(action='say', room='t1', text='@claude just you'); idle('t1')
check('owner naming @claude wakes it (per-message opt-in)', froms('t1', k) == [ME, 'claude'])
ns['user_may_pay'] = lambda uid=None: False
k = mark('t1'); post(action='say', room='t1', text='@claude and @minerva'); idle('t1')
check('account without paid services: Claude left out', froms('t1', k) == [ME, 'minerva'] and any('not allowed' in t for f, t in said('t1', k) if f == 'room'))
ns['user_may_pay'] = lambda uid=None: True
try: post(action='say', room='t1', text='   '); check('empty message refused', False)
except ValueError: check('empty message refused', True)

print('== an AI cannot wake a paid seat')
post(action='seats', room='t2', checked=['minerva', 'claude'])
post(action='say', room='t2', text='please ask claude about it'); idle('t2')
check('Minerva wrote @claude', any(f == 'minerva' and '@claude' in t for f, t in said('t2')))
check('Claude did not answer', 'claude' not in froms('t2'))
check('the room says why', any(f == 'room' and 'Only you can wake a paid seat' in t for f, t in said('t2')))

print('== hop cap')
post(action='seats', room='t3', checked=['minerva', 'thoth'])
v = post(action='say', room='t3', text='debate this please'); idle('t3')
R = ns['room_get']('t3')
check('default cap is 2', R['cap'] == 2)
check('cap 2: Minerva, then 2 AI-to-AI turns, then stop', froms('t3') == [ME, 'minerva', 'thoth', 'minerva'])
check('room paused at the cap', R['paused'] and R['why'] == 'hop cap' and R['held'] == ['thoth'])
k = mark('t3'); post(action='continue', room='t3'); idle('t3')
check('Continue: the held turn runs and 2 more hops are allowed', froms('t3', k) == ['thoth', 'minerva', 'thoth'] and ns['room_get']('t3')['paused'])
post(action='cap', room='t3', cap=0)
k = mark('t3'); post(action='say', room='t3', text='debate once more'); idle('t3')
check('cap 0: no AI-to-AI turn at all, no pause', froms('t3', k) == [ME, 'minerva'] and not ns['room_get']('t3')['paused'])
post(action='cap', room='t3', cap=5)
k = mark('t3'); post(action='say', room='t3', text='debate longer'); idle('t3')
check('cap 5: 1 + 5 answers', froms('t3', k).count('minerva') + froms('t3', k).count('thoth') == 6)
try: post(action='cap', room='t3', cap=99); check('odd cap refused', False)
except ValueError: check('odd cap refused', True)
post(action='seats', room='t3', checked=['minerva']); post(action='cap', room='t3', cap=2)
k = mark('t3'); post(action='say', room='t3', text='debate with nobody'); idle('t3')
check('tagging an unticked seat does nothing', froms('t3', k) == [ME, 'minerva'])

print('== pause')
ns['ROOM_W']['mock_delay'] = 0.4
post(action='seats', room='t4', checked=['minerva', 'thoth', 'claude'])
post(action='say', room='t4', text='@all slow one'); time.sleep(0.1)
v = post(action='pause', room='t4'); idle('t4')
check('Pause: waiting turns dropped, answer in progress dropped', froms('t4') == [ME] and v['paused'] and v['why'] == 'you')
ns['ROOM_W']['mock_delay'] = 0.02
k = mark('t4'); post(action='say', room='t4', text='back again'); idle('t4')
check('writing again un-pauses', froms('t4', k) == [ME, 'minerva'] and not ns['room_get']('t4')['paused'])

print('== log file and context cap')
p = ns['room_log_path']('t1')
rows = [json.loads(l) for l in open(p, encoding='utf-8')]
check('log: one JSON line per message, ids count up', [r['id'] for r in rows] == list(range(1, len(rows) + 1)) and len(rows) == len(ns['room_get']('t1')['lines']))
check('log line has id, ts with date, from, to, text', all(k in rows[0] for k in ('id', 'ts', 'from', 'to', 'text')) and len(rows[0]['ts']) == 19)
tok = ns['room_get']('t1')['tokens']
ns['ROOMS'].clear()
R = ns['room_get']('t1')
check('room comes back from its log after a restart', len(R['lines']) == len(rows) and R['tokens'] == tok and tok > 0)
check('ticked seats and cap are remembered', ns['room_get']('t3')['checked'] == ['minerva'] and ns['room_get']('t3')['cap'] == 2)
for i in range(30): ns['room_add'](R, ME, 'filler %d' % i)
pm = ns['room_prompt'](R, 'minerva')
check('a turn sends only the last 20 lines', pm[1]['content'].count('[' + MEN + '] filler') == 20 and 'filler 29' in pm[1]['content'] and 'filler 9"' not in pm[1]['content'])
check('room notes are not sent to the AIs', 'Only you can wake' not in ns['room_prompt'](ns['room_get']('t2'), 'minerva')[1]['content'])
check('clean: thinking and own name prefix removed', ns['room_clean']('minerva', '<think>hm</think>[Minerva] hi') == 'hi')

print('== real seats (stand-ins for the checks, nothing started)')
ns['DEMO'] = False
AGY0 = ns['agy_path']; ns['agy_path'] = lambda: None      # no agy on this PC: Gemini is the key seat, as before
calls = []
class FakeP:
    def __init__(self, *a, **kw): calls.append(a)
subprocess.Popen = FakeP
asked = []
ROOM_ASK0 = ns['room_ask']
ns['room_ask'] = lambda R, seat: (asked.append(seat) or ('real %s' % seat, 10, 0.01 if seat == 'claude' else 0.0))
ns['port_open'] = lambda port: True
ns['thoth_state'] = lambda h=None, q=None: {'state': 'off'}
ns['claude_ready'] = lambda: None
ns['claude_code_exe'] = lambda: None      # Dec 3: the Claude seat is the claude command now (no API key)
post(action='seats', room='t5', checked=['minerva', 'thoth', 'claude'])
v = post(action='say', room='t5', text='@all status'); idle('t5')
check('Thoth off + Claude offline: both skipped, Minerva answers', froms('t5') == [ME, 'minerva'] and asked == ['minerva'])
check('skips are explained in the room', sum(1 for f, t in said('t5') if f == 'room' and 'skipped' in t) == 2)
check('the room never starts Thoth (no program started)', calls == [])
st = {s['id']: s for s in ns['room_view'](ns['room_get']('t5'))['seats']}
check('seat list shows Thoth and Claude off with a reason', not st['thoth']['on'] and not st['claude']['on'] and st['thoth']['why'] and st['minerva']['on'])
ns['thoth_state'] = lambda h=None, q=None: {'state': 'on'}; ns['claude_ready'] = lambda: ({}, {})
_c5 = {k: ns['CFG'].get(k) for k in ('online', 'mode')}; ns['claude_code_exe'] = lambda: 'C:/fake/claude.exe'; ns['CFG'].update(online=True, mode='hybrid')
k = mark('t5'); post(action='say', room='t5', text='@all again'); idle('t5')
check('all on: three answers', froms('t5', k) == [ME, 'minerva', 'thoth', 'claude'])
check('cost: only the paid seat adds dollars', abs(ns['room_get']('t5')['cost'] - 0.01) < 1e-9)
ns['CFG'].update(_c5)
def boom(R, seat): raise RuntimeError('model fell over')
ns['room_ask'] = boom
k = mark('t5'); post(action='say', room='t5', text='hello'); idle('t5')
check('a failed answer becomes a room note, room keeps working', any(f == 'room' and 'could not answer' in t for f, t in said('t5', k)) and not ns['room_get']('t5')['busy'])

print('== free online seats (stand-in keys, no network)')
check('@nemotron, @nvidia, @openrouter, @gemini are handles', m('@nemotron @nvidia @openrouter @gemini @google')[0] == ['nemotron', 'openrouter', 'gemini'])
C = ns['CFG']; keep = {k: C.get(k) for k in ('providers', 'online', 'mode')}
C['providers'] = {'nvidia': {'key': 'k-test'}, 'openrouter': {'key': 'k-test', 'model': 'nvidia/nemotron-3-ultra-550b-a55b:free'}}
C['online'] = True; C['mode'] = 'local'
seat = lambda rid: {x['id']: x for x in ns['room_view'](ns['room_get'](rid))['seats']}
st = seat('t6'); v6 = ns['room_view'](ns['room_get']('t6'))
check('a service with a key is listed and on', st['nemotron']['on'] and st['openrouter']['on'] and st['nemotron']['hosted'])
check('a service without a key is not listed, but named', 'groq' not in st and 'gemini' not in st and 'Groq' in v6['nokey'] and 'Gemini' in v6['nokey'])
check('free seats are not marked paid', not st['nemotron']['paid'] and not st['openrouter']['paid'])
check('the seat shows its model', 'nemotron-3-ultra' in st['nemotron']['what'])
C['online'] = False
check('online mode off: seat off with a reason', not seat('t6')['nemotron']['on'] and 'Online' in seat('t6')['nemotron']['why'])
C['online'] = True
sent = []
def fake_once(messages, pr=None, c=None, timeout=300, max_tokens=3000):
    sent.append((pr['id'] if pr else 'local', (c or {}).get('model'))); return '[Nemotron] hello from the net'
ns['chat_once'] = fake_once
a6 = ROOM_ASK0(ns['room_get']('t6'), 'nemotron')
check('a hosted seat calls its own service and model', sent == [('nvidia', 'nvidia/nemotron-3-ultra-550b-a55b')] and a6[0] == 'hello from the net' and a6[2] == 0.0)
turn = {'minerva': 'I am not sure. @nemotron can you check?', 'nemotron': 'Checked, it is fine.', 'openrouter': 'or here'}
ns['room_ask'] = lambda R, s: (asked.append(s) or (turn.get(s, 'ok'), 10, 0.0))
post(action='seats', room='t6', checked=['minerva', 'nemotron', 'openrouter'])
k = mark('t6'); post(action='say', room='t6', text='is this right?'); idle('t6')
check('plain message: Minerva first, and she may tag a free online seat', froms('t6', k) == [ME, 'minerva', 'nemotron'])
C['providers']['openrouter']['model'] = 'bigco/costly-model'
check('OpenRouter with a non-free model is a paid seat, Hybrid only', seat('t6')['openrouter']['paid'] and not seat('t6')['openrouter']['on'])
turn['minerva'] = 'Ask @openrouter.'
k = mark('t6'); post(action='say', room='t6', text='and now?'); idle('t6')
check('an AI cannot wake the paid OpenRouter model', froms('t6', k) == [ME, 'minerva'] and any('Only you can wake' in t for f, t in said('t6', k)))
post(action='seats', room='t6', checked=['openrouter'])
k = mark('t6'); post(action='say', room='t6', text='plain'); idle('t6')
check('a paid model is never the default seat', froms('t6', k) == [ME])
C['providers']['openrouter']['model'] = 'x/y:free'
post(action='seats', room='t7', checked=['nemotron', 'openrouter']); post(action='cap', room='t7', cap=2)
turn.update(nemotron='@openrouter your go', openrouter='@nemotron your go')
k = mark('t7'); post(action='say', room='t7', text='@all go'); idle('t7')
R7 = ns['room_get']('t7')
check('hop cap: turns already waiting are held, not run, once the room pauses', R7['paused'] and froms('t7', k) == [ME, 'nemotron', 'openrouter', 'openrouter'] and sum(1 for f, t in said('t7', k) if f == 'room' and 'Paused' in t) == 1 and R7['held'])
for kk, vv in keep.items():
    if vv is None: C.pop(kk, None)
    else: C[kk] = vv
check('page: online label and the seat colours', 'rmNet' in jsrc and "nemotron: '" in jsrc and 'j.nokey' in jsrc)

print('== library look-up for the local seats (stand-in library, no model)')
os.makedirs(ns['lib_path']('Archive'), exist_ok=True)
looked = []
def fake_lib(n, q, k=8, budget=14000):
    looked.append((n, q)); return [{'file': 'Local-Brain/2026-11-20 What_it_is.md', 'part': 2, 'score': 9.0, 'text': 'SECRET-NOTE: Local-Brain is the hub panel on the Dell.'}]
ns['lib_search'] = fake_lib
class FakePL:
    @staticmethod
    def names(): return {'local-brain': 'Local-Brain', 'robot': 'Robot'}
    @staticmethod
    def context(q, budget): return ('PAGE-LINE: Local-Brain has Neurons.', ['Local-Brain']) if 'local-brain' in q.lower() else ('', [])
ns['_proj_lookup'] = lambda: FakePL
ns['CFG']['room_libs'] = ['Archive', 'No-Such-Library']
R8 = ns['room_get']('t8')
ns['room_add'](R8, ME, '@all what do you think of local brain?', to=['all'])
pm, pt = ns['room_prompt'](R8, 'minerva'), ns['room_prompt'](R8, 'thoth')
check('Minerva and Thoth get the project page and the passages, word for word', all('SECRET-NOTE: Local-Brain is the hub panel on the Dell.' in x[0]['content'] and 'PAGE-LINE' in x[0]['content'] for x in (pm, pt)))
check('the passage carries its library and file name', '[Archive / Local-Brain/2026-11-20 What_it_is.md, part 2]' in pm[0]['content'])
check('one look-up per owner message, shared by the local seats', len(looked) == 1 and looked[0][0] == 'Archive' and '@' not in looked[0][1])
FREE = ('nemotron', 'openrouter', 'groq', 'cerebras', 'gemini')
check('no seat outside the house gets the passages from his chats and notes', all('SECRET-NOTE' not in ns['room_prompt'](R8, x)[0]['content'] for x in FREE + ('claude',)))
check('free online seats get the project page', all('PAGE-LINE' in ns['room_prompt'](R8, x)[0]['content'] for x in FREE))
check('Claude gets nothing from the library', 'PAGE-LINE' not in ns['room_prompt'](R8, 'claude')[0]['content'])
ns['CFG']['providers'] = {'openrouter': {'model': 'bigco/costly'}}
check('a paid OpenRouter model gets nothing either', 'PAGE-LINE' not in ns['room_prompt'](R8, 'openrouter')[0]['content'])
ns['CFG']['providers'] = {}; ns['CFG']['room_share_page'] = False
check('room_share_page off: the page stays in the house', 'PAGE-LINE' not in ns['room_prompt'](R8, 'groq')[0]['content'] and 'PAGE-LINE' in ns['room_prompt'](R8, 'minerva')[0]['content'])
ns['CFG']['room_share_page'] = True
check('an online seat asking first still makes one look-up', len(looked) == 1)
check('the room says what was looked up, once', sum(1 for f, t in said('t8') if f == 'room' and t.startswith('Looked up: ') and 'Projects / Local-Brain.md' in t and 'Archive / 2026-11-20 What_it_is.md' in t) == 1)
check('every seat is told what Local-Brain is', 'inside Local-Brain' in ns['room_prompt'](R8, 'groq')[0]['content'])
ns['room_add'](R8, ME, 'go ahead', to=['room'])
check('a short follow-up keeps the look-up before it (no new search, no new note)', 'SECRET-NOTE' in ns['room_prompt'](R8, 'minerva')[0]['content'] and len(looked) == 1 and sum(1 for f, t in said('t8') if t.startswith('Looked up')) == 1)
ns['room_add'](R8, ME, 'how do the neurons join the hub panel?', to=['room']); p3 = ns['room_prompt'](R8, 'minerva')[0]['content']
check('a new owner message is looked up again', len(looked) == 2)
check('a follow-up that names no project keeps the project page of the talk so far', 'PAGE-LINE' in p3)
ns['lib_search'] = lambda n, q, k=8, budget=14000: (looked.append((n, q)) or [{'file': 'Gemini/Fixing_ABS_Warping.md', 'part': 1, 'score': 99.0, 'text': 'OFF-TOPIC: bed adhesion.', 'by': 'meaning+words'},
                                                                                {'file': 'Archive/x.md', 'part': 1, 'score': 5.0, 'text': 'ON-TOPIC: the local-brain panel restarts safely.', 'by': 'words'}])
ns['room_add'](R8, ME, 'does a panel restart stop the asset queue or the neurons?', to=['room']); p4 = ns['room_prompt'](R8, 'minerva')[0]['content']
check('with a project in play, passages that do not mention it are dropped', 'ON-TOPIC' in p4 and 'OFF-TOPIC' not in p4)
R10 = ns['room_get']('t10'); ns['room_add'](R10, ME, 'how do I stop bed warping on prints?', to=['room']); p5 = ns['room_prompt'](R10, 'minerva')[0]['content']
check('no project: only passages that hold enough words of the question', 'OFF-TOPIC: bed adhesion' in p5 and 'ON-TOPIC' not in p5)
ns['lib_search'] = fake_lib; looked[:] = looked[:2]
check('online seats are told they cannot read files; local seats to write the facts out', 'never say you will review' in ns['room_prompt'](R8, 'groq')[0]['content'] and 'write the facts out' in ns['room_prompt'](R8, 'minerva')[0]['content'])
post(action='lookup', room='t8', on=False)
nl = len(looked)
check('Library box off: no look-up, no passages', 'SECRET-NOTE' not in ns['room_prompt'](R8, 'minerva')[0]['content'] and len(looked) == nl and not ns['room_view'](R8)['lookup'])
ns['ROOMS'].pop('t8'); check('the Library box is remembered', ns['room_get']('t8')['lookup'] is False and ns['room_get']('t9')['lookup'] is True)
rc = ns['room_clean']
check('clean: "Groq:", "**Groq:**" and "[Groq]:" in front are removed', rc('groq', 'Groq: hello') == 'hello' and rc('groq', '**Groq:** hello') == 'hello' and rc('groq', '[Groq]: hello') == 'hello' and rc('groq', 'groq : hello') == 'hello')
check('clean: the name inside a sentence stays, and the name of another seat stays', rc('groq', 'Groq is fast: yes') == 'Groq is fast: yes' and rc('groq', 'Minerva: hi') == 'Minerva: hi')
fake = 'I would like to review it.\n\n@groq, please share your assessment.\n' + '[' + MEN + '] Groq, please review the page.' + '\n@thoth, please share.\n[Thoth] Groq, go on.'
check('clean: a made-up turn for somebody else ends the answer', rc('groq', fake) == 'I would like to review it.\n\n@groq, please share your assessment.')
check('clean: "[Owner]" inside a sentence is not a cut', rc('groq', 'You wrote [Owner] in the log.') == 'You wrote [Owner] in the log.')
rp = 'Please share your assessment of the system based on the details.'
check('clean: the same long line again and again is kept once', rc('groq', 'Hi.\n%s\n%s\n%s\nBye.' % (rp, rp, rp)) == 'Hi.\n%s\nBye.' % rp)
R12 = ns['room_get']('t12'); ns['room_add'](R12, 'groq', 'x' * 5000); ns['room_add'](R12, ME, 'short one')
u12 = ns['room_prompt'](R12, 'minerva')[1]['content']
check('a very long room line is cut in the prompt', len(u12) < 1800 and 'cut, 3500 more characters' in u12 and 'short one' in u12)
for i in range(10): ns['room_add'](R12, ME, 'filler line %d' % i)
sm = ns['room_prompt'](R12, 'groq', small=True)
check('small prompt: 6 lines, no page', sm[1]['content'].count('[' + MEN + ']') == 6 and 'project page below' not in sm[0]['content'])
tries = []
def picky(messages, pr=None, c=None, timeout=300, max_tokens=3000):
    tries.append(messages)
    if len(tries) == 1: raise RuntimeError('Groq (free tier) answered 400: {"error":{"message":"Please reduce the length of the messages or completion.","code":"context_length_exceeded"}}')
    return 'short answer'
ns['chat_once'] = picky; ns['CFG']['providers'] = {'groq': {'key': 'k', 'model': 'tiny'}, 'google': {'key': 'k', 'model': 'odd'}}
a12 = ROOM_ASK0(R12, 'groq')
check('prompt too long for a small model: one second try with the small prompt', a12[0] == 'short answer' and len(tries) == 2 and tries[1][1]['content'].count('[' + MEN + ']') == 6)
tries[:] = []
def nosys(messages, pr=None, c=None, timeout=300, max_tokens=3000):
    tries.append(messages)
    if messages[0]['role'] == 'system': raise RuntimeError('Google AI Studio answered 400: Developer instruction is not enabled for models/x')
    return 'gemini here'
ns['chat_once'] = nosys
a13 = ROOM_ASK0(R12, 'gemini')
check('a model that takes no system message: second try with it folded into the user message', a13[0] == 'gemini here' and len(tries) == 2 and len(tries[1]) == 1 and tries[1][0]['role'] == 'user' and 'one seat in a group chat room' in tries[1][0]['content'])
def always(messages, pr=None, c=None, timeout=300, max_tokens=3000): raise RuntimeError('Groq answered 500: down')
ns['chat_once'] = always
try: ROOM_ASK0(R12, 'groq'); check('any other error is passed on, no second try', False)
except RuntimeError: check('any other error is passed on, no second try', True)
ns['CFG']['providers'] = {}
check('clean: a closing think tag alone', ns['room_clean']('minerva', 'let me see...</think>Hello') == 'Hello')
sentb = []
ns['http_json'] = lambda url, data=None, timeout=8: (sentb.append((url, data)) or {'choices': [{'message': {'content': 'hi'}}], 'usage': {'total_tokens': 42}})
a9 = ROOM_ASK0(ns['room_get']('t9'), 'minerva') if ns['room_add'](ns['room_get']('t9'), ME, 'hello') else None
check('Minerva is asked with thinking off and room for an answer', a9 == ('hi', 42, 0.0) and sentb[0][1]['chat_template_kwargs'] == {'enable_thinking': False} and sentb[0][1]['max_tokens'] >= 1000)
check('page: the Library box', "'rmLook'" in jsrc and "action: 'lookup'" in jsrc)

print('== Gemini through agy, the Google plan (stand-in program, nothing run)')
ns['agy_path'] = lambda: 'C:/fake/agy.exe'; C['online'] = True; C['mode'] = 'hybrid'; C['providers'] = {}
runs = []
class FakeRun:
    def __init__(self, out, err='', code=0): self.stdout, self.stderr, self.returncode = out, err, code
agy_out = ['warning: something' + chr(10) + json.dumps({'conversation_id': 'x', 'status': 'SUCCESS', 'response': '[Gemini] hello from the plan' + chr(10), 'usage': {'total_tokens': 9909}})]
_run0 = subprocess.run
subprocess.run = lambda args, **kw: (runs.append((args, kw)) or FakeRun(agy_out[0]))
g = seat('t13')['gemini']
check('agy installed: the Gemini seat is on without an API key, tagged plan, named-only', g['on'] and g['paid'] and g['plan'] and 'Google AI plan' in g['what'])
R13 = ns['room_get']('t13'); ns['room_add'](R13, ME, 'say "hi" to the room')
a13 = ROOM_ASK0(R13, 'gemini'); ar, kw = runs[0]
check('agy answer is read from its JSON line and cleaned', a13 == ('hello from the plan', 9909, 0.0))
check('agy is held tight: plan mode, sandbox, no auto-approve, empty temp folder, no typing into it', '--mode' in ar and ar[ar.index('--mode') + 1] == 'plan' and '--sandbox' in ar and '--dangerously-skip-permissions' not in ar
      and 'lb-room-agy' in kw['cwd'] and kw['stdin'] == subprocess.DEVNULL and ar[ar.index('--output-format') + 1] == 'json')
check('the prompt tells it to only talk, and has no double quotes', 'you only talk' in ar[2] and '"' not in ar[2] and "say 'hi' to the room" in ar[2])
ns['room_ask'] = lambda R, s: (asked.append(s) or ('@gemini what do you say?' if s == 'minerva' else 'ok', 10, 0.0))
post(action='seats', room='t13', checked=['minerva', 'gemini']); post(action='cap', room='t13', cap=2)
k = mark('t13'); post(action='say', room='t13', text='plain question'); idle('t13')
check('an AI cannot wake Gemini on the plan; it is never the default seat', froms('t13', k) == [ME, 'minerva'] and any('Only you can wake' in t for f, t in said('t13', k)))
k = mark('t13'); post(action='say', room='t13', text='@gemini your view?'); idle('t13')
check('naming @gemini (or @agy) wakes it', froms('t13', k)[:2] == [ME, 'gemini'] and m('@agy')[0] == ['gemini'])
C['mode'] = 'local'
check('not in Hybrid mode: the seat is off with a reason', not seat('t13')['gemini']['on'] and 'Hybrid' in seat('t13')['gemini']['why'])
C['mode'] = 'hybrid'; agy_out[0] = '{"status":"ERROR","error":"quota used up until 14:00"}'
try: ROOM_ASK0(R13, 'gemini'); check('an agy error is reported with its reason', False)
except RuntimeError as e: check('an agy error is reported with its reason', 'quota used up' in str(e))
C['room_gemini_agy'] = False
check('room_gemini_agy off: back to the key seat', not ns['room_agy']('gemini') and not ns['room_paid']('gemini'))
C['room_gemini_agy'] = True; subprocess.run = _run0; ns['agy_path'] = lambda: None; C['mode'] = keep.get('mode') or 'local'
check('page: the plan tag', "'plan' : 'paid'" in jsrc)

print('== a follow-up stays with the seat you were talking to')
ns['room_ask'] = lambda R, s: (asked.append(s) or ('ok from %s' % s, 10, 0.0))
C['providers'] = {'groq': {'key': 'k', 'model': 'm'}}; C['online'] = True
post(action='seats', room='t11', checked=['minerva', 'groq', 'claude']); post(action='cap', room='t11', cap=0)
k = mark('t11'); post(action='say', room='t11', text='first, plain'); idle('t11')
check('plain with nobody named: the first ticked free seat', froms('t11', k) == [ME, 'minerva'])
k = mark('t11'); post(action='say', room='t11', text='@groq what do you think?'); idle('t11')
k = mark('t11'); post(action='say', room='t11', text='go ahead and review it'); idle('t11')
check('plain after @groq goes to Groq, not Minerva', froms('t11', k) == [ME, 'groq'] and ns['room_view'](ns['room_get']('t11'))['plain_to'] == ['Groq'])
k = mark('t11'); post(action='say', room='t11', text='@claude your view?'); idle('t11')
k = mark('t11'); post(action='say', room='t11', text='and more?'); idle('t11')
check('a paid seat never sticks: plain after @claude goes to the free default', froms('t11', k) == [ME, 'minerva'])
k = mark('t11'); post(action='say', room='t11', text='@all everyone'); idle('t11')
k = mark('t11'); post(action='say', room='t11', text='thanks'); idle('t11')
check('@all does not stick', froms('t11', k) == [ME, 'minerva'])
post(action='say', room='t11', text='@groq again'); idle('t11'); post(action='seats', room='t11', checked=['minerva'])
k = mark('t11'); post(action='say', room='t11', text='still there?'); idle('t11')
check('an unticked seat does not stick', froms('t11', k) == [ME, 'minerva'])
C['providers'] = {}

print('== owner only')
ns['is_owner'] = lambda: False
try: post(action='say', room='t1', text='hi'); check('guest refused', False)
except PermissionError: check('guest refused', True)
print('%d ok, %d failed' % (ok, bad)); sys.exit(1 if bad else 0)
