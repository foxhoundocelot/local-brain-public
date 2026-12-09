# t_activity.py - Tools\activity.py: the activity registry + the process scan (Dec 8 2026). Never touches the real install:
# every registry call gets its own temp folder (LB_ACTIVITY_DIR), and the classifier is fed a made-up process table modelled
# on what really ran on the hub the day the owner said "I thought the cluster was idle".
#   registry: write / read / heartbeat / end; stale by dead process, by a process id that went to another program, by stopped
#             heartbeats, by time; the context manager; the CLI (run wrapper with output + exit code, start / beat / end / list);
#             Tools\Activity.ps1 writes entries the Python side reads
#   classifier: friendly names, always-on programs left out of the jobs, helpers folded into their job, who started it,
#               registered entries win, wait loops / open editors / things left running go on the "also" line
#   scan: the live process list on this PC (read only) has this very test in it
# Run:  python Tools\tests\activity\t_activity.py
import json, os, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
TMP = tempfile.mkdtemp(prefix='lb_act_')
os.environ['LB_ACTIVITY_DIR'] = os.path.join(TMP, 'never-used-default')      # nothing here may fall back to the install's folder
sys.path.insert(0, os.path.join(ROOT, 'Tools'))
import activity as A
OK, BAD = [], []


def check(name, cond, extra=''):
    (OK if cond else BAD).append(name); print(('PASS ' if cond else 'FAIL ') + name + ('' if cond else '  ' + str(extra)[:700]))


def newdir(n):
    d = os.path.join(TMP, n); os.makedirs(d, exist_ok=True); return d


PY = sys.executable
NOW = time.time()

# ---------------------------------------------------------------- 1. the registry
d = newdir('reg')
aid = A.start('video check', kind='video', by='kc chat', detail='kzm6', dir=d)
es = A.entries(d)
check('start writes one entry with every field', len(es) == 1 and es[0]['id'] == aid and all(k in es[0] for k in ('id', 'name', 'kind', 'pc', 'by', 'detail', 'started', 'heartbeat', 'pid', 'progress')), es)
check('the entry carries this process and this PC', es[0]['pid'] == os.getpid() and es[0]['pc'] == A.this_pc() and es[0]['pid_started'] > 0, es[0])
check('files are small JSON, one per job', os.listdir(d) == [aid + '.json'] and json.load(open(os.path.join(d, aid + '.json')))['name'] == 'video check')
hb0 = es[0]['heartbeat']; time.sleep(0.05)
check('beat updates the heartbeat, progress and detail', A.beat(aid, 40, 'clip 4 of 10', dir=d) and (lambda e: e['heartbeat'] > hb0 and e['progress'] == 40 and e['detail'] == 'clip 4 of 10')(A.entries(d)[0]))
check('end removes it', A.end(aid, dir=d) and A.entries(d) == [] and os.listdir(d) == [])
check('beat on an ended entry says so', A.beat(aid, dir=d) is False)

p = subprocess.Popen([PY, '-c', 'import time; time.sleep(30)'], creationflags=A.NOWIN)
a2 = A.start('sleeper', pid=p.pid, dir=d)
check('an entry for another live process is kept', [e['id'] for e in A.entries(d)] == [a2])
p.kill(); p.wait()
check('dead process: the entry is dropped and its file deleted', A.entries(d) == [] and os.listdir(d) == [], os.listdir(d))
a3 = A.start('reused', dir=d); e = json.load(open(os.path.join(d, a3 + '.json'))); e['pid_started'] -= 5000
json.dump(e, open(os.path.join(d, a3 + '.json'), 'w'))
check('same process id, different start time (the id went to another program): dropped', A.entries(d) == [])
a4 = A.start('beats', pid=0, beat_s=30, dir=d); e = json.load(open(os.path.join(d, a4 + '.json')))
check('promised heartbeats, still fresh: kept', len(A.entries(d)) == 1)
e['heartbeat'] -= 600; json.dump(e, open(os.path.join(d, a4 + '.json'), 'w'))
check('promised heartbeats that stopped (10 min old, every 30 s): dropped', A.entries(d) == [])
a5 = A.start('no pid', pid=0, max_min=30, dir=d); e = json.load(open(os.path.join(d, a5 + '.json')))
check('no process, no heartbeat: kept until its time', len(A.entries(d)) == 1)
e['heartbeat'] -= 1900; e['started'] -= 1900; json.dump(e, open(os.path.join(d, a5 + '.json'), 'w'))
check('... and dropped after max_min', A.entries(d) == [])
a6 = A.start('live but silent', dir=d); e = json.load(open(os.path.join(d, a6 + '.json'))); e['heartbeat'] -= 90000; e['started'] -= 90000
json.dump(e, open(os.path.join(d, a6 + '.json'), 'w'))
check('a live process that never promised heartbeats is kept however old', len(A.entries(d)) == 1)
check('clean=False leaves stale files alone', (A.start('x', pid=p.pid, dir=d), A.entries(d, clean=False), len(os.listdir(d)))[2] == 2 and len(A.entries(d)) == 1)
A.end(a6, dir=d)
open(os.path.join(d, 'junk.json'), 'w').write('{not json'); os.utime(os.path.join(d, 'junk.json'), (NOW - 300, NOW - 300))
check('an unreadable old file is tidied away, never an error', A.entries(d) == [] and os.listdir(d) == [], os.listdir(d))
check('pid_started: None for no such process, a time for this one', A.pid_started(p.pid) is None and abs((A.pid_started(os.getpid()) or 0) - NOW) < 3600)

