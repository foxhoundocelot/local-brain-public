# Per-card claims tests (Nov 24, Panel\PLAN-per-card-claims.md) on the real panel functions, temp folders, fake heartbeats.
# One-card PC behaves as before; a two-card PC runs a card-0 job and TripoSG on card 1 at once; late results free only their
# own card; tag team takes every card or none; chat pauses only for a job on its card; the cards page has one row per card.
import os, sys, json, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lbtest import load
R = []
def ok(name, cond, extra=''): R.append(bool(cond)); print(('PASS ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra else ''))
J = os.path.join
ns = load(); root = ns['_ROOT']; SD = J(root, 'Queue', 'State'); os.makedirs(SD, exist_ok=True)
ns['QUEUE'] = J(root, 'Queue')
ns['DEMO'] = False
ns['CFG']['nodes_on'] = True
def gpu(name, used, total=8188): return {'name': name, 'temp': 50, 'util': 0, 'mem': used, 'mem_total': total}
def beat(name, gpus):
    return {'name': name, 'id': name, 'neuron': '2.10.4', 'hw': {'gpus': gpus, 'on_battery': False}, 'actions': ['draw_picture'],
            'roles': [{'role': 'pictures', 'engine': 'comfyui', 'state': 'ready', 'models': []}], 'pic': {}}
NODES = ns['NODES']
NODES['n1'] = {'beat': beat('ONECARD', [gpu('GeForce RTX 3060', 500)]), 't': time.time(), 'ip': '127.0.0.1'}
NODES['n2'] = {'beat': beat('AM5-PC', [gpu('GeForce RTX 5060', 500), gpu('GeForce RTX 2060 SUPER', 300)]), 't': time.time(), 'ip': '127.0.0.1'}
ns['nodes_saved']().update({'n1': {'approved': True, 'name': 'ONECARD'}, 'n2': {'approved': True, 'name': 'AM5-PC'}})
PN, PC = ns['PIC_NODE'], ns['PIC_CARD']
rec = lambda job, **k: dict({'job': job, 'name': job, 'node': 'x', 'at': time.time()}, **k)

# ---- one card: exactly as before
ok('one card: card 0 hold is PIC_NODE', ns['card_hold']('n1', 0, rec('a')) and PN.get('n1', {}).get('job') == 'a' and not PC)
ok('one card: second job refused', not ns['pic_hold']('n1', rec('b')) and not ns['card_hold']('n1', 0, rec('b')))
ok('one card: late result of another job frees nothing', not ns['card_release']('n1', 0, 'b') and 'n1' in PN)
ok('one card: pc_busy names the job', ns['pc_busy']('n1') == 'a')
ok('one card: own release frees it', ns['pic_release']('n1', 'a') and 'n1' not in PN and ns['pc_busy']('n1') == '')
ok('one card: card_for defaults to 0', ns['card_for']('ONECARD', 'triposg') == 0)
ok('one card: card 1 not in the heartbeat -> None', ns['card_free_mb']('n1', 1) is None)
ok('one card: free MB from the heartbeat', ns['card_free_mb']('n1', 0) == 8188 - 500)

# ---- two cards: two jobs at once, each frees only its own
ok('two cards: picture on card 0', ns['card_hold']('n2', 0, rec('pic1')))
ok('two cards: TripoSG on card 1 at the same time', ns['card_hold']('n2', 1, rec('tsg1', shape=True)))
ok('two cards: card 1 refuses a second job', not ns['card_hold']('n2', 1, rec('tsg2')))
ok('two cards: late card-1 result with the wrong job frees nothing', not ns['card_release']('n2', 1, 'pic1') and ('n2', 1) in PC and 'n2' in PN)
ok('two cards: card 1 release leaves card 0 held', ns['card_release']('n2', 1, 'tsg1') and ('n2', 1) not in PC and PN['n2']['job'] == 'pic1')
ns['card_hold']('n2', 1, rec('tsg3'))
ns['pic_release']('n2', 'pic1')
ok('two cards: pc_busy is true with only card 1 held', ns['pc_busy']('n2') == 'tsg3')
ns['card_release']('n2', 1, 'tsg3')
ok('two cards: all free', ns['pc_busy']('n2') == '' and not PC)

# ---- tsg_card: which card TripoSG gets
CFG = ns['CFG']; tc = ns['tsg_card']
ok('tsg_card: no card_jobs -> card 0 (as before)', tc('n2', 'AM5-PC') == 0)
CFG['card_jobs'] = {'am5-pc': {'triposg': 1}}
ok('tsg_card: card_jobs triposg 1 -> card 1 (name case does not matter)', tc('n2', 'AM5-PC') == 1)
NODES['n2']['beat']['hw']['gpus'] = [gpu('GeForce RTX 5060', 500)]
ok('tsg_card: card 1 gone from the heartbeat -> card 0', tc('n2', 'AM5-PC') == 0)
NODES['n2']['beat']['hw']['gpus'] = [gpu('GeForce RTX 5060', 500), gpu('GeForce RTX 2060 SUPER', 6500)]
ok('tsg_card: card 1 full of chat model, chat not pinned -> still card 1 (the job unloads LM Studio)', tc('n2', 'AM5-PC') == 1)
CFG['chat_card'] = {'AM5-PC': 0}
ok('tsg_card: card 1 full, chat pinned to card 0 -> wait (None)', tc('n2', 'AM5-PC') is None)
ok('card_unloads_chat: job on card 1, chat on card 0 -> no unload', ns['card_unloads_chat']('AM5-PC', 1) is False)
CFG['chat_card'] = {'AM5-PC': 1}
NODES['n2']['beat']['hw']['gpus'][1]['mem'] = 300
ns['NODE_BUSY']['n2'] = 1
ok('tsg_card: chat pinned to card 1 and answering -> wait', tc('n2', 'AM5-PC') is None)
ns['NODE_BUSY']['n2'] = 0
ok('tsg_card: chat pinned to card 1, idle -> card 1, unloads chat', tc('n2', 'AM5-PC') == 1 and ns['card_unloads_chat']('AM5-PC', 1))
CFG['chat_card'] = {}
ok('card_unloads_chat: chat not pinned -> always unload (old behaviour)', ns['card_unloads_chat']('AM5-PC', 0) and ns['card_unloads_chat']('ONECARD', 0))

# ---- tsg_handout end to end: card 0 busy with a picture, TripoSG still starts on card 1
def shapejob(name):
    d = J(SD, name); os.makedirs(d, exist_ok=True)
    json.dump({'name': name, 'seed': 7, 'order': 1, 'batch': '20261124-1'}, open(J(d, 'shapejob.json'), 'w'))
    open(J(d, 'cut.png'), 'wb').write(b'x'); open(J(d, 'engine.txt'), 'w').write('triposg'); return d
STARTED = []
ns['_bh_thread'] = lambda fn, *a: STARTED.append((fn.__name__, a))
d1 = shapejob('prop_crate_a')
ns['pic_hold']('n2', rec('picture_on_5060'))
ns['tsg_handout']()
held1 = PC.get(('n2', 1)) or {}
ok('handout: TripoSG went to card 1 while card 0 draws', STARTED and STARTED[-1][1][0].get('card') == 1 and held1.get('shape') and PN['n2']['job'] == 'picture_on_5060', held1)
tr = STARTED[-1][1][0] if STARTED else {}
ok('handout: the claim names the job', json.load(open(J(d1, 'shape.claim'))).get('job') == tr.get('jid'))
# tsg_run: script gets card 1 and the right unload flag; its finish frees card 1 only
SCRIPTS = []
ns['node_run'] = lambda who, ps, t=0, w=0: (SCRIPTS.append(ps), {'ok': True, 'out': 'sent'})[1]
ns['_bh_my_ip'] = lambda ip: '127.0.0.1'
tr['unload'] = False
ns['tsg_run'](tr)
ok('tsg_run: script uses card 1', SCRIPTS and "CUDA_VISIBLE_DEVICES = '1'" in SCRIPTS[-1] and '--id=1 ' in SCRIPTS[-1])
ok('tsg_run: no LM Studio unload when chat is on the other card', SCRIPTS and '-and $false)' in SCRIPTS[-1] and '__' not in SCRIPTS[-1].replace('__file__', ''))
ok('tsg_run: finishing frees card 1, card 0 stays held', ('n2', 1) not in PC and PN.get('n2', {}).get('job') == 'picture_on_5060')
ns['pic_release']('n2', 'picture_on_5060')
# old behaviour: no card_jobs, card 0 busy -> TripoSG waits
CFG['card_jobs'] = {}
d2 = shapejob('prop_crate_b'); n0 = len(STARTED)
ns['TSG']['jobs'].clear()
ns['pic_hold']('n2', rec('picture_again'))
ns['tsg_handout']()
ok('handout: no card_jobs and card 0 busy -> waits, as before', len(STARTED) == n0 and not os.path.exists(J(d2, 'shape.claim')))
ns['pic_release']('n2', 'picture_again')
ns['tsg_handout']()
ok('handout: no card_jobs, card 0 free -> card 0, as before', len(STARTED) == n0 + 1 and STARTED[-1][1][0].get('card') == 0 and 'n2' in PN and not PC)
ns['card_release']('n2', 0, STARTED[-1][1][0]['jid']); ns['TSG']['jobs'].clear()

# ---- 6-view paint: holds the card it paints on
CFG['card_jobs'] = {'AM5-PC': {'paint': 0}}
r = ns['_mv_runner']({'name': 'amphora'}); mvrec = STARTED[-1][1][0]
ok('paint: card from card_jobs when the request gives none', mvrec['gpu'] == 0)
ns['_mv_runner']({'name': 'amphora', 'gpu': 1})
ok('paint: an explicit gpu wins', STARTED[-1][1][0]['gpu'] == 1)

# ---- chat
CFG['chat_card'] = {}
ns['_chat_nodes_ready_before_cards'] = lambda even_unreachable=False: [('n2', 'AM5-PC', {}), ('n1', 'ONECARD', {})]
ok('chat: nothing held -> both PCs', len(ns['chat_nodes_ready']()) == 2)
ns['pic_hold']('n2', rec('card0job'))
ok('chat: card 0 job, chat not pinned -> still offered (as before)', len(ns['chat_nodes_ready']()) == 2)
ns['pic_release']('n2', 'card0job'); ns['card_hold']('n2', 1, rec('tsg_card1'))
ok('chat: card 1 job, chat not pinned -> PC skipped', [x[0] for x in ns['chat_nodes_ready']()] == ['n1'])
CFG['chat_card'] = {'AM5-PC': 0}
ok('chat: card 1 job, chat pinned to card 0 -> offered', len(ns['chat_nodes_ready']()) == 2)
ns['card_release']('n2', 1, 'tsg_card1'); CFG['chat_card'] = {}

# ---- tag team: every card or none
for d in (d1, d2):                                   # the TripoSG steps above left shape claims (tag team counts them as queue work)
    for f in ('shape.claim', 'shape.failed'):
        if os.path.exists(J(d, f)): os.remove(J(d, f))
ok('tag team: holds both cards', ns['tt_hold_cards']('n2', 'AM5-PC') and PN['n2'].get('tt') and PC[('n2', 1)].get('tt'))
ok('tag team holds are not "busy" for pc_busy', ns['pc_busy']('n2') == '')
ok('tag team holds keep other jobs off card 1', not ns['card_hold']('n2', 1, rec('x')))
ns['tt_release_cards']('n2', 'AM5-PC')
ok('tag team: release frees both', 'n2' not in PN and not PC)
ns['card_hold']('n2', 1, rec('tsg_busy'))
ok('tag team: card 1 taken -> holds nothing', not ns['tt_hold_cards']('n2', 'AM5-PC') and 'n2' not in PN)
ok('tag team: tt_pc_busy sees the card-1 job', 'tsg_busy' in ns['tt_pc_busy']('AM5-PC'), ns['tt_pc_busy']('AM5-PC'))
ns['card_release']('n2', 1, 'tsg_busy')
st = ns['tt_state']('AM5-PC')
def fake_enter_ok(pc, c):
    ok('tag team: both cards held while it loads', PN.get('n2', {}).get('tt') and PC.get(('n2', 1), {}).get('tt'))
    st['mode'] = 'tagteam'
ns['_tt_enter_before_cards'] = fake_enter_ok
ns['tt_enter']('AM5-PC', {'model': 'qwen/qwen3-14b'})
ok('tag team: after a good load both stay held', st['mode'] == 'tagteam' and 'n2' in PN and ('n2', 1) in PC)
ns['_tt_exit_before_cards'] = lambda pc, why: st.update(mode='normal')
ns['tt_exit']('AM5-PC', 'picture work')
ok('tag team: exit frees both', 'n2' not in PN and not PC)
ns['_tt_enter_before_cards'] = lambda pc, c: st.update(mode='normal', error='could not load')
ns['tt_enter']('AM5-PC', {'model': 'x'})
ok('tag team: a failed load frees both', 'n2' not in PN and not PC)
ns['tt_hold_cards']('n2', 'AM5-PC'); st['mode'] = 'normal'
ns['_tt_tick_before_cards'] = lambda: None
ns['tt_tick']()
ok('tag team: holds left after it went offline are freed by the tick', 'n2' not in PN and not PC)

# ---- the cards page
ns['card_hold']('n2', 1, rec('prop_crate_a', shape=True))
cards = ns['gpuslots_state']()['cards']
names = [c['card'] for c in cards]
ok('page: one row per card on the two-card PC', 'AM5-PC card 0 (RTX 5060)' in names and 'AM5-PC card 1 (RTX 2060 SUPER)' in names, names)
ok('page: one row for the one-card PC, name unchanged', 'ONECARD' in names)
c1 = next(c for c in cards if c['card'].endswith('(RTX 2060 SUPER)'))
ok('page: card 1 row shows its shape', c1['doing'] == 'shape: prop_crate_a', c1)
ns['card_release']('n2', 1, 'prop_crate_a')

# ---- {"tool":"cards"}
ns['save_json'] = lambda f, d: None
CFG['card_jobs'] = {}; CFG['chat_card'] = {}
cr = ns['_cards_runner']
r = cr({'pc': 'am5-pc', 'job': 'triposg', 'card': 1})
ok('cards tool: sets card_jobs', r['card_jobs'].get('AM5-PC') == {'triposg': 1} and ns['card_for']('AM5-PC', 'triposg') == 1)
r = cr({'pc': 'AM5-PC', 'chat_card': 1})
ok('cards tool: pins chat', ns['chat_card']('AM5-PC') == 1)
r = cr({'pc': 'AM5-PC', 'job': 'triposg', 'card': None}); r = cr({'pc': 'AM5-PC', 'chat_card': 'all'})
ok('cards tool: back to the old behaviour', 'AM5-PC' not in r['card_jobs'] and ns['chat_card']('AM5-PC') is None)
try: cr({'pc': 'X', 'job': 'pictures', 'card': 1}); ok('cards tool: refuses an unknown job type', False)
except RuntimeError: ok('cards tool: refuses an unknown job type', True)
ok('cards tool: plain read is read-only', ns['RUNNER_READ_ONLY']['cards']({}) and not ns['RUNNER_READ_ONLY']['cards']({'job': 'paint'}))

print('\n%d/%d passed' % (sum(R), len(R)))
