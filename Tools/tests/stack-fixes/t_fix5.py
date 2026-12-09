# Fix 5 tests: checker verdicts must say true; goal-named output files must exist (the Nov 16 runner case).
import os, sys, json, time, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lbtest import load
R = []
def ok(name, cond, extra=''): R.append(bool(cond)); print(('PASS ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra else ''))
ns = load(); vp = ns['verdict_pass']; gc = ns['goal_outputs_check']
for v, want in [({}, False), ({'pass': 'false'}, False), ({'pass': 'no'}, False), ({'pass': False}, False), ({'pass': None}, False),
                ({'pass': 1}, False), ({'pass': True}, True), ({'pass': 'true'}, True), ({'pass': ' TRUE '}, True), (None, False)]:
    ok('verdict %r -> %s' % (v, want), vp(v) is want)
d = tempfile.mkdtemp(prefix='lbt5_'); t0 = time.time()
goal = r'Write two files: %s\dialogue_draft.json (8 talkers) and %s\lore_rutherford.md' % (d, d)
r = gc(goal, t0); ok('Nov 16 case: nothing written -> fail', r and r['pass'] is False and 'dialogue_draft.json' in r['why'], (r or {}).get('why', '')[:120])
open(os.path.join(d, 'dialogue_draft.json'), 'w').write('{"talkers": [')          # broken JSON
open(os.path.join(d, 'lore_rutherford.md'), 'w').write('# lore')
r = gc(goal, t0); ok('broken JSON -> fail', r and 'not valid JSON' in r['why'], (r or {}).get('why', '')[:120])
json.dump({'talkers': []}, open(os.path.join(d, 'dialogue_draft.json'), 'w'))
ok('both written, JSON ok -> no complaint', gc(goal, t0) is None)
old = os.path.join(d, 'old_notes.txt'); open(old, 'w').write('x'); os.utime(old, (t0 - 3600, t0 - 3600))
ok('file the goal READS is not treated as output', gc(r'Read %s and summarise it' % old, t0) is None)
ok('stale output (written before the task) -> fail', (gc(r'Save the report to %s' % old, t0) or {}).get('pass') is False)
ok('goal with no paths -> nothing to say', gc('Check whether the queue is empty', t0) is None)
ok('forward slashes work too', (gc('create C:/nowhere_lbt/x.json', t0) or {}).get('pass') is False)
print('\n%d/%d passed' % (sum(R), len(R)))
