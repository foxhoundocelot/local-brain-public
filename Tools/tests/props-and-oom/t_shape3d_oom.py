"""Dec 8 (report card rows 17 + 18): tests for Panel\\plugins\\3d-asset-pipeline\\parts\\89t_shape3d.py
- an out-of-memory error gets a lighter retry on the same PC (multi-view -> one picture -> lighter settings)
- an out-of-memory with a try left is not counted as one of the queue's 3 tries (no shape.failed)
- "kid bed" is furniture, not a person
Runs the part in a stub namespace: no panel, no Neurons, no GPU.  python Tools\\tests\\props-and-oom\\t_shape3d_oom.py"""
import json, os, re, sys, tempfile, time, threading, shutil, io, base64

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
PART = os.path.join(ROOT, 'Panel', 'plugins', '3d-asset-pipeline', 'parts', '89t_shape3d.py')
TMP = tempfile.mkdtemp(prefix='t_s3d_')
QUEUE = os.path.join(TMP, 'Queue'); os.makedirs(os.path.join(QUEUE, 'State'))
for wf in ('wf_shape_pixal3d.json', 'wf_shape_pixal3d_mv.json'):      # may not be in git: then the live hub's copy (read only)
    src_ = os.path.join(ROOT, 'Queue', wf)
    shutil.copy(src_ if os.path.isfile(src_) else os.path.join('C:\\LocalAI', 'Queue', wf), QUEUE)
LOG = []
FAILED_BASE = []
NODES = {'n1': {'beat': {'name': 'AM5', 'neuron': '3.0', 'roles': [{'engine': 'comfyui', 'models': ['pixal3d', 'pixal3d-mv']}]}},
         'n2': {'beat': {'name': 'MSI', 'neuron': '3.0', 'roles': [{'engine': 'comfyui', 'models': ['pixal3d', 'pixal3d-mv']}]}}}
SENT = []
def base_shape_fail(d, name, why):
    FAILED_BASE.append(why)
    with open(os.path.join(d, 'shape.failed'), 'w') as f: f.write(why)
G = dict(__name__='part', os=os, re=re, json=json, time=time, threading=threading, shutil=shutil, io=io, base64=base64,
         J=os.path.join, QUEUE=QUEUE, CFG={}, site=lambda k, d=None: d, plog=LOG.append, now=lambda: time.strftime('%H:%M:%S'),
         NODES=NODES, NODE_LOCK=threading.Lock(), node_online=lambda live: True, ver_tuple=lambda v: tuple(int(x) for x in str(v).split('.')),
         pic_nodes_ready=lambda: [('n1', 'AM5'), ('n2', 'MSI')], shape_fail=base_shape_fail, shape_jobs_open=lambda: [],
         shape_handout=lambda: None, shape_receive=lambda *a: {'ok': True}, SHAPE_TIMEOUT_S=3600, NODE_CMDS={},
         node_cmd=lambda nid, act, args: SENT.append((nid, args)), node_run=lambda *a, **k: {'out': 'card 0: 8000 of 8151 MB free (needs 6500)'},
         card_unloads_chat=lambda *a: False, pic_hold=lambda nid, rec: True, pic_release=lambda *a: None,
         image_work_waiting=lambda: 0, ext_runner_tool=lambda *a: None, ext_route=lambda *a: None, ext_page_script=lambda *a: None,
         ext_busy_check=lambda *a: None, HERE=os.path.dirname(PART))
def _claim_read(d):
    try:
        with open(os.path.join(d, 'shape.claim')) as f: return json.loads(f.read() or '{}')
    except (OSError, ValueError): return None
G['shape_claim_read'] = _claim_read
src = open(PART, encoding='utf-8').read()
exec(compile(src, PART, 'exec'), G)
fails = 0
def check(what, ok):
    global fails
    print(('PASS  ' if ok else 'FAIL  ') + what)
    if not ok: fails += 1

# --- kid bed
check('"a single kid bed" is not a person', not G['s3d_is_human']('a single kid bed with a blue blanket'))
check('"a kid holding a balloon" is a person', G['s3d_is_human']('a kid holding a balloon'))
check('"a woman next to a baby crib" is a person', G['s3d_is_human']('a woman next to a baby crib'))
check('"a laptop" is not a person', not G['s3d_is_human']('a laptop'))
check('"a kid\'s backpack" is not a person', not G['s3d_is_human']("a kid's backpack with a zip"))
check('"a child car" is not a person', not G['s3d_is_human']('a red child car seat'))
for w in ('ComfyUI failed: Allocation on device 0 would exceed allowed memory. (out of memory)', 'CUDA error: out of memory',
          'torch.OutOfMemoryError: CUDA out of memory. Tried to allocate 2.00 GiB', 'RuntimeError: CUBLAS_STATUS_ALLOC_FAILED'):
    check('OOM wording seen: %s' % w[:40], G['s3d_is_oom'](w))
check('a timeout is not OOM', not G['s3d_is_oom']('no shape from AM5 after 60 minutes'))

