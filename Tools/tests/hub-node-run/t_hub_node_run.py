# Hub node_run (Nov 27): node_run with node "hub" / "dell" / this PC's name runs PowerShell on the hub itself, in the hub lane,
# as the normal user, logged like a Neuron run; "p40": true is refused while another chat holds dell:p40 on the Callosum board,
# while Local-Brain's own P40 work runs or the chat AI is on the P40. Panel parts in demo mode, temp LOCALAI_ROOT, temp board.
# No GPU is used: the test scripts only print. Usage: python Tools\tests\hub-node-run\t_hub_node_run.py
import os, sys, json, time, socket, threading
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'stack-fixes'))
import lbtest
lbtest.PANEL = os.path.join(HERE, '..', '..', '..', 'Panel')
ns = lbtest.load()
ns['comfy_queue'] = lambda *a, **k: {'running': 0, 'pending': 0}     # demo / live ComfyUI may look busy: the P40 counts as free here
fails = []
def check(ok, what):
    print('PASS' if ok else 'FAIL', what)
    if not ok: fails.append(what)
host = (socket.gethostname() or '').upper()
lane, hub = ns['runner_lane'], ns['runner_hub_lane']()

# 1) lanes
for who in ('hub', 'Dell', host, host.lower()):
    check(lane({'tool': 'node_run', 'node': who, 'script': 'x'}) == hub, 'lane: node_run for %s runs in the hub lane' % who)
check(lane({'tool': 'node_run', 'node': 'hub', 'shared': True, 'timeout': 30, 'script': 'x'}) == hub, 'lane: a "shared" short hub node_run is still not free')
check(lane({'tool': 'node_run', 'node': 'Z440', 'shared': True, 'timeout': 30}) == 'free', 'lane: a shared short Neuron node_run is still free (unchanged)')
check(ns['node_is_hub']('hub') and not ns['node_is_hub']('Z440') and not ns['node_is_hub'](''), 'node_is_hub: hub yes, Z440 / empty no')

tin, tout = ns['TASK_IN'], ns['TASK_OUT']
def run(tag, req):
    d = os.path.join(tin, 'running'); os.makedirs(d, exist_ok=True); os.makedirs(tout, exist_ok=True)
    p = os.path.join(d, tag + '.json')
    with open(p, 'w', encoding='utf-8') as fh: json.dump(req, fh)
    ns['run_task'](p, ns['runner_lane'](req))
    return json.load(open(os.path.join(tout, tag + '.json'), encoding='utf-8'))

# 2) a plain run: normal user, no GPU, logged
SCR = ("Write-Output ('user=' + $env:USERNAME); Write-Output ('cuda=' + $env:CUDA_VISIBLE_DEVICES); "
       "Write-Output ('admin=' + ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole('Administrators'))")
r = run('hub_plain', {'tool': 'node_run', 'node': host, 'script': SCR, 'chat': 'test-chat'})
out = r.get('out') or ''
check(r.get('ok') is True and r.get('lane') == hub[3:], 'plain run: ok in the hub lane (%s, %s s)' % (r.get('note'), r.get('secs')))
check('user=' + os.environ.get('USERNAME', '?') in out, 'plain run: runs as this user (%s)' % os.environ.get('USERNAME'))
check('admin=False' in out, 'plain run: not as admin')
check('cuda=-1' in out, 'plain run: GPUs hidden without "p40": true')
plogs = ns['PLOGS']
hc = open(os.path.join(plogs, 'hub-commands.log'), encoding='utf-8').read()
pl = open(os.path.join(plogs, 'panel.log'), encoding='utf-8').read()
check(r.get('cid', '?') in hc and 'test-chat' in hc and 'IsInRole' in hc, 'logged: the whole script in hub-commands.log')
check(('hub command %s -> ' % r.get('cid')) in pl and ('hub command %s finished: exit 0' % r.get('cid')) in pl, 'logged: start and finish lines in panel.log')

# 3) p40 with a free board: allowed, CUDA not hidden
r = run('hub_p40_free', {'tool': 'node_run', 'node': 'hub', 'script': "Write-Output ('cuda=[' + $env:CUDA_VISIBLE_DEVICES + ']')", 'p40': True, 'chat': 'test-chat'})
check(r.get('ok') is True and 'cuda=[-1]' not in (r.get('out') or ''), 'p40 run, board free: runs with the GPUs visible')

