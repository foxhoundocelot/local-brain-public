# smoke.py - checks a Local-Brain panel folder before it goes live (block E3). Run before every deploy and every update.
#
#   python smoke.py [Panel folder] [--port 8390] [--accept-names] [--quick]
#
# 1. every part in Panel\parts parses
# 2. the top-level names match parts\names.txt (added / removed names are listed; --accept-names writes the new list)
# 3. starts panel.py --demo --nodes on a spare port, in a throw-away LOCALAI_ROOT (never touches the real folders)
# 4. GETs every route it can find (Handler's /api/... paths and the extension routes) and expects JSON without a new "error"
#    (routes that already answer with an error, e.g. because they need a ?name=, are kept in parts\smoke-baseline.json)
# 5. checks panel.html's <script> blocks with `node --check` (when node is installed) and lists duplicate element ids;
#    also every .js in Panel\, Panel\ui\ and the add-ons (Panel\plugins\ID\...), skipping bundled libraries (xterm, *.min.js)
# 6. runs the self-test in demo mode and waits for it to finish
# Exit code 0 = all good; otherwise the list of what failed is printed.
import ast, json, os, re, shutil, socket, subprocess, sys, tempfile, time, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
args = [a for a in sys.argv[1:] if not a.startswith('--')]
PANEL = os.path.abspath(args[0] if args else os.path.join(HERE, '..', 'Panel'))
PARTS = os.path.join(PANEL, 'parts')
QUICK = '--quick' in sys.argv
FAIL, NOTE = [], []


def opt(name, default):
    if name in sys.argv:
        i = sys.argv.index(name)
        if i + 1 < len(sys.argv): return sys.argv[i + 1]
    return default


def top_names(src):
    out = set()
    for n in ast.parse(src).body:
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)): out.add(n.name)
        elif isinstance(n, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            for t in (n.targets if isinstance(n, ast.Assign) else [n.target]):
                for x in ast.walk(t):
                    if isinstance(x, ast.Name): out.add(x.id)
        elif isinstance(n, (ast.Import, ast.ImportFrom)):
            for a in n.names: out.add((a.asname or a.name).split('.')[0])
    return out


def step_parse():
    names, srcs = set(), {}
    files = sorted(f for f in os.listdir(PARTS) if f.endswith('.py'))
    if not files: FAIL.append('no parts in ' + PARTS); return names, srcs
    for f in files:
        s = open(os.path.join(PARTS, f), encoding='utf-8').read(); srcs[f] = s
        try: names |= top_names(s)
        except SyntaxError as e: FAIL.append('%s does not parse: line %s: %s' % (f, e.lineno, e.msg))
    # Dec 4 (modular-core): the built-in add-ons' panel parts (Panel\plugins\<id>\parts, loaded after the core by 94_addons.py)
    # are checked too, keyed so they sort after the core parts in the clash check
    pdir = os.path.join(PANEL, 'plugins'); n_add = 0
    for pid in sorted(os.listdir(pdir)) if os.path.isdir(pdir) else []:
        try: meta = json.load(open(os.path.join(pdir, pid, 'plugin.json'), encoding='utf-8'))
        except (OSError, ValueError): continue
        for i, f in enumerate(meta.get('parts') or []):
            p = os.path.join(pdir, pid, 'parts', f)
            if not os.path.isfile(p): FAIL.append('add-on %s lists a part that is not there: %s' % (pid, f)); continue
            s = open(p, encoding='utf-8').read(); srcs['~addon/%s/%02d_%s' % (pid, i, f)] = s; n_add += 1
            try: names |= top_names(s)
            except SyntaxError as e: FAIL.append('add-on %s: %s does not parse: line %s: %s' % (pid, f, e.lineno, e.msg))
    if n_add: print('1. %d add-on parts parse' % n_add)
    for f in ('panel.py', 'lb_extras.py'):
        p = os.path.join(PANEL, f)
        if os.path.isfile(p):
            try: ast.parse(open(p, encoding='utf-8').read())
            except SyntaxError as e: FAIL.append('%s does not parse: line %s: %s' % (f, e.lineno, e.msg))
    print('1. %d parts parse' % len(files))
    return names, srcs


def top_kinds(src):
    """{name: 'def' | 'var'} for one part: functions / classes vs plain assignments, loop and with targets at the top level"""
    out = {}
    def var(t):
        for x in ast.walk(t):
            if isinstance(x, ast.Name): out.setdefault(x.id, 'var')
    for n in ast.parse(src).body:
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)): out[n.name] = 'def'
        elif isinstance(n, ast.Assign):
            if isinstance(n.value, (ast.Name, ast.Attribute, ast.Call, ast.Lambda)):       # Handler = _NewHandler: still something callable
                for tg in n.targets:
                    if isinstance(tg, ast.Name): out[tg.id] = 'def'
                continue
            for tg in n.targets: var(tg)
        elif isinstance(n, (ast.AnnAssign, ast.AugAssign, ast.For, ast.AsyncFor)): var(n.target)
        elif isinstance(n, (ast.With, ast.AsyncWith)):
            for it in n.items:
                if it.optional_vars is not None: var(it.optional_vars)
    return out


