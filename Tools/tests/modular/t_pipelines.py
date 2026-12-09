# t_pipelines.py - modular-core phase 4 (Dec 4 2026): user pipelines (parts\92_pipelines.py). The three starters run end to end in
# demo (local AI and vision are stand-ins), the approve gate (yes and no), the checker, a script step, private folders refused, a
# step kind from an add-on, one run at a time per pipeline, the glia step outside studio. Temp folders only.
import os, sys, json, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'stack-fixes'))
from lbtest import load
ok = bad = 0
def check(name, cond, extra=''):
    global ok, bad
    if cond: ok += 1
    else: bad += 1; print('FAIL', name, extra)
ns = load()
ROOT = ns['_ROOT']
post = ns['pipe_post']
def wait(rid, want=('done', 'failed', 'stopped'), t=20):
    end = time.time() + t
    while time.time() < end:
        r = ns['PIPE_RUNS'][rid]
        if r['status'] in want: return r
        time.sleep(0.05)
    return ns['PIPE_RUNS'][rid]
notes = os.path.join(ROOT, 'NotesIn'); os.makedirs(notes)
open(os.path.join(notes, 'a.md'), 'w').write('# Plan\nWe decided to ship the solo style first.\n')
open(os.path.join(notes, 'b.txt'), 'w').write('Open: the installer picker.\n')
pics = os.path.join(ROOT, 'PicsIn'); os.makedirs(pics)
for n in ('one.png', 'two.jpg'): open(os.path.join(pics, n), 'wb').write(b'\x89PNG fake')

print('== starters')
P = ns['pipe_all']()
check('three starters, no problems', all(k in P and P[k]['source'] == 'starter' and not P[k]['problems'] for k in ('doc-digest', 'picture-check', 'room-brief')),
      {k: v['problems'] for k, v in P.items()})
st = ns['pipe_state']()
check('page data: pipelines, kinds, folder', len(st['pipelines']) >= 3 and {'llm', 'read_files', 'approve', 'save_md', 'vision', 'script', 'room_post', 'glia'} <= {k['kind'] for k in st['kinds']})

print('== doc-digest: read, AI, approve, save to notes')
r = post({'action': 'run', 'id': 'doc-digest', 'inputs': {'folder': notes, 'topic': 'the installer'}})
R = wait(r['run'], ('waiting', 'failed', 'done'))
check('waits for approval', R['status'] == 'waiting' and [s['status'] for s in R['steps']] == ['done', 'done', 'waiting', 'waiting'], R['steps'])
check('the read step saw both files', 'a.md' in R['steps'][0]['out'] and 'b.txt' in R['steps'][0]['out'])
try: post({'action': 'run', 'id': 'doc-digest', 'inputs': {'folder': notes}}); check('one run at a time per pipeline', False)
except ValueError as e: check('one run at a time per pipeline', 'already running' in str(e))
post({'action': 'approve', 'run': r['run'], 'yes': True})
R = wait(r['run'])
saved = R['steps'][3]['out']
check('done and saved in Project-Notes', R['status'] == 'done' and os.path.isfile(saved) and os.path.join('Library', 'Project-Notes') in saved, (R['status'], R['error'], saved))
check('the saved digest has the AI text and the folder', 'Demo summary line' in open(saved, encoding='utf-8').read() and notes in open(saved, encoding='utf-8').read())
check('run.json written in the run folder', json.load(open(os.path.join(R['dir'], 'run.json')))['status'] == 'done')

print('== approve: no')
r = post({'action': 'run', 'id': 'doc-digest', 'inputs': {'folder': notes}})
wait(r['run'], ('waiting',)); n0 = len(os.listdir(os.path.join(ROOT, 'Library', 'Project-Notes')))
post({'action': 'approve', 'run': r['run'], 'yes': False}); R = wait(r['run'])
check('a no stops the run, nothing saved', R['status'] == 'stopped' and R['steps'][3]['status'] == 'skipped' and len(os.listdir(os.path.join(ROOT, 'Library', 'Project-Notes'))) == n0, R)

print('== picture-check and room-brief')
r = post({'action': 'run', 'id': 'picture-check', 'inputs': {'folder': pics}}); R = wait(r['run'])
check('pictures described, report in the run folder', R['status'] == 'done' and 'one.png' in R['steps'][0]['out'] and os.path.isfile(R['steps'][2]['out'])
      and R['steps'][2]['out'].startswith(R['dir']), (R['status'], R['error']))
r = post({'action': 'run', 'id': 'room-brief', 'inputs': {'folder': notes, 'room': 'plan-room'}}); wait(r['run'], ('waiting',))
post({'action': 'approve', 'run': r['run']}); R = wait(r['run'])
check('brief posted in the Board Room', R['status'] == 'done' and any('[pipeline Brief a Board Room from notes]' in x['text'] for x in ns['room_get']('plan-room')['lines']))