d = newdir('ctx')
with A.running('feed round 1b', kind='script', by='kc chat', dir=d) as r:
    r.progress(25, 'file 1 of 4'); e = A.entries(d)
    check('context manager: registered while inside, with progress', len(e) == 1 and e[0]['progress'] == 25 and e[0]['beat_s'] == 30 and e[0]['by'] == 'kc chat', e)
check('context manager: gone afterwards', A.entries(d) == [])
try:
    with A.running('crashes', dir=d): raise ValueError('boom')
except ValueError: pass
check('context manager: gone after an exception too', A.entries(d) == [])
wt = os.path.join(TMP, 'C', 'LocalAI', '.claude', 'worktrees', 'some-branch', 'Tools')
env0 = os.environ.pop('LB_ACTIVITY_DIR'); here0 = A.HERE
A.HERE = wt; dd = A.default_dir(); A.HERE = os.path.join(TMP, 'Install', 'Tools'); d2 = A.default_dir(); A.HERE = os.path.join(TMP, 'Neuron'); d3 = A.default_dir()
A.HERE = here0; os.environ['LB_ACTIVITY_DIR'] = env0
check('folder: a worktree copy writes to the real install', dd == os.path.join(TMP, 'C', 'LocalAI', 'Activity'), dd)
check('folder: <install>\\Activity next to Tools; next to the file on a Neuron', d2 == os.path.join(TMP, 'Install', 'Activity') and d3 == os.path.join(TMP, 'Neuron', 'Activity'), (d2, d3))

# ---------------------------------------------------------------- 2. the command line
d = newdir('cli'); ACT = os.path.join(ROOT, 'Tools', 'activity.py')
def cli(*a, **kw): return subprocess.run([PY, ACT, '--dir', d] + list(a), capture_output=True, text=True, timeout=60, creationflags=A.NOWIN, **kw)
job = os.path.join(TMP, 'job.py')
open(job, 'w').write('import sys, time\nprint("out line"); sys.stderr.write("err line\\n"); sys.stdout.flush(); time.sleep(3); sys.exit(7)\n')
t0 = time.time()
pr = subprocess.Popen([PY, ACT, '--dir', d, 'run', '--name', 'video check', '--kind', 'video', '--by', 'test chat', '--', PY, job, 'kzm6'], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, creationflags=A.NOWIN)
seen = None
while time.time() - t0 < 8 and not seen:
    seen = A.entries(d, clean=False); time.sleep(0.1)
check('run: registered while the command runs', bool(seen) and seen[0]['name'] == 'video check' and seen[0]['kind'] == 'video' and seen[0]['by'] == 'test chat', seen)
check('run: the entry is the command\'s process, the wrapper is noted', bool(seen) and seen[0]['wrapper_pid'] > 0 and seen[0]['pid'] != seen[0]['wrapper_pid'] and A.pid_started(seen[0]['pid']) is not None and seen[0]['detail'] == 'job.py', seen)      # 'kzm6' is a bare word: never shown (review fix 2)
out, err = pr.communicate(timeout=30)
check('run: output and errors are passed on', 'out line' in out and 'err line' in err, (out, err))
check('run: the exit code is passed on', pr.returncode == 7, pr.returncode)
check('run: un-registered when the command ends', A.entries(d) == [] and os.listdir(d) == [])
r = cli('run', '--name', 'nope', '--'); check('run with no command: an error, nothing registered', r.returncode != 0 and A.entries(d) == [])
r = cli('start', '--name', 'long copy', '--kind', 'copy', '--by', 'me', '--max-min', '5'); sid = r.stdout.strip()
check('start prints an id and registers', r.returncode == 0 and sid and [e['id'] for e in A.entries(d)] == [sid], r.stdout + r.stderr)
r = cli('beat', sid, '--progress', '55', '--detail', 'half way')
check('beat sets progress', r.returncode == 0 and A.entries(d)[0]['progress'] == 55 and A.entries(d)[0]['detail'] == 'half way')
r = cli('list'); check('list names it', 'long copy' in r.stdout and 'half way' in r.stdout and 'by me' in r.stdout, r.stdout)
r = cli('list', '--json'); check('list --json is the entries', json.loads(r.stdout)[0]['id'] == sid)
r = cli('end', sid); r2 = cli('list'); check('end removes it; list says nothing is registered', r.returncode == 0 and 'Nothing registered' in r2.stdout)
check('end of an unknown id: exit code 1', cli('end', 'nope').returncode == 1)