# --- the ladder
step = G['s3d_step']
check('no failures -> full', step([]) == 'full')
check('mv out of memory -> plain', step([{'oom': True, 'engine': 'pixal3d-mv'}]) == 'plain')
check('mv + plain out of memory -> lite', step([{'oom': True, 'engine': 'pixal3d-mv'}, {'oom': True, 'engine': 'pixal3d'}]) == 'lite')
check('plain out of memory (multi-view off) -> lite', step([{'oom': True, 'engine': 'pixal3d'}]) == 'lite')
check('lite out of memory -> done', step([{'oom': True, 'engine': 'pixal3d'}, {'oom': True, 'engine': 'pixal3d-lite'}]) is None)
check('a timeout -> done (as before)', step([{'oom': False, 'engine': 'pixal3d'}]) is None)

# --- lite workflow really is lighter
wf = G['s3d_workflow']('pixal3d', {'front': 'x.png'}, 'x', lite=True)
by = {}
for n in wf.values(): by.setdefault(n['class_type'], n['inputs'])
check('lite: upsample 1024', by['Trellis2UpsampleStage']['target_resolution'] == 1024)
check('lite: remesh 512', by['RemeshMesh']['resolution'] == 512)
check('lite: MoGe batch 1', by['MoGeInference']['batch_size'] == 1)
check('lite: texture <= 2048', by['PrimitiveInt']['value'] <= 2048)
wf = G['s3d_workflow']('pixal3d', {'front': 'x.png'}, 'x')
by = {}
for n in wf.values(): by.setdefault(n['class_type'], n['inputs'])
check('full: upsample untouched (1536)', by['Trellis2UpsampleStage']['target_resolution'] == 1536)

# --- archivo again: OOM, OOM, OOM must not skip it while a lighter try is left
d = os.path.join(QUEUE, 'State', 'archivo'); os.makedirs(d)
with open(os.path.join(d, 'engine.txt'), 'w') as f: f.write('pixal3d')
oom = 'ComfyUI failed: Allocation on device 0 would exceed allowed memory. (out of memory)'
def fail_on(node, engine):
    with open(os.path.join(d, 'shape.claim'), 'w') as f: f.write(json.dumps({'by': 'node', 'nid': 'x', 'node': node, 'engine': engine}))
    G['shape_fail'](d, 'archivo', '%s: %s' % (node, oom))
fail_on('AM5', 'pixal3d-mv')
check('1st OOM: no shape.failed, claim cleared', not os.path.exists(os.path.join(d, 'shape.failed')) and not os.path.exists(os.path.join(d, 'shape.claim')))
fail_on('MSI', 'pixal3d-mv')
fail_on('AM5', 'pixal3d')
check('3rd OOM (archivo was skipped here): still not counted', not FAILED_BASE)
pick = G['s3d_pick']({'dir': d}, [('n1', 'AM5'), ('n2', 'MSI')])
check('next pick: MSI with one picture before AM5 with lighter settings, got %s' % (pick,), pick == ('n2', 'MSI', 'plain'))
fail_on('MSI', 'pixal3d'); fail_on('AM5', 'pixal3d-lite')
check('claim moved aside, not left behind', not os.path.exists(os.path.join(d, 'shape.claim')) and os.path.exists(os.path.join(d, 'shape.claim.oom')))
fail_on('MSI', 'pixal3d-lite')
check('every PC used every step: now it counts (shape.failed written once)', len(FAILED_BASE) == 1 and os.path.exists(os.path.join(d, 'shape.failed')))

# the lifetime cap: even with steps left (node_fails expired), at most 6 uncounted OOMs per asset
d3 = os.path.join(QUEUE, 'State', 'capped'); os.makedirs(d3)
with open(os.path.join(d3, 'engine.txt'), 'w') as f: f.write('pixal3d')
with open(os.path.join(d3, 's3d_oom_free.txt'), 'w') as f: f.write('6')
with open(os.path.join(d3, 'shape.claim'), 'w') as f: f.write(json.dumps({'by': 'node', 'nid': 'x', 'node': 'AM5', 'engine': 'pixal3d-mv'}))
n0 = len(FAILED_BASE); G['shape_fail'](d3, 'capped', 'AM5: ' + oom)
check('after 6 uncounted OOMs the next one counts', len(FAILED_BASE) == n0 + 1)

# s3d_send with lite: one picture, lighter workflow, even when asked for multi-view
with open(os.path.join(d, 'cut.png'), 'wb') as f: f.write(b'png')
used = G['s3d_send']('n1', 'AM5', 'j1', 'archivo', 'pixal3d-mv', d, lite=True)
args = SENT[-1][1]; ups = [n['inputs'] for n in args['workflow'].values() if n['class_type'] == 'Trellis2UpsampleStage'][0]
check('lite send: plain pixal3d, one picture, upsample 1024 (got %s, %d pictures)' % (used, len(args['images'])),
      used == 'pixal3d' and len(args['images']) == 1 and ups['target_resolution'] == 1024)

# a non-memory failure counts at once, as before
d2 = os.path.join(QUEUE, 'State', 'other'); os.makedirs(d2)
with open(os.path.join(d2, 'engine.txt'), 'w') as f: f.write('pixal3d')
with open(os.path.join(d2, 'shape.claim'), 'w') as f: f.write(json.dumps({'by': 'node', 'nid': 'x', 'node': 'AM5', 'engine': 'pixal3d'}))
G['shape_fail'](d2, 'other', 'AM5: no shape after 60 minutes')
check('a timeout still counts as a failed try', os.path.exists(os.path.join(d2, 'shape.failed')))

shutil.rmtree(TMP, ignore_errors=True)
print('\n%s' % ('ALL PASSED' if not fails else '%d FAILED' % fails))
sys.exit(1 if fails else 0)