def step_clash(srcs):
    """Dec 4: every part runs in ONE namespace, so a plain variable in a later part silently replaces an earlier part's
    function of the same name (90x_room_tools.py's loop name _s replaced 70_nodes.py's _s() and the node door failed on every
    check-in). A function wrapping an earlier function of the same name (def after def) is fine; def -> variable is not."""
    first_def, bad = {}, []
    for f in sorted(srcs):
        try: kinds = top_kinds(srcs[f])
        except SyntaxError: continue
        for name, kind in kinds.items():
            if kind == 'def': first_def.setdefault(name, f)
            elif name in first_def and first_def[name] != f: bad.append('%s (function in %s, plain variable in %s)' % (name, first_def[name], f))
    if bad: FAIL.append('a part overwrites another part\'s function with a variable: ' + '; '.join(bad[:20]))
    print('2b. %d function names, %d overwritten by a variable' % (len(first_def), len(bad)))


def step_names(names):
    nf = os.path.join(PARTS, 'names.txt')
    old = set(open(nf, encoding='utf-8').read().split()) if os.path.isfile(nf) else set()
    add, gone = sorted(names - old), sorted(old - names)
    if '--accept-names' in sys.argv or not old:
        with open(nf, 'w', encoding='utf-8') as f: f.write('\n'.join(sorted(names)) + '\n')
        print('2. names.txt written (%d names)' % len(names)); return
    if gone: FAIL.append('top-level names removed: ' + ', '.join(gone[:30]))
    if add: NOTE.append('new top-level names (run with --accept-names once they are intended): ' + ', '.join(add[:30]))
    print('2. %d names, %d added, %d removed' % (len(names), len(add), len(gone)))


def get(port, path, timeout=10):
    try:
        with urllib.request.urlopen('http://127.0.0.1:%d%s' % (port, path), timeout=timeout) as r: return r.status, r.read()
    except urllib.error.HTTPError as e: return e.code, e.read()
    except Exception as e: return 0, str(e).encode()


