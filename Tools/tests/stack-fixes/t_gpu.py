# GPU slots tests (worktree code, temp folders, ComfyUI faked): P40 slot rules, workflow, claim like a Neuron, result -> remote.png,
# failure -> remote.failed, resume after restart, early TripoSG engine.txt, R3 lane filter, page rows.
import os, sys, json, time, shutil, threading
HERE = os.path.dirname(os.path.abspath(__file__))
WT = os.environ.get('LB_WT') or os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
sys.path.insert(0, os.path.join(WT, 'Tools', 'tests', 'stack-fixes'))
import lbtest
lbtest.PANEL = os.path.join(WT, 'Panel')
R = []
def ok(name, cond, extra=''): R.append(bool(cond)); print(('PASS ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra else ''))
J = os.path.join
LIVE_Q = r'C:\LocalAI\Queue'
def prep(root):
    os.makedirs(J(root, 'Queue', 'State'), exist_ok=True)
    shutil.copy(J(LIVE_Q, 'wf_picture_fast.json'), J(root, 'Queue', 'wf_picture_fast.json'))
    open(J(root, 'Queue', 'p40_fast.txt'), 'w').write('on')
    os.makedirs(J(root, 'ComfyUI', 'models', 'loras'), exist_ok=True)
    open(J(root, 'ComfyUI', 'models', 'loras', 'Qwen-Image-2512-Lightning-4steps-V1.0.safetensors'), 'w').write('x')
ns = lbtest.load(prepare=prep); root = ns['_ROOT']; SD = J(root, 'Queue', 'State')
def job(name, hero=False, extra=None):
    d = J(SD, name); os.makedirs(d, exist_ok=True)
    pj = {'name': name, 'pos': 'a red mailbox', 'neg': 'text', 'seed': 4242, 'order': 1, 'batch': '20261123-1'}
    if hero is not None: pj['hero'] = hero
    pj.update(extra or {})
    json.dump(pj, open(J(d, 'picjob.json'), 'w')); return d
ns['DEMO'] = False
ns['port_open'] = lambda p: True
ns['comfy_queue'] = lambda: {'running': 0, 'pending': 0}
ns['need_p40'] = lambda why: None
SUBMITTED = []
ns['comfy_submit'] = lambda wf: (SUBMITTED.append(wf), 'pid-123')[1]
OUTDIR = J(root, 'ComfyUI', 'output', 'p40slot'); os.makedirs(OUTDIR, exist_ok=True)
HIST = {}
ns['http_json'] = lambda url, data=None, timeout=8: HIST if '/history/' in url else {}
# rules
ok('P40 slot: free when everything is quiet', ns['p40_slot_why']() == '', ns['p40_slot_why']())
ns['comfy_queue'] = lambda: {'running': 1, 'pending': 0}
ok('P40 slot: not while ComfyUI has work', 'busy' in ns['p40_slot_why']())
ns['comfy_queue'] = lambda: {'running': 0, 'pending': 0}
d0 = job('other_asset'); open(J(d0, 'picture.claim'), 'w').write('p40')
ok('P40 slot: not while the queue draws on the P40 itself', 'asset queue' in ns['p40_slot_why'](), ns['p40_slot_why']())
os.remove(J(d0, 'picture.claim')); open(J(d0, 'shape.claim'), 'w').write('p40')
ok('P40 slot: not while a P40 shape runs', 'asset queue' in ns['p40_slot_why']())
os.remove(J(d0, 'shape.claim')); os.remove(J(d0, 'picjob.json'))
open(J(root, 'Queue', 'p40_fast.txt'), 'w').write('off')
ok('P40 slot: not when P40 fast pictures are off', 'fast' in ns['p40_slot_why']())
open(J(root, 'Queue', 'p40_fast.txt'), 'w').write('on')
# hero rules
dh = job('hero_dragon', hero=True); dn = job('old_job_no_flag', hero=None)
ns['p40_slot_tick']()
ok('P40 slot: never a hero, never a job without the hero mark', not os.path.exists(J(dh, 'picture.claim')) and not os.path.exists(J(dn, 'picture.claim')) and not SUBMITTED)
shutil.rmtree(dh); shutil.rmtree(dn)
# a real non-hero job
d1 = job('rprop_mailbox_t9')
ns['p40_slot_tick']()
time.sleep(1.5)
c = json.load(open(J(d1, 'picture.claim')))
ok('P40 slot: claims like a Neuron (by node, nid P40) with the ComfyUI prompt id', c.get('by') == 'node' and c.get('nid') == 'P40' and c.get('prompt_id') == 'pid-123', c)
wf = SUBMITTED[-1]
txt = json.dumps(wf)
ok('workflow: fast model, LoRA filled in, 4 steps, prompt + seed + own folder', '__' not in txt and 'a red mailbox' in txt and '4242' in txt and 'p40slot/rprop_mailbox_t9_pic' in txt
   and any(n.get('inputs', {}).get('steps') == 4 for n in wf.values()) and 'Lightning' in txt)
ok('workflow: picture only (the queue makes the cut-out)', not any(k in wf for k in ('20', '21', '22', '23', '24')))
ok('page: P40 row says it is drawing', ns['gpuslots_state']()['cards'][0]['doing'].endswith('rprop_mailbox_t9'))
ok('P40 slot: only one picture at a time', ns['p40_slot_why']().startswith('drawing'))
open(J(OUTDIR, 'rprop_mailbox_t9_pic_00001_.png'), 'wb').write(b'\x89PNG fake')
HIST.update({'pid-123': {'status': {'completed': True, 'status_str': 'success'}, 'outputs': {'10': {'images': [{'filename': 'rprop_mailbox_t9_pic_00001_.png', 'subfolder': 'p40slot', 'type': 'output'}]}}}})
t0 = time.time()
while not os.path.isfile(J(d1, 'remote.png')) and time.time() - t0 < 15: time.sleep(0.5)
ok('P40 slot: the picture lands as remote.png (the queue cuts and checks it)', os.path.isfile(J(d1, 'remote.png')) and open(J(d1, 'remote.png'), 'rb').read() == b'\x89PNG fake')
time.sleep(0.5)
ok('P40 slot: free again afterwards, counted', ns['P40SLOT']['job'] is None and ns['P40SLOT']['done'] == 1)
# failure -> remote.failed
d2 = job('rprop_bench_t9'); HIST.clear(); SUBMITTED.clear()
ns['p40_slot_tick'](); time.sleep(1)
HIST.update({'pid-123': {'status': {'status_str': 'error', 'completed': False}, 'outputs': {}}})
t0 = time.time()
while not os.path.isfile(J(d2, 'remote.failed')) and time.time() - t0 < 15: time.sleep(0.5)
ok('P40 slot: a ComfyUI error -> remote.failed (the queue takes it over as before)', os.path.isfile(J(d2, 'remote.failed')))
# resume after a restart
d3 = job('rprop_crate_t9'); HIST.clear()
json.dump({'by': 'node', 'nid': 'P40', 'node': 'P40 (Dell)', 't': time.time() - 60, 'job': 'p40-x', 'prompt_id': 'pid-777'}, open(J(d3, 'picture.claim'), 'w'))
open(J(OUTDIR, 'crate.png'), 'wb').write(b'\x89PNG crate')
HIST.update({'pid-777': {'status': {'completed': True}, 'outputs': {'10': {'images': [{'filename': 'crate.png', 'subfolder': 'p40slot', 'type': 'output'}]}}}})
time.sleep(0.6)
ns['p40_slot_resume']()
t0 = time.time()
while not os.path.isfile(J(d3, 'remote.png')) and time.time() - t0 < 15: time.sleep(0.5)
ok('restart: a P40 picture ComfyUI finished meanwhile is still collected', os.path.isfile(J(d3, 'remote.png')))
# early TripoSG engine.txt (the race)
d4 = job('rprop_cash_register_t9'); d5 = job('creature_goat_t9')
ns['early_engine_tick']()
ok('race: a prop gets engine.txt = triposg as soon as its picture job exists', open(J(d4, 'engine.txt')).read() == 'triposg')
ok('race: a creature is left alone', not os.path.exists(J(d5, 'engine.txt')))
open(J(d4, 'engine.txt'), 'w').write('pixal3d'); ns['early_engine_tick']()
ok('race: an engine already chosen is not overwritten', open(J(d4, 'engine.txt')).read() == 'pixal3d')
# R3: a PC whose runner lane is busy gets no picture and no Blender job
ns['_pic_nodes_ready_before_slots'] = lambda: [('n1', 'AM5-PC'), ('n2', 'GAMING-LAPTOP')]
ns['_bh_free_before_slots'] = lambda: [('n1', 'AM5-PC'), ('n3', 'STORAGE-PC')]
ns['runner_mark']('pc:AM5-PC', 't1', 'node_run')
ok('R3: no picture for a PC whose runner lane is busy', ns['pic_nodes_ready']() == [('n2', 'GAMING-LAPTOP')], ns['pic_nodes_ready']())
ok('R3: no Blender job for it either', ns['bh_free']() == [('n3', 'STORAGE-PC')])
ns['runner_unmark']('pc:AM5-PC', 't1', 'done')
ok('R3: free again when the lane is', len(ns['pic_nodes_ready']()) == 2)
ok('runner: gpuslots state is a quick read', ns['runner_lane']({'tool': 'gpuslots'}) == 'free' and ns['runner_lane']({'tool': 'gpuslots', 'on': False}) != 'free')
r = ns['lanes_ui_state'](); ok('page: /api/x/lanes carries runner, Blender jobs and GPU cards', r['gpus'] and r['gpus']['cards'] and 'runner' in r and 'blendjobs' in r)

# stage 2 (gpu_early): early back view, then early shape, props only, off by default
ok('stage 2 is off by default', ns['CFG'].get('gpu_early') is False)
STARTED = []
ns['views_start'] = lambda body: (STARTED.append(body), {'status': 'starting'})[1]
ns['s3d_jobs_txt'] = lambda: {'rprop_lamp_t9': {'desc': 'a street lamp'}, 'hero_cop_t9': {'desc': 'a police officer character'}, 'rprop_cone_t9': {'desc': 'a traffic cone'}}
for nm in ('rprop_lamp_t9', 'hero_cop_t9', 'rprop_cone_t9'):
    d = J(SD, nm); os.makedirs(d, exist_ok=True); open(J(d, 'cut.png'), 'wb').write(b'x')
ns['early_tick']()
ok('stage 2 off: nothing started', not STARTED)
ns['CFG']['gpu_early'] = True
ns['early_tick']()
ok('stage 2: one early back view started (a prop), not the character', len(STARTED) == 1 and STARTED[0]['name'] in ('rprop_cone_t9', 'rprop_lamp_t9') and STARTED[0]['kind'] == 'prop', STARTED)
ns['VIEW_JOBS'][STARTED[0]['name']] = {'status': 'running'}
ns['early_tick']()
ok('stage 2: only one early views job at a time', len(STARTED) == 1)
first = STARTED[0]['name']; open(J(SD, first, 'back.png'), 'wb').write(b'x'); ns['VIEW_JOBS'][first]['status'] = 'done'
ns['early_tick']()
ok('stage 2: shape offered once the back view is there', os.path.isfile(J(SD, first, 'shapejob.json')) and json.load(open(J(SD, first, 'shapejob.json')))['batch'].startswith('early-'))
ok('stage 2: the next prop gets its back view', len(STARTED) == 2 and STARTED[1]['name'] != first)
open(J(root, 'Queue', 'PAUSED'), 'w').write('on'); n0 = len(STARTED); ns['VIEW_JOBS'].clear(); ns['early_tick']()
ok('stage 2: nothing starts while the queue is paused', len(STARTED) == n0)
os.remove(J(root, 'Queue', 'PAUSED'))
for nm in ('rprop_cone_t9', 'rprop_lamp_t9'): open(J(SD, nm, 'picjob.json'), 'w').write('{}')
n0 = len(STARTED); ns['VIEW_JOBS'].clear(); ns['early_tick']()
ok('stage 2: a picture still being checked (picjob.json there) is left alone', len(STARTED) == n0)
print('\n%d/%d passed' % (sum(R), len(R)))