# ---------------------------------------------------------------- 3. Tools\Activity.ps1
if A.WIN:
    d = newdir('ps'); ps1 = os.path.join(ROOT, 'Tools', 'Activity.ps1')
    script = ("$env:LB_ACTIVITY_DIR = '%s'; . '%s'; $id = Start-LBActivity 'walls pass: townhall' -Kind queue -By 'the asset queue'; "
              "Update-LBActivity $id -Progress 40 -Detail 'face 2 of 5'; Write-Output $id; Start-Sleep 4; Stop-LBActivity $id; Stop-LBActivity ''; Update-LBActivity 'gone' -Progress 1") % (d, ps1)
    pp = subprocess.Popen(['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-Command', script], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, creationflags=A.NOWIN)
    seen, t0 = None, time.time()
    while time.time() - t0 < 20 and not (seen and seen[0].get('progress') == 40):
        seen = A.entries(d, clean=False); time.sleep(0.2)
    check('Activity.ps1: Start-LBActivity writes an entry Python reads', bool(seen) and seen[0]['name'] == 'walls pass: townhall' and seen[0]['kind'] == 'queue' and seen[0]['by'] == 'the asset queue', seen)
    check('Activity.ps1: the entry is that PowerShell and counts as alive', bool(seen) and seen[0]['pid'] == pp.pid and A.stale(seen[0]) == '', seen and A.stale(seen[0]))
    check('Activity.ps1: Update-LBActivity sets progress and detail', bool(seen) and seen[0]['progress'] == 40 and seen[0]['detail'] == 'face 2 of 5', seen)
    fs = [f for f in os.listdir(d) if f.endswith('.json')]
    raw = open(os.path.join(d, fs[0]), 'rb').read() if fs else b''
    check('Activity.ps1: the file is plain UTF-8 JSON with no BOM', raw[:1] == b'{' and json.loads(raw.decode('utf-8'))['pid'] == pp.pid, raw[:20])
    o, e = pp.communicate(timeout=30)
    check('Activity.ps1: Stop-LBActivity removes it; nothing throws', A.entries(d) == [] and pp.returncode == 0 and not e.strip(), e)

