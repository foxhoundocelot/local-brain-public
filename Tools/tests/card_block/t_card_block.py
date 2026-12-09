# Blocked cards (Dec 8, crash-check chat): cuda_env() in 10_hardware_services hides a blocked card (the Dell's GTX 1660 SUPER,
# bad riser) from every CUDA program the panel starts; 89zzzzb_card_block posts it as taken on the board (lb-blocked) and raises an
# alarm when the card is used anyway (and unloads the panel's vision checker when that is the program on it).
# Run: python Tools/tests/card_block/t_card_block.py
import os, sys, socket, types
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'stack-fixes'))
from lbtest import load
R = []
def ok(name, cond, extra=''): R.append(bool(cond)); print(('PASS ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra else ''))
ns = load()
ns['DEMO'] = False
MENV = {}
ns['machine_env'] = lambda n: MENV.get(n, '')
os.environ.pop('LB_BLOCKED_CARDS', None)
CARDS = [{'index': 0, 'name': 'NVIDIA GeForce GTX 1660 SUPER', 'uuid': 'GPU-aaaa-1660'},
         {'index': 1, 'name': 'Tesla P40', 'uuid': 'GPU-bbbb-p40'}, {'index': 2, 'name': 'Tesla M40', 'uuid': 'GPU-cccc-m40'}]
def set_cards(c):
    ns['_CARDS_CACHE'].update(at=9e18 if c else 0, cards=list(c))
set_cards(CARDS)
SITE = ns['SITE']; SITE.setdefault('hub', {})
base = {'PATH': 'x', 'CUDA_VISIBLE_DEVICES': '0,1,2', 'CUDA_DEVICE_ORDER': 'FASTEST_FIRST'}

# ---- nothing blocked: the old behaviour
SITE['hub']['blocked_cards'] = []
e = ns['cuda_env'](base)
ok('no block: every card visible (mask popped, as before)', 'CUDA_VISIBLE_DEVICES' not in e and 'CUDA_DEVICE_ORDER' not in e)
e = ns['cuda_env'](base, [1])
ok('no block: asked for index 1 -> "1" in PCI order', e['CUDA_VISIBLE_DEVICES'] == '1' and e['CUDA_DEVICE_ORDER'] == 'PCI_BUS_ID')
ok('no block: "-1" stays no cards', ns['cuda_env'](base, '-1')['CUDA_VISIBLE_DEVICES'] == '-1')
ok('no block: index_blocked is False', ns['index_blocked'](0) is False)

# ---- site.json hub.blocked_cards
SITE['hub']['blocked_cards'] = ['1660']
ok('card_blocked matches the 1660 by name', ns['card_blocked']('NVIDIA GeForce GTX 1660 SUPER') and not ns['card_blocked']('Tesla P40'))
ok('card_blocked: 16600 or a 1660-less name do not match', not ns['card_blocked']('Card 16600') and not ns['card_blocked']('RTX 5060'))
e = ns['cuda_env'](base)
ok('blocked: default env lists only the P40 and M40, by UUID', e['CUDA_VISIBLE_DEVICES'] == 'GPU-bbbb-p40,GPU-cccc-m40' and e['CUDA_DEVICE_ORDER'] == 'PCI_BUS_ID', e['CUDA_VISIBLE_DEVICES'])
ok('blocked: asking for the 1660 gives no card at all', ns['cuda_env'](base, [0])['CUDA_VISIBLE_DEVICES'] == '-1')
ok('blocked: asking for "0,1" gives only the P40', ns['cuda_env'](base, '0,1')['CUDA_VISIBLE_DEVICES'] == 'GPU-bbbb-p40')
ok('blocked: index_blocked(0) True, (1) False, unknown index True', ns['index_blocked'](0) and not ns['index_blocked'](1) and ns['index_blocked'](7))
ok('blocked: the caller env is not changed', base['CUDA_VISIBLE_DEVICES'] == '0,1,2')

# ---- machine environment (Block-1660.bat), read from the registry
SITE['hub']['blocked_cards'] = []
MENV['LB_BLOCKED_CARDS'] = '1660'
ok('LB_BLOCKED_CARDS in the machine env blocks too', ns['blocked_tokens']() == ['1660'] and ns['cuda_env'](base)['CUDA_VISIBLE_DEVICES'] == 'GPU-bbbb-p40,GPU-cccc-m40')
set_cards([])
ns['SMI'] = None
MENV['CUDA_VISIBLE_DEVICES'] = 'GPU-bbbb-p40,GPU-cccc-m40'
ok('nvidia-smi silent: falls back to the machine-wide mask', ns['cuda_env'](base)['CUDA_VISIBLE_DEVICES'] == 'GPU-bbbb-p40,GPU-cccc-m40')
MENV.pop('CUDA_VISIBLE_DEVICES')
ok('nvidia-smi silent, no machine mask: no cards (never the 1660)', ns['cuda_env'](base)['CUDA_VISIBLE_DEVICES'] == '-1')
set_cards(CARDS)

# ---- every place that starts a CUDA program goes through cuda_env (no popped masks left)
parts = os.path.join(HERE, '..', '..', '..', 'Panel', 'parts')
left = []
for f in sorted(os.listdir(parts)):
    if f.endswith('.py'):
        t = open(os.path.join(parts, f), encoding='utf-8').read()
        if "pop('CUDA_VISIBLE_DEVICES'" in t.replace("env.pop('CUDA_VISIBLE_DEVICES', None); env.pop('CUDA_DEVICE_ORDER', None)\n        return env", ''):
            left += [f]
left = [f for f in left if f != '10_hardware_services.py' or open(os.path.join(parts, f), encoding='utf-8').read().count("pop('CUDA_VISIBLE_DEVICES'") > 1]
ok('no part pops the CUDA mask any more (only cuda_env itself)', not left, left)

# ---- llama.cpp's card list is read with the same mask the launches use
seen = {}
class FakeRun:
    def __init__(self, env): seen['env'] = env; self.stdout = ''; self.stderr = '  CUDA0: Tesla P40 (24438 MiB, 23950 MiB free)\n  CUDA1: Tesla M40 (12210 MiB, 1200 MiB free)\n'
ns['subprocess'] = types.SimpleNamespace(run=lambda *a, **k: FakeRun(k.get('env')), SubprocessError=Exception, TimeoutExpired=Exception)
devs = ns['llama_devices']('llama-server.exe')
ns['subprocess'] = __import__('subprocess')
ok('llama_devices: masked env, and the list has no 1660', seen['env'].get('CUDA_VISIBLE_DEVICES') == 'GPU-bbbb-p40,GPU-cccc-m40' and devs == {'CUDA0': 'Tesla P40', 'CUDA1': 'Tesla M40'}, devs)

# ---- the board: lb-blocked holds dell:1660
ns['CFG']['callosum_pcs'] = {socket.gethostname().upper(): 'dell'}
ok('kb_blocked_here names it dell:1660', [r for r, _ in ns['kb_blocked_here']()] == ['dell:1660'])
h = ns['cb_panel_holds']()
ok('cb_panel_holds posts lb-blocked holding dell:1660', h.get('lb-blocked', ([], ''))[0] == ['dell:1660'] and 'BLOCKED' in h['lb-blocked'][1], h.get('lb-blocked'))
MENV['LB_BLOCKED_CARDS'] = ''
ok('nothing blocked: lb-blocked holds nothing (goes idle)', ns['cb_panel_holds']()['lb-blocked'][0] == [])
MENV['LB_BLOCKED_CARDS'] = '1660'

# ---- suspects: screen programs left out
ns['SMI'] = 'nvidia-smi'
def fake_run(args, t=10):
    if '--query-gpu=index,pci.bus_id' in args: return '0, 00000000:01:00.0\n1, 00000000:02:00.0\n'
    return ('8404, C:/Windows/explorer.exe, 00000000:01:00.0, [N/A]\n'
            '24372, C:/LocalAI/llama.cpp/llama-server.exe, 00000000:01:00.0, [N/A]\n'
            '2804, [Insufficient Permissions], 00000000:01:00.0, [N/A]\n'
            '25176, C:/LocalAI/llama.cpp/llama-server.exe, 00000000:02:00.0, 19692 MiB\n')
ns['run'] = fake_run
sus = ns['kb_suspects'](0)
ok('suspects: only llama-server on the 1660 (explorer and the other card left out)', [s['pid'] for s in sus] == ['24372'], sus)

# ---- the alarm
logs = []; ns['plog'] = lambda m: logs.append(m)
unl = []; ns['vision_unload'] = lambda why: unl.append(why)
ns['PROCS']['vision'] = types.SimpleNamespace(pid=24372, poll=lambda: None)
ns['CFG']['vision_auto'] = True
g = lambda util, w, mem: [{'index': 0, 'name': 'NVIDIA GeForce GTX 1660 SUPER', 'util': util, 'watts': w, 'mem': mem},
                          {'index': 1, 'name': 'Tesla P40', 'util': 100, 'watts': 200, 'mem': 20000}]
ok('quiet screen use: no alarm', ns['kb_tick'](g(8, 9, 700)) is None and ns['kb_tick'](g(10, 12, 800)) is None)
ok('one busy sample: no alarm yet', ns['kb_tick'](g(99, 126, 5300)) is None)
a = ns['kb_tick'](g(99, 126, 5300))
ok('two busy samples: alarm', a and a['card'].endswith('1660 SUPER') and 'working' in a['why'], a)
ok('alarm names the program and logs it', a and a['programs'][0]['pid'] == '24372' and any('BLOCKED CARD IN USE' in l and 'llama-server' in l for l in logs), logs[-1:])
ok('vision checker on the card: unloaded and switched off', unl and ns['CFG']['vision_auto'] is False and 'vision checker' in a['acted'])
ok('no second alarm within 10 min', ns['kb_tick'](g(99, 126, 5300)) is None and ns['kb_tick'](g(99, 126, 5300)) is None)
ok('alarm saved to Logs/card-block-alarm.json', os.path.isfile(ns['KB_FILE']))
ns['KB']['last_alarm'].clear(); ns['KB']['hot'].clear(); ns['KB']['mem'].clear(); unl.clear()
ns['PROCS']['vision'] = types.SimpleNamespace(pid=999, poll=lambda: None)
for _ in range(5): ns['kb_tick'](g(5, 10, 3000))
a2 = ns['kb_tick'](g(5, 10, 3000))
ok('memory held for 30 s: alarm', a2 and 'MB in use' in a2['why'], a2)
ok('vision checker elsewhere (not in the list): left alone', not unl and a2['acted'] == '')
MENV['LB_BLOCKED_CARDS'] = ''
ok('nothing blocked: the alarm never looks', ns['kb_tick'](g(99, 126, 5300)) is None)
MENV['LB_BLOCKED_CARDS'] = '1660'
r = ns['_cardblock'](None, {})
ok('GET /api/x/cardblock answers', r['blocked'] == ['1660'] and r['cards'][0]['board'] == 'dell:1660' and len(r['alarms']) >= 2)

print('\n%d/%d passed' % (sum(R), len(R)))
sys.exit(0 if all(R) else 1)
