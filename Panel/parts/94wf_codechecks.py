# 94wf_codechecks.py - the Code Inspector (code-checks workload, Dec 8): nightly checks on Local-Brain's own code.
# The checking is Tools\code_checks.py (also runs from Tools\Run-Code-Checks.bat): lint (ruff > pyflakes > compile check), the
# test suite (Tools\run_all_tests.py in a throw-away copy, with a time limit), pip-audit, and a secret scan of git-tracked files
# (values never shown). It never fixes anything. This part:
#   - runs it in a subprocess from a thread (the panel never waits), one run at a time; "Run checks now" or the nightly window
#   - nightly: once a day inside the chosen hours (CFG cc_from / cc_to, default 1-6), only while the hub is idle (nothing in
#     busy_jobs(), no pictures / shapes waiting, no chat holding the hub's cpu on the Callosum board); tried again every 10 min
#   - while running, the board shows lb-codechecks holding <hub>:cpu (through cb_panel_holds, the panel's own posting)
#   - the Jobs page card (ui\x_codechecks.js): last run per check, counts, details, history, missing tools with how to install
#   - GET /api/x/codechecks, POST /api/x/codechecks {action: run|settings}; runner {"tool":"codechecks","action":"state|run|report"}
#   - workload 'code-checks' (kind scan) in the workloads list; reports in Logs\code-checks\
import subprocess as _cc_sp, shutil as _cc_sh, importlib.util as _cc_iu
CC_DIR = J(LOGS, 'code-checks')
CC_REPORTS = J(CC_DIR, 'reports')
CC_HIST_FILE = J(CC_DIR, 'history.json')
CC_REPO = os.path.dirname(HERE)                                    # the repo root the panel runs from (the folder above Panel)
CC_TOOL = J(os.path.dirname(HERE), 'Tools', 'code_checks.py')
CC_CHECKS = ('lint', 'tests', 'deps', 'secrets')
CC_NAMES = {'lint': 'Code style and errors (lint)', 'tests': 'Test suite', 'deps': 'Package security (pip-audit)', 'secrets': 'Secret scan'}
CC_HIST_KEEP = 60
CC_REPORTS_KEEP = 20
CC_SLACK_MIN = 30                   # minutes on top of the test time limit for lint, pip-audit and the scan
CC = {'running': False, 'job': '', 'by': '', 'why': '', 'step': '', 'text': '', 'pct': None, 'started': 0, 'proc': None,
      'error': '', 'last_try': 0, 'tools': (0, None), 'checks': []}
CC_LOCK = threading.Lock()
CFG.setdefault('cc_nightly', True); CFG.setdefault('cc_from', 1); CFG.setdefault('cc_to', 6)       # nightly window (hours)
CFG.setdefault('cc_test_limit_min', 90); CFG.setdefault('cc_per_test_s', 0)                       # 0 = run_all_tests' own limit
CC_HINTS = {
    'ruff': 'A fast code checker. Double-click Tools\\Install-Code-Check-Tools.bat. It puts ruff and pip-audit in a separate tools folder (a venv), so the Python that runs Local-Brain (and ComfyUI) is not changed.',
    'pyflakes': 'A simple code checker, used only when ruff is missing. Tools\\Install-Code-Check-Tools.bat puts in ruff instead, which is better.',
    'pip-audit': 'Looks up known security holes in the Python packages. Double-click Tools\\Install-Code-Check-Tools.bat.',
    'git': 'Git lists which files belong to the code (tests and the secret scan need it). Install Git for Windows from git-scm.com.',
}


def cc_py():
    return sys.executable.replace('pythonw.exe', 'python.exe')


def cc_mod():
    """Tools\\code_checks.py loaded as a module (for its tool finder), or None"""
    try:
        spec = _cc_iu.spec_from_file_location('lb_code_checks', CC_TOOL)
        m = _cc_iu.module_from_spec(spec); spec.loader.exec_module(m)
        return m
    except Exception: return None