# ---------------------------------------------------------------- 4. the classifier, on the hub's real kinds of command lines
H = 3600.0
def P(pid, ppid, name, cmd='', age=600): return {'pid': pid, 'ppid': ppid, 'name': name, 'cmd': cmd, 'since': NOW - age}
SNAP = r'-c "source /c/Users/you/.claude/shell-snapshots/snapshot-bash-1.sh 2>/dev/null || true && export TEMP=x && eval '
PROCS = [
    P(4, 0, 'System', age=9e5), P(100, 4, 'svchost.exe', age=9e5), P(200, 4, 'explorer.exe', age=9e5),
    # a Claude chat and what it started from its shell
    P(300, 200, 'claude.exe', '', 5 * H),
    P(310, 300, 'bash.exe', r'"C:\Program Files\Git\bin\bash.exe" ' + SNAP + r"""'python Tools/Unity/KCVideo/kc_video_check.py \"D:/clips/kzm6\"' < /dev/null" """, 2500),
    P(311, 310, 'bash.exe', r'"C:\Program Files\Git\bin\..\usr\bin\bash.exe" ' + SNAP + r"""'python Tools/Unity/KCVideo/kc_video_check.py \"D:/clips/kzm6\"' < /dev/null" """, 2500),
    P(320, 311, 'python.exe', r'python.exe  Tools\Unity\KCVideo\kc_video_check.py "D:\clips\kzm6"', 2500),
    P(321, 320, 'ffmpeg.exe', r'ffmpeg.exe -y -i D:\clips\kzm6\run.mp4 -t 8 "D:\clips\kzm6\clip_03.mp4"', 20),
    P(322, 320, 'agy.EXE', r'agy.EXE --print "is the character walking through the wall?"', 15),
    P(330, 300, 'bash.exe', r'bash.exe ' + SNAP + r"""'cd \"C:/Temp/scratch/alien\" && python -u feed.py round1b.json'" """, 2700),
    P(331, 330, 'python.exe', r'python.exe -u feed.py round1b.json', 2700),
    P(340, 300, 'bash.exe', r'bash.exe ' + SNAP + r"""'python C:/Temp/scratch/msi.py vc-t18 C:/Temp/scratch/run.ps1 1500'" """, 300),
    P(341, 340, 'python.exe', r'python.exe C:\Temp\scratch\msi.py vc-t18 C:\Temp\scratch\run.ps1 1500 --api-key sk-ant-very-secret-value-000000', 300),
    P(350, 300, 'bash.exe', r'bash.exe ' + SNAP + r"""'until [ -f C:/LocalAI/Claude-Tasks/out/x.json ]; do sleep 30; done; echo ok' < /dev/null" """, 3100),
    P(351, 350, 'bash.exe', r'bash.exe ' + SNAP + r"""'until [ -f C:/LocalAI/Claude-Tasks/out/x.json ]; do sleep 30; done; echo ok' < /dev/null" """, 3100),
    P(355, 300, 'bash.exe', r'bash.exe ' + SNAP + r"""'cd /c/LocalAI; git status --short'" """, 40),
    P(360, 300, 'powershell.exe', r'powershell.exe -NoProfile -NonInteractive -Command "Get-Content C:\secret\token.txt | Select -First 1"', 90),
    # Local-Brain itself, its starter, its helper commands and a script it runs
    P(401, 200, 'powershell.exe', r'powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File C:\LocalAI\Tools\Start-Panel.ps1', 60 * H),
    P(399, 401, 'pythonw.exe', r'"C:\LocalAI\python\pythonw.exe" C:\LocalAI\Panel\panel.py', 60 * H),
    P(400, 399, 'pythonw.exe', r'"C:\Python312\pythonw.exe" C:\LocalAI\Panel\panel.py', 60 * H),
    P(410, 400, 'powershell.exe', r'powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "Get-Counter \"\Processor(_Total)\% Processor Time\""', 30),
    P(420, 400, 'python.exe', r'python.exe C:\LocalAI\Tools\h3d_review_render.py crate_01', 120),
    # the asset queue (always on) and its walls pass; the venv's python starts the real one
    P(500, 200, 'cmd.exe', r'C:\WINDOWS\system32\cmd.exe /c ""C:\LocalAI\Tools\Run-Queue.bat" "', 50 * H),
    P(501, 500, 'powershell.exe', r'powershell  -NoProfile -ExecutionPolicy Bypass -File "C:\LocalAI\Tools\Run-Queue.ps1" -Watch', 50 * H),
    P(502, 501, 'python.exe', r'"D:\LocalAI-Tools\venv-relief\Scripts\python.exe" C:\LocalAI\Tools\relief_run.py walls townhall plan_townhall.json style_townhall.json C:\LocalAI\Queue\State\townhall', 200),
    P(503, 502, 'python.exe', r'"C:\Python312\python.exe" C:\LocalAI\Tools\relief_run.py walls townhall plan_townhall.json style_townhall.json C:\LocalAI\Queue\State\townhall', 200),
    # always-on helpers: never jobs
    P(600, 300, 'python.exe', r'python.exe C:\LocalAI\Tools\localbrain_mcp.py', 5 * H), P(601, 300, 'python.exe', r'python.exe D:\EWaste-Catalog\mcp_server.py', 5 * H),
    P(602, 300, 'python.exe', r'python C:\LocalAI\Tools\lb_fs_mcp.py', 5 * H), P(603, 200, 'pythonw.exe', r'pythonw.exe C:\LocalAI\Tools\BigBrain\bigbrain_ui.py', 80 * H),
    P(605, 200, 'cmd.exe', r'cmd.exe /c C:\LocalAI\ComfyUI\run_nvidia_gpu.bat', 59 * H),
    P(604, 605, 'python.exe', r'.\python_embeded\python.exe -s ComfyUI\main.py --windows-standalone-build --port 8188', 59 * H),
    P(609, 604, 'python.exe', r'python.exe main.py --listen 127.0.0.1 --port 8188', 59 * H),
    P(606, 4444, 'python.exe', r'python C:\Temp\scratch\cors_serve.py 8777', 70 * H), P(607, 4444, 'python.exe', r'python C:\Temp\scratch\save_serve.py', 70 * H),
    P(608, 300, 'node.exe', r'node.exe C:\Users\you\AppData\Roaming\npm\node_modules\@modelcontextprotocol\server-filesystem\dist\index.js D:\data', 5 * H),
    P(610, 200, 'llama-server.exe', r'llama-server.exe -m C:\LocalAI\models\embed.gguf --port 8083', 90 * H),
    P(611, 200, 'llama-server.exe', r'llama-server.exe -m C:\LocalAI\models\Qwen3VL.gguf --port 8084', 90 * H),
    P(620, 100, 'powershell.exe', '', 90 * H),                 # the hardware logger from a scheduled task: runs elevated, command line hidden
    # scheduled tasks
    P(630, 100, 'wscript.exe', r'"C:\WINDOWS\System32\WScript.exe" "C:\LocalAI\Tools\Run-Hidden.vbs" "C:\LocalAI\Tools\KC-Sync-Z440.bat"', 45),
    P(631, 630, 'cmd.exe', r'C:\WINDOWS\system32\cmd.exe /c ""C:\LocalAI\Tools\KC-Sync-Z440.bat""', 45), P(632, 631, 'Robocopy.exe', '', 44),
    P(640, 100, 'cmd.exe', r'cmd.exe /c "C:\LocalAI\Tools\Archive\nightly.bat"', 400),
    P(641, 640, 'python.exe', r'python.exe C:\LocalAI\Tools\Archive\archive_all.py --since 1', 395),
    # started by hand
    P(650, 200, 'powershell.exe', r'"C:\WINDOWS\System32\WindowsPowerShell\v1.0\powershell.exe" ', 3 * H),
    P(651, 650, 'python.exe', r'python.exe myscript.py', 100),
    P(655, 200, 'cmd.exe', r'"C:\WINDOWS\system32\cmd.exe" ', 3 * H),
    # things left running, open editors, builds
    P(660, 200, 'node.exe', r'node.exe C:\apps\thing\js\main.js', 190 * H),
    P(670, 200, 'Unity.exe', r'Unity.exe -projectPath D:\Unity\KC', 2 * H),
    P(671, 300, 'Unity.exe', r'Unity.exe -batchmode -quit -projectPath D:\Unity\KC -executeMethod KCBuild.Run -buildTarget Win64', 500),
    P(680, 200, 'blender.exe', r'blender.exe -b D:\scenes\rift.blend --python C:\LocalAI\Tools\h3d_turntable.py', 700),
    # a wrapper-registered job, an orphan, and a "parent" that is really a newer process with a reused number
    P(690, 300, 'python.exe', r'python.exe C:\LocalAI\Tools\activity.py run --name "night render" -- python.exe render_all.py', 900),
    P(691, 690, 'python.exe', r'python.exe render_all.py', 900),
    P(695, 9999, 'python.exe', r'python.exe orphan_job.py', 1000),
    P(696, 300, 'python.exe', r'python.exe old_job.py', 9 * H),      # "parent" 300 (claude) started 5 h ago, this 9 h ago: not its child
    P(700, 300, 'python.exe', None, 5), P(701, 320, 'ffmpeg.exe', None, 2),         # too new: command line not read yet
    # a double-clicked .bat that finished its work and sits at "press any key" (Merge-When-Idle.bat does)
    P(710, 200, 'cmd.exe', r'C:\WINDOWS\system32\cmd.exe /c ""C:\Install\Merge-Thing.bat" "', 300), P(711, 710, 'conhost.exe', '', 300),
]
ENT = [{'id': 'night-render-691', 'name': 'night render', 'kind': 'render', 'pc': A.this_pc(), 'by': 'render chat', 'detail': 'all scenes', 'started': NOW - 900,
        'heartbeat': NOW - 900, 'pid': 691, 'progress': 30, 'wrapper_pid': 690},
       {'id': 'copy-0', 'name': 'copying the KC build to the share', 'kind': 'copy', 'pc': A.this_pc(), 'by': 'kc chat', 'detail': '', 'started': NOW - 60, 'heartbeat': NOW - 5, 'pid': 0, 'progress': None}]
