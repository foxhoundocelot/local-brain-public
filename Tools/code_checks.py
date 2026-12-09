# code_checks.py - the Code Inspector: nightly checks on the Local-Brain code (code-checks workload, Dec 8).
# Never fixes anything; it only looks and writes one JSON report. Four checks:
#   lint     ruff if installed, else pyflakes, else Python's own compile check (py_compile), on every git-tracked .py file
#   tests    Tools\run_all_tests.py (with its skip list) run in a THROW-AWAY COPY of the tracked files, with a time limit,
#            so nothing in the live folder (queue, logs, settings) is touched
#   deps     pip-audit if installed (requirements*.txt in git, else the Python that runs this), else "not installed"
#   secrets  simple patterns (API keys, tokens, private keys) over git-tracked files only. Never prints a value: only
#            file:line, the rule name and a masked value. Skips Keys\, panel-config.json, remote.json and nodes.json.
#
#   python Tools\code_checks.py                       all four checks on the folder above Tools, report in Logs\code-checks\
#   python Tools\code_checks.py --checks lint,secrets --repo D:\other --out D:\r.json
#   python Tools\code_checks.py --tools               which tools are installed (JSON)
# Exit code: 0 = no red check, 1 = something is red, 2 = the checker itself failed.
import argparse, fnmatch, importlib.util, json, os, re, shutil, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
WIN = os.name == 'nt'
NOWIN = getattr(subprocess, 'CREATE_NO_WINDOW', 0) if WIN else 0
CHECKS = ('lint', 'tests', 'deps', 'secrets')
ITEM_CAP = 300                                   # details kept per check in the report
SECRET_SKIP_NAMES = ('panel-config.json', 'remote.json', 'nodes.json')
SECRET_SKIP_DIRS = ('keys/',)
BIN_EXT = ('.png', '.jpg', '.jpeg', '.gif', '.webp', '.bmp', '.ico', '.zip', '.7z', '.gz', '.exe', '.dll', '.pyd', '.so', '.glb',
           '.gltf', '.fbx', '.obj', '.blend', '.vox', '.apk', '.aab', '.jar', '.pdf', '.wav', '.mp3', '.ogg', '.mp4', '.webm',
           '.ttf', '.otf', '.woff', '.woff2', '.gguf', '.safetensors', '.bin', '.onnx', '.pt', '.pth', '.keystore', '.jks')
TEXT_MAX = 2 * 2**20
IGNORE_MARK = re.compile(r'codechecks:\s*ignore|noqa:\s*secret', re.I)
HINTS = {
    'ruff': 'A fast code checker. Double-click Tools\\Install-Code-Check-Tools.bat. It puts ruff and pip-audit in a separate tools folder (a venv), so the Python that runs Local-Brain (and ComfyUI) is not changed.',
    'pyflakes': 'A simple code checker (only used when ruff is missing). Tools\\Install-Code-Check-Tools.bat installs ruff instead, which is better.',
    'pip-audit': 'Looks up known security holes in the Python packages. Double-click Tools\\Install-Code-Check-Tools.bat.',
    'git': 'Git lists which files belong to the code. Install Git for Windows from git-scm.com (all the default choices are fine).',
}
# (rule name, pattern, group with the value)
SECRET_RULES = [
    ('private key', re.compile(r'-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP |ENCRYPTED )?PRIVATE KEY(?: BLOCK)?-----'), 0),
    ('AWS access key', re.compile(r'\b((?:AKIA|ASIA)[0-9A-Z]{16})\b'), 1),
    ('GitHub token', re.compile(r'\b(gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{50,})\b'), 1),
    ('Slack token', re.compile(r'\b(xox[abprs]-[A-Za-z0-9-]{10,})'), 1),
    ('Google API key', re.compile(r'\b(AIza[0-9A-Za-z_\-]{35})'), 1),
    ('AI service key (sk-...)', re.compile(r'\b(sk-(?:ant-|proj-|or-)?[A-Za-z0-9_\-]{20,})'), 1),
    ('Hugging Face token', re.compile(r'\b(hf_[A-Za-z0-9]{30,})\b'), 1),
    ('Tailscale key', re.compile(r'\b(tskey-[a-z]+-[A-Za-z0-9\-]{10,})'), 1),
    ('Bearer token', re.compile(r'\bBearer\s+([A-Za-z0-9\-_.=]{24,})'), 1),
    ('password / key / token in the code',
     re.compile(r'(?i)\b(?:api[_-]?key|secret|token|passwd|password|access[_-]?key|auth[_-]?key)\w*["\']?\s*[:=]\s*[rbuf]?["\']([A-Za-z0-9_\-+/=.]{20,})["\']'), 1),
]
PLACEHOLDER = re.compile(r'(?i)x{4,}|your[_-]|example|placeholder|changeme|dummy|sample|test|fake|redacted|secret|not-?real|<|\*{3,}|0{8,}|1234567')


