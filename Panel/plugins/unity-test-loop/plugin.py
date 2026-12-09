# Game test loop (Dec 8 2026): one plug-in for "let the game test itself". Pick a game profile, tick the steps you want
# (compile check, comment check, build, self-play / film, video check), press Run. Local-Brain books the PC on the Callosum
# board (waits politely if another job holds it), sends each step through the task runner (Claude-Tasks\in, node_run), runs
# the hub steps here, then shows one plain report: PASS / FAIL list, fps chart, map findings, video-check flags with the exact
# frame, screenshots.
# A profile is a JSON file: this plug-in's profiles\ folder (examples), any Plugins\<pack>\test-profiles\*.json (your own games,
# kept out of the public build), or one made on the page (saved in this plug-in's settings). Nothing game-specific is in here.
# Wraps the tools other chats made: a game's own test switches (self-test, filming), a video check script (set in Settings),
# comment_check.py (copied into tools\), the frame finder (frames.csv lookup) and the build-log shader check.
import os, re, csv, json, time, glob, shutil, threading, subprocess, sys

PID = 'unity-test-loop'
RUN_RE = re.compile(r'^[a-z0-9][a-z0-9-]{2,60}$')
SAFE_INPUT = re.compile(r'^[^"`$;&|<>\r\n]{0,200}$')
PASSFAIL = re.compile(r'^\s*(?:[\d.:]+\s+)?(?:\[[^\]]*\]\s*)?(PASS|FAIL|OK|ERROR)\b[\s:-]*(.*)$')
TRAILING = re.compile(r'^\s*(.*\S)\s*\((ok|pass|fail|failed)\)\s*$', re.I)   # report lines ending (ok) / (FAIL)
STEP_KINDS = ('node', 'hub', 'copy', 'wait_file')


def ps_quote(v): return str(v).replace("'", "''")


def fill(t, vars_, ps=False):
    """{name} -> value ({name/} = with forward slashes, for bash). In PowerShell text the value is made safe for a '...' string."""
    def rep(m):
        k = m.group(1)
        if k not in vars_: return m.group(0)
        v = str(vars_[k]).replace(chr(92), '/') if m.group(2) else str(vars_[k])
        return ps_quote(v) if ps else v
    return re.sub(r'\{([a-z_][a-z0-9_]*)(/?)\}', rep, str(t))


# ----------------------------------------------------------------------------- reading results
def read_text(p, most=400000):
    try:
        with open(p, encoding='utf-8-sig', errors='replace') as f: return f.read(most)
    except OSError: return ''


def parse_checks(folder, names):
    """PASS / FAIL lines of the check files a profile names (e.g. selftest_result.txt, tribe_log.txt)"""
    out = []
    for n in names or []:
        for p in sorted(glob.glob(os.path.join(folder, n)))[:5]:
            for line in read_text(p).splitlines():
                m = PASSFAIL.match(line)
                if m and m.group(2).strip() and not m.group(2).lower().startswith(('all ', '- all')):
                    out.append({'ok': m.group(1) in ('PASS', 'OK'), 'what': m.group(2).strip()[:200], 'file': os.path.basename(p)})
                elif not m:
                    m2 = TRAILING.match(line)
                    if m2: out.append({'ok': m2.group(2).lower() in ('ok', 'pass'), 'what': m2.group(1).strip()[:200], 'file': os.path.basename(p)})
    return out[:300]


def parse_summary(folder, names):
    """the last 'RESULT' / 'N pass, M fail' / 'DONE' style line of each check file"""
    out = []
    for n in names or []:
        for p in sorted(glob.glob(os.path.join(folder, n)))[:5]:
            lines = [l.strip() for l in read_text(p).splitlines() if l.strip()]
            hit = [l for l in lines if re.search(r'RESULT|\d+\s+pass|passed|FINDINGS', l, re.I)]
            if hit: out.append(hit[-1][:200])
    return out