c = A.classify(PROCS, ENT, own_pids=[400], own_name='Local-Brain', now=NOW)
J = {j['pid']: j for j in c['jobs']}
def lab(pid): return '%s: %s' % (J[pid]['label'], J[pid]['detail']) if pid in J else None

check('video checker: a friendly name with the folder it checks', lab(320) == 'video checker: kzm6', lab(320))
check('video checker: started by a Claude chat (through two bash shells)', J[320]['by'] == 'a Claude chat', J.get(320))
check('video checker: its ffmpeg, its Gemini CLI and the too-new ffmpeg are folded in, not listed', J[320]['n'] == 3 and set(J[320]['pids']) == {320, 321, 322, 701} and not ({321, 322, 701} & set(J)), J[320])
check('feed.py: "Claude chat script" with its argument', lab(331) == 'Claude chat script: feed.py round1b.json' and J[331]['by'] == 'a Claude chat', lab(331))
check('msi.py: script and arguments by file name; nothing that looks like a key', lab(341) == 'Claude chat script: msi.py run.ps1' and 'secret' not in json.dumps(c), lab(341))
check('the shells that only run a job are not listed', not ({310, 311, 330, 340} & set(J)))
check('a chat\'s wait loop: one "shell command: wait loop" (the nested shell folded), marked weak', 350 in J and J[350]['weak'] and J[350]['detail'] == 'wait loop' and 351 not in J and J[350]['by'] == 'a Claude chat', J.get(350))
check('a chat\'s one-liner: named by its program only', 355 in J and J[355]['detail'] == 'git' and J[355]['weak'], J.get(355))
check('an inline PowerShell command: shown without its text', 360 in J and J[360]['label'] == 'PowerShell command' and J[360]['detail'] == '' and 'token.txt' not in json.dumps(c), J.get(360))
check('Local-Brain itself, its venv twin and its starter are not jobs', not ({399, 400, 401} & set(J)))
check('Local-Brain\'s own one-line helper commands are not listed', 410 not in J)
check('a script Local-Brain runs: shown, started by Local-Brain', lab(420) == 'Python script: h3d_review_render.py' and J[420]['by'] == 'Local-Brain', J.get(420))
check('the asset queue watcher and its .bat are not jobs', not ({500, 501} & set(J)))
check('the walls pass: named, started by the asset queue, the venv\'s second python folded in', lab(502) == 'walls / relief pass: plan_townhall.json style_townhall.json' and J[502]['by'] == 'the asset queue' and J[502]['n'] == 1 and 503 not in J, J.get(502))
check('MCP servers, BigBrain, ComfyUI (+ its .bat and its second python), left-behind web servers, model servers: never jobs',
      not ({600, 601, 602, 603, 604, 605, 606, 607, 608, 609, 610, 611} & set(J)), sorted(set(J) & {600, 601, 602, 603, 604, 605, 606, 607, 608, 609, 610, 611}))