def cc_tools(fresh=False):
    """which helper tools the hub has: {'ruff','pyflakes','pip-audit','git': bool} (cached 5 min). Same finder as the checker:
    the Code Inspector's own venv first (Install-Code-Check-Tools.bat), then PATH, then the panel's Python"""
    t, v = CC['tools']
    if v is not None and not fresh and time.time() - t < 300: return v
    m = cc_mod()
    try: v = m.tools() if m else None
    except Exception: v = None
    if not isinstance(v, dict):
        def mod(n):
            try: return _cc_iu.find_spec(n) is not None
            except Exception: return False
        v = {'ruff': bool(_cc_sh.which('ruff') or mod('ruff')), 'pyflakes': mod('pyflakes'),
             'pip-audit': bool(_cc_sh.which('pip-audit') or mod('pip_audit')), 'git': bool(_cc_sh.which('git'))}
    CC['tools'] = (time.time(), v)
    return v


def cc_missing():
    have = cc_tools(); out = []
    if not have['ruff']: out.append({'tool': 'ruff', 'for': 'lint', 'hint': CC_HINTS['ruff']})
    if not have['ruff'] and not have['pyflakes']: out.append({'tool': 'pyflakes', 'for': 'lint', 'hint': CC_HINTS['pyflakes']})
    if not have['pip-audit']: out.append({'tool': 'pip-audit', 'for': 'deps', 'hint': CC_HINTS['pip-audit']})
    if not have['git']: out.append({'tool': 'git', 'for': 'tests, secrets', 'hint': CC_HINTS['git']})
    return out


def cc_lint_tool():
    have = cc_tools()
    return 'ruff' if have['ruff'] else 'pyflakes' if have['pyflakes'] else 'py_compile'


def cc_history():
    h = load_json(CC_HIST_FILE, [])
    return h if isinstance(h, list) else []


def cc_report(job=''):
    """the full report of a run (the newest when no job is named), or None"""
    for e in cc_history():
        if not job or e.get('job') == job:
            p = e.get('report') or ''
            if p and os.path.isfile(p): return load_json(p, None)
            return None
    return None


def cc_hub_res():
    try: return '%s:cpu' % cb_pc(socket.gethostname())
    except Exception: return 'hub:cpu'


def cc_idle_why():
    """'' when the hub is idle enough for the nightly run, else why not (plain words)"""
    try:
        b = busy_jobs()
        if b: return 'the hub is busy: %s' % ', '.join(b)[:160]
    except Exception: pass
    try:
        if image_work_waiting(): return 'pictures or 3D shapes are waiting'
    except Exception: pass
    try:
        e = cb_chat_holder(cc_hub_res())
        if e: return '%s holds %s on the Callosum board (%s)' % (e.get('chat'), cc_hub_res(), e.get('doing') or '')
    except Exception: pass
    return ''


def cc_in_window(hour=None):
    h = time.localtime().tm_hour if hour is None else hour
    a, b = int(CFG.get('cc_from', 1)) % 24, int(CFG.get('cc_to', 6)) % 24
    return a <= h < b if a < b else (h >= a or h < b) if a > b else False


def cc_night_of(ts=None):
    """the night a moment belongs to: with hours that wrap midnight (22-5), 02:00 belongs to the night that started the day before"""
    ts = time.time() if ts is None else ts
    a, b = int(CFG.get('cc_from', 1)) % 24, int(CFG.get('cc_to', 6)) % 24
    lt = time.localtime(ts)
    if a > b and lt.tm_hour < b: lt = time.localtime(ts - 86400)
    return time.strftime('%Y-%m-%d', lt)


def cc_ran_today(now_ts=None):
    """has tonight's nightly run happened (tonight = this night window, also across midnight)?"""
    night = cc_night_of(now_ts)
    for e in cc_history():
        if e.get('why') != 'nightly': continue
        try: ts = time.mktime(time.strptime(str(e.get('started') or ''), '%Y-%m-%d %H:%M'))
        except ValueError: continue
        if cc_night_of(ts) == night: return True
    return False


