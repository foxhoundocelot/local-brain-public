# render-farm workload (Dec 8, glia-render branch): parts\94wb_renderfarm.py on the real panel functions (lbtest), fake Neurons,
# fake capability checks and a fake node_run: nothing is ever rendered. Covers ok() (which PCs have Blender), the goal parser,
# the plan shown before starting, start -> a Glia blender-render job, status mapping + frames done, Collect, retry, the
# auto-retry policy (never more than N, not for cancelled jobs, logged), the runner tool, the Browse list's safety rules,
# owner-only changes, the staff job file and the page script; agy review fixes (PIN, auto-retry races, plan cannot/waits).
# Run: python Tools\tests\render-farm\t_renderfarm.py
import os, sys, json, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'stack-fixes'))
from lbtest import load
R = []
def ok(name, cond, extra=''): R.append(bool(cond)); print(('PASS ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra else ''))
J = os.path.join
ns = load(); root = ns['_ROOT']
ns['DEMO'] = False
CFG, GL, NODES = ns['CFG'], ns['GL'], ns['NODES']
CFG['nodes_on'] = True
CFG['glia_out'] = J(root, 'share', 'Glia'); os.makedirs(J(root, 'share', 'Glia', 'inputs'))
REPO = os.path.abspath(J(HERE, '..', '..', '..'))

ok('part loaded: routes, runner tool, page script, workload entry',
   ('GET', '/api/x/renderfarm') in ns['EXT']['routes'] and ('POST', '/api/x/renderfarm') in ns['EXT']['routes'] and 'renderfarm' in ns['EXT']['runner']
   and '/x/renderfarm.js' in ns['EXT']['scripts'] and ns['workload_get']('render-farm') and ns['workload_get']('render-farm')['kind'] == 'render')
ok('auto-retry default is 2', ns['rf_retry_max']() == 2)

# ---- no PCs / no Blender
ns['nodes_saved'] = lambda: {}
r = ns['rf_ok']()
ok('ok(): no accepted PCs -> plain no', not r[0] and 'accepted' in r[1], r)

def beat(name, cpu=5):
    return {'name': name, 'id': name, 'neuron': '2.14', 'hw': {'cpu': cpu, 'cpu_temp': 50, 'on_battery': False, 'ram_total': 32, 'ram_used': 8, 'gpus': [], 'threads': 12},
            'roles': [], 'actions': []}
for nid, name in (('n1', 'PC-ALPHA'), ('n2', 'PC-BRAVO'), ('n3', 'PC-CHARLIE')):
    NODES[nid] = {'beat': beat(name), 't': time.time(), 'ip': '10.0.0.%s' % nid[-1]}
ns['nodes_saved'] = lambda: {k: {'approved': True} for k in ('n1', 'n2', 'n3')}
RUNS = []
ns['node_run'] = lambda who, script, timeout=120, wait=150: (RUNS.append((who, script)), {'ok': True, 'out': 'started: worker pid 1'})[1]
ns['_bh_thread'] = lambda fn, *a: fn(*a)
ns['_bh_my_ip'] = lambda peer: '10.0.0.9'
r = ns['rf_ok']()
ok('ok(): PCs not checked yet -> says so and how to check', not r[0] and 'not checked' in r[1] and 'PC-ALPHA' in r[1], r)
for pc in ('PC-ALPHA', 'PC-BRAVO', 'PC-CHARLIE'): GL['caps'][pc] = {'state': 'ok', 'base': 'D:\\LocalAI-Glia', 'threads': 8, 'blender': ''}
r = ns['rf_ok']()
ok('ok(): checked, nobody has Blender -> says install Blender', not r[0] and 'Install Blender' in r[1], r)
GL['caps']['PC-ALPHA'] = {'state': 'ok', 'base': 'D:\\LocalAI-Glia', 'threads': 16, 'blender': 'C:\\B\\blender.exe', 'blenders': [{'path': 'C:\\B\\blender.exe', 'ver': '5.2.0'}],
                          'ffmpeg': 'C:\\ff\\ffmpeg.exe', 'share': True}
GL['caps']['PC-BRAVO'] = {'state': 'ok', 'base': 'D:\\LocalAI-Glia', 'threads': 8, 'blender': 'C:\\B\\blender.exe', 'blenders': [{'path': 'C:\\B\\blender.exe', 'ver': '5.2.1'}], 'share': False}
r = ns['rf_ok']()
ok('ok(): names the PCs with Blender and the ones without', r[0] and 'Blender on: PC-ALPHA, PC-BRAVO' in r[1] and 'No Blender: PC-CHARLIE' in r[1], r)
lst = {w['id']: w for w in ns['workloads_list']()}
ok('workloads list shows render-farm ready, with start + status', lst['render-farm']['ok'] and lst['render-farm']['can_start'] and lst['render-farm']['has_status'])

# ---- goal parser
blend = J(root, 'Assets', 'Anim', 'my scene.blend'); os.makedirs(os.path.dirname(blend)); open(blend, 'wb').write(b'BLENDER' + b'x' * 2000)
g = ns['rf_goal']('"%s" frames 1-30 chunk 10 gpu' % blend)
ok('goal: quoted path with a space, frames, chunk, gpu', g == {'scene': blend, 'start': 1, 'end': 30, 'chunk': 10, 'device': 'gpu'}, g)
g = ns['rf_goal'](r'render C:\LocalAI\Assets\x2\clip3.blend 5 to 48, 200 samples, frames only')
ok('goal: bare path, "5 to 48", samples, no video', g.get('scene', '').endswith('clip3.blend') and g['start'] == 5 and g['end'] == 48 and g['samples'] == 200 and g['stitch'] == 'no', g)
g = ns['rf_goal']('clip.blend frame 7')
ok('goal: a bare name is looked up in N:\\Glia\\inputs; one frame', g['scene'] == J(ns['rf_inputs_dir'](), 'clip.blend') and g['start'] == 7 and g['end'] == 7, g)
g = ns['rf_goal']('test 1-4')
ok('goal: "test" = Glia\'s own test scene', g == {'scene': 'test', 'start': 1, 'end': 4}, g)
for bad_goal in ('', 'render my video please', 'C:\\LocalAI\\x.fbx 1-4'):
    try: ns['rf_goal'](bad_goal); refused = False
    except RuntimeError as e: refused = '.blend' in str(e)
    ok('goal without a .blend refused plainly: %r' % bad_goal, refused)

# ---- the plan, before anything is queued
nj = len(GL['jobs'])
p = ns['rf_plan']({'scene': blend, 'start': 1, 'end': 30, 'chunk': 10, 'device': 'cpu'})
whens = {c['name']: c['when'] for c in p['pcs']}
ok('plan: 30 frames in 3 chunks + 1 stitch = 4 parts, Blender 5.2, file sent from the hub', p['can_start'] and p['n_frames'] == 30 and len(p['chunks']) == 3 and p['parts'] == 4
   and p['blender'] == '5.2' and p['file_mode'] == 'pack', p)
ok('plan: who takes chunks (PC without Blender = cannot, with the reason)', whens == {'PC-ALPHA': 'now', 'PC-BRAVO': 'now', 'PC-CHARLIE': 'never'}
   and 'has no blender' in [c.lower() for c in [x['why'] for x in p['pcs'] if x['name'] == 'PC-CHARLIE']][0] and [c for c in p['pcs'] if c['name'] == 'PC-CHARLIE'][0]['why'], p['pcs'])
ok('plan: estimated chunks follow the threads (16 vs 8)', [c['est_chunks'] for c in p['pcs']] == [2, 1, 0], [c['est_chunks'] for c in p['pcs']])
ok('plan: the stitch PC is the one with ffmpeg', p['stitch_pcs'] == ['PC-ALPHA'])
ok('plan queues nothing', len(GL['jobs']) == nj)
NODES['n2']['beat']['hw']['cpu'] = 95
p = ns['rf_plan']({'scene': blend, 'start': 1, 'end': 30})
ok('plan: a busy PC "waits" (later), it is not ruled out', {c['name']: c['when'] for c in p['pcs']}['PC-BRAVO'] == 'later')
NODES['n2']['beat']['hw']['cpu'] = 5
p = ns['rf_plan']({'scene': blend, 'start': 1, 'end': 3000, 'chunk': 1})
ok('plan: never more than 60 chunks (chunk made bigger, said so)', len(p['chunks']) <= 60 and p['chunk_grew'] and p['chunk'] == 50, (len(p['chunks']), p['chunk']))
p = ns['rf_plan']({'scene': blend, 'start': 30, 'end': 1})
ok('plan: last frame before the first -> a problem, no crash', not p['can_start'] and any('before the first' in x for x in p['problems']))
outside = J(os.path.dirname(root), 'rf_outside.blend'); open(outside, 'wb').write(b'x')
p = ns['rf_plan']({'scene': outside})
ok('plan: a .blend outside C:\\LocalAI / N:\\Glia\\inputs is refused', not p['can_start'] and any('inside C:\\LocalAI' in x for x in p['problems']), p['problems'])
cf = dict(GL['caps']['PC-ALPHA']); GL['caps']['PC-ALPHA'].pop('ffmpeg')
p = ns['rf_plan']({'scene': blend, 'stitch': 'yes'})
ok('plan: no PC with ffmpeg -> says the video cannot be stitched', not p['can_start'] and any('ffmpeg' in x for x in p['problems']))
p = ns['rf_plan']({'scene': blend, 'stitch': 'no'})
ok('plan: frames only needs no ffmpeg (no stitch part)', p['can_start'] and p['parts'] == len(p['chunks']) and not p['stitch'], p['problems'])
GL['caps']['PC-ALPHA'] = cf
p = ns['_rf_runner']({'action': 'plan', 'goal': '"%s" 1-20 chunk 5' % blend})
ok('runner plan from plain words', p.get('ok') and p.get('can_start') and len(p['chunks']) == 4, p.get('error'))

# ---- start (workload entry) -> a Glia blender-render job; nothing is sent to a PC by start itself
os.makedirs(ns['TOOLS'], exist_ok=True)
for f in ('Glia-Worker.ps1', 'glia_render_setup.py', 'glia_test_scene.py'): open(J(ns['TOOLS'], f), 'w').write('# stand-in')
RUNS.clear()
r = ns['workloads_action']({'action': 'start', 'id': 'render-farm', 'goal': '"%s" frames 1-30 chunk 10' % blend}, 'test')
jid = r.get('id')
job = GL['jobs'].get(jid) or {}
parts = sorted([q for q in GL['parts'].values() if q['job'] == jid], key=lambda q: q['idx'])
ok('workload start: a blender-render job with 3 chunks + the stitch part', r.get('ok') and job.get('kind') == 'blender-render' and len(parts) == 4
   and [q['frames'] for q in parts[:3]] == [[1, 10], [11, 20], [21, 30]] and parts[3].get('role') == 'join', r)
ok('workload start text says what was queued', 'my scene.blend' in r.get('text', '') and '4 parts' in r.get('text', ''), r.get('text'))
ok('start sends nothing to any PC (no node_run)', RUNS == [])
ok('start is logged', any(jid in l['text'] for l in ns['RF']['log']))
s = ns['workloads_action']({'action': 'status', 'id': 'render-farm', 'job': jid})
ok('status: queued, 0 of 30 frames, files empty', s['state'] == 'queued' and s['frames_done'] == 0 and s['frames_total'] == 30 and s['files'] == [], s)

# ---- dispatch with the fake node_run, then progress / failures
n = ns['glia_dispatch']()
run = [q for q in parts if q['state'] == 'running']
ok('dispatch (fake node_run): chunks go only to the PCs with Blender', n >= 1 and run and all(q['pc'] in ('PC-ALPHA', 'PC-BRAVO') for q in run), [(q['pc'], q['state']) for q in parts])
s = ns['rf_status'](jid)
ok('status: running, names the PC', s['state'] == 'running' and 'running:' in s['text'], s['text'])
first = run[0]
ns['glia_finish'](first['id'], first['token'], True, 'ok')
s = ns['rf_status'](jid)
ok('status: a finished chunk counts its frames', s['frames_done'] == first['frames'][1] - first['frames'][0] + 1, s['text'])
# a chunk that fails twice: Glia retries once by itself, then it is "failed"
victim = [q for q in parts[:3] if q['state'] != 'done'][0]
for i in range(2):
    if victim['state'] != 'running':
        victim.update(state='running', pc='PC-BRAVO', nid='n2', token='tok%d' % i, start=time.time()); GL['tokens']['tok%d' % i] = victim['id']
    ns['glia_finish'](victim['id'], victim['token'], False, 'Blender crashed')
ok('Glia\'s own retry once, then failed', victim['state'] == 'failed' and len(victim['tries']) == 2, (victim['state'], victim['tries']))
for q in parts[:3]:
    if q['state'] in ('running', 'sending', 'queued'): GL['tokens'].pop(q.get('token'), None); q.update(state='done', token='')
s = ns['rf_status'](jid)
ok('status while auto-retries are left: running, says it retries by itself', s['state'] == 'running' and 'retrying by itself' in s['text'] and s['retries_left'] == 1, s['text'])
n1 = ns['rf_auto_tick']()
ok('auto-retry 1: the failed chunk is queued again, counted, logged', n1 == 1 and victim['state'] == 'queued' and ns['RF']['retries'][victim['id']] == 1
   and any('auto-retry 1 of 2' in l['text'] for l in ns['RF']['log']))
victim.update(state='failed'); ns['rf_auto_tick']()
ok('auto-retry 2', victim['state'] == 'queued' and ns['RF']['retries'][victim['id']] == 2)
victim.update(state='failed'); n3 = ns['rf_auto_tick']()
ok('never more than N (2): the third failure stays failed', n3 == 0 and victim['state'] == 'failed' and ns['RF']['retries'][victim['id']] == 2)
s = ns['rf_status'](jid)
ok('status: failed, tells the owner to press Retry failed chunks', s['state'] == 'failed' and 'press Retry failed chunks' in s['text'], s['text'])
ok('auto-retry counts survive a restart (saved)', json.load(open(ns['RF_STATE']))['retries'].get(victim['id']) == 2)
# the button: Retry failed chunks
r = ns['_rf_runner']({'action': 'retry', 'job': jid})
ok('runner retry: failed chunks queued again', r.get('ok') and r.get('queued_again') == 1 and victim['state'] == 'queued', r)
r = ns['_rf_runner']({'action': 'retry', 'job': jid, 'part': 'nope-01'})
ok('retry of a part from another job refused', not r.get('ok') and 'not a chunk' in r.get('error', ''), r)
# auto-retry off
CFG['rf_retry_max'] = 0; victim.update(state='failed')
ok('auto-retry 0 = off', ns['rf_auto_tick']() == 0 and victim['state'] == 'failed')
CFG['rf_retry_max'] = 2; ns['RF']['retries'].clear()
# cancelled job: no auto-retry
ns['glia_cancel'](jid)
victim.update(state='failed')
ok('a cancelled job is never auto-retried', ns['rf_auto_tick']() == 0 and victim['state'] == 'failed')
GL['jobs'][jid]['cancelled'] = False

# ---- Collect: where frames + video landed
d = ns['rf_job_dir'](job)
os.makedirs(J(d, 'frames')); os.makedirs(J(d, 'video')); os.makedirs(J(d, parts[0]['name']))
for f in range(1, 11): open(J(d, 'frames', 'frame_%04d.png' % f), 'wb').write(b'p')
open(J(d, 'video', 'Render.mp4'), 'wb').write(b'v'); open(J(d, parts[0]['name'], '_job.log'), 'w').write('log')
c = ns['_rf_runner']({'action': 'collect', 'job': jid})
ok('collect: frames count, first/last, video path, chunk logs', c.get('ok') and c['frames'] == 10 and c['first'] == 'frame_0001.png' and c['last'] == 'frame_0010.png'
   and c['videos'] == [J(d, 'video', 'Render.mp4')] and len(c['logs']) == 1, c)
s = ns['_rf_wl_status'](jid)
ok('workload status lists the frames folder + video as files', J(d, 'frames') in s['files'] and J(d, 'video', 'Render.mp4') in s['files'], s['files'])
for q in parts: q.update(state='done')
ok('status: all parts done -> done', ns['rf_status'](jid)['state'] == 'done')
r = ns['_rf_runner']({'action': 'status', 'job': 'g0000-nope'})
ok('status of an unknown job: plain error', not r.get('ok') and 'no render job' in r.get('error', ''))
tj = ns['glia_submit']({'kind': 'test-hello', 'params': {'seconds': 20, 'parts': 1}}, 'test')['job']
r = ns['_rf_runner']({'action': 'status', 'job': tj})
ok('status of a non-render Glia job refused', not r.get('ok') and 'not a render' in r.get('error', ''))

# ---- runner tool
r = ns['_rf_runner']({'action': 'pcs'})
ok('runner pcs: each PC with Blender yes/no and versions', r.get('ok') and {x['name']: x['blender'] for x in r['pcs']} == {'PC-ALPHA': True, 'PC-BRAVO': True, 'PC-CHARLIE': False}
   and r['pcs'][0]['blender_vers'] == ['5.2'])
r = ns['_rf_runner']({'action': 'explode'})
ok('runner: unknown action -> plain error', not r.get('ok') and 'unknown render farm action' in r.get('error', ''))
ro = ns['RUNNER_READ_ONLY']['renderfarm']
ok('runner: pcs/plan/status/collect read-only, start/retry/cancel/settings are writes',
   all(ro({'action': a}) for a in ('pcs', 'plan', 'status', 'collect', 'inputs', 'browse')) and not any(ro({'action': a}) for a in ('start', 'retry', 'cancel', 'settings')))
r = ns['_rf_runner']({'action': 'start', 'goal': 'no file here'})
ok('runner start without a .blend: clear error, nothing queued', not r.get('ok') and '.blend' in r.get('error', ''))
r = ns['_rf_runner']({'action': 'settings', 'retry_max': 9})
ok('settings: retry count kept to 0-5', r.get('ok') and r['retry_max'] == 5 and CFG['rf_retry_max'] == 5)
CFG['rf_retry_max'] = 2
# missing Blender everywhere: start refused
saved_caps = json.loads(json.dumps(GL['caps']))
for pc in GL['caps']: GL['caps'][pc]['blender'] = ''; GL['caps'][pc]['blenders'] = []
r = ns['_rf_runner']({'action': 'start', 'goal': '"%s" 1-10' % blend})
try: ns['workloads_action']({'action': 'start', 'id': 'render-farm', 'goal': '"%s" 1-10' % blend}); wl_refused = False
except RuntimeError as e: wl_refused = 'cannot run yet' in str(e)
ok('no Blender anywhere: runner + workload start refuse plainly', not r.get('ok') and 'no PC has Blender' in r.get('error', '') and wl_refused, r)
GL['caps'] = saved_caps; ns['GL']['caps'] = saved_caps

# ---- Browse / inputs: only C:\LocalAI and N:\Glia\inputs, no secrets
open(J(root, 'share', 'Glia', 'inputs', 'big.blend'), 'wb').write(b'x' * 10)
open(J(root, 'share', 'Glia', 'inputs', 'song.wav'), 'wb').write(b'x')
os.makedirs(J(root, 'Keys'), exist_ok=True); open(J(root, 'Keys', 'k.blend'), 'wb').write(b'x')
open(J(root, 'Assets', 'Anim', 'apikey.blend'), 'wb').write(b'x')
i = ns['_rf_runner']({'action': 'inputs'})
ok('inputs: the .blend + music files in N:\\Glia\\inputs', i.get('ok') and [x['name'] for x in i['blends']] == ['big.blend'] and [x['name'] for x in i['audio']] == ['song.wav'], i)
b = ns['_rf_runner']({'action': 'browse'})
ok('browse with no folder: the starting places', b.get('ok') and any('inputs' in x['path'] for x in b['items']) and any(x['path'] == ns['ROOT'] for x in b['items']))
b = ns['_rf_runner']({'action': 'browse', 'dir': ns['ROOT']})
ok('browse C:\\LocalAI: the Keys folder is not listed', b.get('ok') and 'Keys' not in [x['name'] for x in b['items']] and 'Assets' in [x['name'] for x in b['items']])
b = ns['_rf_runner']({'action': 'browse', 'dir': J(root, 'Assets', 'Anim')})
ok('browse: .blend files listed with size, a secret-looking name hidden', b.get('ok') and [x['name'] for x in b['items']] == ['my scene.blend'] and b['up'] == J(root, 'Assets'), b)
b = ns['_rf_runner']({'action': 'browse', 'dir': J(root, 'Keys')})
ok('browse into Keys refused', not b.get('ok'))
b = ns['_rf_runner']({'action': 'browse', 'dir': os.path.dirname(root)})
ok('browse outside C:\\LocalAI refused', not b.get('ok') and 'may look in' in b.get('error', ''))

# ---- the page route: reads open, changes owner-only
st = ns['_rf_get'](None, {})
ok('page read: ready, PCs, render jobs, retry setting, log', st.get('ok') and st['ready'] and any(j['id'] == jid for j in st['jobs']) and st['retry_max'] == 2 and st['log'])
_fb, _io = ns['_f_bind'], ns['is_owner']
ns['_f_bind'] = lambda h, b, w=False: None; ns['is_owner'] = lambda: False
r1 = ns['_rf_post'](None, {'action': 'start', 'scene': blend}); r2 = ns['_rf_post'](None, {'action': 'plan', 'scene': blend})
ok('page: a non-owner may plan but not start', r1.get('_status') == 403 and r2.get('ok') and 'can_start' in r2, (r1, r2.get('error')))
r3 = ns['_rf_post'](None, {'action': 'plan', 'scene': outside})
ok('page plan with a problem: the call answers, can_start is false (Start stays off)', r3.get('ok') and r3.get('can_start') is False and r3['problems'])
ns['is_owner'] = lambda: True
r = ns['_rf_post'](None, {'action': 'start', 'scene': blend, 'start': 1, 'end': 4, 'chunk': 2, 'stitch': 'no', 'title': 'From the wizard'})
ok('page: the owner starts a render from the wizard fields', r.get('ok') and r['parts'] == 2 and GL['jobs'][r['job']]['title'] == 'From the wizard', r)
r = ns['_rf_post'](None, {'action': 'start', 'scene': ''})
ok('page: start without a file -> "Pick a .blend file first"', not r.get('ok') and 'Pick a .blend' in r.get('error', ''))
ns['_f_bind'], ns['is_owner'] = _fb, _io

# ---- agy review (Dec 8): PIN, auto-retry races, plan "cannot" vs "waits", status / state robustness
def _fail(q, pc='PC-BRAVO'):
    q.update(state='failed', pc=pc, tries=['PC-ALPHA', pc], token='')
jr = ns['glia_submit']({'kind': 'blender-render', 'params': {'scene': blend, 'start': 1, 'end': 20, 'chunk': 10, 'stitch': 'yes'}}, 'test')['job']
rparts = sorted([q for q in GL['parts'].values() if q['job'] == jr], key=lambda q: q['idx'])
c0 = rparts[0]
class HookLock:
    """wraps Glia's lock: runs hook() just before the n-th acquire (to land a cancel / manual retry inside rf_auto_tick's window)"""
    def __init__(s, real, n, hook): s.real, s.n, s.hook, s.k = real, n, hook, 0
    def __enter__(s):
        s.k += 1
        if s.k == s.n: s.hook()
        return s.real.__enter__()
    def __exit__(s, *a): return s.real.__exit__(*a)
    def acquire(s, *a, **k): return s.real.acquire(*a, **k)
    def release(s): return s.real.release()
real_lock = GL['lock']
_fail(c0); ns['RF']['retries'].pop(c0['id'], None)
GL['lock'] = HookLock(real_lock, 2, lambda: GL['jobs'][jr].update(cancelled=True))
n = ns['rf_auto_tick']()
GL['lock'] = real_lock
ok('race: a cancel landing between the look and the retry wins (no retry, job stays cancelled, not counted)',
   n == 0 and c0['state'] == 'failed' and GL['jobs'][jr]['cancelled'] and not ns['RF']['retries'].get(c0['id']), (n, c0['state']))
GL['jobs'][jr]['cancelled'] = False
GL['lock'] = HookLock(real_lock, 2, lambda: c0.update(state='queued'))
n = ns['rf_auto_tick']()
GL['lock'] = real_lock
ok('race: a manual retry in between is not counted as an auto-retry', n == 0 and not ns['RF']['retries'].get(c0['id']))
_fail(c0)
ns['rf_auto_tick']()
ok('auto-retry: one more try, on another PC first (tries keeps only the last PC)', c0['state'] == 'queued' and c0['tries'] == ['PC-BRAVO'], c0['tries'])
c0.update(state='running', pc='PC-ALPHA', nid='n1', token='tokR', start=time.time()); GL['tokens']['tokR'] = c0['id']
ns['glia_finish'](c0['id'], 'tokR', False, 'crashed again')
ok('auto-retry: a failure after it is final (Glia does not add its own retry again)', c0['state'] == 'failed' and len(c0['tries']) == 2, (c0['state'], c0['tries']))
jn = rparts[-1]
for q in rparts[:-1]: q.update(state='done')
jn.update(state='failed', tries=['PC-ALPHA', 'PC-ALPHA'])
ns['rf_auto_tick']()
ok('auto-retry: a failed video (join) part is retried too', jn['state'] in ('queued', 'waiting') and ns['RF']['retries'].get(jn['id']) == 1, jn['state'])
# cancelled job: pill + no "retrying by itself"
c0.update(state='failed'); ns['RF']['retries'].pop(c0['id'], None)
ns['glia_cancel'](jr)
s = ns['rf_status'](jr)
ok('status of a cancelled job: "cancelled" pill, never "retrying by itself"', s['pill'] == 'cancelled' and 'retrying by itself' not in s['text'] and s['state'] == 'failed', (s['pill'], s['text']))
# plan: a PC that cannot ever take chunks shows "cannot" even while paused / off-hours
h = (time.localtime().tm_hour + 3) % 24
CFG['glia_hours'] = {'PC-CHARLIE': '%d-%d' % (h, (h + 1) % 24)}
ok('setup: PC-CHARLIE is outside its hours now', 'outside its hours' in ns['glia_pc_why']('n3', 'PC-CHARLIE', {'needs': ['blender'], 'heat': 'cpu'}))
p = ns['rf_plan']({'scene': blend})
ok('plan: an off-hours PC without Blender = cannot (has no Blender), not "waits"', {c['name']: c['when'] for c in p['pcs']}['PC-CHARLIE'] == 'never'
   and [c for c in p['pcs'] if c['name'] == 'PC-CHARLIE'][0]['why'] == 'has no Blender')
CFG['glia_hours'] = {'PC-ALPHA': '%d-%d' % (h, (h + 1) % 24)}
p = ns['rf_plan']({'scene': blend})
ok('plan: an off-hours PC WITH Blender waits (later)', {c['name']: c['when'] for c in p['pcs']}['PC-ALPHA'] == 'later')
CFG['glia_hours'] = {}
CFG['glia_gpu'] = {'PC-ALPHA': '5060'}
p = ns['rf_plan']({'scene': blend, 'device': 'gpu'})
w = {c['name']: c for c in p['pcs']}
ok('plan GPU: a PC with no allowed card = cannot, the one with an allowed card is not ruled out',
   w['PC-BRAVO']['when'] == 'never' and 'GPU' in w['PC-BRAVO']['why'] and w['PC-ALPHA']['when'] != 'never' and p['device'] == 'GPU', {k: (v['when'], v['why']) for k, v in w.items()})
CFG['glia_gpu'] = {}
p = ns['rf_plan']({'scene': J(ns['rf_inputs_dir'](), 'big.blend')})
w = {c['name']: c for c in p['pcs']}
ok('plan share-mode .blend: copied from the share; a PC that cannot reach it = cannot', p['file_mode'] == 'share' and w['PC-BRAVO']['when'] == 'never'
   and 'share' in w['PC-BRAVO']['why'] and w['PC-ALPHA']['when'] == 'now', (p['file_mode'], {k: v['why'] for k, v in w.items()}, p['problems']))
p = ns['rf_plan']({})
ok('plan without a file: "Pick a .blend file first", Start stays off', not p['can_start'] and p['problems'][0] == 'Pick a .blend file first.')
p = ns['rf_plan']({'scene': blend, 'stitch': 'yes'})
GL['caps']['PC-ALPHA'].pop('ffmpeg', None); p = ns['rf_plan']({'scene': blend, 'stitch': 'yes'})
ok('plan: the ffmpeg hint names the real control (Video: frames only)', any('frames only' in x for x in p['problems']))
GL['caps']['PC-ALPHA']['ffmpeg'] = 'C:\\ff\\ffmpeg.exe'
g = ns['rf_goal']('clip.blend, frames 1-48')
ok('goal: punctuation after the file name is fine', g['scene'].endswith('clip.blend') and g['end'] == 48, g)
g = ns['rf_goal']('render "%s".' % blend)
ok('goal: a quoted path at the end of a sentence', g['scene'] == blend, g)
# state: a share hiccup or a broken job never drops it from the list; the page poll does no per-chunk log stats
_ls = ns['_rf_ls']; ns['_rf_ls'] = lambda d: None; ns['RF'].get('col', {}).clear()
st = ns['rf_state']()
ok('state: output folder unreachable -> the job is still listed and says so', any(j['id'] == jr and 'cannot be reached' in j['text'] for j in st['jobs']))
ns['_rf_ls'] = _ls
_rs = ns['rf_status']; ns['rf_status'] = lambda jid, light=False: (_ for _ in ()).throw(OSError('share gone'))
st = ns['rf_state']()
ok('state: a job whose status fails is shown with the reason, not dropped', any(j['id'] == jr and 'could not be read' in j['text'] for j in st['jobs']))
ns['rf_status'] = _rs
ok('collect for the poll skips the per-chunk log stats', ns['rf_collect'](jid, logs=False)['logs'] == [] and len(ns['rf_collect'](jid)['logs']) == 1)
# PIN: cluster reads open, file lists and changes need the right PIN (the real _f_bind, user_bind refusing)
_ub = ns['user_bind']
ns['user_bind'] = lambda *a: (_ for _ in ()).throw(PermissionError('Wrong PIN for Owner.'))
r = ns['_rf_post'](None, {'action': 'plan', 'scene': blend}); r2 = ns['_rf_post'](None, {'action': 'state'}); r3 = ns['_rf_post'](None, {'action': 'collect', 'job': jid})
ok('PIN: plan / state / collect work without the workspace PIN', r.get('ok') and r2.get('ok') and r3.get('ok'), (r.get('error'), r2.get('error'), r3.get('error')))
def refused(b):
    try: ns['_rf_post'](None, b); return False
    except PermissionError as e: return 'PIN' in str(e)              # 90_web turns this into 403 {'error': 'Wrong PIN ...'}: the page asks for it
ok('PIN: browse / inputs (file lists) and start / retry / settings need it', all(refused(b) for b in ({'action': 'browse'}, {'action': 'inputs'},
   {'action': 'start', 'scene': blend}, {'action': 'retry', 'job': jid}, {'action': 'settings', 'retry_max': 1})))
ns['user_bind'] = _ub
js = open(J(REPO, 'Panel', 'ui', 'x_renderfarm.js'), encoding='utf-8').read()
ok('page script asks for the PIN and tries again (like the Glia page)', "prompt('This workspace has a PIN" in js and 'post(b, quiet, true)' in js and 'rfInRe' in js)

# ---- files shipped with the branch
ok('page script file exists and talks to /api/x/renderfarm', 'api/x/renderfarm' in open(J(REPO, 'Panel', 'ui', 'x_renderfarm.js'), encoding='utf-8').read())
sj = json.load(open(J(REPO, 'Panel', 'staff', 'jobs.d', 'render-farm.json'), encoding='utf-8'))
jb = sj['jobs'][0]
ok('staff job: Render Farm Lead, render-farm workload, renderfarm + workloads tools', jb['title'] == 'Render Farm Lead' and jb['workload'] == 'render-farm'
   and 'renderfarm' in jb['tools'] and 'workloads' in jb['tools'] and jb['dept'] == 'operations' and sj['departments'][0]['id'] == 'operations')
src = open(J(REPO, 'Panel', 'parts', '94wb_renderfarm.py'), encoding='utf-8').read()
ok('nothing personal in the part (no PC names / IPs)', not any(w in src for w in ('DESKTOP-', '192.168.', 'Owner', 'Z440', 'AM5')))
print('%d/%d passed' % (sum(R), len(R)))
sys.exit(0 if all(R) else 1)