sv = {s['name']: s for s in c['services']}
check('... they are named as always-on programs, with counts', sv.get('an MCP server', {}).get('n') == 4 and sv.get('a llama.cpp model server', {}).get('n') == 2 and sv.get('ComfyUI', {}).get('n') == 2
      and sv.get('a small web server', {}).get('n') == 2 and 'the BigBrain window' in sv and 'the asset queue' in sv and sv.get('Local-Brain', {}).get('n') == 2, sorted(sv))
check('a process whose command line Windows hides (runs elevated) is an always-on line, not a job', 620 not in J and any('not readable' in k for k in sv), sorted(sv))
check('scheduled task: the .bat behind Run-Hidden.vbs, started by a scheduled task, its cmd folded in', lab(630) == 'script: KC-Sync-Z440.bat' and J[630]['by'] == 'a scheduled task' and J[630]['n'] == 1 and 631 not in J, J.get(630))
check('scheduled task: nightly.bat with its python folded in', lab(640) == 'batch file: nightly.bat' and J[640]['by'] == 'a scheduled task' and 641 not in J and J[640]['n'] == 1, J.get(640))
check('open prompts are not jobs; a script typed into one is, started by hand', 650 not in J and 655 not in J and lab(651) == 'Python script: myscript.py' and J[651]['by'] == 'you (by hand)', J.get(651))
check('a script named main.js gets its folder', lab(660) == 'node script: js/main.js', lab(660))
check('Unity: the open editor is "open" (not busy), the batch build is a job with its project', J[670]['open'] and J[670]['label'] == 'Unity editor open' and lab(671) == 'Unity build: KC Run' and not J[671]['open'], (J.get(670), J.get(671)))
check('Blender background job with its scene and script', lab(680) == 'Blender background job: rift.blend h3d_turntable.py', lab(680))
check('registered entry wins over the scan: its name, kind, who, progress', J[691]['label'] == 'night render' and J[691]['by'] == 'render chat' and J[691]['source'] == 'registry' and J[691]['progress'] == 30 and J[691]['detail'] == 'all scenes', J.get(691))
check('... and the activity.py wrapper around it is not listed', 690 not in J)
check('a registered job with no process is listed too', any(j['id'] == 'copy-0' and j['label'].startswith('copying') and j['source'] == 'registry' for j in c['jobs']))
check('an orphan (its parent is gone): listed, nobody named', lab(695) == 'Python script: orphan_job.py' and J[695]['by'] == '', J.get(695))
check('a parent number that went to a newer process is not believed', lab(696) == 'Python script: old_job.py' and J[696]['by'] == '', J.get(696))
check('a process too new to have a command line is not listed yet', 700 not in J)
check('a .bat with nothing running under it is marked idle (at its prompt); one with work under it is not', J[710]['idle'] and not J[640]['idle'] and not J[630]['idle'], (J.get(710), J.get(640)))
check('elapsed time comes from when the process started', abs((NOW - J[320]['started']) - 2500) < 2 and abs((NOW - J[331]['started']) - 2700) < 2)
check('job_line says it all in one line', A.job_line(J[320], NOW) == 'video checker: kzm6 (started by a Claude chat, 41 min, +3 helpers)', A.job_line(J[320], NOW))