def cc_tool_ok():
    if not os.path.isfile(CC_TOOL): return False, 'Tools\\code_checks.py is missing'
    return True, ''


def cc_start(by='page', why='by hand', checks=None):
    """start a run in the background; returns {'id', 'text'} (the running one when a run is already going)"""
    ok, msg = cc_tool_ok()
    if not ok: raise RuntimeError(msg)
    want = [c for c in (checks or CC_CHECKS) if c in CC_CHECKS] or list(CC_CHECKS)
    if 'tests' in want and by not in ('page', 'nightly') and not CC['running']:
        why_not = cc_idle_why()
        if why_not: raise RuntimeError('not now: %s. The test suite is heavy, so it waits for an idle hub; the quick check (no tests) can run now.' % why_not)
    with CC_LOCK:
        if CC['running']: return {'id': CC['job'], 'text': 'Code checks are already running (%s).' % (CC['text'] or CC['step'] or 'starting'), 'already': True}
        job = 'cc-' + time.strftime('%Y%m%d-%H%M%S')
        CC.update(running=True, job=job, by=str(by)[:30], why=why, step='starting', text='starting', pct=0, started=time.time(),
                  error='', checks=want, proc=None)
    threading.Thread(target=cc_run, args=(job, want), daemon=True).start()
    return {'id': job, 'text': 'Code checks started (%s). They never change any file.' % ', '.join(CC_NAMES[c] for c in want)}


def _cc_post_board():
    if DEMO or not callable(globals().get('cb_post_tick')): return
    threading.Thread(target=cb_post_tick, daemon=True).start()


def _cc_summary(job, rep, by, why, started, path, error=''):
    e = {'job': job, 'by': by, 'why': why, 'started': time.strftime('%Y-%m-%d %H:%M', time.localtime(started)),
         'secs': round(time.time() - started), 'report': path, 'error': error, 'overall': 'error' if error else 'grey', 'checks': {}}
    if isinstance(rep, dict):
        e['overall'] = rep.get('overall') or 'grey'
        for c, r in (rep.get('checks') or {}).items():
            e['checks'][c] = {'state': r.get('state'), 'summary': r.get('summary'), 'counts': r.get('counts') or {}, 'tool': r.get('tool') or ''}
    return e


def cc_run(job, want):
    """the background run: subprocess, progress, board hold, history"""
    os.makedirs(CC_REPORTS, exist_ok=True)
    out = J(CC_REPORTS, 'report-%s.json' % job); prog = J(CC_DIR, 'progress-%s.json' % job)
    limit = max(5, float(CFG.get('cc_test_limit_min', 90) or 90))
    cmd = [cc_py(), CC_TOOL, '--repo', CC_REPO, '--out', out, '--progress', prog, '--checks', ','.join(want),
           '--test-limit-min', str(limit)] + (['--per-test-s', str(int(CFG.get('cc_per_test_s') or 0))] if CFG.get('cc_per_test_s') else [])
    err, rep = '', None
    _cc_post_board()
    try:
        p = _cc_sp.Popen(cmd, cwd=CC_REPO, stdout=_cc_sp.DEVNULL, stderr=_cc_sp.PIPE, creationflags=getattr(_cc_sp, 'CREATE_NO_WINDOW', 0) if WIN else 0)
        CC['proc'] = p
        t_end = time.time() + (limit + CC_SLACK_MIN) * 60            # tests' own limit + room for lint, pip-audit and the scan
        while p.poll() is None:
            if time.time() > t_end:
                err = 'stopped: took longer than %d minutes' % round(limit + CC_SLACK_MIN)
                try:
                    if WIN: _cc_sp.run(['taskkill', '/T', '/F', '/PID', str(p.pid)], capture_output=True, timeout=30, creationflags=getattr(_cc_sp, 'CREATE_NO_WINDOW', 0))
                    else: p.kill()
                except Exception: pass
                break
            time.sleep(2)
            pr = load_json(prog, None)
            if isinstance(pr, dict): CC.update(step=pr.get('step') or CC['step'], text=str(pr.get('text') or '')[:200], pct=pr.get('pct'))
        try: tail = (p.stderr.read() or b'').decode('utf-8', 'replace')[-400:] if p.stderr else ''
        except Exception: tail = ''
        rep = load_json(out, None)
        if not isinstance(rep, dict) and not err: err = 'the checker stopped without a report (exit %s) %s' % (p.returncode, tail.strip()[:300])
    except Exception as e:
        err = 'could not start the checker: %s' % str(e)[:300]
    finally:
        try: os.remove(prog)
        except OSError: pass
        try:
            e = _cc_summary(job, rep, CC['by'], CC['why'], CC['started'], out if isinstance(rep, dict) else '', err)
            with CC_LOCK:
                h = [x for x in cc_history() if x.get('job') != job]
                save_json(CC_HIST_FILE, ([e] + h)[:CC_HIST_KEEP])
            cc_prune()
            plog('code checks %s: %s' % (job, err or e['overall']))
        except Exception as ex: plog('code checks: saving the result failed: %s' % ex)
        CC.update(running=False, step='', text='', pct=None, proc=None, error=err)
        _cc_post_board()


