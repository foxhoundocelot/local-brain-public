# Corpus Callosum on Local-Brain (Nov 26): parts\89zzzz_callosum.py on the real panel functions, temp folders, fake heartbeats.
# Card names from the heartbeat (am5:5060, am5:2060s); a chat's live hold keeps Local-Brain's picture / shape / paint off that
# card (and am5:* off the whole PC), a stale hold or an lb-* file does not, the switch turns it off; the P40 slot waits for a
# chat's dell:p40; Local-Brain's own jobs are posted as lb-* files and cleared when they end; the page route answers.
# Run: python Tools\tests\callosum\t_callosum_panel.py
import os, sys, json, time, glob, datetime as dt
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'stack-fixes'))
from lbtest import load
R = []
def ok(name, cond, extra=''): R.append(bool(cond)); print(('PASS ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra else ''))
J = os.path.join
ns = load(); root = ns['_ROOT']
ns['QUEUE'] = J(root, 'Queue'); os.makedirs(J(root, 'Queue', 'State'), exist_ok=True)
ns['DEMO'] = False
ns['port_open'] = lambda port: False                      # no ComfyUI here
C = ns['CBM']
ok('helper loaded into the panel', C is not None and ns['CB']['error'] == '', ns['CB']['error'])
ok('board folder is under LOCALAI_ROOT', ns['CB_DIR'] == J(root, 'Callosum'))
def gpu(name, used=500, total=8188): return {'name': name, 'temp': 50, 'util': 0, 'mem': used, 'mem_total': total}
def beat(name, gpus):
    return {'name': name, 'id': name, 'neuron': '2.10.4', 'hw': {'gpus': gpus, 'on_battery': False}, 'actions': ['draw_picture'],
            'roles': [{'role': 'pictures', 'engine': 'comfyui', 'state': 'ready', 'models': []}], 'pic': {}}
NODES = ns['NODES']
NODES['n1'] = {'beat': beat('STORAGE-PC', [gpu('Tesla M40 24GB')]), 't': time.time(), 'ip': '127.0.0.1'}
NODES['n2'] = {'beat': beat('AM5-PC', [gpu('GeForce RTX 5060'), gpu('GeForce RTX 2060 SUPER')]), 't': time.time(), 'ip': '127.0.0.1'}
NODES['n3'] = {'beat': beat('NEWPC', [gpu('GeForce GTX 1660 Ti')]), 't': time.time(), 'ip': '127.0.0.1'}
rec = lambda job, node, **k: dict({'job': job, 'name': job, 'node': node, 'at': time.time()}, **k)

# ---- names
ok('card names: am5:5060 / am5:2060s', ns['cb_card']('n2', 0) == 'am5:5060' and ns['cb_card']('n2', 1) == 'am5:2060s')
ok('card names: z440:m40', ns['cb_card']('n1', 0) == 'z440:m40')
ok('card names: unknown PC = name without desktop-, 1660ti', ns['cb_card']('n3', 0) == 'newpc:1660ti', ns['cb_card']('n3', 0))
ok('card names: card not in the heartbeat = cardN', ns['cb_card']('n1', 3) == 'z440:card3')
ns['CFG']['callosum_pcs'] = {'NEWPC': 'shop'}
ok('callosum_pcs overrides the PC name', ns['cb_card']('n3', 0) == 'shop:1660ti')

# ---- respecting chats' holds
def chat(name, holds, mins):
    now = C.now_dt()
    C.post(name, holds, 'test run', now + dt.timedelta(minutes=mins), 'hub-pc', '', ns['CB_DIR'])
    ns['CB']['cache'] = (0, None)
chat('kc-chat', ['am5:2060s'], 20)
ok('chat holds am5:2060s: card 1 refused', not ns['card_hold']('n2', 1, rec('tsg1', 'AM5-PC', shape=True)) and ('n2', 1) not in ns['PIC_CARD'])
ok('... and the wait is noted for the page', 'kc-chat' in ns['CB']['last'])
ok('chat holds am5:2060s: card 0 (5060) still fine', ns['card_hold']('n2', 0, rec('pic1', 'AM5-PC')) and 'n2' in ns['PIC_NODE'])
ns['pic_release']('n2', 'pic1')
chat('kc-chat', ['am5:*'], 20)
ok('am5:* keeps pic_hold off the 5060', not ns['pic_hold']('n2', rec('pic2', 'AM5-PC')) and 'n2' not in ns['PIC_NODE'])
ok('am5:* does not touch the Z440', ns['pic_hold']('n1', rec('pic3', 'STORAGE-PC')))
ns['pic_release']('n1', 'pic3')
chat('kc-chat', ['am5:*'], -20)
ok('stale chat hold: the card is free again', ns['pic_hold']('n2', rec('pic4', 'AM5-PC')))
ns['pic_release']('n2', 'pic4')
chat('kc-chat', ['am5:5060'], 20)
ns['CFG']['callosum_respect'] = False
ok('callosum_respect off: chat holds ignored', ns['pic_hold']('n2', rec('pic5', 'AM5-PC')))
ns['pic_release']('n2', 'pic5'); ns['CFG']['callosum_respect'] = True
C.release('kc-chat', root=ns['CB_DIR'])
chat('lb-cards', ['am5:5060'], 20)
ok('an lb-* file (Local-Brain itself) does not block Local-Brain', ns['pic_hold']('n2', rec('pic6', 'AM5-PC')))
ns['pic_release']('n2', 'pic6'); C.release('lb-cards', root=ns['CB_DIR']); ns['CB']['cache'] = (0, None)
chat('p40-chat', ['dell:p40'], 20)
ok('P40 slot waits while a chat holds dell:p40', 'p40-chat' in ns['p40_slot_why'](), ns['p40_slot_why']())
C.release('p40-chat', root=ns['CB_DIR']); ns['CB']['cache'] = (0, None)
ok('P40 slot: back to its own reasons after release', 'p40-chat' not in ns['p40_slot_why']())

# ---- posting Local-Brain's own jobs
def lb(name): return C.read_chat(name, ns['CB_DIR']) or {}
ns['cb_post_tick']()
ok('first tick with nothing running writes no new lb files', not os.path.exists(J(ns['CB_DIR'], 'chats', 'lb-runner.json')))
ns['card_hold']('n2', 1, rec('shape_rock', 'AM5-PC', shape=True))
ns['pic_hold']('n1', rec('pic_tree', 'STORAGE-PC'))
ns['cb_post_tick']()
e = lb('lb-cards')
ok('lb-cards posts both cards', sorted(e.get('holds') or []) == ['am5:2060s', 'z440:m40'], e.get('holds'))
ok('lb-cards says what each does', 'shape shape_rock on am5:2060s' in e.get('doing', '') and 'picture pic_tree on z440:m40' in e.get('doing', ''), e.get('doing'))
b = {x['chat']: x for x in C.board(ns['CB_DIR'])}
ok('lb-cards is live with a ~10 min heartbeat', b['lb-cards']['status'] == 'live' and 9 <= b['lb-cards']['mins_left'] <= 10)
ok('a chat now sees the panel job on the board', [x['chat'] for x in C.who_has('am5:2060s', ns['CB_DIR'])] == ['lb-cards'])
t0 = os.path.getmtime(J(ns['CB_DIR'], 'chats', 'lb-cards.json')); time.sleep(0.05)
ns['cb_post_tick']()
ok('unchanged and fresh: not rewritten every tick', os.path.getmtime(J(ns['CB_DIR'], 'chats', 'lb-cards.json')) == t0)
ns['card_release']('n2', 1, 'shape_rock'); ns['pic_release']('n1', 'pic_tree')
ns['cb_post_tick']()
e = lb('lb-cards')
ok('jobs ended: lb-cards back to idle', e.get('holds') == [] and e.get('doing') == 'idle')
# tag team
ns['card_hold']('n2', 0, rec('tagteam-AM5-PC', 'AM5-PC', tt=True, edit=True))
ns['card_hold']('n2', 1, rec('tagteam-AM5-PC', 'AM5-PC', tt=True, edit=True))
ns['cb_post_tick']()
e = lb('lb-tagteam')
ok('tag team posts both cards and LM Studio', sorted(e.get('holds') or []) == ['am5:2060s', 'am5:5060', 'am5:lmstudio'], e.get('holds'))
ok('tag team is not in lb-cards', lb('lb-cards').get('holds') == [])
ns['card_release']('n2', 0, 'tagteam-AM5-PC'); ns['card_release']('n2', 1, 'tagteam-AM5-PC')
# runner + asset queue
ns['runner_state'] = lambda: {'lanes': [{'lane': 'STORAGE-PC', 'busy': 'kc_walk_test (unity_check)', 'secs': 40, 'last': ''}, {'lane': 'free', 'busy': None}]}
ns['_p40_claims_live'] = lambda: ['rock_01 picture']
ns['cb_post_tick']()
ok('runner lane busy: lb-runner holds dell:runner', lb('lb-runner').get('holds') == ['dell:runner'] and 'kc_walk_test' in lb('lb-runner').get('doing', ''))
ok('Run-Queue on the P40: lb-queue holds dell:queue and dell:p40', lb('lb-queue').get('holds') == ['dell:queue', 'dell:p40'])
ok('tag team ended: lb-tagteam idle', lb('lb-tagteam').get('holds') == [])
ns['runner_state'] = lambda: {'lanes': []}; ns['_p40_claims_live'] = lambda: []
ns['cb_post_tick']()
ok('all done: every lb file idle', all(lb(n).get('holds') == [] for n in ('lb-cards', 'lb-tagteam', 'lb-queue', 'lb-runner')))
# a held file left by an earlier run is cleared on the first tick
C.post('lb-runner', ['dell:runner'], 'old run', C.now_dt() + dt.timedelta(minutes=5), root=ns['CB_DIR'])
ns['CB']['posted'].clear()
ns['cb_post_tick']()
ok('after a restart: a leftover held lb file is cleared', lb('lb-runner').get('holds') == [])

# ---- the page
chat('kc-chat', ['z440:unity'], 15); chat('old-chat', ['msi:3060'], -40)
C.message('paint-chat', 'kc-chat', 'z440:unity', 'a build', root=ns['CB_DIR'])
s = ns['cb_state']()
st = {x['chat']: x['status'] for x in s['board']}
ok('page state: live, stale and idle rows', st.get('kc-chat') == 'live' and st.get('old-chat') == 'stale' and st.get('lb-cards') == 'idle', st)
ok('page state: inbox counts', s['inbox'] == {'kc-chat': 1})
ok('page state: no file paths sent to the page', all('file' not in x for x in s['board']))
ok('route and script registered', ('GET', '/api/x/callosum') in ns['EXT']['routes'] and '/x/callosum.js' in ns['EXT']['scripts'])
ok('runner tool callosum is read-only', 'callosum' in ns['EXT']['runner'] and ns['RUNNER_READ_ONLY']['callosum']({}))
ok('background loop registered', ns['cb_loop'] in ns['EXT']['bg'])
ok('page script exists', os.path.isfile(J(ns['HERE'], 'ui', 'x_callosum.js')))

# ---- Dec 8: per-part bookings on the panel side
for f in glob.glob(J(ns['CB_DIR'], 'chats', '*.json')): os.remove(f)
ns['CB']['cache'] = (0, None)
chat('c-one', ['z440:cpu'], 20)
ok('a chat on 1 of 2 CPU shares: Local-Brain may still use the CPU', ns['cb_chat_holder']('z440:cpu') is None)
chat('lb-glia', ['z440:cpu'], 20)
ok('... once the CPU is full (chat + Local-Brain), the chat is named', (ns['cb_chat_holder']('z440:cpu') or {}).get('chat') == 'c-one')
chat('c-one', ['z440:m40'], 20)
ok('a card is still one at a time', (ns['cb_chat_holder']('z440:m40') or {}).get('chat') == 'c-one')
chat('c-one', [], 20); C.release('lb-glia', root=ns['CB_DIR']); ns['CB']['cache'] = (0, None)
bp = ns['cb_part_blocker']
chat('kc-chat', ['am5:5060'], 20)
ok('runner part check: a chat\'s card blocks another chat\'s job', 'kc-chat' in bp('AM5-PC', '5060', 'paint-chat'))
ok('... not the same chat\'s own job', bp('AM5-PC', '5060', 'kc-chat') == '')
ok('... and not another part of that PC', bp('AM5-PC', '2060s', 'paint-chat') == '')
chat('kc-chat', ['am5:cpu'], 20)
ok('runner part check: CPU 1 of 2 shares used by a chat: free', bp('AM5-PC', 'cpu', 'x', 0, 2) == '')
ok('runner part check: plus one runner job = full', 'slot' in bp('AM5-PC', 'cpu', 'x', 1, 2))
C.post('w-chat', ['am5:*'], 'driver update', C.now_dt() + dt.timedelta(minutes=20), 'x', 'whole PC: driver update', ns['CB_DIR']); ns['CB']['cache'] = (0, None)
ok('runner part check: a whole-PC booking blocks every part', 'whole PC' in bp('AM5-PC', 'igpu', 'x'))
C.release('w-chat', root=ns['CB_DIR']); C.release('kc-chat', root=ns['CB_DIR']); ns['CB']['cache'] = (0, None)
# slots.json and the runner's parts on the board
ns['runner_state'] = lambda: {'lanes': [{'lane': 'STORAGE-PC', 'busy': 'u1 (node_run)'}, {'lane': 'STORAGE-PC#u2', 'busy': 'u2 (node_run)'}],
                              'unity': {'STORAGE-PC': {'slots': 2}, 'AM5-PC': {'slots': 1}}}
ns['runner_parts_now'] = lambda: {'STORAGE-PC': [['unity'], ['unity'], ['cpu']]}
ns['cb_post_tick'](force=True)
sj = json.load(open(J(ns['CB_DIR'], 'slots.json'), encoding='utf-8'))
ok('slots.json written from the runner\'s Unity slots', sj.get('z440') == {'unity': 2} and sj.get('am5') == {'unity': 1}, sj)
ok('chats\' claims now see 2 Unity slots on the Z440', C.slots('z440:unity', ns['CB_DIR']) == 2)
ok('lb-runner posts each build\'s Unity slot and the CPU job, never the whole PC',
   lb('lb-runner').get('holds') == ['dell:runner', 'z440:unity', 'z440:unity#2', 'z440:cpu'], lb('lb-runner').get('holds'))
ok('two runner builds fill the Z440: a chat\'s claim is refused', not C.claim('kc-chat', ['z440:unity'], mins=5, root=ns['CB_DIR'])[0])
ok('... but the Z440\'s other parts are free to book', C.claim('kc-chat', ['z440:m40', 'z440:blender'], mins=5, root=ns['CB_DIR'])[0])
s = ns['cb_state']()
z = next((p for p in s.get('pcs') or [] if p['pc'] == 'z440'), {})
ok('page: one plain line per PC, partly in use with what is free', z.get('state') == 'partly' and 'Still free:' in z.get('text', ''), z)
ns['runner_state'] = lambda: {'lanes': []}; ns['runner_parts_now'] = lambda: {}
C.release('kc-chat', root=ns['CB_DIR'])

print('\n%d/%d passed' % (sum(R), len(R)))
sys.exit(0 if all(R) else 1)