c2 = A.classify(PROCS, ENT, own_pids=[400], services=[r'myscript\.py', r'old_job'], now=NOW)
check('more always-on patterns (the activity_ignore setting) take programs out of the jobs', not ({651, 696} & {j['pid'] for j in c2['jobs']}) and any(s['name'] == 'myscript.py' for s in c2['services']), [s['name'] for s in c2['services']])
c3 = A.classify(PROCS, [], own_pids=[400], now=NOW)
J3 = {j['pid']: j for j in c3['jobs']}
check('without the registry the wrapped job still shows, from the scan', 691 in J3 or 690 in J3, sorted(J3))
c4 = A.classify(PROCS + [P(800, 300, 'python.exe', 'python.exe blip.py', 3)], [], own_pids=[400], now=NOW, min_age=10)
check('a process younger than min_age is not listed yet (no flicker from one-second helpers)', 800 not in {j['pid'] for j in c4['jobs']})

v = A.view(PROCS, ENT, own_pids=[400], own_name='Local-Brain', now=NOW, old_h=12)
VJ = {j['pid']: j for j in v['jobs']}
check('view: real work is jobs', {320, 331, 341, 420, 502, 630, 640, 651, 671, 680, 691, 695} <= set(VJ), sorted(VJ))
check('view: wait loops and one-liners are one "also" line per starter, not jobs', not ({350, 355, 360} & set(VJ)) and any(x.startswith('3 shell commands started by a Claude chat') and 'wait loop' in x for x in v['also']), v['also'])
check('view: an open editor is an "also" line', 670 not in VJ and 'Unity editor open: KC' in v['also'], v['also'])
check('view: unregistered things left running for days are "also", not jobs', 660 not in VJ and any(x.startswith('left running 7 days: node script: js/main.js') for x in v['also']), v['also'])
ENT_OLD = [dict(ENT[0], started=NOW - 40 * H)]
check('view: a .bat waiting at its prompt is an "also" line, not a job', 710 not in VJ and 'batch file: Merge-Thing.bat is waiting at its prompt (started by you (by hand))' in v['also'], v['also'])
check('view: registered work is a job however old', 691 in {j['pid'] for j in A.view(PROCS, ENT_OLD, own_pids=[400], now=NOW, old_h=12)['jobs']})
check('view: always-on programs are plain names with counts', 'an MCP server x4' in v['services'] and 'the asset queue' in v['services'], v['services'])

# single command lines
D = A.describe
check('describe: python -m module / inline code / a bare prompt', D('python.exe', 'python -m pytest tests')['detail'].startswith('module pytest') and D('python.exe', 'python -c "print(1)"')['role'] == 'wrap' and D('python.exe', 'python.exe')['role'] == 'shell')
check('describe: python -m http.server is a small web server', D('python.exe', 'python -m http.server 8000')['role'] == 'service')
check('describe: powershell -Command "& \'X.ps1\'" is that script; a positional .ps1 too', D('powershell.exe', "powershell -NoProfile -Command \"& 'C:\\Tools\\Sync-Assets.ps1' -All\"")['detail'] == 'Sync-Assets.ps1'
      and D('powershell.exe', r'powershell -ExecutionPolicy Bypass C:\Tools\Do-Thing.ps1 now')['detail'] == 'Do-Thing.ps1', D('powershell.exe', r'powershell -ExecutionPolicy Bypass C:\Tools\Do-Thing.ps1 now'))