def cc_prune():
    """keep the newest CC_REPORTS_KEEP reports (and test logs); only files this part wrote"""
    try:
        for pat in (r'report-cc-\d{8}-\d{6}\.json', r'tests-log-[\d_-]+\.txt'):
            fs = sorted(f for f in os.listdir(CC_REPORTS) if re.fullmatch(pat, f))
            for f in fs[:-CC_REPORTS_KEEP]:
                try: os.remove(J(CC_REPORTS, f))
                except OSError: pass
    except OSError: pass


def cc_nightly_tick():
    """one look: start the nightly run when it is due (returns what it decided, for the page and the tests)"""
    if not CFG.get('cc_nightly', True): return 'nightly runs are switched off'
    if CC['running']: return 'running'
    if not cc_in_window(): return 'outside the nightly hours'
    if cc_ran_today(): return 'already ran tonight'
    if time.time() - CC['last_try'] < 600: return 'waiting to look again'
    CC['last_try'] = time.time()
    why = cc_idle_why()
    if why: return 'waiting: ' + why
    cc_start('nightly', 'nightly')
    return 'started'


def cc_loop():
    time.sleep(90)
    while True:
        try: cc_nightly_tick()
        except Exception as e: plog('code checks nightly: %s' % e)
        time.sleep(60)


def cc_state():
    h = cc_history()
    last = h[0] if h else None
    per = {}
    for c in CC_CHECKS:                                             # newest result of each check, even from a partial run
        for e in h:
            if c in (e.get('checks') or {}):
                per[c] = dict(e['checks'][c], job=e['job'], when=e['started']); break
    details, reports = {}, {}
    for c, r0 in per.items():                                       # each check's details from the run it came from
        jid = r0['job']
        if jid not in reports: reports[jid] = cc_report(jid)
        r = ((reports[jid] or {}).get('checks') or {}).get(c)
        if isinstance(r, dict): details[c] = {k: r.get(k) for k in ('items', 'more', 'note', 'commands', 'skipped', 'log', 'tail', 'missing')}
    return {'running': CC['running'], 'job': CC['job'] if CC['running'] else '', 'step': CC['step'], 'text': CC['text'], 'pct': CC['pct'],
            'started': CC['started'] if CC['running'] else 0, 'checks_running': CC['checks'] if CC['running'] else [],
            'error': CC['error'], 'last': last, 'per_check': per, 'details': details, 'history': h[:30], 'names': CC_NAMES,
            'missing': cc_missing(), 'tools': cc_tools(), 'lint_tool': cc_lint_tool(), 'repo': CC_REPO,
            'nightly': {'on': bool(CFG.get('cc_nightly', True)), 'from': int(CFG.get('cc_from', 1)), 'to': int(CFG.get('cc_to', 6)),
                        'test_limit_min': CFG.get('cc_test_limit_min', 90), 'idle_why': cc_idle_why(), 'in_window': cc_in_window(),
                        'ran_today': cc_ran_today()},
            'board_hold': cc_hub_res(), 'tool_ok': cc_tool_ok()[0], 'plan': cc_plan()}