# ---------------------------------------------------------------- helpers
def py_exe():
    return sys.executable.replace('pythonw.exe', 'python.exe')


def has_module(name):
    try: return importlib.util.find_spec(name) is not None
    except Exception: return False


def tool_venvs():
    """the Code Inspector's own tools folder (a venv made by Install-Code-Check-Tools.bat, never the panel's / ComfyUI's Python):
    LB_CODECHECKS_VENV, the path the installer wrote in Logs\\code-checks\\venv.txt, or venv-codechecks in the Local-Brain folder"""
    root = os.path.dirname(HERE); out = [os.environ.get('LB_CODECHECKS_VENV') or '']
    try:
        with open(os.path.join(root, 'Logs', 'code-checks', 'venv.txt'), encoding='utf-8-sig') as f: out.append(f.read().strip())
    except OSError: pass
    out.append(os.path.join(root, 'venv-codechecks'))
    return [v for v in out if v]


def find_tool(name):
    """a tool's program: from the Code Inspector's own venv first, then PATH; '' when missing"""
    for v in tool_venvs():
        exe = os.path.join(v, 'Scripts' if WIN else 'bin', name + ('.exe' if WIN else ''))
        if os.path.isfile(exe): return exe
    return shutil.which(name) or ''


def tools():
    """which helper tools are installed: {'ruff': bool, 'pyflakes': bool, 'pip-audit': bool, 'git': bool}"""
    return {'ruff': bool(find_tool('ruff') or has_module('ruff')), 'pyflakes': bool(find_tool('pyflakes') or has_module('pyflakes')),
            'pip-audit': bool(find_tool('pip-audit') or has_module('pip_audit')), 'git': bool(shutil.which('git'))}


def tool_cmd(name):
    """the command that starts a tool (its own venv or PATH, else python -m)"""
    exe = find_tool(name)
    if exe: return [exe]
    return [py_exe(), '-m', {'pip-audit': 'pip_audit'}.get(name, name)]


def run(cmd, cwd=None, timeout=600, env=None, split=False):
    """(exit code, output); 'timeout' / 'error' instead of a number when it did not finish.
    split=True: (exit code, stdout, stderr), for tools whose stdout is JSON (their warnings on stderr must not mix in)"""
    try:
        r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=timeout,
                           env=env, creationflags=NOWIN)
        if split: return r.returncode, r.stdout or '', r.stderr or ''
        return r.returncode, (r.stdout or '') + (('\n' + r.stderr) if r.stderr else '')
    except subprocess.TimeoutExpired: c, o = 'timeout', 'did not finish in %d s' % timeout
    except OSError as e: c, o = 'error', str(e)
    return (c, '', o) if split else (c, o)


def json_out(text):
    """the JSON a tool printed on stdout (whole text first, then from the first [ or {), or None"""
    s = (text or '').strip()
    for start in [0] + [i for i in (s.find('['), s.find('{')) if i > 0]:
        try: return json.loads(s[start:])
        except ValueError: pass
    return None


def kill_tree(p):
    try:
        if WIN: subprocess.run(['taskkill', '/T', '/F', '/PID', str(p.pid)], capture_output=True, creationflags=NOWIN, timeout=30)
        else: p.kill()
    except Exception:
        try: p.kill()
        except Exception: pass


def secret_skipped(rel):
    r = rel.replace('\\', '/').lower()
    return os.path.basename(r) in SECRET_SKIP_NAMES or any(r.startswith(d) or ('/' + d) in r for d in SECRET_SKIP_DIRS)


def git_files(repo):
    """git-tracked files (relative, forward slashes) or None when git / the repo is missing"""
    if not shutil.which('git'): return None
    code, out = run(['git', '-c', 'core.quotepath=off', 'ls-files', '-z'], cwd=repo, timeout=120)
    if code != 0: return None
    return [f for f in out.split('\0') if f.strip() and not f.startswith('\n')]