check('describe: an open PowerShell with only switches is a prompt', D('powershell.exe', 'powershell.exe -NoLogo -NoExit -ExecutionPolicy Bypass')['role'] == 'shell')
check('describe: cmd /k (a kept-open prompt) is not a job; cmd /c program is a bare command', D('cmd.exe', 'cmd.exe /k vcvars.bat')['role'] == 'shell' and D('cmd.exe', 'cmd /c robocopy A B /MIR') == dict(D('cmd.exe', 'cmd /c robocopy A B /MIR'), role='wrap', detail='robocopy'))
check('describe: the hardware logger / GPU watch by script name', D('powershell.exe', r'powershell -File C:\LocalAI\Tools\HW-Logger.ps1')['role'] == 'service' and D('powershell.exe', r'powershell -File C:\LocalAI\Tools\GPU-Watch.ps1 -Loop')['label'] == 'the hardware logger')
check('describe: a video checker is not mistaken for a server because its folder is called mcp', D('python.exe', r'python video_check.py D:\mcp\clips')['role'] == 'job')
check('describe: claude.exe and a node Claude Code are who, not what', D('claude.exe', '')['role'] == 'actor' and D('node.exe', r'node C:\x\node_modules\@anthropic-ai\claude-code\cli.js')['role'] == 'actor')
check('describe: the scan\'s own PowerShell is skipped', D('powershell.exe', 'powershell -Command "# %s ..."' % A.MARK)['role'] == 'skip')
check('ago: seconds, minutes, hours, days', [A.ago(x) for x in (30, 600, 3 * H, 100 * H)] == ['30 s', '10 min', '3.0 h', '4 days'], [A.ago(x) for x in (30, 600, 3 * H, 100 * H)])

# ---------------------------------------------------------------- 5. the live scan on this PC (read only)
if A.WIN:
    snap = A.snapshot()
    check('snapshot: Windows\' own process list has this test and its parent', bool(snap) and any(p == os.getpid() and pp == os.getppid() for p, pp, n in snap))
    st = {}; t0 = time.time(); p1 = A.scan(st, min_age=3600); dt1 = time.time() - t0
    check('scan: with nothing new enough, no PowerShell is started (and it is quick)', st.get('cim_n', 0) == 0 and dt1 < 2 and any(x['pid'] == os.getpid() and x['cmd'] is None for x in p1), (st.get('cim_n'), dt1))
    p2 = A.scan(st, min_age=0); me = next((x for x in p2 if x['pid'] == os.getpid()), {})
    check('scan: a new process is read once with one hidden PowerShell', st.get('cim_n') == 1 and 't_activity.py' in (me.get('cmd') or '') and me.get('since', 0) > 0, me)
    p3 = A.scan(st, min_age=3600)                          # (min_age keeps other programs starting on this PC out of the count)
    check('scan: the next pass costs no PowerShell', st.get('cim_n') == 1 and any(x['pid'] == os.getpid() and 't_activity.py' in (x['cmd'] or '') for x in p3), st.get('cim_n'))
    lv = A.classify(p3, [], own_pids=[], now=time.time(), min_age=0)
    mine = [j for j in lv['jobs'] if os.getpid() in j['pids']]
    check('scan + classify: this test shows up as a job (or inside the job that started it)', len(mine) == 1, [A.job_line(j) for j in lv['jobs']][:8])
    check('scan: its own PowerShell never lists itself', A.MARK not in json.dumps(lv))
    a7 = A.start('registered test', kind='test', by='t_activity', dir=newdir('live'))
    lv2 = A.classify(p3, A.entries(os.path.join(TMP, 'live')), now=time.time(), min_age=0)
    check('live: registering this process renames its row', any(j['label'] == 'registered test' and j['pid'] == os.getpid() and j['by'] == 't_activity' for j in lv2['jobs']), [A.job_line(j) for j in lv2['jobs']][:8])
    A.end(a7, dir=os.path.join(TMP, 'live'))

# ---------------------------------------------------------------- 6. Neuron ships the same file
a, b = open(os.path.join(ROOT, 'Tools', 'activity.py'), 'rb').read(), open(os.path.join(ROOT, 'Neuron', 'Neuron', 'activity.py'), 'rb').read()
check('Neuron\\Neuron\\activity.py is the same file as Tools\\activity.py', a == b)
check('LF line endings, no machine or owner names in the shipped file', b'\r\n' not in a and not any(w in a.lower() for w in (b'desktop-', b'owner', b'user', b'dell')), '')
check('nothing was written outside the test folders', not os.path.exists(os.environ['LB_ACTIVITY_DIR']))

print('\n%d passed, %d failed' % (len(OK), len(BAD)))
if BAD: print('FAILED: ' + '; '.join(BAD))
sys.exit(1 if BAD else 0)
