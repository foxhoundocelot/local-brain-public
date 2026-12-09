# Per-card claims, part 2 (Nov 26): pictures keep chat when it is pinned to another card (hub keep_chat + Neuron 2.11.2),
# and two painters for the 6-view paint (AM5 RTX 5060 + MSI GE76 RTX 3060). Real panel functions through lbtest (temp
# folders, fake heartbeats) and a temp copy of this worktree's neuron.py. Nothing touches a real PC.
import os, sys, json, time, shutil, tempfile, importlib.util, textwrap
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from lbtest import load
R = []
def ok(name, cond, extra=''): R.append(bool(cond)); print(('PASS ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra else ''))
J = os.path.join
ns = load(); root = ns['_ROOT']; SD = J(root, 'Queue', 'State'); os.makedirs(SD, exist_ok=True)
ns['QUEUE'] = J(root, 'Queue'); ns['DEMO'] = False; ns['CFG']['nodes_on'] = True
ns['save_json'] = lambda f, d: None
CFG = ns['CFG']; NODES = ns['NODES']; PN, PC = ns['PIC_NODE'], ns['PIC_CARD']
def gpu(name, used, total=8188): return {'name': name, 'temp': 50, 'util': 0, 'mem': used, 'mem_total': total}
def beat(name, gpus, ver='2.11.2', battery=False):
    return {'name': name, 'id': name, 'neuron': ver, 'hw': {'gpus': gpus, 'on_battery': battery}, 'actions': ['draw_picture'],
            'roles': [{'role': 'pictures', 'engine': 'comfyui', 'state': 'ready', 'models': []}], 'pic': {}}
NODES['am5'] = {'beat': beat('AM5-PC', [gpu('GeForce RTX 5060', 700), gpu('GeForce RTX 2060 SUPER', 0)]), 't': time.time(), 'ip': '10.0.0.5'}
NODES['msi'] = {'beat': beat('GAMING-LAPTOP', [gpu('GeForce RTX 3060 Laptop GPU', 150, 6144)]), 't': time.time(), 'ip': '10.0.0.6'}
ns['nodes_saved']().update({'am5': {'approved': True, 'name': 'AM5-PC'}, 'msi': {'approved': True, 'name': 'GAMING-LAPTOP'}})
rec = lambda job, **k: dict({'job': job, 'name': job, 'node': 'x', 'at': time.time()}, **k)

# ---- hub: draw_picture carries keep_chat only when chat lives on another card and the Neuron knows the flag
CMDS = ns['NODE_CMDS']
def sent(nid): return CMDS[nid][-1]['args']
CFG['chat_card'] = {}
ns['node_cmd']('am5', 'draw_picture', {'job': 'j1', 'name': 'p1', 'workflow': {}})
ok('keep_chat: chat not pinned -> no flag (old behaviour, LM Studio unloaded)', 'keep_chat' not in sent('am5'))
CFG['chat_card'] = {'AM5-PC': 1}
ns['node_cmd']('am5', 'draw_picture', {'job': 'j2', 'name': 'p2', 'workflow': {}})
ok('keep_chat: chat pinned to card 1, picture on card 0 -> keep_chat', sent('am5').get('keep_chat') is True)
CFG['chat_card'] = {'AM5-PC': 0}
ns['node_cmd']('am5', 'draw_picture', {'job': 'j3', 'name': 'p3', 'workflow': {}})
ok('keep_chat: chat pinned to card 0 (the picture card) -> no flag', 'keep_chat' not in sent('am5'))
CFG['chat_card'] = {'AM5-PC': 1}
NODES['am5']['beat']['neuron'] = '2.11.1'
ns['node_cmd']('am5', 'draw_picture', {'job': 'j4', 'name': 'p4', 'workflow': {}})
ok('keep_chat: an older Neuron (2.11.1) gets no flag', 'keep_chat' not in sent('am5'))
NODES['am5']['beat']['neuron'] = '2.11.2'
a = {'job': 'j5', 'name': 'p5', 'workflow': {}}
ns['node_cmd']('am5', 'draw_picture', a)
ok("keep_chat: the caller's dict is not changed", 'keep_chat' not in a and sent('am5').get('keep_chat'))
ns['node_cmd']('msi', 'draw_picture', {'job': 'j6', 'name': 'p6', 'workflow': {}})
ok('keep_chat: a one-card PC with no chat_card -> no flag', 'keep_chat' not in sent('msi'))
NODES['am5']['beat']['actions'].append('set_pause')
ns['node_cmd']('am5', 'set_pause', {'on': True})
ok('keep_chat: other commands untouched', CMDS['am5'][-1]['args'] == {'on': True})
ns['pic_hold']('am5', rec('pic'))
ok('chat: card-0 picture with chat pinned to card 1 does not pause chat there', ns['card_chat_blocked']('am5') == '')
ns['pic_release']('am5', 'pic'); CFG['chat_card'] = {}

# ---- painters
STARTED = []
ns['_bh_thread'] = lambda fn, *a: STARTED.append((fn.__name__, a))
mp, fp = ns['mv_painters'], ns['mv_free_painters']
ok('painters: default list = AM5 then MSI', mp() == ['AM5-PC', 'GAMING-LAPTOP'])
ok('painters: both free', fp() == ['AM5-PC', 'GAMING-LAPTOP'])
ns['pic_hold']('am5', rec('picture'))
ok('painters: AM5 card 0 drawing a picture -> only the MSI', fp() == ['GAMING-LAPTOP'])
ns['pic_release']('am5', 'picture')
CFG['card_jobs'] = {'AM5-PC': {'paint': 1}}
ns['pic_hold']('am5', rec('picture'))
ok('painters: paint on card 1 by card_jobs -> AM5 free although card 0 draws', fp() == ['AM5-PC', 'GAMING-LAPTOP'])
ns['pic_release']('am5', 'picture'); CFG['card_jobs'] = {}
NODES['msi']['beat']['hw']['on_battery'] = True
ok('painters: MSI on battery -> skipped', fp() == ['AM5-PC'])
NODES['msi']['beat']['hw']['on_battery'] = False
NODES['msi']['t'] = time.time() - 3600
ok('painters: MSI offline -> skipped', fp() == ['AM5-PC'])
NODES['msi']['t'] = time.time()
r = ns['_mv_runner']({'action': 'painters', 'pcs': ['gaming-laptop']})
ok('painters tool: sets the list', r['painters'] == ['GAMING-LAPTOP'] and mp() == ['GAMING-LAPTOP'])
r = ns['_mv_runner']({'action': 'painters', 'pcs': []})
ok('painters tool: [] = default again', mp() == ['AM5-PC', 'GAMING-LAPTOP'] and 'painters' not in CFG['mvpaint'])
ro = ns['RUNNER_READ_ONLY']['mvpaint']
ok('painters tool: read is read-only, set and run are not', ro({'action': 'painters'}) and ro({'action': 'state'}) and not ro({'action': 'painters', 'pcs': []}) and not ro({'name': 'x'}))

# auto loop: one pass hands two assets to the two painters, never the same asset twice
def asset(nm):
    d = J(SD, nm); os.makedirs(d, exist_ok=True)
    for f in ('clean.glb', 'cut.png'): open(J(d, f), 'wb').write(b'x')
    open(J(d, 'build.done'), 'w').write('x'); old = time.time() - 600; os.utime(J(d, 'build.done'), (old, old))
    a = J(root, 'Assets', 'Props', nm); os.makedirs(a, exist_ok=True); open(J(a, nm + '_game.glb'), 'wb').write(b'x')
for nm in ('rprop_a', 'rprop_b', 'rprop_c'): asset(nm)
CFG['mvpaint'] = {'auto': True, 'since': time.time() - 7200}
ns['MV']['jobs'].clear(); STARTED.clear()
# one pass of mv_auto_loop's body (the loop itself sleeps forever)
src = open(J(ns['HERE'], 'plugins', '3d-asset-pipeline', 'parts', '89v_mvpaint.py'), encoding='utf-8').read()
body = src.split('def mv_auto_loop():')[1].split('ext_background(mv_auto_loop)')[0]
inner = body.split('        try:\n', 1)[1].split('        except Exception as e:')[0]
exec('def _mv_one_pass():\n' + textwrap.indent(textwrap.dedent(inner), '    '), ns)
ns['_mv_one_pass']()
jobs = [a[0] for f, a in STARTED if f == 'mv_run']
ok('auto: two painters -> two jobs in one pass', len(jobs) == 2, [(j['name'], j['node']) for j in jobs])
ok('auto: one on each PC, different assets', {j['node'] for j in jobs} == {'AM5-PC', 'GAMING-LAPTOP'} and len({j['name'] for j in jobs}) == 2)
ok("auto: each job paints on its own PC's paint card (card 0)", all(j['gpu'] == 0 for j in jobs))
ns['_mv_one_pass']()
ok('auto: both painters busy -> no third job', len([1 for f, a in STARTED if f == 'mv_run']) == 2)
for j in jobs: j['state'] = 'done'; open(J(SD, j['name'], 'mv.done'), 'w').write('x')
ns['MV']['backfill'] = ['rprop_c', 'rprop_a']
STARTED.clear(); ns['_mv_one_pass']()
jobs2 = [a[0] for f, a in STARTED if f == 'mv_run']
ok('auto: backfill list is used first, one asset per painter', [j['name'] for j in jobs2] == ['rprop_c', 'rprop_a'], [j['name'] for j in jobs2])
ns['MV']['jobs'].clear(); ns['MV']['backfill'] = []
CFG['mvpaint'] = {'auto': True, 'since': time.time() - 7200, 'painters': ['AM5-PC']}
STARTED.clear(); ns['_mv_one_pass']()
ok('auto: painters = AM5 only -> one job, on the AM5 (the old behaviour)', [a[0]['node'] for f, a in STARTED if f == 'mv_run'] == ['AM5-PC'])
ns['MV']['jobs'].clear(); CFG['mvpaint'].pop('painters')

# mv_run on the MSI: holds the MSI's card, script asks for card size less 900 MB, unloads LM Studio, frees the card after
SCRIPTS = []
ns['node_run'] = lambda who, ps, t=0, w=0: (SCRIPTS.append((who, ps)), {'ok': True, 'out': 'sent'})[1]
ns['_bh_my_ip'] = lambda ip: '10.0.0.1'
ns['mv_blender'] = lambda script, args, timeout=3600: []
HELD = []
_ch = ns['card_hold']
ns['card_hold'] = lambda nid, n, r: (HELD.append((nid, n)), _ch(nid, n, r))[1]
os.makedirs(ns['MV_DIR'], exist_ok=True)
os.makedirs(ns['MV_TOOLS'], exist_ok=True); open(J(ns['MV_TOOLS'], 'mvpaint_run.py'), 'w').write('# fake')
STARTED.clear(); ns['mv_start']('rprop_b', install=False, node='GAMING-LAPTOP'); mvr = STARTED[-1][1][0]
os.makedirs(mvr['work'], exist_ok=True); open(J(mvr['work'], 'control.npy'), 'wb').write(b'x')
ns['mv_run'](mvr)
who, ps = SCRIPTS[-1] if SCRIPTS else ('', '')
ok('mv_run MSI: script sent to the MSI', who == 'GAMING-LAPTOP', mvr.get('error'))
ok('mv_run MSI: held the MSI card 0 while painting, freed after', HELD and HELD[-1] == ('msi', 0) and 'msi' not in PN, HELD)
ok('mv_run MSI: memory need follows the card size', '[Math]::Min(6000, [int]$q[1] - 900)' in ps and '--id=0 ' in ps)
ok('mv_run MSI: LM Studio unload on (chat not pinned)', '-and $true)' in ps and '__' not in ps.replace('__file__', ''))
ok('mv_run MSI: no views came back -> failed with a clear error', mvr['state'] == 'failed' and 'did not send the views back' in mvr['error'], mvr.get('error'))
ns['card_hold'] = _ch

# ---- Neuron 2.11.2: keep_chat skips the LM Studio unload and keeps chat taking work while it draws
WT = os.path.abspath(J(HERE, '..', '..', '..'))
nd = tempfile.mkdtemp(prefix='lbn_'); shutil.copy(J(WT, 'Neuron', 'Neuron', 'neuron.py'), nd)
spec = importlib.util.spec_from_file_location('neuron_t%d' % int(time.time() * 1000), J(nd, 'neuron.py'))
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
m.ini = lambda k, dflt='': 'NODE1' if k == 'id' else dflt
ok('Neuron is 2.11.2', m.VERSION == '2.11.2')
RAN = []; PAUSED = []
def fake_run(cmd, timeout=120, extra=None):
    RAN.append(cmd[0]); m._PAUSE['at'] = 0; PAUSED.append(m.pause_reason()); return True, ''
m.run_cmd = fake_run
m.pic_role = lambda: {'engine': 'comfyui', 'port': 8188, 'cfg': {'before_picture': [['%USERPROFILE%\\.lmstudio\\bin\\lms.exe', 'unload', '--all'], ['C:\\tools\\other.exe']]}}
def stop(r): raise RuntimeError('test stop')
m.comfy_up = stop; m.pic_upload = lambda b: None; m.plugin_call = lambda *a, **k: None
def draw(**extra):
    RAN.clear(); PAUSED.clear()
    try: m.draw_picture(dict({'job': 'j1', 'name': 'p1', 'workflow': {'1': {}}}, **extra))
    except RuntimeError: pass
draw()
ok('Neuron: no keep_chat -> LM Studio unloaded first (as before)', RAN[:1] == ['%USERPROFILE%\\.lmstudio\\bin\\lms.exe'] and len(RAN) == 2, RAN)
ok('Neuron: no keep_chat -> chat paused while drawing (as before)', PAUSED and 'drawing' in PAUSED[0], PAUSED)
draw(keep_chat=True)
ok('Neuron: keep_chat -> LM Studio unload skipped, other before_picture commands still run', RAN == ['C:\\tools\\other.exe'], RAN)
ok('Neuron: keep_chat -> chat keeps taking work while drawing', PAUSED == [''], PAUSED)
ok('Neuron: flag cleared after the job', m.DRAW.get('keep_chat') is False and m.DRAW['job'] == '')
draw()
ok('Neuron: the next job without the flag unloads again', RAN[:1] == ['%USERPROFILE%\\.lmstudio\\bin\\lms.exe'])

# ---- Nov 26 b: chat pinned to the 2060 (LM Studio's custom split [0,1] on the AM5, chat_card 1): no tag team on a pinned PC
CFG['tagteam'] = {'AM5-PC': {'model': 'qwen/qwen3-14b', 'on': True}}
CFG['chat_card'] = {}
ok('tag team: configured PC listed while chat is not pinned', 'AM5-PC' in ns['tt_cfg']())
CFG['chat_card'] = {'AM5-PC': 1}
ok('tag team: chat pinned -> no tag team on that PC', 'AM5-PC' not in ns['tt_cfg']())
CFG['chat_card'] = {}
EXITS = []
ns['tt_exit'] = lambda pc, why: EXITS.append((pc, why))
ns['tt_state']('AM5-PC')['mode'] = 'tagteam'
ns['_cards_runner']({'pc': 'AM5-PC', 'chat_card': 1})
ok('cards tool: pinning chat ends a running tag team there', EXITS and EXITS[0][0] == 'AM5-PC' and 'pinned' in EXITS[0][1], EXITS)
ns['tt_state']('AM5-PC')['mode'] = 'normal'; EXITS.clear()
ns['_cards_runner']({'pc': 'AM5-PC', 'chat_card': 'all'})
ok('cards tool: unpinning does not touch tag team', not EXITS and ns['chat_card']('AM5-PC') is None)

print('\n%d/%d passed' % (sum(R), len(R)))