def cc_plan():
    """what each check will run (plain words), for the page before and between runs"""
    lt = cc_lint_tool(); have = cc_tools()
    return {'lint': {'ruff': 'ruff check (no fixes) on every Python file in git',
                     'pyflakes': 'pyflakes on every Python file in git (ruff is not installed)',
                     'py_compile': "Python's own compile check on every Python file in git (ruff and pyflakes are not installed)"}[lt],
            'tests': 'Tools\\run_all_tests.py (with its skip list) in a throw-away copy of the git-tracked files, stopped after %s min' % CFG.get('cc_test_limit_min', 90),
            'deps': ('pip-audit on the package list of the Python that runs Local-Brain (needs the internet)' if have.get('pip-audit') else 'nothing: pip-audit is not installed'),
            'secrets': 'patterns for keys, tokens and private keys over the git-tracked files; Keys\\, panel-config.json, remote.json and nodes.json are skipped; values are never shown'}


def cc_settings(b):
    if 'nightly' in b: CFG['cc_nightly'] = bool(b.get('nightly'))
    for k, lo, hi in (('from', 0, 23), ('to', 0, 23), ('test_limit_min', 5, 600)):
        if k in b:
            try: CFG['cc_' + k] = max(lo, min(hi, int(b[k])))
            except (TypeError, ValueError): raise RuntimeError('%s must be a number' % k)
    save_json(CFG_FILE, CFG)
    return {'nightly': {'on': CFG['cc_nightly'], 'from': CFG['cc_from'], 'to': CFG['cc_to'], 'test_limit_min': CFG['cc_test_limit_min']}}


def cc_trim(rep, n=100):
    if not isinstance(rep, dict): return rep
    r = dict(rep); r['checks'] = {}
    for c, v in (rep.get('checks') or {}).items():
        v = dict(v); items = v.get('items') or []
        v['items'] = items[:n]; v['more'] = (v.get('more') or 0) + max(0, len(items) - n); v.pop('tail', None)
        r['checks'][c] = v
    return r


def cc_checks_from(text):
    """'lint secrets' / 'quick' / '' -> the checks to run"""
    t = str(text or '').lower()
    if 'quick' in t: return ['lint', 'deps', 'secrets']
    w = [c for c in CC_CHECKS if c in t or (c == 'deps' and ('audit' in t or 'package' in t)) or (c == 'secrets' and 'secret' in t)
         or (c == 'tests' and 'test' in t)]
    return w or list(CC_CHECKS)


def cc_action(b, by='runner'):
    a = str(b.get('action') or 'state')
    if a == 'state':
        s = cc_state(); s.pop('details', None); return dict(s, ok=True)
    if a == 'report':
        rep = cc_report(str(b.get('job') or ''))
        if rep is None: return {'ok': True, 'report': None, 'text': 'No code-check report yet. Start one with action run.'}
        return {'ok': True, 'report': cc_trim(rep)}
    if a == 'run':
        checks = b.get('checks')
        checks = [str(c) for c in checks] if isinstance(checks, list) else cc_checks_from(checks or b.get('goal') or '')
        return dict(cc_start(by, 'by hand', checks), ok=True)
    if a == 'settings': return dict(cc_settings(b), ok=True)
    raise RuntimeError('unknown codechecks action: %s (state, run, report)' % a)