def tracked_py(repo, files):
    if files is None:                              # no git: the code folders, walked
        files = []
        for top in ('Panel', 'Neuron', 'Tools', 'Agents'):
            for dp, dns, fns in os.walk(os.path.join(repo, top)):
                dns[:] = [d for d in dns if d not in ('__pycache__', '.git', 'venv', '.venv', 'node_modules')]
                files += [os.path.relpath(os.path.join(dp, f), repo).replace('\\', '/') for f in fns if f.endswith('.py')]
    return sorted(f for f in files if f.endswith('.py') and not secret_skipped(f) and os.path.isfile(os.path.join(repo, f)))


def is_part(rel):
    """Panel\\parts\\*.py share one namespace (the panel loads them into one), so their names come from other parts"""
    return fnmatch.fnmatch(rel.replace('\\', '/').lower(), 'panel/parts/*.py')


class Progress:
    def __init__(self, path): self.path = path
    def __call__(self, step, text, pct=None):
        if not self.path: return
        try:
            with open(self.path + '.tmp', 'w', encoding='utf-8') as f: json.dump({'step': step, 'text': text, 'pct': pct, 'at': time.time()}, f)
            os.replace(self.path + '.tmp', self.path)
        except OSError: pass


def result(state, tool, summary, counts=None, items=None, **kw):
    items = items or []
    r = {'state': state, 'tool': tool, 'summary': summary, 'counts': counts or {}, 'items': items[:ITEM_CAP],
         'more': max(0, len(items) - ITEM_CAP)}
    r.update(kw)
    return r


# ---------------------------------------------------------------- 1. lint
LINT_ERRORS = re.compile(r"undefined name|syntax|invalid|unexpected indent|unindent|expected an indented|EOL while|unterminated|"
                         r"'return' outside|'break' outside|'continue' outside|could not compile|problem decoding", re.I)


def lint(repo, files, have, prog):
    pys = tracked_py(repo, files)
    if not pys: return result('grey', '', 'No Python files found.', {'files': 0})
    items, cmds = [], []
    if have.get('ruff'):
        tool = 'ruff'
        for i in range(0, len(pys), 80):
            prog('lint', 'ruff: %d of %d files' % (min(i + 80, len(pys)), len(pys)), int(100 * i / len(pys)))
            cmd = tool_cmd('ruff') + ['check', '--no-fix', '--exit-zero', '--output-format', 'json', '--no-cache'] + pys[i:i + 80]
            if not cmds: cmds.append(' '.join(tool_cmd('ruff') + ['check', '--no-fix', '--exit-zero', '--output-format', 'json', '<files>']))
            code, out, err_txt = run(cmd, cwd=repo, timeout=600, split=True)
            data = json_out(out)
            if not isinstance(data, list): return result('error', tool, 'ruff did not answer: %s' % str(err_txt or out)[:300], {'files': len(pys)}, commands=cmds)
            for d in data:
                rel = os.path.relpath(d.get('filename') or '', repo).replace('\\', '/')
                code_ = d.get('code') or 'syntax'
                if is_part(rel) and code_ in ('F821', 'F405', 'F403', 'F811', 'F822'): continue
                err = code_ in ('syntax', 'invalid-syntax') or 'syntax' in code_.lower() or str(d.get('message') or '').startswith('SyntaxError') \
                    or code_.startswith(('E9', 'F63', 'F7', 'F82'))
                items.append({'file': rel, 'line': (d.get('location') or {}).get('row') or 0, 'code': code_,
                              'msg': str(d.get('message') or '')[:200], 'level': 'error' if err else 'warning'})
    elif have.get('pyflakes'):
        tool = 'pyflakes'
        cmds.append(' '.join([py_exe(), '-m', 'pyflakes', '<files>']))
        for i in range(0, len(pys), 80):
            prog('lint', 'pyflakes: %d of %d files' % (min(i + 80, len(pys)), len(pys)), int(100 * i / len(pys)))
            code, out = run([py_exe(), '-m', 'pyflakes'] + pys[i:i + 80], cwd=repo, timeout=600)
            if code not in (0, 1): return result('error', tool, 'pyflakes did not run: %s' % str(out)[:300], {'files': len(pys)}, commands=cmds)
            for ln in out.splitlines():
                m = re.match(r'^(.+?\.py):(\d+):(?:\d+:?)?\s*(.*)$', ln.strip())
                if not m: continue
                rel = os.path.relpath(os.path.join(repo, m.group(1)), repo).replace('\\', '/')
                msg = m.group(3)
                if is_part(rel) and ('undefined name' in msg or 'star imports' in msg or 'redefinition of unused' in msg): continue
                items.append({'file': rel, 'line': int(m.group(2)), 'code': '', 'msg': msg[:200],
                              'level': 'error' if LINT_ERRORS.search(msg) else 'warning'})
    else:
        tool = 'py_compile'
        cmds.append("Python's own compile check on each file (nothing is written, no .pyc)")
        for i, rel in enumerate(pys):
            if i % 50 == 0: prog('lint', 'compile check: %d of %d files' % (i, len(pys)), int(100 * i / len(pys)))
            try:
                with open(os.path.join(repo, rel), 'rb') as f: src = f.read()
                compile(src, rel, 'exec', dont_inherit=True)
            except SyntaxError as e:
                items.append({'file': rel, 'line': e.lineno or 0, 'code': 'syntax', 'msg': str(e.msg or e)[:200], 'level': 'error'})
            except (ValueError, OSError) as e:
                items.append({'file': rel, 'line': 0, 'code': 'read', 'msg': str(e)[:200], 'level': 'error'})
    errs = sum(1 for x in items if x['level'] == 'error'); warns = len(items) - errs
    items.sort(key=lambda x: (x['level'] != 'error', x['file'], x['line']))
    used = {'ruff': 'ruff', 'pyflakes': 'pyflakes (ruff is not installed)',
            'py_compile': "Python's compile check only (ruff and pyflakes are not installed: only real syntax errors are found)"}[tool]
    if errs: s, txt = 'red', '%d error%s, %d warning%s in %d files. Checked with %s.' % (errs, 's'[:errs != 1], warns, 's'[:warns != 1], len(pys), used)
    elif warns: s, txt = 'amber', 'No errors, %d warning%s in %d files. Checked with %s.' % (warns, 's'[:warns != 1], len(pys), used)
    else: s, txt = 'green', 'All %d files are fine. Checked with %s.' % (len(pys), used)
    return result(s, tool, txt, {'files': len(pys), 'errors': errs, 'warnings': warns}, items, commands=cmds,
                  note='Panel\\parts files share one namespace, so "undefined name" is not counted there.' if tool != 'py_compile' else '')


