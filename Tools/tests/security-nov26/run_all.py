# Runs every Nov 26 security-leftovers test (temp folders only; nothing live is touched): python Tools/tests/security-nov26/run_all.py
import os, sys, subprocess
HERE = os.path.dirname(os.path.abspath(__file__))
env = dict(os.environ, PYTHONIOENCODING='utf-8')
bad = []
for f in sorted(os.listdir(HERE)):
    if f.startswith('t_') and f.endswith('.py'): cmd = [sys.executable, os.path.join(HERE, f)]
    elif f.startswith('t_') and f.endswith('.ps1'): cmd = ['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', os.path.join(HERE, f)]
    else: continue
    r = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace', env=env, timeout=600)
    lines = [l for l in (r.stdout or '').splitlines() if l.startswith(('PASS', 'FAIL'))]
    fails = [l for l in lines if l.startswith('FAIL')]
    print('%-24s %s  (%d checks)' % (f, 'ok' if r.returncode == 0 else 'FAILED', len(lines)))
    for l in fails: print('    ' + l)
    if r.returncode: bad.append(f); print((r.stdout or '')[-600:], (r.stderr or '')[-600:]) if not fails else None
print('ALL PASSED' if not bad else 'FAILED: ' + ', '.join(bad)); sys.exit(1 if bad else 0)