def parse_fps(folder):
    """fps over time (perf_log.csv time_s,fps or frames.csv real,worst_dt) and single numbers from report files"""
    series, numbers = [], {}
    p = os.path.join(folder, 'perf_log.csv')
    if os.path.isfile(p):
        try:
            for r in csv.DictReader(open(p, encoding='utf-8-sig', errors='replace')):
                series.append([round(float(r.get('time_s') or 0), 1), round(float(r.get('fps') or 0), 1)])
        except (ValueError, KeyError): pass
    if not series:
        p = os.path.join(folder, 'video', 'frames.csv')
        if os.path.isfile(p):
            try:
                rows = list(csv.DictReader(open(p, encoding='utf-8-sig', errors='replace')))
                step = max(1, len(rows) // 300)
                for r in rows[::step]:
                    dt = float(r.get('worst_dt') or 0)
                    if dt > 0: series.append([round(float(r.get('real') or 0), 1), round(min(240.0, 1.0 / dt), 1)])
            except (ValueError, KeyError, ZeroDivisionError): pass
    for n in ('benchmark_result.txt', '*report*.txt', '*_log.txt'):
        for f in glob.glob(os.path.join(folder, n))[:6]:
            for line in read_text(f, 60000).splitlines():
                m = re.search(r'((?:avg|average|median|1% low|fps)[^:=\n]{0,40})[:=]\s*([\d.]+)', line, re.I)
                if m and 'fps' in line.lower(): numbers[m.group(1).strip()[:50]] = float(m.group(2))
    return {'series': series[:600], 'numbers': dict(list(numbers.items())[:12])}


def parse_findings(folder):
    """road_walk.csv style findings: id,type,severity,town,...,what,detail,shot"""
    p = os.path.join(folder, 'road_walk.csv')
    if not os.path.isfile(p): return None
    rows, by = [], {}
    try:
        for r in csv.DictReader(open(p, encoding='utf-8-sig', errors='replace')):
            sev = int(float(r.get('severity') or 1))
            rows.append({'type': r.get('type', ''), 'sev': sev, 'town': r.get('town', ''), 'what': r.get('what', ''), 'detail': r.get('detail', '')[:200], 'shot': r.get('shot', '')})
            t = by.setdefault(r.get('town') or '?', [0, 0, 0]); t[3 - max(1, min(3, sev))] += 1
    except (ValueError, KeyError): pass
    return {'rows': rows[:400], 'by_town': by, 'total': len(rows)}


def parse_video(folder):
    """the video check's bug_report.md: the flag tables (local checks, game errors, AI watcher)"""
    p = os.path.join(folder, 'video', 'bug_report.md')
    if not os.path.isfile(p): return None
    flags, head, section = [], [], ''
    for line in read_text(p).splitlines():
        if line.startswith('#'): section = line.strip('# ').strip(); continue
        if line.startswith('|') and not re.match(r'^\|[\s:-]+\|', line):
            cells = [c.strip() for c in line.strip().strip('|').split('|')]
            if cells and cells[0].lower() in ('run time', 'time'): head = [c.lower() for c in cells]; continue
            row = dict(zip(head, cells)) if head else {}
            log = row.get('log') or ''
            flags.append({'section': section[:60], 'time': row.get('run time', cells[0]), 'log': log, 'what': row.get('what', ' | '.join(cells[1:]))[:300],
                          'sure': row.get('how sure', ''), 'clip': row.get('clip', '')})
    return {'flags': flags[:200], 'report': p}


def frame_at(video_dir, t):
    """the filmed frame for a time in the bug report's Log column (as frame_at.py does: nearest 'real' in frames.csv)"""
    p = os.path.join(video_dir, 'frames.csv')
    rows = list(csv.DictReader(open(p, encoding='utf-8-sig', errors='replace')))
    if not rows: raise ValueError('frames.csv is empty')
    best = min(rows, key=lambda r: abs(float(r.get('real') or 0) - float(t)))
    f = os.path.join(video_dir, 'frames', 'f_%06d.jpg' % int(best['frame']))
    return {'file': f, 'real': best.get('real'), 'scene': best.get('scene', ''), 'pos': [best.get('px', ''), best.get('py', ''), best.get('pz', '')]}


def parse_buildlog(folder, names):
    """compile errors and shader errors in build logs (a shader that builds but runs at 5 fps shows up here)"""
    out = []
    for n in names or []:
        for p in glob.glob(os.path.join(folder, n))[:4]:
            for line in read_text(p, 2000000).splitlines():
                if re.search(r'error CS\d+|Shader error|Compilation failed|BuildFailedException', line):
                    out.append({'file': os.path.basename(p), 'line': line.strip()[:240], 'shader': 'Shader error' in line})
    return out[:100]


def list_shots(folder, most=60):
    out = []
    for pat in ('*.jpg', '*.png'):
        out += [os.path.basename(f) for f in glob.glob(os.path.join(folder, pat))]
    return sorted(set(out))[:most]


def build_report(prof, folder):
    r = prof.get('results') or {}
    rep = {'folder': folder, 'exists': os.path.isdir(folder)}
    if not rep['exists']: return rep
    rep['checks'] = parse_checks(folder, r.get('checks') or [])
    rep['summary'] = parse_summary(folder, (r.get('checks') or []) + (r.get('summary') or []))
    rep['fps'] = parse_fps(folder)
    rep['findings'] = parse_findings(folder)
    vids = [parse_video(os.path.join(folder, d)) for d in (r.get('video_dirs') or ['.'])]
    rep['video'] = None
    for d, v in zip(r.get('video_dirs') or ['.'], vids):
        if not v: continue
        for fl in v['flags']: fl['dir'] = d
        if rep['video'] is None: rep['video'] = {'flags': [], 'reports': []}
        rep['video']['flags'] += v['flags']; rep['video']['reports'].append(v['report'])
    rep['buildlog'] = parse_buildlog(folder, r.get('logs') or [])
    rep['shots'] = list_shots(folder)
    for g in r.get('shots') or []:
        rep['shots'] += [os.path.relpath(f, folder).replace(os.sep, '/') for f in sorted(glob.glob(os.path.join(folder, g)))[:40]]
    fails = len([c for c in rep['checks'] if not c['ok']]) + len(rep['buildlog'])
    rep['verdict'] = 'FAIL' if fails else ('PASS' if rep['checks'] else 'LOOK')
    return rep


# ----------------------------------------------------------------------------- the plug-in
def setup(api):
    S = {'runs': {}, 'lock': threading.Lock(), 'stop': set()}

    def root():
        c = api.cfg()
        if c.get('root'): return c['root']
        d = os.path.dirname(api.file('plugin.json'))
        for _ in range(4):
            d = os.path.dirname(d)
            if os.path.isdir(os.path.join(d, 'Panel')): return d
        return os.environ.get('LOCALAI_ROOT') or d

    def data_dir():
        d = api.cfg().get('data') or os.path.join(root(), 'Logs', 'test-loop'); os.makedirs(os.path.join(d, 'runs'), exist_ok=True); return d

    def tasks(): return api.cfg().get('tasks') or os.path.join(root(), 'Claude-Tasks')
    def callosum_py(): return api.cfg().get('callosum') or os.path.join(root(), 'Tools', 'callosum.py')

    def base_vars():
        vc = api.cfg().get('video_check') or ''          # set in Settings, or a profile pack sets {video_check} in its vars
        return {'python': api.cfg().get('python') or sys.executable, 'root': root(), 'video_check': vc,
                'comment_check': api.file(os.path.join('tools', 'comment_check.py')), 'plugin_tools': api.file('tools')}

    # ---- profiles
    def profiles():
        out = {}
        def add(p, src):
            if isinstance(p, dict) and re.match(r'^[a-z0-9][a-z0-9-]{1,40}$', str(p.get('id') or '')) and isinstance(p.get('steps'), list):
                out[p['id']] = dict(p, source=src)
        for f in sorted(glob.glob(os.path.join(api.file('profiles'), '*.json'))):
            try: add(json.load(open(f, encoding='utf-8-sig')), 'example')
            except (OSError, ValueError) as e: api.log('profile %s: %r' % (f, e))
        plug_root = api.cfg().get('packs') or os.path.join(root(), 'Plugins')
        for f in sorted(glob.glob(os.path.join(plug_root, '*', 'test-profiles', '*.json'))):
            try: add(dict(json.load(open(f, encoding='utf-8-sig')), _dir=os.path.dirname(os.path.dirname(f))), os.path.basename(os.path.dirname(os.path.dirname(f))))
            except (OSError, ValueError) as e: api.log('profile %s: %r' % (f, e))
        for p in api.cfg().get('profiles') or []: add(p, 'made here')
        return out

    def prof_brief(p):
        return {'id': p['id'], 'name': p.get('name', p['id']), 'game': p.get('game', ''), 'what': p.get('what', ''), 'pc': p.get('pc', ''),
                'holds': p.get('holds') or [], 'source': p.get('source', ''), 'inputs': p.get('inputs') or [],
                'steps': [{'id': s.get('id'), 'title': s.get('title', s.get('id')), 'kind': s.get('kind', 'node'), 'default': s.get('default', True),
                           'warn': s.get('warn', ''), 'what': s.get('what', '')} for s in p['steps']]}

    # ---- one run
    def run_file(rid): return os.path.join(data_dir(), 'runs', rid + '.json')

    def save_run(R):
        tmp = run_file(R['id']) + '.tmp'
        with open(tmp, 'w', encoding='utf-8', newline='') as f: json.dump(R, f, indent=1)
        os.replace(tmp, run_file(R['id']))

    def load_run(rid):
        if not RUN_RE.match(str(rid or '')): raise ValueError('bad run name')
        if rid in S['runs']: return S['runs'][rid]
        try: return json.load(open(run_file(rid), encoding='utf-8'))
        except (OSError, ValueError): raise ValueError('no such run')

    def say(R, step, text):
        R['log'].append('%s  %s' % (time.strftime('%H:%M:%S'), text)); R['log'] = R['log'][-300:]
        if step is not None: step['note'] = str(text)[:300]
        save_run(R)

    def callosum(args, timeout=30):
        cp = callosum_py()
        if not os.path.isfile(cp): return 0, 'no Callosum board on this hub (skipped)'
        try:
            r = subprocess.run([base_vars()['python'], cp] + args, capture_output=True, text=True, timeout=timeout, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            return r.returncode, (r.stdout + r.stderr).strip()
        except Exception as e: return 1, repr(e)

    def book(R, prof, vars_=None):
        """the Callosum hand-off: wait while someone else holds the parts (leave them one note), then claim them"""
        holds = [h for h in (fill(x, vars_ or {}) for x in prof.get('holds') or []) if re.match(r'^[a-z0-9][a-z0-9_.:-]{1,40}$', str(h))]
        if not holds: return True
        me = R['me'] = board_me(R)
        mins = int(prof.get('minutes') or 60); wait_max = int(api.cfg().get('wait_minutes', 120)); t0 = time.time(); told = False
        while True:
            if R['id'] in S['stop']: return False
            code, out = callosum(['claim', me, *holds, '--doing', 'test loop: %s' % prof.get('name', prof['id'])[:60], '--mins', str(mins)])
            if code == 0: R['booked'] = holds; say(R, None, 'Booked %s on the board.' % ', '.join(holds)); return True
            if code != 2: say(R, None, 'Board said: %s (going on without a booking)' % out[:200]); return True
            who = re.findall(r'TAKEN \S+: ([a-z0-9_.-]+) holds it', out)
            if who and not told:
                callosum(['message', me, who[0], '--about', holds[0], '--want', 'a %d min test run (%s); I will wait' % (mins, prof.get('name', ''))]); told = True
            if time.time() - t0 > wait_max * 60: say(R, None, 'Gave up waiting for %s after %d min: %s' % (', '.join(holds), wait_max, out[:200])); return False
            R['status'] = 'waiting for the PC'; say(R, None, 'Waiting: %s' % out[:200]); time.sleep(60)

    def board_me(R):
        """one board name per run (two runs that share a part must not release each other's holds)"""
        base = re.sub(r'[^a-z0-9_.-]', '', str(api.cfg().get('board_name') or 'lb-testloop').lower())[:24] or 'lb-testloop'
        return '%s-%s' % (base, re.sub(r'[^a-z0-9-]', '', R['id'].lower())[-11:])

    def unbook(R):
        if R.get('booked'):
            callosum(['release', R.get('me') or board_me(R)] + R['booked']); R['booked'] = []

    def extend(R, prof):
        """keep the booking alive on a long run (before each step)"""
        if R.get('booked'): callosum(['extend', R.get('me') or board_me(R), '--mins', str(int(prof.get('minutes') or 60))])

    def node_job(R, step, prof, vars_, n):
        name = 'utl-%s-%s-%d' % (R['id'], step['id'], n)
        script = fill(step.get('script') or '', vars_, ps=True)
        to = int(step.get('timeout') or 120)
        job = {'tool': 'node_run', 'node': fill(step.get('pc') or prof.get('pc') or '', vars_), 'timeout': to, 'wait': to + 30, 'shared': bool(step.get('every')), 'script': script}
        if not job['node']: raise RuntimeError('the profile names no PC')
        d_in, d_out = os.path.join(tasks(), 'in'), os.path.join(tasks(), 'out')
        os.makedirs(d_in, exist_ok=True)
        tmp = os.path.join(d_in, name + '.part')
        with open(tmp, 'w', encoding='utf-8', newline='') as f: json.dump(job, f)
        os.replace(tmp, os.path.join(d_in, name + '.json'))
        res, t0 = os.path.join(d_out, name + '.json'), time.time()
        while time.time() - t0 < to + 1800:                 # the runner may be busy with that PC: allow for the queue
            if os.path.isfile(res):
                time.sleep(0.5)
                try: return json.load(open(res, encoding='utf-8'))
                except ValueError: pass
            if R['id'] in S['stop']:
                try: os.remove(os.path.join(d_in, name + '.json')); return {'ok': False, 'code': -1, 'out': 'stopped (the job was taken back before it ran)'}
                except OSError: return {'ok': False, 'code': -1, 'out': 'stopped (the runner had already taken the job; it may still run)'}
            time.sleep(3)
        return {'ok': False, 'code': -1, 'out': 'no answer from the task runner'}

    def do_node(R, step, prof, vars_):
        every, until = int(step.get('every') or 0), time.time() + 60 * int(step.get('max_minutes') or 30)
        n = 0
        while True:
            n += 1; r = node_job(R, step, prof, vars_, n)
            out = str(r.get('out') or r.get('note') or '')
            if step.get('every') and r.get('code') == 3 and time.time() < until and R['id'] not in S['stop']:
                say(R, step, 'still going: %s' % (out.strip().splitlines() or [''])[-1][:160]); time.sleep(every); continue
            return bool(r.get('ok')) and r.get('code', 0) == 0, out

    def do_hub(R, step, prof, vars_):
        cmd = [fill(a, vars_) for a in step.get('cmd') or []]
        if not cmd: return False, 'no command'
        if cmd[0].endswith('.py') : cmd = [vars_['python']] + cmd
        miss = [a for a in cmd[:2] if (a.endswith('.py') or a.endswith('.exe')) and os.path.isabs(a) and not os.path.isfile(a)]
        if miss: return False, 'not installed on this hub: %s' % miss[0]
        log = os.path.join(data_dir(), 'runs', '%s-%s.log' % (R['id'], step['id']))
        try:
            with open(log, 'w', encoding='utf-8', errors='replace') as lf:
                p = subprocess.Popen(cmd, stdout=lf, stderr=subprocess.STDOUT, cwd=fill(step.get('cwd') or root(), vars_),
                                     creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0) | getattr(subprocess, 'BELOW_NORMAL_PRIORITY_CLASS', 0))
                t0 = time.time(); to = int(step.get('timeout') or 1800)
                while p.poll() is None:
                    if R['id'] in S['stop'] or time.time() - t0 > to: p.kill(); break
                    time.sleep(2)
        except OSError as e: return False, 'could not start: %s' % e
        out = read_text(log)[-4000:]
        ok_codes = step.get('ok_codes') or [0]
        return p.returncode in ok_codes, out

    def do_copy(R, step, prof, vars_):
        """copies folders into place (adds and overwrites files, never deletes anything)"""
        pairs = step.get('items') or [[step.get('from') or '', step.get('to') or '']]
        said = []
        for a, b in pairs:
            src, dst = fill(a, vars_), fill(b, vars_)
            if not os.path.isdir(src):
                if step.get('optional_items'): continue
                return False, 'nothing at %s' % src
            n = 0
            for r, _, fs in os.walk(src):
                for f in fs:
                    d = os.path.join(dst, os.path.relpath(r, src)); os.makedirs(d, exist_ok=True); shutil.copy2(os.path.join(r, f), os.path.join(d, f)); n += 1
            said.append('%d files to %s' % (n, dst))
        return True, 'copied ' + '; '.join(said)

    def do_wait_file(R, step, prof, vars_):
        """waits until a file shows up (e.g. the runner's answer to a job a hub step queued), optionally holding some text"""
        p = fill(step.get('path') or '', vars_); want = step.get('contains') or ''
        until = time.time() + 60 * int(step.get('max_minutes') or 30); every = max(5, int(step.get('every') or 15))
        while time.time() < until and R['id'] not in S['stop']:
            if os.path.isfile(p):
                txt = read_text(p, 200000)
                if not want or re.search(want, txt): 
                    try: j = json.loads(txt); return bool(j.get('ok', True)) and j.get('code', 0) in (0, None), str(j.get('out') or j.get('note') or txt)
                    except ValueError: return True, txt[-3000:]
            time.sleep(every)
        return False, 'gave up waiting for %s' % p

    def worker(R, prof, vars_):
        try:
            if any(s['on'] for s in R['steps']) and not book(R, prof, vars_):      # hub-only runs book too (e.g. a P40 picture batch)
                R['status'] = 'stopped' if R['id'] in S['stop'] else 'PC busy'; return
            R['status'] = 'running'
            for st in R['steps']:
                if not st['on']: st['state'] = 'skipped'; continue
                if R['id'] in S['stop']: st['state'] = 'skipped'; continue
                spec = next(s for s in prof['steps'] if s.get('id') == st['id'])
                st['state'] = 'running'; st['start'] = time.strftime('%H:%M:%S'); say(R, st, 'started'); extend(R, prof)
                try:
                    kind = spec.get('kind', 'node')
                    ok, out = {'node': do_node, 'hub': do_hub, 'copy': do_copy, 'wait_file': do_wait_file}[kind](R, spec, prof, vars_)
                    if ok and spec.get('fail_if'):                      # e.g. "error CS|Shader error": a build that 'succeeded' with these is not good
                        bad = [l.strip() for l in str(out).splitlines() if re.search(spec['fail_if'], l)]
                        if bad: ok, out = False, 'flagged lines:\n' + '\n'.join(bad[:20]) + '\n---\n' + str(out)
                except Exception as e: ok, out = False, 'failed: %r' % e
                st['state'] = 'done' if ok else 'failed'; st['out'] = str(out)[-3000:]; st['end'] = time.strftime('%H:%M:%S')
                say(R, st, ('done' if ok else 'FAILED') + ': ' + ((str(out).strip().splitlines() or [''])[-1])[:200])
                if not ok and spec.get('stop_on_fail', True):
                    for later in R['steps']:
                        if later['state'] == 'waiting': later['state'] = 'skipped'
                    break
            R['status'] = 'stopped' if R['id'] in S['stop'] else ('failed' if any(s['state'] == 'failed' for s in R['steps']) else 'done')
        except Exception as e:
            R['status'] = 'failed'; say(R, None, 'run failed: %r' % e)
        finally:
            unbook(R); R['ended'] = time.strftime('%Y-%m-%d %H:%M')
            try: R['report'] = build_report(prof, R['results'])
            except Exception as e: R['report'] = {'error': repr(e)[:200]}
            save_run(R); S['runs'].pop(R['id'], None); S['stop'].discard(R['id'])
            api.log('test loop %s: %s' % (R['id'], R['status']))

    def start(b, by='page'):
        P = profiles(); prof = P.get(str(b.get('profile') or ''))
        if not prof: raise ValueError('pick a game profile first')
        with S['lock']:
            busy = [r for r in S['runs'].values() if r.get('pc') == prof.get('pc')]
            if busy: raise ValueError('%s is already testing on %s. Wait for it or stop it.' % (busy[0]['id'], prof.get('pc') or 'this PC'))
            rid = '%s-%s' % (prof['id'][:30], time.strftime('%m%d-%H%M%S'))
            vars_ = dict(base_vars()); vars_.update({k: str(v) for k, v in (prof.get('vars') or {}).items()})
            vars_['pack'] = prof.get('_dir') or api.file('profiles')       # {pack}: the pack's own folder (scripts a pack brings, for hub steps)
            given = b.get('inputs') or {}
            for i in prof.get('inputs') or []:
                v = str(given.get(i['id'], i.get('default', '')))
                if not SAFE_INPUT.match(v): raise ValueError('%s: plain words and paths only (no quotes or ; & | < >)' % i.get('label', i['id']))
                if i.get('required') and not v.strip(): raise ValueError('%s is needed' % i.get('label', i['id']))
                vars_[i['id']] = v
            vars_['run'] = rid
            for k in list(vars_):                                    # vars may use other vars ({work}\{run})
                vars_[k] = fill(vars_[k], vars_)
            ticked = b.get('steps')
            steps = []
            for s in prof['steps']:
                on = (s.get('id') in ticked) if isinstance(ticked, list) else bool(s.get('default', True))
                steps.append({'id': s.get('id'), 'title': s.get('title', s.get('id')), 'kind': s.get('kind', 'node'), 'on': on, 'state': 'waiting' if on else 'skipped', 'note': ''})
            if not any(s['on'] for s in steps): raise ValueError('tick at least one step')
            R = {'id': rid, 'profile': prof['id'], 'name': prof.get('name', prof['id']), 'pc': prof.get('pc', ''), 'by': by,
                 'started': time.strftime('%Y-%m-%d %H:%M'), 'status': 'starting', 'steps': steps, 'log': [], 'booked': [],
                 'results': fill((prof.get('results') or {}).get('folder') or os.path.join(data_dir(), 'runs', rid), vars_)}
            S['runs'][rid] = R; save_run(R)
        threading.Thread(target=worker, args=(R, prof, vars_), daemon=True, name='test loop ' + rid).start()
        return {'message': 'Started %s.' % R['name'], 'run': rid}

    def runs_list():
        out = []
        for f in sorted(glob.glob(os.path.join(data_dir(), 'runs', '*.json')), key=os.path.getmtime, reverse=True)[:30]:
            try: R = json.load(open(f, encoding='utf-8'))
            except (OSError, ValueError): continue
            out.append({'id': R['id'], 'name': R.get('name'), 'started': R.get('started'), 'status': R.get('status'),
                        'verdict': (R.get('report') or {}).get('verdict', '')})
        return out

    def state():
        return {'profiles': [prof_brief(p) for p in sorted(profiles().values(), key=lambda p: p.get('name', p['id']))],
                'running': [{'id': r['id'], 'name': r['name'], 'status': r['status']} for r in S['runs'].values()],
                'runs': runs_list(), 'video_check': os.path.isfile(base_vars()['video_check']), 'board': os.path.isfile(callosum_py())}

    def add_game(b):
        """the 'Add a game' form: one exe on one PC, its test switches, its output folder -> a simple profile"""
        name = str(b.get('name') or '').strip()[:40]; pc = str(b.get('pc') or '').strip()
        exe, args, work, hub = (str(b.get(k) or '').strip() for k in ('exe', 'args', 'work', 'hub'))
        for lbl, v in (('Name', name), ('PC', pc), ('Game file', exe), ('Folder on that PC', work), ('Same folder seen from here', hub)):
            if not v: raise ValueError('%s is needed' % lbl)
            if not SAFE_INPUT.match(v): raise ValueError('%s: plain words and paths only' % lbl)
        if not SAFE_INPUT.match(args): raise ValueError('Test switches: plain words only')
        pid = re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')[:30] or 'game'
        proc = os.path.splitext(os.path.basename(exe.replace('\\', '/')))[0]
        argl = ','.join("'%s'" % ps_quote(a) for a in args.replace('{out}', '__OUT__').split())
        holds = [h.strip() for h in str(b.get('holds') or '').split(',') if h.strip()]
        prof = {'id': pid, 'name': name, 'game': name, 'what': 'Plays %s%s and reads what it writes.' % (name, (' with ' + args) if args else ''),
                'pc': pc, 'holds': holds, 'vars': {'exe': exe, 'proc': proc, 'out': work.rstrip('\\') + '\\{run}', 'hub_out': hub.rstrip('\\') + '\\{run}'},
                'steps': [
                    {'id': 'play', 'title': 'Start the game in test mode', 'kind': 'node', 'timeout': 60,
                     'script': "$ErrorActionPreference='Continue'\nif (Get-Process '{proc}' -EA SilentlyContinue) { 'the game is already running - not starting'; exit 3 }\n"
                               "$d='{out}'; New-Item -ItemType Directory $d -Force | Out-Null\n$a=@(%s) | %% { $_ -replace '__OUT__', $d }\n"
                               "$p=Start-Process '{exe}' -ArgumentList $a -PassThru; 'STARTED pid ' + $p.Id" % argl},
                    {'id': 'wait', 'title': 'Wait until it quits', 'kind': 'node', 'every': 60, 'max_minutes': int(b.get('minutes') or 30), 'timeout': 60,
                     'script': "if (Get-Process '{proc}' -EA SilentlyContinue) { 'still playing'; exit 3 }\n'finished'"},
                    {'id': 'video', 'title': 'Video check (finds hitches and odd frames)', 'kind': 'hub', 'default': bool(b.get('video')), 'timeout': 3600,
                     'cmd': ['{video_check}', '{hub_out}', '--max-clips', '45'], 'stop_on_fail': False}],
                'results': {'folder': '{hub_out}', 'checks': ['*result*.txt', '*_log.txt'], 'logs': ['*.log']}}
        c = api.cfg(); lst = [p for p in c.get('profiles') or [] if p.get('id') != pid]; lst.append(prof); c['profiles'] = lst; api.save_cfg()
        return {'message': '%s added. Pick it in the list and press Run.' % name, 'id': pid}

    def r_state(h, q): return state()

    def r_run(h, q):
        R = load_run(str(q.get('id') or ''))
        if R.get('status') in ('done', 'failed', 'stopped', 'PC busy') and not R.get('report'):
            prof = profiles().get(R['profile'])
            if prof: R['report'] = build_report(prof, R['results'])
        return R

    def r_file(h, q):
        R = load_run(str(q.get('id') or '')); base = os.path.realpath(R['results'])
        p = os.path.realpath(os.path.join(base, str(q.get('f') or '')))
        if not p.startswith(base + os.sep) or not p.lower().endswith(('.jpg', '.jpeg', '.png', '.txt', '.md', '.csv', '.mp4')) or not os.path.isfile(p):
            raise PermissionError('not a result file of this run')
        return ('FILE', p)

    def r_frame(h, q):
        R = load_run(str(q.get('id') or '')); sub = str(q.get('dir') or '.')
        vd = os.path.realpath(os.path.join(R['results'], sub, 'video'))
        base = os.path.realpath(R['results'])
        if not (vd + os.sep).startswith(base + os.sep): raise PermissionError('not a folder of this run')
        fr = frame_at(vd, float(q.get('t')))
        fr['f'] = os.path.relpath(fr['file'], R['results']).replace('\\', '/'); fr.pop('file')
        return fr

    def r_post(h, b):
        a = str((b or {}).get('action') or '')
        if a == 'start': return start(b)
        if a == 'stop':
            rid = str(b.get('id') or '')
            if rid not in S['runs']: raise ValueError('that run is not running')
            S['stop'].add(rid); return {'message': 'Stopping after the current step. A game already started on a PC quits by itself.'}
        if a == 'add_game': return add_game(b)
        if a == 'remove_game':
            c = api.cfg(); c['profiles'] = [p for p in c.get('profiles') or [] if p.get('id') != b.get('id')]; api.save_cfg(); return {'message': 'Removed.'}
        raise ValueError('unknown action')

    def tool(req):
        a = str((req or {}).get('action') or 'state')
        try:
            if a == 'state': return state()
            if a == 'start': return start(req, by='runner')
            if a == 'status': return r_run(None, req)
        except Exception as e: return {'error': str(e)[:300]}
        return {'error': 'action is state, start or status'}

    def cut_off():
        """runs live in memory: a run file still 'running' after a restart was cut off"""
        for f in glob.glob(os.path.join(data_dir(), 'runs', '*.json')):
            try:
                R = json.load(open(f, encoding='utf-8'))
                if R.get('status') in ('running', 'starting', 'waiting for the PC'):
                    R['status'] = 'cut off by a restart'; R.setdefault('log', []).append('Local-Brain restarted during this run.')
                    if R.get('booked'): callosum(['release', R.get('me') or board_me(R)] + R['booked']); R['booked'] = []
                    save_run(R)
            except (OSError, ValueError, KeyError): pass
    try: cut_off()
    except OSError as e: api.log('could not check old runs: %r' % e)

    api.route('GET', '/api/p/%s/state' % PID, r_state)
    api.route('GET', '/api/p/%s/run' % PID, r_run)
    api.route('GET', '/api/p/%s/file' % PID, r_file)
    api.route('GET', '/api/p/%s/frame' % PID, r_frame)
    api.route('POST', '/api/p/%s/do' % PID, r_post)
    api.runner_tool('run', tool)
    api.agent_tool('state', {'fn': lambda a, t: state(), 'desc': 'Game test loop: the game profiles, runs going now and past results.', 'args': {}})
    api.agent_tool('start', {'fn': lambda a, t: tool({'action': 'start', 'profile': a.get('profile')}), 'changes': True,
                             'desc': 'Start a game test run with a profile\'s default steps (books the PC on the board first).', 'args': {'profile': 'profile id from state'}})
    api.agent_tool('result', {'fn': lambda a, t: tool({'action': 'status', 'id': a.get('run')}), 'desc': 'One test run: steps and its report.', 'args': {'run': 'run id'}})
    api.busy_check(lambda: ['game test run %s' % r for r in list(S['runs'])])
    api.page_script('/p/%s/page.js' % PID)
    api.nav_page('testloop', 'Game tests')
    api._utl = {'start': start, 'state': state, 'profiles': profiles, 'runs': S['runs'], 'stop': S['stop'], 'report': build_report,
                'frame_at': frame_at, 'fill': fill, 'add_game': add_game, 'load_run': load_run}
