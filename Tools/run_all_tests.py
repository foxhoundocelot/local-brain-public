# run_all_tests.py - one button for Local-Brain's tests (Run-All-Tests.bat). Finds every test under Tools\tests\
# (t_*.py, t_*.ps1, t_*.js), skips the ones listed in Tools\tests\skip-in-run-all.txt (need Blender, a live runner, kiwix,
# the Android SDK ...), runs each with a time limit, and prints one PASS/FAIL line per test plus a summary.
# Full output of every test: Logs\tests\run-all-DATE.txt. Nothing here touches the live panel or the queue.
#
#   python Tools\run_all_tests.py            fast set (everything not skipped)
#   python Tools\run_all_tests.py smoke      also runs smoke.py on Panel first
#   python Tools\run_all_tests.py backup cards   only tests whose folder or file name contains one of these words
# Exit code 0 = all passed.
import os, shutil, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
TESTS = os.path.join(HERE, 'tests')
SKIP_FILE = os.path.join(TESTS, 'skip-in-run-all.txt')
LIMIT = int(os.environ.get('LB_TEST_LIMIT', '600'))          # seconds per test
WIN = os.name == 'nt'


def skips():
    out = set()
    try:
        for l in open(SKIP_FILE, encoding='utf-8'):
            l = l.split('#', 1)[0].strip().replace('\\', '/').strip('/')
            if l: out.add(l.lower())
    except OSError: pass
    return out


def find(words):
    sk, found = skips(), []
    for dp, dns, fns in os.walk(TESTS):
        dns[:] = sorted(d for d in dns if d not in ('__pycache__', 'fixtures') and not d.endswith('_out'))
        rel_dir = os.path.relpath(dp, TESTS).replace('\\', '/')
        if rel_dir == '.': continue                                    # helpers at the top of tests\ are not tests
        for f in sorted(fns):
            if not f.startswith('t_') or not f.endswith(('.py', '.ps1', '.js')): continue
            rel = rel_dir + '/' + f
            if rel.lower() in sk or rel_dir.lower() in sk: continue
            if words and not any(w.lower() in rel.lower() for w in words): continue
            found.append(rel)
    return found


def command(rel):
    p = os.path.join(TESTS, *rel.split('/'))
    if rel.endswith('.py'): return [sys.executable, p]
    if rel.endswith('.js'): return [shutil.which('node') or 'node', p]
    return ['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', p]


def run(cmd, log, title):
    t0 = time.time()
    log.write('\n' + '=' * 100 + '\n' + title + '\n' + ' '.join(cmd) + '\n' + '=' * 100 + '\n'); log.flush()
    env = dict(os.environ, PYTHONIOENCODING='utf-8', LOCALAI_TEST='1')
    try:
        r = subprocess.run(cmd, cwd=os.path.dirname(cmd[-1]) if os.path.isfile(cmd[-1]) else ROOT, env=env, timeout=LIMIT,
                           capture_output=True, text=True, encoding='utf-8', errors='replace',
                           creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0) if WIN else 0)
        out, code = (r.stdout or '') + (r.stderr or ''), r.returncode
    except subprocess.TimeoutExpired as e:
        out, code = ((e.stdout or b'') if isinstance(e.stdout, str) else (e.stdout or b'').decode('utf-8', 'replace')) + \
                    '\n[run_all_tests] TIMED OUT after %d s' % LIMIT, 'timeout'
    except OSError as e:
        out, code = '[run_all_tests] could not start: %s' % e, 'error'
    log.write(out + '\n[exit %s, %.0f s]\n' % (code, time.time() - t0)); log.flush()
    last = [l for l in out.strip().splitlines() if l.strip()][-1:] or ['']
    fails = [l.strip() for l in out.splitlines() if l.lstrip().startswith(('FAIL ', 'FAIL:'))]
    if code == 0 and fails: code = 'FAIL lines'; last = fails[:1]          # some tests print FAIL but still exit 0
    return code == 0, time.time() - t0, code, last[0].strip()[:110]


def main():
    words = [a for a in sys.argv[1:] if a != 'smoke']
    os.makedirs(os.path.join(ROOT, 'Logs', 'tests'), exist_ok=True)
    log_path = os.path.join(ROOT, 'Logs', 'tests', 'run-all-%s.txt' % time.strftime('%Y-%m-%d_%H%M'))
    todo = find(words)
    jobs = ([('smoke.py (Panel)', [sys.executable, os.path.join(HERE, 'smoke.py'), os.path.join(ROOT, 'Panel')])] if 'smoke' in sys.argv else []) + \
           [(rel, command(rel)) for rel in todo]
    print('Local-Brain tests: %d to run (limit %d s each). Full output: %s\n' % (len(jobs), LIMIT, log_path))
    bad, t_all = [], time.time()
    with open(log_path, 'w', encoding='utf-8') as log:
        for i, (title, cmd) in enumerate(jobs, 1):
            print('[%2d/%d] %-52s ' % (i, len(jobs), title), end='', flush=True)
            ok, secs, code, last = run(cmd, log, title)
            print(('PASS' if ok else 'FAIL') + ' %4.0f s' % secs + ('' if ok else '   (exit %s) %s' % (code, last)), flush=True)
            if not ok: bad.append(title)
        log.write('\nSUMMARY: %d passed, %d failed: %s\n' % (len(jobs) - len(bad), len(bad), ', '.join(bad) or '-'))
    print('\n%d passed, %d failed in %.0f min.%s' % (len(jobs) - len(bad), len(bad), (time.time() - t_all) / 60,
          '' if not bad else '  Failed: ' + ', '.join(bad)))
    print('Skipped on purpose (need extra setup): see %s' % SKIP_FILE)
    return 1 if bad else 0


if __name__ == '__main__': sys.exit(main())