def post(port, path, body):
    req = urllib.request.Request('http://127.0.0.1:%d%s' % (port, path), data=json.dumps(body).encode(), headers={'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=10) as r: return r.status, r.read()
    except urllib.error.HTTPError as e: return e.code, e.read()
    except Exception as e: return 0, str(e).encode()


def free_port(start):
    for p in range(start, start + 200, 3):
        ok = True
        for q in (p, p + 1, p + 2):
            s = socket.socket()
            try: s.bind(('127.0.0.1', q))
            except OSError: ok = False
            finally: s.close()
        if ok: return p
    return start


def routes(srcs):
    web = srcs.get('90_web.py', '')
    get_part = web.split('def do_POST', 1)[0]
    paths = sorted(set(re.findall(r"u\.path == '(/api/[A-Za-z0-9_/\-]+)'", get_part)))
    for s in srcs.values():
        paths += [x for x in re.findall(r"ext_route\('GET', '(/api/[A-Za-z0-9_/\-]+)'", s) if not x.endswith('/')]
        for body in re.findall(r"\ndef _\w*get\(h, q\):\n(.*?)(?=\ndef |\Z)", s, re.S):       # prefix routes answered by one function
            paths += re.findall(r"== '(/api/[A-Za-z0-9_/\-]+)'", body)
    return sorted(set(paths))


def step_run(srcs):
    port = free_port(int(opt('--port', 8390)))
    tmp = tempfile.mkdtemp(prefix='lb_smoke_')
    pan = os.path.join(tmp, 'Panel')
    shutil.copytree(PANEL, pan, ignore=shutil.ignore_patterns('Old', 'output', 'Manual', '__pycache__', '_next', '*.zip'))
    for f in ('panel-config.json', 'site.json', 'nodes.json'):             # never the owner's settings or keys
        try: os.remove(os.path.join(pan, f))
        except OSError: pass
    env = dict(os.environ, LOCALAI_ROOT=tmp, PYTHONIOENCODING='utf-8')
    log = open(os.path.join(tmp, 'smoke-panel.log'), 'w', encoding='utf-8')
    proc = subprocess.Popen([sys.executable, os.path.join(pan, 'panel.py'), '--demo', '--nodes', '--port', str(port)], cwd=pan, env=env,
                            stdout=log, stderr=subprocess.STDOUT, creationflags=0x08000000 if os.name == 'nt' else 0)
    try:
        t0 = time.time()
        while time.time() - t0 < 40:
            c, _ = get(port, '/api/state', 3)
            if c == 200: break
            if proc.poll() is not None: break
            time.sleep(0.5)
        else: c = 0
        if c != 200:
            log.flush(); FAIL.append('the demo panel did not start:\n' + open(log.name, encoding='utf-8', errors='replace').read()[-1500:]); return
        print('3. demo panel started on port %d (%.1f s)' % (port, time.time() - t0))
        base_f = os.path.join(PARTS, 'smoke-baseline.json')
        base = json.load(open(base_f, encoding='utf-8')) if os.path.isfile(base_f) else None
        errs, bad = [], []
        rs = routes(srcs)
        for r in rs:
            c, body = get(port, r)
            if c == 0: bad.append('%s -> %s %s' % (r, c, body[:160].decode('utf-8', 'replace'))); continue
            try: j = json.loads(body)
            except ValueError: bad.append('%s -> not JSON' % r); continue
            if isinstance(j, dict) and j.get('error'): errs.append(r)
        if base is None or '--accept-names' in sys.argv:
            json.dump({'error_routes': errs}, open(base_f, 'w', encoding='utf-8'), indent=1)
        else:
            new = sorted(set(errs) - set(base.get('error_routes', [])))
            if new: FAIL.append('routes that now answer with an error: ' + ', '.join(new))
        if bad: FAIL.append('routes that broke:\n  ' + '\n  '.join(bad))
        c, body = get(port, '/')
        if c != 200 or b'</nav>' not in body: FAIL.append('the page itself did not load (%s)' % c)
        print('4. %d routes checked, %d broke, %d answer with an error (%s)' % (len(rs), len(bad), len(errs), 'baseline' if base is None else 'compared'))
        if not QUICK:
            c, _ = post(port, '/api/selftest', {'deep': False})
            t0 = time.time(); res = []
            while time.time() - t0 < 120:
                time.sleep(2)
                c, body = get(port, '/api/selftest')
                try: j = json.loads(body)
                except ValueError: continue
                if not j.get('running') and j.get('results'): res = j['results']; break
            if not res: FAIL.append('self-test did not finish in 2 minutes')
            else:
                broken = [r for r in res if isinstance(r, dict) and r.get('ok') is False and not r.get('demo_ok')]
                print('6. self-test: %d checks, %d not ok in demo' % (len(res), len(broken)))
        log.flush()
        tb = [l for l in open(log.name, encoding='utf-8', errors='replace') if 'Traceback' in l or 'lb_extras:' in l or 'plugin' in l.lower() and 'error' in l.lower()]
        if tb: FAIL.append('the demo panel logged errors:\n  ' + ''.join(tb[:10]))
    finally:
        proc.terminate()
        try: proc.wait(10)
        except Exception: proc.kill()
        log.close()
        shutil.rmtree(tmp, ignore_errors=True)


SKIP_JS_DIRS = {'xterm', 'node_modules', 'vendor', 'Old', 'old', '__pycache__'}
def page_js_files():
    """Dec 8: the page's own scripts. Before, only Panel\\*.js was checked, so a syntax error in any Panel\\ui script passed."""
    out = [os.path.join(PANEL, f) for f in sorted(os.listdir(PANEL)) if f.endswith('.js')]
    for sub in ('ui', 'plugins'):
        for dp, dns, fns in os.walk(os.path.join(PANEL, sub)):
            dns[:] = sorted(x for x in dns if x not in SKIP_JS_DIRS)
            out += [os.path.join(dp, f) for f in sorted(fns) if f.endswith('.js') and not f.endswith('.min.js')]
    return out


def node_err(err):
    """the useful line of a node --check error (newer node ends with its version number); with the line number when given"""
    ls = [l.strip() for l in err.strip().splitlines() if l.strip()]
    msg = next((l for l in ls if 'Error' in l), ls[-1] if ls else '?')
    at = next((l for l in ls if re.search(r':\d+$', l)), '')
    return ((os.path.basename(at) + ' ') if at else '') + msg[:200]


def step_page():
    p = os.path.join(PANEL, 'panel.html')
    if not os.path.isfile(p): return
    html = open(p, encoding='utf-8').read()
    markup = re.sub(r'<script\b.*?</script>', '', html, flags=re.S)       # ids written by scripts replace markup; only count the page itself
    ids = [i for i in re.findall(r'\bid="([^"]+)"', markup) if re.fullmatch(r'[\w\-:.]+', i)]
    dup = sorted({i for i in ids if ids.count(i) > 1})
    if dup: FAIL.append('duplicate element ids in panel.html: ' + ', '.join(dup))
    node = shutil.which('node')
    blocks = [b for b in re.findall(r'<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>', html, re.S) if b.strip()]
    extra = page_js_files()
    if node:
        d = tempfile.mkdtemp(prefix='lb_js_')
        try:
            for k, b in enumerate(blocks):
                f = os.path.join(d, 'block%d.js' % k)
                open(f, 'w', encoding='utf-8').write(b)
                r = subprocess.run([node, '--check', f], capture_output=True, text=True)
                if r.returncode: FAIL.append('panel.html script block %d: %s' % (k, node_err(r.stderr)))
            for f in extra:
                r = subprocess.run([node, '--check', f], capture_output=True, text=True)
                if r.returncode and re.search(r'import statement|export', r.stderr):      # an ES module: check it as one
                    m = os.path.join(d, 'mod%d.mjs' % len(os.listdir(d))); shutil.copy(f, m)
                    r = subprocess.run([node, '--check', m], capture_output=True, text=True)
                if r.returncode: FAIL.append('%s: %s' % (os.path.relpath(f, PANEL), node_err(r.stderr)))
        finally: shutil.rmtree(d, ignore_errors=True)
    else: NOTE.append('node is not installed: page scripts were not syntax-checked')
    print('5. page: %d script blocks, %d .js files, %d ids, %d duplicates' % (len(blocks), len(extra), len(ids), len(dup)))


def main():
    print('smoke test of', PANEL)
    names, srcs = step_parse()
    step_clash(srcs)
    if not FAIL:
        step_names(names)
        step_page()
        if not FAIL or '--keep-going' in sys.argv: step_run(srcs)
    for n in NOTE: print('note:', n)
    if FAIL:
        print('\nFAILED:'); [print(' -', f) for f in FAIL]; sys.exit(1)
    print('\nall good'); sys.exit(0)


if __name__ == '__main__':
    main()