def _cc_by(v, dflt):
    """who started it; 'page' and 'nightly' are the panel's own (they skip the idle check), so a runner cannot claim them"""
    by = str(v or dflt)[:20]
    return dflt if by in ('page', 'nightly') else by


def _cc_runner(req):
    try: return cc_action(req, _cc_by(req.get('by'), 'runner'))
    except Exception as e: return {'ok': False, 'error': str(e)[:300]}


def _cc_get(h, q): return cc_state()


def _cc_post(h, b):
    _f_bind(h, b, True)
    if str(b.get('action') or 'state') not in ('state', 'report') and not is_owner(): return {'_status': 403, 'error': 'only the owner can run code checks or change their settings'}
    try: return cc_action(b, 'page')
    except Exception as e: return {'ok': False, 'error': str(e)[:300]}


# ---------------------------------------------------------------- the Callosum board: lb-codechecks holds the hub's cpu while running
if callable(globals().get('cb_panel_holds')):
    _cc_cb_panel_holds_before = cb_panel_holds
    def cb_panel_holds():
        out = _cc_cb_panel_holds_before()
        out['lb-codechecks'] = ([cc_hub_res()], 'code checks: %s' % (CC['text'] or CC['step'] or 'starting')) if CC['running'] else ([], '')
        return out


# ---------------------------------------------------------------- the workloads list
def _cc_wl_ok():
    ok, msg = cc_tool_ok()
    if not ok: return False, msg
    notes = []
    lt = cc_lint_tool()
    if lt != 'ruff': notes.append('lint uses %s (ruff not installed)' % lt)
    if not cc_tools()['pip-audit']: notes.append('pip-audit not installed (package check is skipped)')
    if not cc_tools()['git']: notes.append('git missing (tests and secret scan are skipped)')
    return True, '; '.join(notes)


def _cc_wl_start(goal, by):
    return cc_start(_cc_by(by, 'workloads'), 'by hand', cc_checks_from(goal))


def _cc_wl_status(job_id):
    jid = str(job_id or '')
    if CC['running'] and (not jid or jid == CC['job']):
        return {'state': 'running', 'text': '%s (%s%%)' % (CC['text'] or CC['step'] or 'starting', CC['pct'] if CC['pct'] is not None else '?'), 'files': []}
    for e in cc_history():
        if not jid or e.get('job') == jid:
            if e.get('error'): return {'state': 'failed', 'text': e['error'], 'files': [e['report']] if e.get('report') else []}
            parts = ['%s: %s' % (c, (r or {}).get('state')) for c, r in (e.get('checks') or {}).items()]
            return {'state': 'done', 'text': 'overall %s. %s' % (e.get('overall'), ', '.join(parts)), 'files': [e['report']] if e.get('report') else []}
    return {'state': 'failed', 'text': 'no code-check run called %s' % jid, 'files': []}


def _cc_busy():
    return ['code checks (%s)' % (CC['text'] or CC['step'] or 'starting')[:60]] if CC['running'] else []


if callable(globals().get('workload_add')):
    workload_add({'id': 'code-checks', 'name': 'Code Inspector', 'kind': 'scan',
                  'what': 'Checks the Local-Brain code every night: lint, the test suite, package security and a secret scan. It never changes any file.',
                  'ok': _cc_wl_ok, 'start': _cc_wl_start, 'status': _cc_wl_status})
ext_route('GET', '/api/x/codechecks', _cc_get)
ext_route('POST', '/api/x/codechecks', _cc_post)
ext_route('GET', '/x/codechecks.js', lambda h, q: ('FILE', J(HERE, 'ui', 'x_codechecks.js')))
ext_page_script('/x/codechecks.js')
ext_runner_tool('codechecks', _cc_runner)
RUNNER_READ_ONLY['codechecks'] = lambda r: str(r.get('action') or 'state') in ('state', 'report')
ext_busy_check(_cc_busy)
ext_background(cc_loop)