# 4) another chat holds dell:p40 on the board
CBM, CB_DIR = ns['CBM'], ns['CB_DIR']
check(CBM is not None, 'board module loaded (Tools\\callosum.py)')
import datetime as dt
CBM.post('z440-game-chat', ['dell:p40'], 'loading a 70B model', CBM.now_dt() + dt.timedelta(minutes=30), 'STORAGE-PC', 'test hold', CB_DIR)
ns['CB']['cache'] = (0, None)
r = run('hub_p40_held', {'tool': 'node_run', 'node': 'hub', 'script': 'Write-Output ran', 'p40': True, 'chat': 'test-chat'})
check(r.get('ok') is False and r.get('refused') and 'z440-game-chat' in (r.get('error') or '') and 'ran' not in (r.get('out') or ''),
      'p40 run, other chat holds dell:p40: refused, names the holder (%s)' % (r.get('error') or '')[:140])
r = run('hub_p40_own', {'tool': 'node_run', 'node': 'hub', 'script': 'Write-Output ran', 'p40': True, 'chat': 'z440-game-chat'})
check(r.get('ok') is True and 'ran' in (r.get('out') or ''), 'p40 run by the chat that holds dell:p40 itself: runs')
r = run('hub_nogpu_held', {'tool': 'node_run', 'node': 'hub', 'script': 'Write-Output ran', 'chat': 'test-chat'})
check(r.get('ok') is True and 'ran' in (r.get('out') or ''), 'run without "p40" while another chat holds the P40: runs (no GPU)')
CBM.post('z440-game-chat', [], 'idle', None, 'STORAGE-PC', '', CB_DIR); ns['CB']['cache'] = (0, None)

# 5) one big model on the P40: the chat AI on the P40 / Local-Brain's own P40 work
ns['LIVE']['llm_on'] = ['P40']
r = run('hub_p40_chatai', {'tool': 'node_run', 'node': 'hub', 'script': 'Write-Output ran', 'p40': True})
check(r.get('ok') is False and 'chat AI' in (r.get('error') or ''), 'p40 run while the chat AI is on the P40: refused (%s)' % (r.get('error') or '')[:100])
ns['LIVE']['llm_on'] = []
real = ns['cb_panel_holds']
ns['cb_panel_holds'] = lambda: dict(real(), **{'lb-queue': (['dell:queue', 'dell:p40'], 'asset queue: bear picture')})
r = run('hub_p40_queue', {'tool': 'node_run', 'node': 'hub', 'script': 'Write-Output ran', 'p40': True})
check(r.get('ok') is False and 'asset queue' in (r.get('error') or ''), 'p40 run while the asset queue uses the P40: refused (%s)' % (r.get('error') or '')[:100])
ns['cb_panel_holds'] = real

# 6) while a p40 hub run is going: the board shows it, the P40 slot waits, a second hub run is turned away
res = {}
th = threading.Thread(target=lambda: res.update(r=ns['hub_run']({'script': 'Start-Sleep 4; Write-Output done', 'p40': True, 'chat': 'test-chat'}, 'long')))
th.start()
t0 = time.time()
while not ns['hub_p40_job']() and time.time() - t0 < 10: time.sleep(0.1)
holds = ns['cb_panel_holds']()['lb-runner']
check('dell:p40' in holds[0] and 'test-chat' in holds[1], 'running: lb-runner holds dell:p40 for test-chat on the board')
check('runner hub script' in ns['p40_slot_why'](), 'running: the P40 picture slot waits (%s)' % ns['p40_slot_why']())
try: ns['hub_run']({'script': 'Write-Output x'}, 'second'); check(False, 'running: a second hub script is turned away')
except RuntimeError as e: check('Another hub script' in str(e), 'running: a second hub script is turned away')
th.join(30)
check((res.get('r') or {}).get('ok') is True and ns['hub_p40_job']() is None and 'dell:p40' not in ns['cb_panel_holds']()['lb-runner'][0],
      'finished: ok, the P40 hold is gone')

# 7) time limit and admin guard
r = run('hub_timeout', {'tool': 'node_run', 'node': 'hub', 'script': 'Write-Output started; Start-Sleep 60', 'timeout': 5})
check(r.get('ok') is False and r.get('code') == -1 and 'stopped after 5 s' in (r.get('out') or '') and r.get('secs', 99) < 40, 'time limit: stopped after 5 s (%s s)' % r.get('secs'))
ns['hub_elevated'] = lambda: True
r = run('hub_admin', {'tool': 'node_run', 'node': 'hub', 'script': 'Write-Output ran'})
check(r.get('ok') is False and 'admin' in (r.get('error') or '') and 'ran' not in (r.get('out') or ''), 'Local-Brain as admin: refused')
print('ALL PASS' if not fails else '%d FAILED' % len(fails))
sys.exit(1 if fails else 0)