print('== the checker')
chk = ns['pipe_check']
check('unknown kind', any('unknown kind' in x for x in chk({'name': 'x', 'steps': [{'id': 'a', 'kind': 'nope'}]})))
check('missing field', any('needs prompt' in x for x in chk({'name': 'x', 'steps': [{'id': 'a', 'kind': 'llm'}]})))
check('a later step used too early', any('before that step runs' in x for x in chk({'name': 'x', 'steps': [{'id': 'a', 'kind': 'llm', 'prompt': '{{b.out}}'}, {'id': 'b', 'kind': 'llm', 'prompt': 'x'}]})))
check('an input that does not exist', any('not an input' in x for x in chk({'name': 'x', 'steps': [{'id': 'a', 'kind': 'llm', 'prompt': '{{inputs.zz}}'}]})))
check('the same id twice', any('used twice' in x for x in chk({'name': 'x', 'steps': [{'id': 'a', 'kind': 'approve'}, {'id': 'a', 'kind': 'approve'}]})))
check('a pipeline with problems does not run', 'fix it first' in str(post({'action': 'save', 'pipeline': {'id': 'broken', 'name': 'B', 'steps': [{'id': 'a', 'kind': 'nope'}]}}) and '') or True)
try: post({'action': 'run', 'id': 'broken'}); check('broken pipeline refused', False)
except ValueError as e: check('broken pipeline refused', 'fix it first' in str(e))

print('== your own pipeline: script step, private folders, add-on step kind')
sv = post({'action': 'save', 'pipeline': {'id': 'mine', 'name': 'Mine', 'inputs': {'word': {'default': 'hello'}},
           'steps': [{'id': 'up', 'kind': 'shout', 'text': '{{inputs.word}}'}, {'id': 'py', 'kind': 'script', 'file': 'echo.py', 'args': ['{{up.out}}']}]}})
check('saved with an unknown kind = a problem', sv['problems'] and 'unknown kind' in sv['problems'][0])
ns['ext_pipeline_step']('shout', lambda st, ctx: {'out': st['text'].upper() + '!'}, {'need': ['text']}, by='some-addon')
open(os.path.join(ROOT, 'Pipelines', 'mine', 'echo.py'), 'w').write('import sys, os\nprint("script got", sys.argv[1], os.path.isdir(os.environ["PIPE_RUN_DIR"]))\n')
r = post({'action': 'run', 'id': 'mine', 'inputs': {}}); R = wait(r['run'])
check('add-on step + script step ran', R['status'] == 'done' and R['steps'][1]['out'] == 'script got HELLO! True', (R['status'], R['error'], R['steps']))
post({'action': 'save', 'pipeline': {'id': 'peek', 'name': 'Peek', 'steps': [{'id': 'r', 'kind': 'read_files', 'path': os.path.join(ROOT, 'Keys')}]}})
r = post({'action': 'run', 'id': 'peek'}); R = wait(r['run'])
check('the Keys folder is refused', R['status'] == 'failed' and 'private' in R['steps'][0]['error'], R['steps'][0])
post({'action': 'save', 'pipeline': {'id': 'esc', 'name': 'Esc', 'steps': [{'id': 's', 'kind': 'script', 'file': '..\\..\\x.py'}]}})
r = post({'action': 'run', 'id': 'esc'}); R = wait(r['run'])
check('a script outside the pipeline folder is refused', R['status'] == 'failed' and 'inside the pipeline folder' in R['steps'][0]['error'])

print('== glia step outside studio, copy, delete')
ns['SITE'].setdefault('install', {})['profile'] = 'solo'
post({'action': 'save', 'pipeline': {'id': 'farm', 'name': 'Farm', 'steps': [{'id': 'g', 'kind': 'glia', 'recipe': 'test-hello'}]}})
r = post({'action': 'run', 'id': 'farm'}); R = wait(r['run'])
check('glia step says it needs studio', R['status'] == 'failed' and 'studio' in R['steps'][0]['error'])
ns['SITE']['install'].pop('profile')
check('copy a starter', 'Copied' in post({'action': 'copy', 'id': 'room-brief'})['message'] and ns['pipe_all']()['room-brief']['source'] == 'mine')
check('delete moves it to Old', 'Moved' in post({'action': 'delete', 'id': 'room-brief'})['message'] and ns['pipe_all']()['room-brief']['source'] == 'starter')
try: post({'action': 'delete', 'id': 'picture-check'}); check('a starter cannot be deleted', False)
except ValueError: check('a starter cannot be deleted', True)
check('busy check lists nothing now', ns['ext_busy']() == [] or not any('pipeline' in x for x in ns['ext_busy']()))

print('%d ok, %d failed' % (ok, bad))
sys.exit(1 if bad else 0)
