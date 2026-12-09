# A15: a part that does not compile -> restart refused, this copy keeps running (worktree code; the broken file is removed after)
import os, sys
WT = os.environ.get('LB_WT') or os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
sys.path.insert(0, os.path.join(WT, 'Tools', 'tests', 'stack-fixes'))
import lbtest
lbtest.PANEL = os.path.join(WT, 'Panel')
ns = lbtest.load()
bad = os.path.join(WT, 'Panel', 'parts', '99_zz_broken_test.py')
open(bad, 'w', encoding='utf-8').write('def x(:\n')
try:
    ns['DEMO'] = False
    r = ns['restart_self'](0.1)
    print(('PASS' if r.startswith('Not restarted') and '99_zz_broken_test.py' in r else 'FAIL') + ' A15: broken part -> restart refused: ' + r)
finally:
    os.remove(bad)
print('broken test file removed:', not os.path.exists(bad))
