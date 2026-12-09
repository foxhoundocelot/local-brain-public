# Glia Phase 1 (Nov 26): parts\89zzzzz_glia.py on the real panel functions, temp folders, fake heartbeats, node_run faked.
# Recipes load (a broken one is reported), submit checks every setting, dispatch follows the rules (paused, battery, hours, heat,
# board holds, missing tools, one heavy CPU job per PC shared with the Blender builds, max_jobs), the node door takes progress
# and results only from the right PC with the right token, a failure is retried once on another PC, cancel / retry, energy and
# cost land in the logs, state survives a restart, the board / phone / runner / usage hooks answer.
# Phase 2 (Nov 27): blender-render recipe, split by frames into chunks, Blender version per job, file inputs (node door / share,
# size cap), frames land in <job>\frames, the stitch join waits for every chunk then goes to the PC with ffmpeg, GPU parts only on
# allowed cards not held on the board, the capability check reads every Blender + the share, retry brings the join back.
# Run: python Tools\tests\glia\t_glia_panel.py
import os, sys, json, time, io, zipfile, datetime as dt
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'stack-fixes'))
from lbtest import load
R = []
def ok(name, cond, extra=''): R.append(bool(cond)); print(('PASS ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra else ''))
J = os.path.join
ns = load(); root = ns['_ROOT']
ns['DEMO'] = False
ns['port_open'] = lambda port: False
CFG, GL, NODES = ns['CFG'], ns['GL'], ns['NODES']
CFG['nodes_on'] = True
ok('Glia part loaded, the three recipes found', set(ns['glia_recipes']()) == {'test-hello', 'blender-script', 'blender-render'}, sorted(ns['glia_recipes']()))
ok('Glia routes, door routes, runner tool, page script registered',
   ('GET', '/api/x/glia') in ns['EXT']['routes'] and ('POST', '/neuron/g/glres') in ns['EXT']['door'] and 'glia' in ns['EXT']['runner'] and '/x/glia.js' in ns['EXT']['scripts'])
ok('runner: every Glia action runs in the free lane (never waits behind a long task)', ns['runner_lane']({'tool': 'glia', 'action': 'submit'}) == 'free' and ns['runner_lane']({'tool': 'glia'}) == 'free')
_ub = ns['user_bind']
ns['user_bind'] = lambda *a: (_ for _ in ()).throw(PermissionError('Wrong PIN for Owner.'))
ok("the page read (GET) needs no PIN", 'recipes' in ns['_r_glia_get'](None, {}))
try: ns['_r_glia_post'](None, {'action': 'clear'}); refused = False
except PermissionError as e: refused = 'PIN' in str(e)
ok('a change (POST) with a wrong PIN is refused', refused)
ns['user_bind'] = _ub

# ---- fake PCs: Z440 (12 threads), AM5 (12), Thin (8); all accepted
def beat(name, cpu=5, temp=50, battery=False, roles=None, gpus=None):
    return {'name': name, 'id': name, 'neuron': '2.12', 'hw': {'cpu': cpu, 'cpu_temp': temp, 'on_battery': battery, 'ram_total': 32, 'ram_used': 8,
            'gpus': gpus or [], 'threads': 12}, 'roles': roles or [], 'actions': []}
def put(nid, name, **kw): NODES[nid] = {'beat': beat(name, **kw), 't': time.time(), 'ip': '10.0.0.%d' % (len(nid) + int(nid[-1]))}
put('n1', 'STORAGE-PC'); put('n2', 'AM5-PC'); put('n3', 'THIN-LAPTOP')
ns['nodes_saved'] = lambda: {k: {'approved': True} for k in ('n1', 'n2', 'n3')}
for pc, thr in (('STORAGE-PC', 12), ('AM5-PC', 12), ('THIN-LAPTOP', 8)):
    GL['caps'][pc] = {'state': 'ok', 'base': "D:\\Robot's\\LocalAI-Glia", 'threads': thr, 'blender': 'C:\\Blender\\blender.exe' if pc != 'THIN-LAPTOP' else ''}
RUNS = []
def fake_run(who, script, timeout=120, wait=150):
    RUNS.append((who, script)); return {'ok': True, 'out': 'started: worker pid 1234'}
ns['node_run'] = fake_run
ns['_bh_thread'] = lambda fn, *a: fn(*a)
ns['_bh_my_ip'] = lambda peer: '10.0.0.1'
_isp = ns['node_is_phone']; ns['node_is_phone'] = lambda nid: nid == 'n9'; NODES['n9'] = {'beat': beat('PHONE-1 (PHONE)'), 't': time.time(), 'ip': '10.0.0.99'}
ns['nodes_saved'] = lambda: {k: {'approved': True} for k in ('n1', 'n2', 'n3', 'n9')}
ok('glia_names: the three accepted Neurons, not the hub, not a lent phone', [n for _, n in ns['glia_names']()] == ['STORAGE-PC', 'THIN-LAPTOP', 'AM5-PC'])

# ---- hours
lt = lambda h: time.mktime(time.struct_time((2026, 11, 26, h, 0, 0, 0, 0, -1)))
ok('hours 22-07: 23:00 in, 03:00 in, 12:00 out', ns['glia_in_hours']('GAMING-LAPTOP', lt(23)) and ns['glia_in_hours']('GAMING-LAPTOP', lt(3)) and not ns['glia_in_hours']('GAMING-LAPTOP', lt(12)))
ok('no hours set: any time', ns['glia_in_hours']('STORAGE-PC', lt(12)))

# ---- submit checks
def bad(req, word):
    try: ns['glia_submit'](req); return False
    except RuntimeError as e: return word in str(e)
ok('unknown kind refused', bad({'kind': 'nope'}, 'No recipe'))
ok('seconds out of range refused', bad({'kind': 'test-hello', 'params': {'seconds': 1}}, '5 to 900'))
ok('not a number refused', bad({'kind': 'test-hello', 'params': {'seconds': 'lots'}}, 'whole number'))
ok('blender-script: unapproved script refused', bad({'kind': 'blender-script', 'params': {'script': 'evil.py'}, 'items': [{'name': 'a'}]}, 'approved script'))
os.makedirs(J(root, 'Tools'), exist_ok=True)
open(J(root, 'Tools', 'h3d_test.py'), 'w').write('print(1)\n')
open(J(root, 'Tools', 'Glia-Worker.ps1'), 'w').write('# worker\n')
src = J(root, 'Assets', 'goat.fbx'); os.makedirs(os.path.dirname(src)); open(src, 'wb').write(b'x' * 100)
outside = os.path.join(os.path.dirname(root), 'outside_glia_test.fbx'); open(outside, 'wb').write(b'x')
ok('blender-script: input outside C:\\LocalAI refused', bad({'kind': 'blender-script', 'params': {'script': 'h3d_test.py'}, 'items': [{'name': 'a', 'inputs': [outside]}]}, 'not allowed'))
ok('blender-script: args with a path refused', bad({'kind': 'blender-script', 'params': {'script': 'h3d_test.py'}, 'items': [{'name': 'a', 'args': ['C:\\x']}]}, 'plain names'))
ok('blender-script: two items with one name refused', bad({'kind': 'blender-script', 'params': {'script': 'h3d_test.py'}, 'items': [{'name': 'a'}, {'name': 'A'}]}, 'same name'))
r = ns['glia_submit']({'kind': 'test-hello', 'params': {'seconds': 20, 'parts': 3}, 'title': 'three'}, 'test')
jid = r['job']
ok('test-hello x3: one job, three queued parts', r['parts'] == 3 and sum(1 for p in GL['parts'].values() if p['job'] == jid and p['state'] == 'queued') == 3)
ok('job state saved to <root>\\Glia\\state.json', os.path.isfile(J(root, 'Glia', 'state.json')))

# ---- dispatch: free PCs each take one (max_jobs 1); the third part waits for a slot
RUNS.clear()
n = ns['glia_dispatch']()
parts = sorted([p for p in GL['parts'].values() if p['job'] == jid], key=lambda p: p['idx'])
ok('dispatch: 3 PCs free -> 3 parts handed out', n == 3 and all(p['state'] == 'running' for p in parts), [(p['pc'], p['state']) for p in parts])
ok('dispatch: the 12-thread PCs first', parts[0]['pc'] in ('STORAGE-PC', 'AM5-PC'))
sc = RUNS[0][1]
ok('start script: pack / progress / result URLs on the node door, token, quoted folder',
   '/neuron/g/glpack?t=' in sc and '/neuron/g/glprog?t=' in sc and '/neuron/g/glres?t=' in sc and "D:\\Robot''s\\LocalAI-Glia" in sc and parts[0]['token'] in [x for x in [p['token'] for p in parts]])
ok('pack zip holds the worker and job.json', zipfile.ZipFile(parts[0]['pack']).namelist() == ['tools/Glia-Worker.ps1', 'job.json'])
ok('a PC at its Glia limit says so', 'Glia limit' in ns['glia_pc_why']('n1', 'STORAGE-PC'))
light = ns['glia_heavy_pcs']()
ok('light parts do not block the Blender builds', not light)

# ---- the node door
class H:
    def __init__(s, path, ip, body=b'', token=None):
        s.path = path; s.client_address = (ip, 5555); s.rfile = io.BytesIO(body); s.wfile = io.BytesIO(); s.code = None; s.out = None
        s.headers = {'Content-Length': str(len(body))}
        if token: s.headers['X-Glia-Token'] = token
    def send(s, code, body): s.code = code; s.out = body
p0 = parts[0]; ip0 = NODES[p0['nid']]['ip']
h = H('/neuron/g/glprog?t=%s&pct=42&step=hashing' % p0['token'], ip0, b'line1\nline2', p0['token']); ns['_r_glprog'](h)
ok('progress: pct, step and log tail stored', h.code == 200 and p0['pct'] == 42 and p0['step'] == 'hashing' and 'line2' in p0['log'])
h = H('/neuron/g/glprog?t=%s&pct=50' % p0['token'], '10.9.9.9', b'', p0['token']); ns['_r_glprog'](h)
ok('progress from another address refused', h.code == 403 and p0['pct'] == 42)
h = H('/neuron/g/glprog?t=%s&pct=50' % p0['token'], ip0, b'', 'wrong'); ns['_r_glprog'](h)
ok('progress with a wrong token refused', h.code == 403)
CFG['glia_out'] = J(root, 'share', 'Glia'); os.makedirs(J(root, 'share'))
buf = io.BytesIO()
with zipfile.ZipFile(buf, 'w') as z:
    z.writestr('out/hello.txt', 'hi'); z.writestr('job.log', 'log'); z.writestr('../evil.txt', 'no'); z.writestr('out/../../evil2.txt', 'no')
NODES[p0['nid']]['beat']['hw'].update(cpu=50, gpus=[{'watts': 100}])
p0['last_pt'] = time.time() - 60
ns['glia_power_tick']()
idle, cw = ns['glia_watts_of'](p0['pc'])
ok('power: idle + CPU share + card watts; 1 min of it = W / 60 Wh', abs(p0['w'] - (idle + cw * 0.5 + 100)) < 0.2 and abs(p0['wh'] - p0['w'] / 60) < 0.05, (p0['w'], p0['wh']))
h = H('/neuron/g/glres?t=%s&ok=1' % p0['token'], ip0, buf.getvalue(), p0['token']); ns['_r_glres'](h)
dest = J(root, 'share', 'Glia', '%s-test-hello' % jid, p0['name'])
ok('result: files land in the share under <job>\\<part>', h.code == 200 and open(J(dest, 'hello.txt')).read() == 'hi' and os.path.isfile(J(dest, '_job.log')), h.out)
ok('result: nothing written outside the part folder', not os.path.exists(J(root, 'share', 'Glia', 'evil.txt')) and not os.path.exists(J(root, 'share', 'evil2.txt')))
ok('result: part done, token dropped, pack removed', p0['state'] == 'done' and p0['token'] == '' and not GL['tokens'].get(parts[0].get('token', 'x')))
tl = json.load(open(J(root, 'Panel', 'tokens-log.json')))
day = tl['glia'][time.strftime('%Y-%m-%d')]
ok('usage: tokens-log.json counts the part, Wh and cost at 14c', day['parts'] == 1 and day['ok'] == 1 and abs(day['usd'] - day['wh'] / 1000 * 0.14) < 0.0002, day)
ok('usage: Logs\\glia-jobs.jsonl has the line', json.loads(open(J(root, 'Logs', 'glia-jobs.jsonl')).read().splitlines()[-1])['ok'] is True)
u = ns['glia_usage_totals']()
ok('usage totals: all / today count the part, since today, at 14c', u['all']['parts'] >= 1 and u['today']['parts'] >= 1 and u['since'] == time.strftime('%Y-%m-%d') and u['kwh'] == 0.14, u)
ok('Glia state carries the usage totals (Token log row)', ns['glia_state'](True)['usage']['all']['parts'] == u['all']['parts'])
h = H('/neuron/g/glres?t=%s&ok=1' % 'deadbeef', ip0, buf.getvalue(), 'deadbeef'); ns['_r_glres'](h)
ok('result with an unknown token refused', h.code == 403)

# ---- failure -> retried once on another PC -> failed
p1 = parts[1]; first = p1['pc']
h = H('/neuron/g/glres?t=%s&ok=0&why=boom' % p1['token'], NODES[p1['nid']]['ip'], b'error text', p1['token']); ns['_r_glres'](h)
ok('first failure: queued again, the PC remembered', p1['state'] == 'queued' and p1['tries'] == [first] and 'trying another PC' in p1['note'])
ns['glia_dispatch']()
ok('retry goes to a different PC', p1['state'] == 'running' and p1['pc'] != first and p1['pc'] == p0['pc'], (first, p1['pc']))
h = H('/neuron/g/glres?t=%s&ok=0&why=boom2' % p1['token'], NODES[p1['nid']]['ip'], b'again', p1['token']); ns['_r_glres'](h)
ok('second failure: failed for good, log kept', p1['state'] == 'failed' and 'boom2' in p1['note'] and 'again' in p1['log'])
ok('job status: running (one part still out)', ns['glia_job_status'](jid)[0] == 'running')

# ---- cancel and retry
p2 = parts[2]; RUNS.clear()
c = ns['glia_cancel'](part_id=p2['id'])
ok('cancel a running part: stopped on its PC with taskkill', c['stopped_on_pcs'] == 1 and p2['state'] == 'cancelled' and 'taskkill' in RUNS[0][1] and p2['token'] == '')
ok('job status now partial (1 done, 1 failed, 1 cancelled)', ns['glia_job_status'](jid)[0] == 'partial')
rr = ns['glia_retry'](jid)
ok('retry the job: the failed and the cancelled part queue again', rr['queued_again'] == 2 and p1['state'] == 'queued' and p2['state'] == 'queued' and p1['tries'] == [])
ns['glia_cancel'](jid)
ok('cancel the job: queued parts cancelled, nothing handed out after', p1['state'] == 'cancelled' and ns['glia_dispatch']() == 0)

# ---- rules, one at a time on a fresh test job
r2 = ns['glia_submit']({'kind': 'test-hello', 'params': {'seconds': 10, 'parts': 1}}, 'test')
job2 = GL['jobs'][r2['job']]
why = lambda nid, name, job=job2: ns['glia_pc_why'](nid, name, job)
ok('free PC: no reason', why('n1', 'STORAGE-PC') == '', why('n1', 'STORAGE-PC'))
NODES['n1']['beat']['roles'] = [{'role': 'chat', 'state': 'paused'}]
ok('paused Neuron (Unity / Steam / Blender running): no', 'paused' in why('n1', 'STORAGE-PC'))
NODES['n1']['beat']['roles'] = [{'role': 'chat', 'state': 'paused', 'note': 'Starts again in 5 min if nothing needs the GPU.'}]
ok("engine cool-down after Blender closed ('Starts again in 5 min'): still takes Glia work", why('n1', 'STORAGE-PC') == '', why('n1', 'STORAGE-PC'))
NODES['n1']['beat']['roles'] = [{'role': 'chat', 'state': 'paused', 'note': 'Stopped to free the GPU: blender.exe is running.'}]
ok('... but not while Blender / Unity is running', 'paused' in why('n1', 'STORAGE-PC'))
# Neuron 2.12 sends no role note: the cool-down after a Glia Blender part is told by the part's end time
NODES['n1']['beat']['roles'] = [{'role': 'chat', 'state': 'paused'}]
GL['bl_end']['STORAGE-PC'] = time.time() - 60
ok('no note, Glia Blender part ended 1 min ago (its cool-down): still takes Glia work', why('n1', 'STORAGE-PC') == '', why('n1', 'STORAGE-PC'))
GL['bl_end']['STORAGE-PC'] = time.time() - 900
ok('no note, last Glia Blender part 15 min ago: paused (someone opened Unity / Blender)', 'paused' in why('n1', 'STORAGE-PC'))
GL['bl_end']['STORAGE-PC'] = time.time() - 60
NODES['n1']['beat']['roles'] = [{'role': 'chat', 'state': 'paused', 'note': 'Stopped to free the GPU: Unity.exe is running.'}]
ok('a note that says Unity is running wins over the cool-down window', 'paused' in why('n1', 'STORAGE-PC'))
GL['bl_end'].clear()
NODES['n1']['beat']['roles'] = []; NODES['n1']['beat']['hw']['on_battery'] = True
ok('on battery: no', why('n1', 'STORAGE-PC') == 'on battery')
NODES['n1']['beat']['hw']['on_battery'] = False; NODES['n1']['beat']['hw']['cpu_temp'] = 95
ok('too hot: no (and stays out until it is down to resume)', 'cooling' in why('n1', 'STORAGE-PC'))
NODES['n1']['beat']['hw']['cpu_temp'] = 85
ok('... still out at 85 (resume is 80)', 'cooling' in why('n1', 'STORAGE-PC'))
NODES['n1']['beat']['hw']['cpu_temp'] = 60; ns['BH']['last_end'].pop('STORAGE-PC', None)
ok('cooled down: free again', why('n1', 'STORAGE-PC') == '', why('n1', 'STORAGE-PC'))
CFG['glia_hours'] = {'STORAGE-PC': '%d-%d' % ((time.localtime().tm_hour + 2) % 24, (time.localtime().tm_hour + 3) % 24)}
ok('outside its hours: no', 'outside its hours' in why('n1', 'STORAGE-PC'))
CFG['glia_hours'] = {}
C = ns['CBM']
C.post('kc-chat', ['z440:cpu'], 'unity build', C.now_dt() + dt.timedelta(minutes=20), 'storage-pc', '', ns['CB_DIR']); ns['CB']['cache'] = (0, None)
ok('a chat holds 1 of the 2 z440:cpu shares: Glia may still go (Dec 8 per-part bookings)', 'kc-chat' not in why('n1', 'STORAGE-PC'))
C.post('kc-two', ['z440:cpu'], 'bake', C.now_dt() + dt.timedelta(minutes=20), 'storage-pc', '', ns['CB_DIR']); ns['CB']['cache'] = (0, None)
ok('two chats hold both z440:cpu shares: no', 'holds z440:cpu' in why('n1', 'STORAGE-PC'))
C.release('kc-two', root=ns['CB_DIR'])
C.post('kc-chat', ['z440:*'], 'everything', C.now_dt() + dt.timedelta(minutes=20), 'storage-pc', '', ns['CB_DIR']); ns['CB']['cache'] = (0, None)
ok('a chat holds z440:* : no', 'kc-chat' in why('n1', 'STORAGE-PC'))
C.release('kc-chat', root=ns['CB_DIR']); ns['CB']['cache'] = (0, None)
bjob = {'needs': ['blender'], 'heat': 'cpu'}
ok('Blender job on the PC without Blender: no', why('n3', 'THIN-LAPTOP', bjob) == 'has no blender')
ns['BH']['jobs']['tok'] = {'pc': 'STORAGE-PC', 'name': 'x', 't': time.time()}
ok('heavy job on a PC already doing a Blender build: no', 'heavy CPU' in why('n1', 'STORAGE-PC', bjob))
ok('... a light job still may', why('n1', 'STORAGE-PC') == '')
ns['BH']['jobs'].pop('tok')
NODES['n1']['beat']['hw']['cpu'] = 90
ok('CPU busy with someone else\'s work: no', 'CPU busy' in why('n1', 'STORAGE-PC'))
NODES['n1']['beat']['hw']['cpu'] = 5
GL['caps']['STORAGE-PC']['state'] = 'error'
ok('capability check not done: no', 'capability' in why('n1', 'STORAGE-PC'))
GL['caps']['STORAGE-PC']['state'] = 'ok'
NODES['n1']['t'] = time.time() - 3600
ok('offline: no', why('n1', 'STORAGE-PC') == 'offline')
NODES['n1']['t'] = time.time()

# ---- a heavy Glia part blocks the Blender builds on that PC; the board shows lb-glia
r3 = ns['glia_submit']({'kind': 'blender-script', 'params': {'script': 'h3d_test.py'}, 'items': [{'name': 'goat', 'inputs': [src], 'args': ['goat.fbx', 'out']}]}, 'test')
ns['glia_cancel'](r2['job'])
CFG['glia_limits'] = {}
for pid, p in GL['parts'].items():
    if p['state'] in ('running', 'sending'): ns['glia_cancel'](part_id=pid)
for k in list(ns['BH']['last_end']): ns['BH']['last_end'].pop(k)
ns['glia_dispatch']()
bp = next(p for p in GL['parts'].values() if p['job'] == r3['job'])
ok('blender-script part handed to a PC with Blender', bp['state'] == 'running' and bp['pc'] in ('STORAGE-PC', 'AM5-PC'), (bp['state'], bp['pc'], bp.get('note')))
ok('its pack holds the h3d scripts and the input', {'tools/h3d_test.py', 'in/goat.fbx', 'job.json'} <= set(zipfile.ZipFile(bp['pack']).namelist()))
ok('the start script passes that PC\'s Blender', 'C:\\Blender\\blender.exe' in RUNS[-1][1])
ok('bh_busy_pcs now includes that PC (no Blender build on top)', bp['pc'] in ns['bh_busy_pcs']())
holds = ns['cb_panel_holds']()
ok('Callosum: lb-glia holds <pc>:glia and <pc>:cpu', 'lb-glia' in holds and any(h.endswith(':glia') for h in holds['lb-glia'][0]) and any(h.endswith(':cpu') for h in holds['lb-glia'][0]), holds.get('lb-glia'))
ok('restart guard lists the running part', ns['_glia_busy']())

# ---- restart: running parts keep their token (results still land), sending ones queue again
ns['glia_save'](True)
bp['state'] = 'sending'; ns['glia_save'](True); bp['state'] = 'running'; GL['dirty'] = True; ns['glia_save'](True)
saved_token = bp['token']
ns['glia_load']()
bp2 = GL['parts'][bp['id']]
ok('after a restart the running part is still running with its token', bp2['state'] == 'running' and GL['tokens'].get(saved_token) == bp['id'])

# ---- state / phone / runner
s = ns['glia_state']()
ok('state: recipes, jobs, PC lanes with W and A', len(s['recipes']) == 3 and s['jobs'] and all('a' in p for p in s['pcs']) and s['kwh'] == 0.14)
ph = ns['phone_op']('dev', 'glia', {})
ok('phone op glia answers jobs and PCs', 'jobs' in ph and 'pcs' in ph)
ok('phone glia_do is a change (blocked on a look-only phone away from home)', 'glia_do' in ns['PHONE_CHANGES'])
rt = ns['_glia_runner']({'action': 'submit', 'kind': 'nope'})
ok('runner: a bad request answers ok=false with the reason', rt.get('ok') is False and 'No recipe' in rt.get('error', ''))


# ================================================================ Phase 2: Blender render farm
for j in list(GL['jobs']): ns['glia_cancel'](j)
for k in list(ns['BH']['last_end']): ns['BH']['last_end'].pop(k)
ns['glia_clear']()
for pc, thr in (('STORAGE-PC', 12), ('AM5-PC', 12), ('THIN-LAPTOP', 8)):
    GL['caps'][pc] = {'state': 'ok', 'base': 'D:\LocalAI-Glia', 'threads': thr, 'blender': 'C:\Blender\blender.exe' if pc != 'THIN-LAPTOP' else ''}
open(J(root, 'Tools', 'glia_render_setup.py'), 'w').write('# setup\n'); open(J(root, 'Tools', 'glia_test_scene.py'), 'w').write('# scene\n')
GL['caps']['STORAGE-PC'].update(blenders=[{'path': 'C:\\B52\\blender.exe', 'ver': '5.2.3'}], share=True, ffmpeg='C:\\ff\\ffmpeg.exe')
GL['caps']['AM5-PC'].update(blenders=[{'path': 'D:\\LocalAI-Blender\\blender-5.2.3-windows-x64\\blender.exe', 'ver': ''}], share=False)
GL['caps']['THIN-LAPTOP'].update(blenders=[{'path': 'C:\\Program Files\\Blender Foundation\\Blender 5.3\\blender.exe', 'ver': '5.3.0'}], share=True,
                                     blender='C:\\Program Files\\Blender Foundation\\Blender 5.3\\blender.exe')
ok('Blender versions per PC (from the check, or the path name)', ns['glia_blender_vers']('AM5-PC') == ['5.2'] and ns['glia_blender_vers']('THIN-LAPTOP') == ['5.3'])
ok("'auto' version = the one most PCs have (5.2)", ns['glia_pick_ver']() == '5.2')
ok('glia_blender picks the path of the wanted version', ns['glia_blender']('STORAGE-PC', '5.2') == 'C:\\B52\\blender.exe' and ns['glia_blender']('STORAGE-PC', '5.3') == '')

RB = lambda **p: {'kind': 'blender-render', 'params': dict({'scene': 'test', 'start': 1, 'end': 48, 'chunk': 10}, **p), 'title': 'Test render'}
ok('render: last frame before the first refused', bad(RB(start=20, end=10), 'before the first'))
ok('render: a bad version refused', bad(RB(version='five'), 'does not fit'))
ok('render: a .blend outside C:\\LocalAI refused', bad(RB(scene=outside.replace('.fbx', '.blend')), 'inside C:\\LocalAI'))
ok('render: wrong file type refused', bad(RB(scene=src), '.blend'))
ok('render: GPU / CPU only', bad(RB(device='tpu'), 'pick one of'))
r5 = ns['glia_submit'](RB(), 'test'); j5 = GL['jobs'][r5['job']]
p5 = sorted([p for p in GL['parts'].values() if p['job'] == r5['job']], key=lambda p: p['idx'])
ok('48 frames, chunk 10 -> 5 chunks + 1 stitch part', r5['parts'] == 6 and [p['name'] for p in p5] == ['f0001-0010', 'f0011-0020', 'f0021-0030', 'f0031-0040', 'f0041-0048', 'video'],
   [p['name'] for p in p5])
ok('chunks carry their frames, the stitch waits, the job pins Blender 5.2', p5[4]['frames'] == [41, 48] and p5[5]['state'] == 'waiting' and p5[5]['role'] == 'join'
   and j5['blender_ver'] == '5.2' and r5['blender'] == '5.2' and j5['test_scene'] and j5['heat'] == 'cpu')
big = ns['glia_submit'](RB(start=1, end=1000, chunk=1, stitch='no'), 'test')
ok('1000 frames, chunk 1 -> at most 60 chunks, no stitch part when switched off', big['parts'] <= 60, big['parts'])
ns['glia_cancel'](big['job'])
pj = lambda p: ns['glia_part_job'](p)
ok('the Thin (Blender 5.3) is left out of a 5.2 job', ns['glia_pc_why']('n3', 'THIN-LAPTOP', pj(p5[0])) == 'has Blender 5.3, job needs 5.2', ns['glia_pc_why']('n3', 'THIN-LAPTOP', pj(p5[0])))
ok('the stitch part needs ffmpeg (only the Z440 has it)', 'ffmpeg' in ns['glia_pc_why']('n2', 'AM5-PC', pj(p5[5])) and ns['glia_pc_why']('n1', 'STORAGE-PC', pj(p5[5])) == '')

RUNS.clear()
ns['glia_dispatch']()
run5 = [p for p in p5 if p['state'] == 'running']
ok('dispatch: the Z440 and AM5 take a chunk each, the Thin none, the stitch still waits',
   sorted(p['pc'] for p in run5) == ['STORAGE-PC', 'AM5-PC'] and p5[5]['state'] == 'waiting', [(p['name'], p['state'], p['pc']) for p in p5])
pk = run5[0]
zn = zipfile.ZipFile(pk['pack'])
jj = json.loads(zn.read('job.json'))
ok('render pack: worker, setup script, test-scene script, job.json with frames / version / test scene',
   set(zn.namelist()) == {'tools/Glia-Worker.ps1', 'tools/glia_render_setup.py', 'tools/glia_test_scene.py', 'job.json'}
   and jj['runner'] == 'blender-render' and jj['frames'] == pk['frames'] and jj['blender_ver'] == '5.2' and jj['test_scene'] is True and jj['gpus'] == [], jj)
sc5 = [x[1] for x in RUNS if 'gl-' + pk['token'] in x[1]][0]
ok('start script passes the 5.2 Blender of that PC and an empty ffmpeg', ('C:\\B52\\blender.exe' in sc5 or 'blender-5.2.3' in sc5) and '-Ffmpeg ""' in sc5)
ok('a running render chunk counts as a heavy job (no Blender build on top)', pk['pc'] in ns['bh_busy_pcs']())

def result(p, files, okf=True):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        for n, d in files.items(): z.writestr(n, d)
        z.writestr('job.log', 'log of ' + p['name'])
    h = H('/neuron/g/glres?t=%s&ok=%d' % (p['token'], 1 if okf else 0), NODES[p['nid']]['ip'], buf.getvalue(), p['token']); ns['_r_glres'](h); return h
def frames_of(p): return {'out/frame_%04d.png' % f: 'png%d' % f for f in range(p['frames'][0], p['frames'][1] + 1)}
h = result(pk, frames_of(pk))
jd = J(root, 'share', 'Glia', '%s-blender-render' % r5['job'])
ok('chunk result: frames land flat in <job>\\frames, the log in <job>\\<chunk>', h.code == 200 and os.path.isfile(J(jd, 'frames', 'frame_%04d.png' % pk['frames'][0]))
   and os.path.isfile(J(jd, pk['name'], '_job.log')) and not os.path.exists(J(jd, pk['name'], 'frame_%04d.png' % pk['frames'][0])), h.out)
ok('one chunk done: the stitch still waits, job running', p5[5]['state'] == 'waiting' and ns['glia_job_status'](r5['job'])[0] == 'running')
# a chunk that fails twice: job partial, the stitch keeps waiting; retry brings both back
other = [p for p in run5 if p is not pk][0]
result(other, {}, okf=False)
for k in list(ns['BH']['last_end']): ns['BH']['last_end'].pop(k)
ns['glia_dispatch']()
ok('failed chunk goes to the other 5.2 PC (not the Thin)', other['state'] == 'running' and other['pc'] == pk['pc'] and other['tries'] != [pk['pc']], (other['state'], other['pc']))
for p in p5[:5]:
    if p['state'] == 'running' and p is not other: result(p, frames_of(p))
if other['state'] == 'running': result(other, {}, okf=False)
ok('failed twice: chunk failed, stitch still waiting', other['state'] == 'failed' and p5[5]['state'] == 'waiting')
for _ in range(10):
    for k in list(ns['BH']['last_end']): ns['BH']['last_end'].pop(k)
    ns['glia_dispatch']()
    for p in p5[:5]:
        if p['state'] == 'running': result(p, frames_of(p))
ok('every other chunk done, one failed: job partial, no stitch', ns['glia_job_status'](r5['job'])[0] == 'partial' and p5[5]['state'] == 'waiting', ns['glia_job_status'](r5['job']))
ns['glia_retry'](r5['job'])
ok('retry: the failed chunk queues again, the stitch keeps waiting', other['state'] == 'queued' and p5[5]['state'] == 'waiting')
RUNS.clear()
for k in list(ns['BH']['last_end']): ns['BH']['last_end'].pop(k)
ns['glia_dispatch'](); result(other, frames_of(other))
ok('a finished Blender chunk starts that PC own cool-down window', bool(GL['bl_end']))
ok('last chunk in: the stitch is queued', p5[5]['state'] in ('queued', 'running') and other['state'] == 'done', (p5[5]['state'], p5[5]['note']))
for k in list(ns['BH']['last_end']): ns['BH']['last_end'].pop(k)
ns['glia_dispatch']()
st = p5[5]
ok('the stitch goes to the Z440 (the PC with ffmpeg)', st['state'] == 'running' and st['pc'] == 'STORAGE-PC', (st['state'], st['pc'], st['note']))
zs = zipfile.ZipFile(st['pack']); js = json.loads(zs.read('job.json'))
ok('stitch pack: runner ffmpeg-stitch, frames 1-48; share down -> the 48 frames travel in the pack',
   js['runner'] == 'ffmpeg-stitch' and js['frames'] == [1, 48] and js['frames_dir'] == '' and sum(1 for n in zs.namelist() if n.startswith('in/frames/frame_')) == 48)
ok('stitch start script passes ffmpeg, no Blender', '-Ffmpeg "C:\\ff\\ffmpeg.exe"' in RUNS[-1][1] and '-Blender ""' in RUNS[-1][1])
ok('the stitch is a heavy CPU part on the board', 'z440:cpu' in ns['cb_panel_holds']()['lb-glia'][0])
h = result(st, {'out/Test_render.mp4': 'mp4data'})
ok('stitch result: <job>\\video\\Test_render.mp4, job done', os.path.isfile(J(jd, 'video', 'Test_render.mp4')) and os.path.isfile(J(jd, 'video', '_job.log')), os.listdir(jd))
ok('job status done', ns['glia_job_status'](r5['job'])[0] == 'done')
row = [j for j in ns['glia_state']()['jobs'] if j['id'] == r5['job']][0]
ok('state shows frames, Blender and the join part', row['frames'] == [1, 48] and row['blender'] == '5.2' and row['parts'][-1]['role'] == 'join')

# ---- input files: node door (pack mode), size cap, share mode
blend = J(root, 'Assets', 'clip.blend'); open(blend, 'wb').write(b'B' * 300)
song = J(root, 'Assets', 'song.mp3'); open(song, 'wb').write(b'M' * 50)
r6 = ns['glia_submit'](RB(scene=blend, audio=song, end=10), 'test'); j6 = GL['jobs'][r6['job']]
ok('file params: .blend and music recorded (pack mode, cache name has size)', j6['files']['scene']['mode'] == 'pack' and '-300-' in j6['files']['scene']['cache']
   and j6['files']['audio']['use'] == 'join' and not j6['test_scene'])
for k in list(ns['BH']['last_end']): ns['BH']['last_end'].pop(k)
ns['glia_dispatch']()
p6 = next(p for p in GL['parts'].values() if p['job'] == r6['job'] and p['state'] == 'running')
j6p = json.loads(zipfile.ZipFile(p6['pack']).read('job.json'))
ok('chunk job.json lists only the .blend (the music is for the stitch)', [f['key'] for f in j6p['files']] == ['scene'] and 'path' not in j6p['files'][0])
class HF(H):
    def send_response(s, c): s.code = c
    def send_header(s, *a): pass
    def end_headers(s): pass
hf = HF('/neuron/g/glfile?t=%s&f=scene' % p6['token'], NODES[p6['nid']]['ip'], b'', p6['token']); ns['_r_glfile'](hf)
ok('node door hands the .blend to the PC running the part', hf.code == 200 and hf.wfile.getvalue() == b'B' * 300)
hf = HF('/neuron/g/glfile?t=%s&f=scene' % p6['token'], NODES[p6['nid']]['ip'], b'', 'nope'); ns['_r_glfile'](hf)
ok('... not with a wrong token', hf.code == 403)
hf = HF('/neuron/g/glfile?t=%s&f=scene' % p6['token'], '10.9.9.9', b'', p6['token']); ns['_r_glfile'](hf)
ok('... not to another address', hf.code == 403)
ns['glia_cancel'](r6['job'])
_mx = ns['GLIA_MAX_INPUT']; ns['GLIA_MAX_INPUT'] = 100
ok('a .blend over the cap is refused with "put it in N:\\Glia\\inputs"', bad(RB(scene=blend), 'N:\\Glia\\inputs'))
ns['GLIA_MAX_INPUT'] = _mx
os.makedirs(J(root, 'share', 'Glia', 'inputs'), exist_ok=True); open(J(root, 'share', 'Glia', 'inputs', 'huge.blend'), 'wb').write(b'H' * 500)
r7 = ns['glia_submit'](RB(scene='N:\\Glia\\inputs\\huge.blend', end=10), 'test'); j7 = GL['jobs'][r7['job']]
p7 = next(p for p in GL['parts'].values() if p['job'] == r7['job'])
ok('N:\\Glia\\inputs file: share mode, its chunks need the share', j7['files']['scene']['mode'] == 'share' and p7['need_share'])
ok('the AM5 (cannot see the share) is left out', ns['glia_pc_why']('n2', 'AM5-PC', pj(p7)) == 'cannot reach the cluster share')
ns['glia_cancel'](r7['job'])

# ---- GPU parts: allowed cards only, board holds on the card
NODES['n2']['beat']['hw']['gpus'] = [{'name': 'NVIDIA GeForce RTX 5060', 'watts': 10}, {'name': 'NVIDIA GeForce RTX 2060 SUPER', 'watts': 30}]
r8 = ns['glia_submit'](RB(device='gpu', end=10, stitch='no'), 'test'); j8 = GL['jobs'][r8['job']]
p8 = next(p for p in GL['parts'].values() if p['job'] == r8['job'])
ok('device gpu -> job heat gpu', j8['heat'] == 'gpu')
ok('the Z440 (no Glia card) is left out of GPU parts', 'no card' in ns['glia_pc_why']('n1', 'STORAGE-PC', pj(p8)))
GL['caps']['AM5-PC']['share'] = True
for k in list(ns['BH']['last_end']): ns['BH']['last_end'].pop(k)
ok('the AM5 with its 5060 may take it', ns['glia_pc_why']('n2', 'AM5-PC', pj(p8)) == '', ns['glia_pc_why']('n2', 'AM5-PC', pj(p8)))
C.post('kc-chat', ['am5:2060s'], 'chat', C.now_dt() + dt.timedelta(minutes=20), 'hub-pc', '', ns['CB_DIR']); ns['CB']['cache'] = (0, None)
ok('a chat holding the 2060S does not stop it (Glia uses the 5060)', ns['glia_pc_why']('n2', 'AM5-PC', pj(p8)) == '')
C.post('kc-chat', ['am5:5060'], 'pictures', C.now_dt() + dt.timedelta(minutes=20), 'hub-pc', '', ns['CB_DIR']); ns['CB']['cache'] = (0, None)
ok('a chat holding am5:5060 does', 'am5:5060' in ns['glia_pc_why']('n2', 'AM5-PC', pj(p8)))
C.release('kc-chat', root=ns['CB_DIR']); ns['CB']['cache'] = (0, None)
ns['glia_dispatch']()
ok('GPU chunk handed to the AM5, job.json names the card, board holds am5:5060', p8['pc'] == 'AM5-PC'
   and json.loads(zipfile.ZipFile(p8['pack']).read('job.json'))['gpus'] == ['5060'] and 'am5:5060' in ns['cb_panel_holds']()['lb-glia'][0], (p8['state'], p8['pc'], p8['note']))
ns['glia_cancel'](r8['job'])
# ---- Dec 3 (part holds): a busy card closes only that card, not the PC
CFG['glia_gpu'] = {'AM5-PC': '5060, 2060'}
ok('both AM5 cards allowed and free: a GPU part gets both', ns['glia_cards_free']('n2', 'AM5-PC') == (['5060', '2060'], ['am5:5060', 'am5:2060s'], ''), ns['glia_cards_free']('n2', 'AM5-PC'))
r9 = ns['glia_submit'](RB(device='gpu', end=10, stitch='no'), 'test')
p9 = next(p for p in GL['parts'].values() if p['job'] == r9['job'])
ns['PIC_NODE']['n2'] = {'job': 'jx', 'name': 'mvpaint_bytewyrm', 'node': 'AM5-PC', 'at': time.time()}
ok('Local-Brain paints on the 5060: the 2060S is still free for Glia', ns['glia_cards_free']('n2', 'AM5-PC') == (['2060'], ['am5:2060s'], ''), ns['glia_cards_free']('n2', 'AM5-PC'))
ok('... so the AM5 may take the GPU part (before: "its GPU is busy")', ns['glia_pc_why']('n2', 'AM5-PC', pj(p9)) == '', ns['glia_pc_why']('n2', 'AM5-PC', pj(p9)))
C.post('kc-chat', ['am5:2060s', 'am5:unity'], 'unity build on the 2060', C.now_dt() + dt.timedelta(minutes=20), 'hub-pc', '', ns['CB_DIR']); ns['CB']['cache'] = (0, None)
why9 = ns['glia_pc_why']('n2', 'AM5-PC', pj(p9))
ok('paint on the 5060 + a chat on the 2060S: nothing free, says who holds it', 'kc-chat holds am5:2060s' in why9, why9)
ns['PIC_NODE'].pop('n2')
ok('the chat keeps the 2060S, the 5060 is free again: Glia gets the 5060 only', ns['glia_cards_free']('n2', 'AM5-PC') == (['5060'], ['am5:5060'], ''))
C.post('kc-chat', ['am5:unity', 'am5:igpu'], 'unity build on the igpu', C.now_dt() + dt.timedelta(minutes=20), 'hub-pc', '', ns['CB_DIR']); ns['CB']['cache'] = (0, None)
ok('a Unity build held as am5:unity + am5:igpu closes no card', ns['glia_cards_free']('n2', 'AM5-PC')[1] == ['am5:5060', 'am5:2060s'])
C.release('kc-chat', root=ns['CB_DIR']); ns['CB']['cache'] = (0, None)
ns['PIC_NODE']['n2'] = {'job': 'jx', 'name': 'mvpaint_bytewyrm', 'node': 'AM5-PC', 'at': time.time()}
ns['glia_dispatch']()
h9 = ns['cb_panel_holds']()['lb-glia'][0]
ok('handed out beside the paint: job.json names only the 2060, the board holds am5:2060s and not am5:5060', p9['pc'] == 'AM5-PC' and p9['cards'] == ['am5:2060s']
   and json.loads(zipfile.ZipFile(p9['pack']).read('job.json'))['gpus'] == ['2060'] and 'am5:2060s' in h9 and 'am5:5060' not in h9, (p9['state'], p9.get('cards'), h9))
ns['PIC_NODE'].pop('n2')
ok('while that part renders on the 2060S the 5060 stays free for a next one', ns['glia_cards_free']('n2', 'AM5-PC') == (['5060'], ['am5:5060'], ''), ns['glia_cards_free']('n2', 'AM5-PC'))
ns['PIC_CARD'][('n2', 1)] = {'job': 'jy', 'name': 'triposg_x', 'node': 'AM5-PC', 'tt': True}
ok("tag team's parked model does not count as a job (as before)", 'am5:5060' in ns['glia_cards_free']('n2', 'AM5-PC')[1])
ns['PIC_CARD'].pop(('n2', 1))
CFG['glia_gpu'] = {'AM5-PC': 'rtx'}
ns['PIC_NODE']['n2'] = {'job': 'jx', 'name': 'mvpaint_bytewyrm', 'node': 'AM5-PC', 'at': time.time()}
w9 = ns['glia_cards_free']('n2', 'AM5-PC')
ok('one word naming both cards cannot be split: a busy card closes both, with the reason', w9[1] == [] and 'GPU is busy' in w9[2], w9)
ns['PIC_NODE'].pop('n2')
ns['glia_cancel'](r9['job'])
p_old = dict(p9, state='running', id='old-part'); p_old.pop('cards', None); p_old.pop('card_words', None)
CFG['glia_gpu'] = {'AM5-PC': '5060, 2060'}
GL['parts']['old-part'] = p_old
ok('a part started before this change (no card list) counts as on every allowed card', ns['glia_cards_free']('n2', 'AM5-PC')[1] == [])
GL['parts'].pop('old-part')
ok('settings: GPU cards per PC saved; junk refused', ns['glia_settings']({'pc': 'STORAGE-PC', 'gpus': 'm40'}) and ns['glia_gpu_cards']('STORAGE-PC') == ['m40'])
try: ns['glia_settings']({'pc': 'STORAGE-PC', 'gpus': 'rm -rf /'}); junk = False
except RuntimeError: junk = True
ok('... junk refused', junk)
CFG['glia_gpu'] = {}

# ---- capability check reads every Blender with its version and the share
ns['node_run'] = lambda who, script, t=0, w=0: (RUNS.append((who, script)) or {'ok': True, 'out': json.dumps({'base': 'D:\\LocalAI-Glia', 'cores': 4, 'threads': 8,
    'blender': 'C:\\B\\5.3\\blender.exe', 'blenders': [{'path': 'C:\\B\\5.3\\blender.exe', 'ver': '5.3.0'}, {'path': 'D:\\LocalAI-Blender\\blender-5.2.3\\blender.exe', 'ver': '5.2.3'}], 'share': True})})
rec = ns['glia_probe']('THIN-LAPTOP')
ok('caps: every Blender kept, share seen, the share path is in the script', len(rec['blenders']) == 2 and rec['share'] is True and ns['glia_blender_vers']('THIN-LAPTOP') == ['5.2', '5.3']
   and CFG['glia_out'].replace("'", "''") in RUNS[-1][1] and '__SHARE__' not in RUNS[-1][1])
ok('... so the Thin may now take a 5.2 chunk', ns['glia_blender']('THIN-LAPTOP', '5.2').endswith('blender-5.2.3\\blender.exe'))
ns['node_run'] = fake_run

# ---- a broken recipe file is reported and left out
open(J(ns['GLIA_RECIPES'], 'zz-broken-test.json'), 'w').write('{"runner": "rm -rf"}')
try:
    ok('broken recipe left out and reported', 'zz-broken-test' not in ns['glia_recipes']() and 'zz-broken-test.json' in ns['glia_state']()['error'])
finally: os.remove(J(ns['GLIA_RECIPES'], 'zz-broken-test.json'))


# ---- Install ffmpeg (Nov 27): the Dell's checked builds, served only to the right PC with its one-time token
import hashlib
ffd = J(root, 'fftools'); os.makedirs(ffd)
z64 = b'PK-fake-x64-zip' * 100; zarm = b'PK-fake-arm-zip' * 50
open(J(ffd, 'ffmpeg-master-latest-win64-gpl.zip'), 'wb').write(z64)
open(J(ffd, 'ffmpeg-master-latest-winarm64-gpl.zip'), 'wb').write(zarm)
open(J(ffd, 'checksums.sha256'), 'w').write('%s  ffmpeg-master-latest-win64-gpl.zip\n%s  ffmpeg-master-latest-winarm64-gpl.zip\n0000  junk\n'
                                           % (hashlib.sha256(z64).hexdigest(), hashlib.sha256(zarm).hexdigest()))
CFG['glia_ffmpeg_dir'] = ffd
fb = ns['glia_ffmpeg_builds']()
ok('ffmpeg: both builds found with their published SHA-256', set(fb) == {'win64', 'winarm64'} and fb['win64']['sha256'] == hashlib.sha256(z64).hexdigest())
pc0 = 'AM5-PC'; nid0 = next(n for n, nm in ns['glia_names']() if nm == pc0)
GL['caps'][pc0] = dict(GL['caps'].get(pc0) or {}, state='ok', base="D:\\Robot's\\LocalAI-Glia")
seen = {}
def ff_run(who, script, timeout=120, wait=150):
    if 'neuron/g/glff' in script:
        seen['script'] = script; tok = script.split('glff?t=')[1].split('&')[0]; seen['token'] = tok
        hh = H('/neuron/g/glff?t=%s&arch=win64' % tok, NODES[nid0]['ip']); ns['_r_glff'](hh); seen['ok_code'] = getattr(hh, 'sent', None)
        hb = H('/neuron/g/glff?t=%s&arch=win64' % tok, '10.9.9.9'); ns['_r_glff'](hb); seen['other_ip'] = hb.code
        hx = H('/neuron/g/glff?t=%s&arch=linux' % tok, NODES[nid0]['ip']); ns['_r_glff'](hx); seen['bad_arch'] = hx.code
        return {'ok': True, 'out': 'OK win64 ffmpeg version N-1234'}
    return {'ok': True, 'out': '{"base": "D:\\\\LocalAI-Glia", "ffmpeg": "D:\\\\LocalAI-Glia\\\\tools\\\\ffmpeg\\\\bin\\\\ffmpeg.exe"}'}
ns['node_run'] = ff_run
class HS(H):
    def send_response(s, code): s.code = code; s.sent = code
    def send_header(s, *a): pass
    def end_headers(s): pass
H.send_response = HS.send_response; H.send_header = HS.send_header; H.end_headers = HS.end_headers
r = ns['glia_action']({'action': 'install_ffmpeg', 'pc': pc0}, 'test')
ok('install_ffmpeg answers and runs', r.get('ok') and 'installing' in r.get('note', ''), r)
ok('the install script fetches from the node door with both checksums and the quoted folder',
   'glff?t=' in seen.get('script', '') and hashlib.sha256(z64).hexdigest() in seen['script'] and hashlib.sha256(zarm).hexdigest() in seen['script'] and "Robot''s" in seen['script'])
ok('the PC with its token gets the zip', seen.get('ok_code') == 200)
ok('another address is refused', seen.get('other_ip') == 403)
ok('an unknown arch gets 404', seen.get('bad_arch') == 404)
ok('afterwards: state says installed, token gone, tools checked again (ffmpeg found)',
   GL['ff_state'][pc0].startswith('installed') and not GL['ff'] and 'ffmpeg' in ns['glia_tools'](pc0), (GL['ff_state'][pc0], ns['glia_tools'](pc0)))
hz = H('/neuron/g/glff?t=%s&arch=win64' % seen['token'], NODES[nid0]['ip']); ns['_r_glff'](hz)
ok('the token works only once (403 after the install)', hz.code == 403)
ok('the lane shows the install note', any(p.get('ff_state', '').startswith('installed') for p in ns['glia_state'](True)['pcs'] if p['name'] == pc0))
try: ns['glia_ffmpeg_install']('NOT-A-PC'); refused = False
except RuntimeError: refused = True
ok('an unknown PC is refused', refused)

print('\n%d / %d passed' % (sum(R), len(R)))
sys.exit(0 if all(R) else 1)
