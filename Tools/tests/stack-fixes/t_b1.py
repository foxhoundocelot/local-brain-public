# Batch 1 tests on temp folders (worktree code): runner take/recover, answers always saved, plan_read_ok, phone touch throttle,
# run() with odd bytes, busy_jobs extras, restart_panel waiting_for, log rotation.
import os, sys, json, time, tempfile, threading
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lbtest
lbtest.PANEL = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', 'Panel')
R = []
def ok(name, cond, extra=''): R.append(bool(cond)); print(('PASS ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra else ''))
ns = lbtest.load(); root = ns['_ROOT']; J = os.path.join
# plan_read_ok (R6)
pro = ns['plan_read_ok']
def mk(rel):
    p = J(root, rel); os.makedirs(os.path.dirname(p), exist_ok=True); open(p, 'w').write('x'); return p
ok('R6: Keys folder blocked', not pro(mk(r'Keys\android.p12')))
ok('R6: Old\\settings blocked', not pro(mk(r'Old\settings\panel-config.json.20261122-1')))
ok('R6: hub-sign-key.json blocked', not pro(mk(r'Panel\hub-sign-key.json')))
ok('R6: keypass.txt blocked', not pro(mk(r'Tools\keypass.txt')))
ok('R6: donkey.fbx allowed', pro(mk(r'Assets\Tripo\animals\donkey.fbx')))
ok('R6: turkey_rigged.glb allowed', pro(mk(r'Assets\Tripo\animals\turkey_rigged.glb')))
ok('R6: a .jks anywhere blocked', not pro(mk(r'Assets\x\release.jks')))
# run() with bytes cp1252 cannot decode (A14)
r = ns['run']([sys.executable, '-c', 'import sys; sys.stdout.buffer.write(bytes([0x81,0x8d,0x8f,0x90,0x9d]) + b"ok")'])
ok('A14: run() survives odd bytes', r.endswith('ok'), repr(r))
# log rotation (A17)
lf = J(root, 'big.log'); open(lf, 'wb').write(b'x' * (21 * 1048576)); ns['log_rotate'](lf)
ok('A17: a 21 MB log becomes .old', not os.path.isfile(lf) and os.path.isfile(lf + '.old'))
# busy_jobs extras (A10)
ns['BK']['running'] = True; ns['BK']['step'] = 'zipping Panel'
ok('A10: backup counts as busy', any('backup' in b for b in ns['busy_jobs']()), ns['busy_jobs']())
ns['BK']['running'] = False
# runner: take + run + answer + done, and recover after a "restart"
TIN, TOUT = ns['TASK_IN'], ns['TASK_OUT']
def drop(name, obj):
    p = J(TIN, name + '.json'); json.dump(obj, open(p, 'w')); old = time.time() - 10; os.utime(p, (old, old)); return p
p = drop('t1', {'tool': 'runner_status'})
nf = ns['runner_take'](p)
ok('A8: take moves the request to in\\running\\', nf and os.path.isfile(nf) and not os.path.isfile(p))
ns['run_task'](nf, 'free')
ok('A8: after running it is in done\\, answer written', os.path.isfile(J(TIN, 'done', 't1.json')) and json.load(open(J(TOUT, 't1.json'))).get('ok'))
# an answer that json can't serialise (set) is still written
ns['EXT']['runner']['x_odd'] = lambda req: {'weird': {1, 2}}
p = drop('t2', {'tool': 'x_odd'}); nf = ns['runner_take'](p); ns['run_task'](nf, 'pc:TEST')
a2 = json.load(open(J(TOUT, 't2.json')))
ok('R4: an odd answer is still saved and the request leaves in\\', 'weird' in a2 and not os.path.isfile(nf) and os.path.isfile(J(TIN, 'done', 't2.json')), a2.get('weird'))
# restart recovery: a request left in running\ is NOT run again
os.makedirs(J(TIN, 'running'), exist_ok=True); json.dump({'tool': 'node_run', 'node': 'X', 'script': 'x'}, open(J(TIN, 'running', 't3.json'), 'w'))
ns['runner_recover']()
a3 = json.load(open(J(TOUT, 't3.json')))
ok('R5: cut-off request goes to failed\\ with a clear answer, not re-run', a3.get('cut_off') and os.path.isfile(J(TIN, 'failed', 't3.json')) and not os.path.isfile(J(TIN, 'running', 't3.json')))
# the loop itself: two requests for two lanes run, nothing left in in\
ns['CFG']['runner'] = True; ns['CFG']['runner_lanes'] = True
ns['EXT']['runner']['x_sleep'] = lambda req: (time.sleep(1), {'slept': 1})[1]
drop('t4', {'tool': 'x_sleep'}); drop('t5', {'tool': 'runner_status'})
th = threading.Thread(target=ns['runner_loop'], daemon=True); th.start()
t0 = time.time()
while time.time() - t0 < 20 and not (os.path.isfile(J(TOUT, 't4.json')) and os.path.isfile(J(TOUT, 't5.json'))): time.sleep(0.3)
ok('loop: both answered', os.path.isfile(J(TOUT, 't4.json')) and os.path.isfile(J(TOUT, 't5.json')))
time.sleep(1)
ok('loop: in\\ and in\\running\\ are empty afterwards', not [f for f in os.listdir(TIN) if f.endswith('.json')] and not os.listdir(J(TIN, 'running')))
# restart_panel answer does not list its own lane
p = drop('t6', {'tool': 'restart_panel'}); nf = ns['runner_take'](p)
ns['runner_mark']('pc:' + ns['socket'].gethostname().upper(), 't6', 'restart_panel')
orig = ns['restart_when_idle']; ns['restart_when_idle'] = lambda *a, **k: None          # don't actually restart in the test
ns['run_task'](nf, 'pc:' + ns['socket'].gethostname().upper())
ok('restart_panel: own lane not under waiting_for', not json.load(open(J(TOUT, 't6.json'))).get('waiting_for'), json.load(open(J(TOUT, 't6.json'))).get('waiting_for'))
# phone touch throttle (A57)
pf = ns['PHONE_FILE']; json.dump({'devices': {'p1': {'name': 'x'}}}, open(pf, 'w'))
ns['phone_touch']('p1', '192.168.1.50'); m1 = os.path.getmtime(pf); time.sleep(1.1)
ns['phone_touch']('p1', '192.168.1.50'); m2 = os.path.getmtime(pf)
ok('A57: second touch within a minute does not rewrite phone.json', m1 == m2)
ns['phone_touch']('p1', '192.168.1.51')
ok('A57: a new address is written at once', json.load(open(pf))['devices']['p1']['last_ip'] == '192.168.1.51')
print('\n%d/%d passed' % (sum(R), len(R)))
