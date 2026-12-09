# House runners, hub part (Nov 30): parts\89zzzzzzz_house.py on the real panel functions, a temp folder, fake heartbeats.
# Health block in every accepted reply (panel / ComfyUI / chat AI / queue + since, disks, alarm_for = panel only, quiet hours),
# a Neuron with extra.watch.on becomes a house runner (chores: ping list without itself, share from site.json, no PC names in
# the code), outages logged once, end time filled in later, acked; switched off again with house_runner = no; house runners get
# no chat / picture / Glia work (unless named, or house_runners_work); phone report route (owner only); card data; selftest line.
# Run: python Tools\tests\house-runners\t_house_runners.py
import os, sys, json, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'stack-fixes'))
from lbtest import load
R = []
def ok(name, cond, extra=''): R.append(bool(cond)); print(('PASS ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra else ''))

ns = load(); root = ns['_ROOT']
CFG, NODES = ns['CFG'], ns['NODES']
ns['SITE'].setdefault('storage', {})['unity_inbox'] = ['N:\\Unity Inbox', '\\\\SHAREPC\\Cluster\\Unity Inbox']
CFG['nodes_on'] = True; CFG['nodes_ask'] = False
LOG = []
_plog = ns['plog']; ns['plog'] = lambda m: (LOG.append(m), _plog(m))

part = open(os.path.join(HERE, '..', '..', '..', 'Panel', 'parts', '89zzzzzzz_house.py'), encoding='utf-8').read()
ok('no PC names in the part (repo split)', 'DESKTOP-' not in part)
ok('routes and page script registered', ('GET', '/api/x/house') in ns['EXT']['routes'] and ('POST', '/api/x/house/report') in ns['EXT']['routes']
   and ('GET', '/x/house.js') in ns['EXT']['routes'] and '/x/house.js' in ns['EXT']['scripts'])
ok('the card script is there', os.path.isfile(os.path.join(HERE, '..', '..', '..', 'Panel', 'ui', 'x_house.js')))

def beat(nid, name, watch=None, tags=None):
    b = {'id': nid, 'name': name, 'neuron': '2.14', 'hw': {'cpu': 5}, 'roles': [], 'actions': [], 'tags': tags or []}
    if watch is not None: b['extra'] = {'watch': watch}
    return b

# ---- an ordinary Neuron: health in the reply, no house part
r1 = ns['node_beat']('10.0.0.11', beat('node-aaaa', 'BIGPC'))
h = (r1.get('house') or {}).get('health') or {}
ok('ordinary Neuron reply carries house.health', set((h.get('services') or {}).keys()) == {'panel', 'comfy', 'chat', 'queue'}, h.get('services'))
ok('health: panel up, alarm only for the panel, quiet 23:00-07:00', h['services']['panel']['up'] is True and h.get('alarm_for') == ['panel'] and h.get('quiet') == '23:00-07:00')
ok('health: since stamps and queue paused flag', all(v.get('since') for v in h['services'].values()) and 'paused' in h['services']['queue'])
ok('health: disk C: listed', any(d['d'] == 'C' and d['total'] > 0 for d in h.get('disks') or []), h.get('disks'))
ok('ordinary Neuron gets no chores and no ack', 'chores' not in r1['house'] and 'ack' not in r1['house'])
ok('ordinary Neuron is not a house runner', not ns['node_is_house']('node-aaaa'))

# ---- the Surface turns house_runner on
r2 = ns['node_beat']('10.0.0.12', beat('node-surf', 'SURFACE', {'on': True, 'every_s': 60}))
ho = r2.get('house') or {}
ok('house runner reply has health, chores and ack', 'health' in ho and 'chores' in ho and ho.get('ack') == [], ho.keys())
ping = [p['pc'] for p in ho['chores']['ping']]
ok('chores: pings the other Neuron, not itself', ping == ['BIGPC'], ping)
ok('chores: share from site.json (storage.unity_inbox)', ho['chores']['share'] == '\\\\SHAREPC\\Cluster', ho['chores']['share'])
ok('Surface is now a house runner', ns['node_is_house']('node-surf'))
ok('log says it is watching', any('House runner SURFACE is watching the hub' in m for m in LOG))

# ---- outages: logged once, end time later, acked
w = {'on': True, 'every_s': 60, 'outages': [{'from': '2026-11-30 01:00', 'to': '', 'what': 'panel'}, {'from': 'garbage', 'what': 'panel'}]}
r3 = ns['node_beat']('10.0.0.12', beat('node-surf', 'SURFACE', w))
ok('open outage acked, garbage dropped', r3['house']['ack'] == ['2026-11-30 01:00'], r3['house']['ack'])
w['outages'][0]['to'] = '2026-11-30 01:04'
n_before = sum('saw the hub down' in m for m in LOG)
r4 = ns['node_beat']('10.0.0.12', beat('node-surf', 'SURFACE', w))
st = ns['house_state']()
ok('same outage again: one row, end time filled in', len(st['outages']) == 1 and st['outages'][0]['to'] == '2026-11-30 01:04', st['outages'])
ok('end time logged once more', sum('saw the hub down' in m for m in LOG) == n_before + 1)
r5 = ns['node_beat']('10.0.0.12', beat('node-surf', 'SURFACE', w))
ok('sent a third time: nothing new logged', sum('saw the hub down' in m for m in LOG) == n_before + 1)

# ---- chores results
w2 = {'on': True, 'every_s': 60, 'chores': {'pings': [{'pc': 'BIGPC', 'ok': False}], 'share_free_gb': 812.4, 'share_ok': True}}
ns['node_beat']('10.0.0.12', beat('node-surf', 'SURFACE', w2))
ok('a Neuron not answering the runner is logged', any('no answer from BIGPC' in m for m in LOG))
w2['chores']['pings'][0]['ok'] = True
ns['node_beat']('10.0.0.12', beat('node-surf', 'SURFACE', w2))
ok('and again when it answers', any('every Neuron answers again' in m for m in LOG))
st = ns['house_state']()
sr = [x for x in st['runners'] if x['name'] == 'SURFACE'][0]
ok('card data: Surface watching, not late, share GB', sr['on'] and not sr['late'] and sr['chores']['share_free_gb'] == 812.4, sr)

# ---- no work for house runners
ns['_chat_nodes_ready_before_house'] = lambda even_unreachable=False: [('node-aaaa', 'BIGPC', {}), ('node-surf', 'SURFACE', {})]
ok('chat: house runner left out', [x[0] for x in ns['chat_nodes_ready']()] == ['node-aaaa'])
ok('chat picked by name: still allowed', [x[0] for x in ns['chat_nodes_ready'](True)] == ['node-aaaa', 'node-surf'])
ns['_pic_nodes_ready_before_house'] = lambda: [('node-aaaa', 'BIGPC'), ('node-surf', 'SURFACE')]
ok('pictures: house runner left out', [x[0] for x in ns['pic_nodes_ready']()] == ['node-aaaa'])
if '_glia_names_before_house' in ns:
    ns['_glia_names_before_house'] = lambda: [('node-aaaa', 'BIGPC'), ('node-surf', 'SURFACE')]
    ok('Glia: house runner left out', [x[1] for x in ns['glia_names']()] == ['BIGPC'])
    CFG['glia_pcs'] = ['SURFACE', 'BIGPC']
    ok('Glia: named in glia_pcs, still allowed', [x[1] for x in ns['glia_names']()] == ['BIGPC', 'SURFACE'])
    CFG.pop('glia_pcs')
CFG['house_runners_work'] = True
ok('house_runners_work on: they get work too', len(ns['chat_nodes_ready']()) == 2)
CFG.pop('house_runners_work')

# ---- selftest line
ns['ST']['results'] = []
ns['_selftest_run_before_house'] = lambda deep=True: None
ns['selftest_run'](False)
line = [x for x in ns['ST']['results'] if x['name'] == 'House runners']
ok('selftest: one House runners line, fine, names the Surface', line and line[0]['ok'] and 'SURFACE' in line[0]['text'] and 'Outages seen today' in line[0]['text'], line)

# ---- state survives a restart (file in Logs\panel)
f = ns['HOUSE_FILE']
ok('saved to Logs\\panel\\house-runners.json', os.path.isfile(f) and 'SURFACE' in open(f, encoding='utf-8').read(), f)
ns['HOUSE'].update(loaded=False, runners={}, outages=[])
ok('reloaded after a restart', len(ns['house_state']()['outages']) == 1)

# ---- switched off
ns['node_beat']('10.0.0.12', beat('node-surf', 'SURFACE', {'on': False}))
ok('house_runner = no: not a house runner any more, logged', not ns['node_is_house']('node-surf') and any('switched off' in m for m in LOG))
ok('and gets chat work again', len(ns['chat_nodes_ready']()) == 2)

# ---- the phone over the remote panel
ns['_f_bind'] = lambda h, b, post: None
ns['is_owner'] = lambda: False
ok('phone report: refused for a non-owner', ns['_house_post'](None, {'name': 'S20', 'watch': {}}).get('_status') == 403)
ns['is_owner'] = lambda: True
pr = ns['_house_post'](None, {'name': 'S20 phone', 'watch': {'charging': True, 'away': True, 'outages': [{'from': '2026-11-30 02:10', 'to': '2026-11-30 02:12', 'what': 'dell'}]}})
ok('phone report: acked, health back', pr.get('ok') and pr['ack'] == ['2026-11-30 02:10'] and 'services' in pr['health'], pr)
st = ns['_house_get'](None, {})
ph = [x for x in st['runners'] if x['kind'] == 'phone']
ok('phone shows as a runner (away, charging), never "late"', ph and ph[0]['away'] and ph[0]['charging'] and not ph[0]['late'], ph)
ok('Dell outage from the phone listed and logged', any(o['what'] == 'dell' and o['who'] == 'S20 phone' for o in st['outages']) and any('saw the Dell down' in m for m in LOG))
ok('quiet hours from panel-config (bad value -> default)', (CFG.update(house_quiet='22:30-06:00') or ns['house_quiet']()) == '22:30-06:00'
   and (CFG.update(house_quiet='late') or ns['house_quiet']()) == '23:00-07:00')

print('\n%d of %d passed' % (sum(R), len(R)))
sys.exit(0 if all(R) else 1)
