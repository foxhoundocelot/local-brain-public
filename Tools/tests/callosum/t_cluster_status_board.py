# cluster_status.py shows the Callosum board (Nov 26): run on a temp LOCALAI_ROOT with a board in it and no panel (port 1).
# The board section lists live and stale holds, a chat's live hold makes the verdict BUSY, Local-Brain's lb-* jobs don't add
# a board line to the verdict, --json carries the rows, and notes in Handoff\Notes are read. Read-only, starts nothing.
# Run: python Tools\tests\callosum\t_cluster_status_board.py
import os, sys, json, tempfile, subprocess, datetime as dt
HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.abspath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, TOOLS)
import callosum as C
R = []
def ok(name, cond, extra=''): R.append(bool(cond)); print(('PASS ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra else ''))
root = tempfile.mkdtemp(prefix='cst_'); cb = os.path.join(root, 'Callosum')
now = C.now_dt()
C.post('kc-chat', ['z440:unity'], 'walk test', now + dt.timedelta(minutes=20), 'hub-pc', '', cb)
C.post('old-chat', ['msi:3060'], 'left over', now - dt.timedelta(minutes=50), 'gaming-laptop', '', cb)
C.post('lb-cards', ['am5:5060'], 'picture rock on am5:5060', now + dt.timedelta(minutes=10), 'hub-pc', '', cb)
C.post('idle-chat', [], '', None, 'x', '', cb)
os.makedirs(os.path.join(root, 'Handoff', 'Notes'))
open(os.path.join(root, 'Handoff', 'Notes', 'notes-kc.txt'), 'w').write('NOW: walk test on Z440 until 12:00\n')
env = dict(os.environ, LOCALAI_ROOT=root, PYTHONIOENCODING='utf-8')
def run(*a): return subprocess.run([sys.executable, os.path.join(TOOLS, 'cluster_status.py'), '--port', '1'] + list(a), capture_output=True, text=True, env=env, timeout=120, encoding='utf-8')
r = run('--json'); j = json.loads(r.stdout)
rows = {x['chat']: x for x in j['board']['rows']}
ok('json: board rows with status', rows['kc-chat']['status'] == 'live' and rows['old-chat']['status'] == 'stale' and rows['idle-chat']['status'] == 'idle')
ok('verdict: chat hold listed', any('board: kc-chat holds z440:unity' in v for v in j['verdict']), j['verdict'])
ok('verdict: stale and Local-Brain jobs not listed as board lines', not any('old-chat' in v or 'lb-cards' in v for v in j['verdict']))
ok('notes in Handoff\\Notes are read', any(n['chat'] == 'kc' for n in j['notes_now']), j['notes_now'])
r = run(); out = r.stdout
ok('text: board section shown', 'CALLOSUM BOARD' in out and 'kc-chat' in out and 'z440:unity' in out, r.stderr[-300:])
ok('text: stale marked', 'stale' in out and 'treat as free' in out)
ok('text: idle chats on one line', 'idle: idle-chat' in out)
ok('text: verdict BUSY', 'VERDICT: BUSY' in out)
empty = tempfile.mkdtemp(prefix='cst0_')
r = subprocess.run([sys.executable, os.path.join(TOOLS, 'cluster_status.py'), '--port', '1'], capture_output=True, text=True, env=dict(env, LOCALAI_ROOT=empty), timeout=120, encoding='utf-8')
ok('no board folder: says so, no crash', 'no board yet' in r.stdout and r.returncode == 0, r.stderr[-300:])
print('\n%d/%d passed' % (sum(R), len(R)))
sys.exit(0 if all(R) else 1)
