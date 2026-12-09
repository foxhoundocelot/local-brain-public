# Status view (Nov 27): parts\89zzzzzz_status.py on the real panel functions, temp folders, fake heartbeats.
# Every kind of job shows on the right PC with its model and card (picture, TripoSG shape on card 1, 6-view paint, Blender build,
# Glia part with a real %, chat answer, tag team), estimated % and minutes left from the learned times, running late, real %
# -> time left, the hub's P40 slot, cards' uses (chat pinned card), paused / offline PCs, a lent phone left out, the board's holds,
# the 3 s cache, the text for the runner / MCP, the route without PIN.
# Run: python Tools\tests\status\t_status_panel.py
import os, sys, time, datetime as dt
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'stack-fixes'))
from lbtest import load
R = []
def ok(name, cond, extra=''): R.append(bool(cond)); print(('PASS ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra else ''))
ns = load(); root = ns['_ROOT']
ns['DEMO'] = False
ns['port_open'] = lambda port: False
ns['queue_now'] = lambda: None
NODES, CFG = ns['NODES'], ns['CFG']
def gpu(name, util=50, w=100): return {'name': name, 'temp': 60, 'util': util, 'mem': 4000, 'mem_total': 8192, 'watts': w}
def beat(name, gpus, roles=None, cpu=20, pic=None):
    return {'name': name, 'id': name, 'neuron': '2.12', 'hw': {'cpu': cpu, 'cpu_temp': 55, 'on_battery': False, 'ram_total': 32, 'ram_used': 8, 'gpus': gpus},
            'roles': roles or [], 'pic': pic, 'actions': []}
now = time.time()
NODES['am5'] = {'beat': beat('AM5-PC', [gpu('GeForce RTX 5060'), gpu('GeForce RTX 2060 SUPER')],
                             [{'role': 'chat', 'engine': 'lmstudio', 'state': 'ready', 'models': ['qwen/qwen3-8b', 'gemma-4-e4b']},
                              {'role': 'pictures', 'engine': 'comfyui', 'state': 'drawing', 'models': ['qwen-image']}],
                             pic={'job': 'pic1', 'name': 'tree_03', 'step': 'drawing', 'secs': 60}), 't': now, 'ip': '10.0.0.2'}
NODES['z440'] = {'beat': beat('STORAGE-PC', [gpu('Tesla M40 24GB', 0, 60)]), 't': now, 'ip': '10.0.0.3'}
NODES['thin'] = {'beat': beat('THIN-LAPTOP', [gpu('GeForce GTX 1650 Ti', 0, 5)], [{'role': 'chat', 'engine': 'lmstudio', 'state': 'paused', 'models': []}]), 't': now, 'ip': '10.0.0.4'}
NODES['ge76'] = {'beat': beat('GAMING-LAPTOP', [gpu('RTX 3060 Laptop GPU')]), 't': now - 3600, 'ip': '10.0.0.5'}
NODES['phone'] = {'beat': beat('PHONE-1 (PHONE)', []), 't': now, 'ip': '10.0.0.6'}
ns['nodes_saved'] = lambda: {k: {'approved': True} for k in ('am5', 'z440', 'thin', 'ge76', 'phone')}
ns['node_is_phone'] = lambda nid: nid == 'phone'
ns['node_label'] = lambda nid: {'am5': 'AM5 media PC', 'z440': 'Cortex', 'thin': 'MSI Thin', 'ge76': 'MSI GE76'}.get(nid, nid)
CFG['cards'] = {'AM5-PC': {'chat_card': 1}}
ns['_pc_cfg'] = lambda table, pc: 1 if (table == 'chat_card' and pc == 'AM5-PC') else None
# jobs the hub handed out
CW = ns['CW']; CW['took'][('AM5-PC', 'picture')] = 200.0; CW['took'][('AM5-PC', 'shape')] = 100.0
ns['PIC_NODE']['am5'] = {'job': 'pic1', 'name': 'tree_03', 'node': 'AM5-PC', 'at': now - 50}
ns['PIC_CARD'][('am5', 1)] = {'job': 'tsg9', 'name': 'rock_02', 'node': 'AM5-PC', 'at': now - 150, 'shape': True, 'card': 1}
ns['BH']['jobs']['tok1'] = {'pc': 'STORAGE-PC', 'name': 'crate', 't': now - 120}
GL = ns['GL']
GL['jobs']['gj'] = {'id': 'gj', 'kind': 'blender-render', 'title': 'music video', 'needs': ['blender'], 'heat': 'cpu', 'created': now}
GL['parts']['gj-01'] = {'id': 'gj-01', 'job': 'gj', 'idx': 0, 'name': 'frames 1-24', 'state': 'running', 'pc': 'STORAGE-PC', 'nid': 'z440', 'pct': 25,
                        'step': 'frame 6 of 24', 'start': now - 120, 'w': 180.0}
ns['NODE_BUSY']['am5'] = 1; ns['NODE_STATS']['am5'] = {'last_model': 'qwen/qwen3-8b', 'tps': 61}
C = ns['CBM']
C.post('kc-z33', ['z440:unity', 'dell:runner'], 'kz33 build', C.now_dt() + dt.timedelta(minutes=30), 'hub-pc', '', ns['CB_DIR']); ns['CB']['cache'] = (0, None)
ns['P40SLOT']['job'] = {'name': 'lamp_01', 't': now - 60, 'job': 'p40j'}

s = ns['_st_build']()
by = {p['id']: p for p in s['pcs']}
ok('hub first, then the accepted PCs; the lent phone left out', s['pcs'][0]['id'] == 'hub' and 'phone' not in by and {'am5', 'z440', 'thin', 'ge76'} <= set(by), list(by))
am5 = by['am5']; kinds = {j['kind']: j for j in am5['jobs']}
ok('AM5: the picture on card 0 with its model', kinds.get('drawing a picture', {}).get('card') == 0 and kinds['drawing a picture']['model'] == 'Qwen-Image', am5['jobs'])
pj = kinds['drawing a picture']
ok('picture: estimated 25 % (50 s of the usual 200 s), about 2.5 min left', pj['est'] and pj['pct'] == 25 and pj['left_min'] == 2.5, (pj['pct'], pj['left_min']))
ok('picture: the step comes from the heartbeat', pj['step'] == 'drawing')
sh = kinds.get('making a 3D shape', {})
ok('TripoSG shape on card 1, named TripoSG', sh.get('card') == 1 and sh.get('model') == 'TripoSG', sh)
ok('shape past its usual time: 95 %, no minutes, says running late in the page', sh.get('pct') == 95 and sh.get('left_min') is None and sh.get('est'))
ch = kinds.get('answering a chat', {})
ok('chat answer with the model it used and the pinned card', ch.get('model') == 'qwen/qwen3-8b' and ch.get('card') == 1 and '61' in ch.get('step', ''), ch)
ok('only one picture row (the heartbeat drawing is the same job)', sum(1 for j in am5['jobs'] if 'picture' in j['kind'] or j['kind'] == 'drawing') == 1)
cards = {c['n']: c for c in am5['cards']}
ok('card uses: 5060 = the picture, 2060 = the shape (job beats the chat line)', 'picture' in cards[0]['use'] and 'shape' in cards[1]['use'], [c['use'] for c in am5['cards']])
ok('engines listed with their first model', any(e['role'] == 'chat' and e['model'] == 'qwen/qwen3-8b' for e in am5['engines']))
z = by['z440']; zk = {j['kind'].split(':')[0]: j for j in z['jobs']}
ok('Z440: the Blender build, estimated', zk.get('Blender asset build', {}).get('est') and zk['Blender asset build']['model'] == 'Blender (CPU)')
g = zk.get('Glia', {})
ok('Z440: the Glia part with its real 25 %, about 6 min left (120 s x 75/25)', g.get('pct') == 25 and not g.get('est') and g.get('left_min') == 6.0 and '180' in g.get('extra', ''), g)
ok('Z440: held by kc-z33 on the board', any(h['chat'] == 'kc-z33' and 'z440:unity' in h['holds'] for h in z['board']))
ok('Thin: paused, no jobs', by['thin']['paused'] and not by['thin']['jobs'])
ok('GE76: offline, no jobs', not by['ge76']['online'] and not by['ge76']['jobs'])
hub = by['hub']
ok('hub: the P40 slot picture with Qwen-Image', any('P40' in j['kind'] and j['model'] == 'Qwen-Image' for j in hub['jobs']), hub['jobs'])
ok('hub: held by kc-z33 (dell:runner)', any(h['chat'] == 'kc-z33' for h in hub['board']))
ok('totals: working PCs, jobs, online', s['working'] >= 3 and s['jobs'] >= 6 and s['online'] >= 4, (s['working'], s['jobs'], s['online']))
ok('waiting counts there', 'Glia parts' in s['waiting'])
ok('power in W and A for the Z440', z['w'] and abs(z['a'] - z['w'] / 120) < 0.01)
# real percent math
ok('st_eta: 50 % after 10 min = 10 min left', ns['st_eta'](50, 600) == 10.0)
ok('st_eta: under 3 % is too early to tell', ns['st_eta'](2, 600) is None)
# cache, text, route
a = ns['st_state'](); b = ns['st_state']()
ok('st_state cached for 3 s (same object)', a is b)
txt = ns['st_text'](a)
ok('text: one line per job with model, % and time left', 'drawing a picture: tree_03 [Qwen-Image] about 25%, about 2.5 min left' in txt, txt[:300])
ok('text: the board hold shows, and what is still free (Dec 8)', 'kc-z33 uses dell:runner' in txt and 'still free to book:' in txt)
ok('route, page script and runner tool registered', ('GET', '/api/x/status') in ns['EXT']['routes'] and '/x/status.js' in ns['EXT']['scripts'] and 'pc_status' in ns['EXT']['runner'])
ok('route answers without a workspace / PIN', 'pcs' in ns['EXT']['routes'][('GET', '/api/x/status')](None, {}))
ok('route ?text=1 gives the text', 'text' in ns['EXT']['routes'][('GET', '/api/x/status')](None, {'text': ['1']}))
ok('runner tool is in the free lane', ns['runner_lane']({'tool': 'pc_status'}) == 'free')

# ---- Nov 27: Neuron 2.13.0 apps + pause reason, runner tasks, status for the Neurons, Z440-first rollout
cl = ns['node_clean']({'name': 'STORAGE-PC', 'pause_why': 'Unity.exe is running' + 'x' * 300,
                        'apps': [{'name': 'Unity.exe', 'kind': 'Unity build', 'detail': 'KhaosContinuum BuildWin64', 'since': now - 600, 'pid': 9},
                                 {'name': 'blender.exe', 'kind': 'Blender background job', 'detail': 'music.blend', 'since': now - 60, 'ours': True}, 'junk'],
                        'hw': {}, 'roles': []})
ok('heartbeat: pause_why kept (cut to 120), apps kept and cleaned', cl.get('pause_why', '').startswith('Unity.exe is running') and len(cl['pause_why']) <= 120
   and len(cl.get('apps') or []) == 2 and cl['apps'][1]['ours'] is True, cl.get('apps'))
NODES['z440']['beat'].update(pause_why='Unity.exe is running', apps=cl['apps'],
                             roles=[{'role': 'chat', 'engine': 'llama', 'state': 'paused', 'models': []}])
ns['RUNNER_LANES']['pc:STORAGE-PC'] = {'busy': 'kz33-f-test (node_run)', 'since': now - 240, 'last': ''}
ns['_ST']['data'] = None
s2 = ns['_st_build'](); z2 = next(p for p in s2['pcs'] if p['id'] == 'z440')
kinds2 = [j['kind'] for j in z2['jobs']]
ok('Z440: says why it paused', z2['paused'] == 'paused: Unity.exe is running', z2['paused'])
ub = next((j for j in z2['jobs'] if j['kind'] == 'Unity build'), {})
ok('Z440: the Unity build shows with its project and 10 min so far', ub.get('name') == 'KhaosContinuum BuildWin64' and ub.get('mins') == 10.0, ub)
ok('Z440: our own Blender (Glia part running there) is not shown twice', 'Blender background job' not in kinds2, kinds2)
rj = next((j for j in z2['jobs'] if j['source'] == 'runner'), {})
ok('Z440: the Claude chat runner task shows, 4 min so far', rj.get('name') == 'kz33-f-test (node_run)' and rj.get('mins') == 4.0, rj)
GL['parts']['gj-01']['state'] = 'done'; ns['BH']['jobs'].pop('tok1', None); ns['_ST']['data'] = None
z3 = next(p for p in ns['_st_build']()['pcs'] if p['id'] == 'z440')
ok('with no Glia part or Blender build of ours there, a Blender background job does show', any(j['kind'] == 'Blender background job' for j in z3['jobs']))
c = ns['st_compact']()
ok('compact status for the Neurons: every PC, jobs trimmed to the fields drawn', len(c['pcs']) == len(s2['pcs']) and all(set(j) <= {'kind', 'name', 'model', 'card', 'step', 'mins', 'pct', 'est', 'left_min', 'usual_min'} for p in c['pcs'] for j in p['jobs']))
import json as _json
ok('compact status is small (under 12 KB here)', len(_json.dumps(c)) < 12000, len(_json.dumps(c)))
shared = {'nodes': [], 'at': 'x'}
ns['_node_beat_before_status'] = lambda ip, b: {'ok': True, 'cluster': shared}
rb = ns['node_beat']('10.0.0.3', {})
ok('heartbeat reply: the cluster view carries the status; the shared summary is not changed', 'status' in rb['cluster'] and 'status' not in shared)
ok('heartbeat reply without a cluster view stays as it was', 'cluster' not in (lambda: (ns.__setitem__('_node_beat_before_status', lambda ip, b: {'ok': True}), ns['node_beat']('x', {}))[1])())
# rollout: auto-update off -> the Status page shows the PCs on an older Neuron and a button that turns it back on
ns['neuron_bundle'] = lambda: {'version': '2.13.0', 'sha': 'abc', 'manifest': {}}
for nid, v in (('z440', '2.13.0'), ('am5', '2.12.0'), ('thin', '2.12.0')): NODES[nid]['beat']['neuron'] = v
NODES['thin']['t'] = time.time()
CFG['neuron_auto_update'] = False
ro = ns['st_rollout']()
ok('rollout: auto off + PCs on 2.12.0 = held, those PCs listed (not the Z440, not offline / phone)', ro['held'] and ro['older'] == ['THIN-LAPTOP', 'AM5-PC'], ro)
ns['is_owner'] = lambda: True; ns['_f_bind'] = lambda *a: None; ns['save_json'] = lambda *a: None
rr = ns['_st_post'](None, {'action': 'rollout'})
ok('Send to all PCs: auto-update back on, nothing held', rr.get('ok') and CFG['neuron_auto_update'] is True and not ns['st_rollout']()['held'])
ns['is_owner'] = lambda: False
ok('only the owner can turn it back on', ns['_st_post'](None, {'action': 'rollout'}).get('_status') == 403)
# the Neuron's own labels (Neuron\Neuron\neuron.py app_kind)
nsrc = open(os.path.join(HERE, '..', '..', '..', 'Neuron', 'Neuron', 'neuron.py'), encoding='utf-8').read()
kns = {'re': __import__('re'), 'os': os}; exec(nsrc[nsrc.index('def _app_arg'):nsrc.index('def apps_scan')], kns); k = kns['app_kind']
ok('Neuron: Unity -batchmode with a build method = Unity build + project', k('Unity.exe', r'Unity.exe -batchmode -quit -projectPath "F:\Games\KhaosContinuum" -executeMethod KC.Build.Win64') == ('Unity build', 'KhaosContinuum Win64'))
ok('Neuron: Unity without -batchmode = editor open', k('Unity.exe', r'Unity.exe -projectPath "F:\Games\KC"') == ('Unity editor open', 'KC'))
ok('Neuron: Blender -b with a .blend = background job', k('blender.exe', r'blender.exe -b "D:\w\music.blend" -a') == ('Blender background job', 'music.blend'))
ok('Neuron: ffmpeg = encode with the output name', k('ffmpeg.exe', r'ffmpeg -i a.mp4 "F:\Magma\out\clip.mp4"') == ('ffmpeg encode', 'clip.mp4'))
ok('Neuron: a game from pause_when = "<name> running"', k('Cyberpunk2077.exe', '') == ('Cyberpunk2077 running', ''))
ok('Neuron version 2.13 or newer', __import__('re') and tuple(int(x) for x in __import__('re').search(r"VERSION = '([\d.]+)'", nsrc).group(1).split('.')) >= (2, 13, 0))   # 2.13.1 (A40/A41), 2.14 (power) are fine too

print('\n%d / %d passed' % (sum(R), len(R)))
sys.exit(0 if all(R) else 1)