# ---------------------------------------------------------------- 2. tests (in a throw-away copy)
TEST_LINE = re.compile(r'^\[\s*(\d+)/(\d+)\]\s+(\S.*?)\s+(PASS|FAIL)\s+(\d+) s(?:\s+\(exit (.*?)\)\s*(.*))?\s*$')


def copy_tracked(repo, files, dest):
    n = 0
    for rel in files:
        if secret_skipped(rel): continue
        src = os.path.join(repo, rel)
        if not os.path.isfile(src): continue                      # deleted but not committed
        dst = os.path.join(dest, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(src, dst); n += 1
    return n


def tests(repo, files, limit_min, per_test_s, prog, out_dir):
    runner = os.path.join(repo, 'Tools', 'run_all_tests.py')
    if not os.path.isfile(runner): return result('grey', '', 'No test runner here (Tools\\run_all_tests.py is missing).', missing='run_all_tests.py')
    if files is None: return result('grey', '', 'Needs git to make a clean throw-away copy of the code for the tests.', missing='git')
    tmp = tempfile.mkdtemp(prefix='lb_codechecks_')
    try:
        prog('tests', 'copying the code to a throw-away folder', 0)
        n = copy_tracked(repo, files, tmp)
        skip = []
        try:
            for ln in open(os.path.join(tmp, 'Tools', 'tests', 'skip-in-run-all.txt'), encoding='utf-8'):
                a = ln.split('#', 1)[0].strip()
                if a: skip.append({'test': a, 'why': ln.split('#', 1)[1].strip() if '#' in ln else ''})
        except OSError: pass
        cmd = [py_exe(), os.path.join(tmp, 'Tools', 'run_all_tests.py')]
        env = dict(os.environ, PYTHONIOENCODING='utf-8', LOCALAI_TEST='1', LOCALAI_ROOT=tmp)
        if per_test_s: env['LB_TEST_LIMIT'] = str(int(per_test_s))
        prog('tests', 'running the tests in %s' % tmp, 2)
        p = subprocess.Popen(cmd, cwd=tmp, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8',
                             errors='replace', creationflags=NOWIN)
        lines, items, total, t_end, timed_out = [], [], 0, time.time() + limit_min * 60, False
        import threading
        def reader():
            for ln in p.stdout: lines.append(ln.rstrip('\n'))
        th = threading.Thread(target=reader, daemon=True); th.start()
        seen = 0
        while p.poll() is None:
            if time.time() > t_end: timed_out = True; kill_tree(p); break
            time.sleep(1)
            while seen < len(lines):
                m = TEST_LINE.match(lines[seen].strip()); seen += 1
                if m:
                    total = int(m.group(2))
                    items.append({'test': m.group(3), 'ok': m.group(4) == 'PASS', 'secs': int(m.group(5)), 'exit': m.group(6) or '',
                                  'why': (m.group(7) or '')[:200]})
                    prog('tests', 'test %s of %d: %s' % (m.group(1), total, m.group(3)), int(100 * int(m.group(1)) / max(total, 1)))
        th.join(10)
        for ln in lines[seen:]:
            m = TEST_LINE.match(ln.strip())
            if m:
                total = int(m.group(2))
                items.append({'test': m.group(3), 'ok': m.group(4) == 'PASS', 'secs': int(m.group(5)), 'exit': m.group(6) or '', 'why': (m.group(7) or '')[:200]})
        logs = sorted(os.listdir(os.path.join(tmp, 'Logs', 'tests'))) if os.path.isdir(os.path.join(tmp, 'Logs', 'tests')) else []
        log_copy = ''
        if logs and out_dir:
            log_copy = os.path.join(out_dir, 'tests-log-%s.txt' % time.strftime('%Y-%m-%d_%H%M%S'))
            try: shutil.copy2(os.path.join(tmp, 'Logs', 'tests', logs[-1]), log_copy)
            except OSError: log_copy = ''
        passed = sum(1 for x in items if x['ok']); failed = len(items) - passed
        cnt = {'total': total or len(items), 'ran': len(items), 'passed': passed, 'failed': failed, 'skipped': len(skip), 'files_copied': n}
        items.sort(key=lambda x: x['ok'])
        extra = dict(skipped=skip, log=log_copy, commands=[' '.join(cmd) + '   (in a throw-away copy of %d tracked files, LOCALAI_ROOT = that copy)' % n],
                     tail=lines[-15:])
        if timed_out:
            return result('red', 'run_all_tests.py', 'Stopped after the time limit (%d min): %d of %d tests ran, %d failed.' % (limit_min, len(items), total, failed), cnt, items, **extra)
        if not items:
            return result('error', 'run_all_tests.py', 'The test runner gave no results (exit %s). Last lines: %s' % (p.returncode, ' | '.join(lines[-3:])[:300]), cnt, items, **extra)
        if failed: return result('red', 'run_all_tests.py', '%d of %d tests failed (%d left out on purpose: they need extra setup).' % (failed, len(items), len(skip)), cnt, items, **extra)
        return result('green', 'run_all_tests.py', 'All %d tests passed (%d left out on purpose: they need extra setup).' % (len(items), len(skip)), cnt, items, **extra)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------- 3. dependency audit
def deps(repo, files, have, prog):
    if not have.get('pip-audit'):
        return result('grey', '', 'pip-audit is not installed, so the Python packages were not checked for known security holes.', missing='pip-audit')
    reqs = sorted(f for f in (files or []) if re.match(r'(?i)(.*/)?requirements[^/]*\.txt$', f))
    targets = [('-r', r) for r in reqs] or [('env', 'the Python that runs Local-Brain')]
    items, pk, cmds, problems, tmp = [], 0, [], [], ''
    try:
        for i, (flag, what) in enumerate(targets):
            prog('deps', 'pip-audit: %s' % what, int(100 * i / len(targets)))
            if flag == 'env':
                # pip-audit lives in its own venv: it is given the package list of the panel's Python (pip freeze), so it audits
                # that Python and not its own; --no-deps --disable-pip: the pinned list is checked as it is, nothing is installed
                c, frz, e = run([py_exe(), '-m', 'pip', 'list', '--format=freeze'], cwd=repo, timeout=120, split=True)
                pins = [l.strip() for l in frz.splitlines() if re.match(r'^[A-Za-z0-9_.\-]+==[^\s;]+$', l.strip())]
                if c != 0 or not pins: problems.append('%s: could not list its packages (%s)' % (what, (e or frz).strip()[:160])); continue
                tmp = tmp or tempfile.mkdtemp(prefix='lb_cc_audit_')
                req = os.path.join(tmp, 'panel-python-packages.txt')
                with open(req, 'w', encoding='utf-8') as f: f.write('\n'.join(pins) + '\n')
                args = ['-r', req, '--no-deps', '--disable-pip']
                shown = ['-r', '<pip list of %s>' % py_exe(), '--no-deps', '--disable-pip']
            else:
                args = shown = [flag, os.path.join(repo, what)]
            cmd = tool_cmd('pip-audit') + ['--format', 'json', '--progress-spinner', 'off'] + args
            cmds.append(' '.join(tool_cmd('pip-audit') + ['--format', 'json', '--progress-spinner', 'off'] + shown))
            code, out, err_txt = run(cmd, cwd=repo, timeout=900, split=True)
            data = json_out(out)
            if not isinstance(data, (dict, list)): problems.append('%s: %s' % (what, str(err_txt or out).strip()[:200])); continue
            dl = data.get('dependencies', []) if isinstance(data, dict) else data
            for d in dl:
                pk += 1
                for v in d.get('vulns') or []:
                    items.append({'package': d.get('name'), 'version': d.get('version'), 'id': v.get('id'), 'fix': ', '.join(v.get('fix_versions') or []) or 'no fix yet',
                                  'where': what, 'msg': str(v.get('description') or '')[:200]})
    finally:
        if tmp: shutil.rmtree(tmp, ignore_errors=True)
    cnt = {'packages': pk, 'vulns': len(items), 'sources': len(targets)}
    if problems and not pk: return result('error', 'pip-audit', 'pip-audit did not finish (it needs the internet): %s' % '; '.join(problems)[:300], cnt, items, commands=cmds)
    note = ('Could not check: ' + '; '.join(problems)[:300]) if problems else ''
    if items: return result('red', 'pip-audit', '%d known security hole%s in %d packages checked.' % (len(items), 's'[:len(items) != 1], pk), cnt, items, commands=cmds, note=note)
    return result('green', 'pip-audit', 'No known security holes in %d packages.' % pk, cnt, items, commands=cmds, note=note)


# ---------------------------------------------------------------- 4. secret scan
def mask(v):
    v = str(v)
    keep = 4 if len(v) > 12 else 1
    return v[:keep] + '*' * 8 + ' (%d characters)' % len(v)


def wordy(v):
    """made of plain lower-case words ('sk-ant-very-secret-words'): a sample in the code, not a real random key"""
    return not re.search(r'\d', v) and not re.search(r'[A-Z]', v.split('-', 1)[-1] if v[:4] != 'AKIA' else '') and         bool(re.fullmatch(r'[A-Za-z]+(?:[-_][a-z]+)+', v))


def scan_text(rel, text):
    out = []
    for no, ln in enumerate(text.splitlines(), 1):
        if len(ln) > 5000 or IGNORE_MARK.search(ln): continue
        for name, rx, g in SECRET_RULES:
            for m in rx.finditer(ln):
                val = m.group(g)
                if name == 'password / key / token in the code':
                    if not (re.search(r'\d', val) and re.search(r'[A-Za-z]', val)) or PLACEHOLDER.search(val): continue
                    if re.fullmatch(r'[a-z_.]+', val, re.I): continue
                elif name != 'private key' and (PLACEHOLDER.search(val) or wordy(val)): continue
                out.append({'file': rel, 'line': no, 'rule': name, 'masked': mask(val) if name != 'private key' else 'a private key block starts here'})
                break
    return out


def secrets(repo, files, prog):
    if files is None: return result('grey', '', 'Needs git: only files that belong to the code (git-tracked) are scanned.', missing='git')
    items, scanned, skipped = [], 0, []
    for i, rel in enumerate(files):
        if i % 200 == 0: prog('secrets', 'scanning %d of %d files' % (i, len(files)), int(100 * i / max(len(files), 1)))
        if secret_skipped(rel): skipped.append(rel); continue
        p = os.path.join(repo, rel)
        if rel.lower().endswith(BIN_EXT) or not os.path.isfile(p): continue
        try:
            if os.path.getsize(p) > TEXT_MAX: continue
            with open(p, 'rb') as f: raw = f.read()
        except OSError: continue
        if b'\0' in raw[:8192]: continue
        scanned += 1
        items += scan_text(rel, raw.decode('utf-8', 'replace'))
    cnt = {'files': scanned, 'findings': len(items), 'skipped': len(skipped)}
    sk = 'Left out on purpose: Keys\\, panel-config.json, remote.json, nodes.json%s.' % (' (%d tracked file%s)' % (len(skipped), 's'[:len(skipped) != 1]) if skipped else '')
    cmds = ['git ls-files, then %d patterns per line (values are never shown, only masked)' % len(SECRET_RULES)]
    if items: return result('red', 'patterns', '%d possible secret%s in %d files. Check each one; a real key must be changed at its service.' % (len(items), 's'[:len(items) != 1], scanned), cnt, items, note=sk, commands=cmds)
    return result('green', 'patterns', 'No secrets found in %d files.' % scanned, cnt, items, note=sk, commands=cmds)


# ---------------------------------------------------------------- the run
def main(argv=None):
    ap = argparse.ArgumentParser(description='Local-Brain code checks (never fixes anything)')
    ap.add_argument('--repo', default=os.path.dirname(HERE))
    ap.add_argument('--out', default='')
    ap.add_argument('--progress', default='')
    ap.add_argument('--checks', default=','.join(CHECKS))
    ap.add_argument('--test-limit-min', type=float, default=90)
    ap.add_argument('--per-test-s', type=int, default=0)
    ap.add_argument('--tools', action='store_true')
    a = ap.parse_args(argv)
    if a.tools: print(json.dumps(tools())); return 0
    repo = os.path.abspath(a.repo)
    out = a.out or os.path.join(repo, 'Logs', 'code-checks', 'report-%s.json' % time.strftime('%Y-%m-%d_%H%M%S'))
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    want = [c for c in re.split(r'[,\s]+', a.checks.lower()) if c in CHECKS] or list(CHECKS)
    prog = Progress(a.progress)
    have = tools(); t0 = time.time()
    files = git_files(repo)
    rep = {'version': 1, 'repo': repo, 'started': time.strftime('%Y-%m-%d %H:%M:%S'), 'tools': have, 'python': py_exe(),
           'git': files is not None, 'checks': {}, 'missing_tools': []}
    for c in CHECKS:
        if c not in want: continue
        prog(c, 'starting', 0)
        try:
            if c == 'lint': r = lint(repo, files, have, prog)
            elif c == 'tests': r = tests(repo, files, a.test_limit_min, a.per_test_s, prog, os.path.dirname(os.path.abspath(out)))
            elif c == 'deps': r = deps(repo, files, have, prog)
            else: r = secrets(repo, files, prog)
        except Exception as e:
            r = result('error', '', 'The check itself failed: %s' % str(e)[:300])
        rep['checks'][c] = r
    miss = []
    if not have['ruff']: miss.append({'tool': 'ruff', 'for': 'lint', 'hint': HINTS['ruff']})
    if not have['ruff'] and not have['pyflakes']: miss.append({'tool': 'pyflakes', 'for': 'lint', 'hint': HINTS['pyflakes']})
    if not have['pip-audit']: miss.append({'tool': 'pip-audit', 'for': 'deps', 'hint': HINTS['pip-audit']})
    if not have['git']: miss.append({'tool': 'git', 'for': 'tests, secrets', 'hint': HINTS['git']})
    rep['missing_tools'] = miss
    rep['finished'] = time.strftime('%Y-%m-%d %H:%M:%S'); rep['secs'] = round(time.time() - t0, 1)
    states = [r['state'] for r in rep['checks'].values()]
    rep['overall'] = 'red' if any(s in ('red', 'error') for s in states) else 'amber' if 'amber' in states else 'green' if 'green' in states else 'grey'
    with open(out + '.tmp', 'w', encoding='utf-8') as f: json.dump(rep, f, indent=1)
    os.replace(out + '.tmp', out)
    prog('done', 'finished', 100)
    print('Code checks on %s (%.0f s). Report: %s' % (repo, rep['secs'], out))
    for c, r in rep['checks'].items(): print('  %-8s %-6s %s' % (c, r['state'].upper(), r['summary']))
    for m in miss: print('  missing: %s (for %s) - %s' % (m['tool'], m['for'], m['hint']))
    return 1 if rep['overall'] == 'red' else 0


if __name__ == '__main__':
    try: sys.exit(main())
    except SystemExit: raise
    except Exception as e:
        print('code_checks failed: %s' % e); sys.exit(2)
