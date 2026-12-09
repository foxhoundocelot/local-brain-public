# t_activity_gate.py - a real panel (--demo, spare port, throw-away LOCALAI_ROOT) with hub work it did not hand out (Dec 8 2026):
# the Status page lists it, the update gate waits for it as a hold and says so, "Don't wait for hub work" lets one update past
# it, and once the work ends the update goes in by itself (handoff to a new copy). Never touches the real install.
# LB_UG_TEST=1 runs the gate in demo; LB_ACT_TEST=1 makes the scan read <ROOT>\act-test-procs.json instead of this PC.
# Run:  python Tools\tests\activity\t_activity_gate.py [Panel folder]
import json, os, shutil, socket, subprocess, sys, tempfile, time, urllib.request, urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
SRC_ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
SRC_PANEL = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(SRC_ROOT, 'Panel')
OK, BAD = [], []


def check(name, cond, extra=''):
    (OK if cond else BAD).append(name); print(('PASS ' if cond else 'FAIL ') + name + ('' if cond else '  ' + str(extra)[:700]))


def free_port():
    for p in range(8890, 9190, 3):
        try:
            for q in (p, p + 1, p + 2, p + 3):
                s = socket.socket(); s.bind(('127.0.0.1', q)); s.close()
            return p
        except OSError: continue
    raise SystemExit('no free port')


def get(port, path):
    try:
        with urllib.request.urlopen('http://127.0.0.1:%d%s' % (port, path), timeout=5) as r: return json.loads(r.read())
    except Exception as e: return {'_err': str(e)}


def post(port, body, path='/api/x/update-gate'):
    req = urllib.request.Request('http://127.0.0.1:%d%s' % (port, path), data=json.dumps(body).encode(), headers={'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=10) as r: return json.loads(r.read())
    except urllib.error.HTTPError as e: return {'_err': e.read().decode('utf-8', 'replace')}
    except Exception as e: return {'_err': str(e)}


def wait(fn, secs=40, step=0.5):
    t0 = time.time()
    while time.time() - t0 < secs:
        v = fn()
        if v: return v
        time.sleep(step)
    return None


def main():
    tmp = tempfile.mkdtemp(prefix='lb_actgate_')
    pan = os.path.join(tmp, 'Panel')
    shutil.copytree(SRC_PANEL, pan, ignore=shutil.ignore_patterns('Old', 'output', 'Manual', '__pycache__', '*.zip'))
    for f in ('panel-config.json', 'site.json', 'nodes.json', 'remote.json'):
        try: os.remove(os.path.join(pan, f))
        except OSError: pass
    os.makedirs(os.path.join(tmp, 'Tools'))
    for f in ('callosum.py', 'activity.py'): shutil.copy(os.path.join(os.path.dirname(SRC_PANEL), 'Tools', f), os.path.join(tmp, 'Tools', f))
    sys.path.insert(0, os.path.join(tmp, 'Tools')); import activity as A
    adir = os.path.join(tmp, 'Activity'); now = time.time()
    procs = [{'pid': 4, 'ppid': 0, 'name': 'System', 'cmd': '', 'since': now - 9e5}, {'pid': 300, 'ppid': 4, 'name': 'claude.exe', 'cmd': '', 'since': now - 7200},
             {'pid': 320, 'ppid': 300, 'name': 'python.exe', 'cmd': r'python.exe Tools\video_check.py "D:\clips\kzm6"', 'since': now - 1500},
             {'pid': 321, 'ppid': 320, 'name': 'ffmpeg.exe', 'cmd': 'ffmpeg.exe -i a.mp4 clip.mp4', 'since': now - 10},
             {'pid': 600, 'ppid': 300, 'name': 'python.exe', 'cmd': r'python.exe C:\x\Tools\localbrain_mcp.py', 'since': now - 7200}]
    pf = os.path.join(tmp, 'act-test-procs.json')
    json.dump(procs, open(pf, 'w'))
    port = free_port()
    env = dict(os.environ, LOCALAI_ROOT=tmp, PYTHONIOENCODING='utf-8', LB_UG_TEST='1', LB_ACT_TEST='1')
    env.pop('LB_ACTIVITY_DIR', None)
    log = open(os.path.join(tmp, 'first.log'), 'w')
    first = subprocess.Popen([sys.executable, os.path.join(pan, 'panel.py'), '--demo', '--nodes', '--port', str(port)], cwd=pan, env=env, stdout=log, stderr=subprocess.STDOUT)
    pids = []
    try:
        s = wait(lambda: (lambda j: j if 'pid' in j else None)(get(port, '/api/x/update-gate')))
        check('the panel started and the gate answers', bool(s), s); pid0 = s['pid']; pids.append(pid0)
        hubjobs = lambda: [(j.get('kind'), j.get('name'), j.get('step')) for j in ((get(port, '/api/x/status').get('pcs') or [{}])[0].get('jobs') or [])]
        j = wait(lambda: [x for x in hubjobs() if x[0] == 'video checker'], 20)
        check('Status page: the chat\'s video checker is a hub job with who started it', bool(j) and j[0][1] == 'kzm6' and j[0][2] == 'started by a Claude chat · 1 helper process', hubjobs())
        st = get(port, '/api/x/status'); hub = (st.get('pcs') or [{}])[0]
        check('Status page: the MCP server is on the always-on line, not a job', 'an MCP server' in (hub.get('services') or []) and not any('mcp' in str(x).lower() for x in hubjobs()), hub.get('services'))
        check('Status page: the hub counts as working', st.get('working', 0) >= 1 and st.get('jobs', 0) >= 1, (st.get('working'), st.get('jobs')))
        rid = A.start('night render', kind='render', by='render chat', detail='all scenes', pid=os.getpid(), dir=adir)
        j = wait(lambda: [x for x in hubjobs() if x[0] == 'night render'], 15)
        check('Status page: a job registered with activity.py shows within seconds', bool(j) and j[0][1] == 'all scenes' and j[0][2] == 'started by render chat', hubjobs())
        tx = get(port, '/api/x/status?text=1').get('text', '')
        check('pc_status text: both jobs, with who started them', 'video checker: kzm6' in tx and 'started by a Claude chat' in tx and 'night render: all scenes' in tx, tx[:600])
        a = get(port, '/api/x/activity')
        check('GET /api/x/activity says what the gate would wait for', len(a.get('gate_waits_for') or []) == 2 and not a.get('error'), a)

        # the panel's own Status page in a browser (screenshot next to this file)
        try:
            from playwright.sync_api import sync_playwright
        except ImportError: sync_playwright = None; print('     (no Playwright here: the Status page was not opened)')
        if sync_playwright:
            json.dump(procs + [{'pid': 350, 'ppid': 300, 'name': 'bash.exe', 'cmd': 'bash.exe -c "source /c/x.sh && eval \'until [ -f x ]; do sleep 30; done\'"', 'since': now - 900}], open(pf, 'w'))
            with sync_playwright() as pw:
                try: br = pw.chromium.launch(channel='msedge')
                except Exception: br = pw.chromium.launch()
                pg = br.new_context(viewport={'width': 1400, 'height': 900}).new_page(); errs = []
                pg.on('pageerror', lambda e: errs.append(str(e)))
                pg.goto('http://127.0.0.1:%d/' % port); pg.wait_for_selector('nav button[data-page="status"]', state='attached', timeout=20000)
                pg.evaluate("document.querySelector('nav button[data-page=\"status\"]').click()"); pg.wait_for_timeout(6000)
                t = pg.inner_text('#stPcs')
                check('panel Status page: the video checker row with who started it and how long', 'video checker kzm6' in t and 'started by a Claude chat' in t and '25 min so far' in t, t[:700])
                check('panel Status page: the registered job', 'night render all scenes' in t and 'started by render chat' in t, t[:700])
                check('panel Status page: the "Also running" and "Always on" lines', 'Also running, not counted as work: 1 shell command started by a Claude chat (wait loop)' in t and 'Always on: ' in t and 'an MCP server' in t, t[:900])
                check('panel Status page: no script errors', not [e for e in errs if 'status' in e.lower() or 'esc' in e], errs)
                pg.locator('#status').screenshot(path=os.path.join(HERE, 'panel-status-activity.png')); br.close()
            json.dump(procs, open(pf, 'w')); time.sleep(2.5)

        # the gate: a restart waits for the hub work, as a hold (no drain), and names it
        r = post(port, {'action': 'apply'})
        check('restart asked while hub work runs -> waits', 'waits for' in (r.get('message') or ''), r)
        s = wait(lambda: (lambda j: j if j.get('state') == 'waiting' else None)(get(port, '/api/x/update-gate')), 10)
        wf = (s or {}).get('waiting_for') or []
        check('the strip names the hub work it waits for', any(w.startswith('hub work: video checker: kzm6 (started by a Claude chat, since ') for w in wf) and any('night render' in w for w in wf), wf)
        check('no drain for hub work (that wait could be hours)', bool(s) and not s['drain'], s)
        time.sleep(3); check('still the same copy while it waits', get(port, '/api/x/update-gate').get('pid') == pid0)

        # "Don't wait for hub work": this update goes past it (an own job still holds it, so the test can look)
        open(os.path.join(tmp, 'ug-test-busy.txt'), 'w').write('x')
        r = post(port, {'action': 'skipwork'})
        s = wait(lambda: (lambda j: j if j.get('waiting_for') == ['a test job'] else None)(get(port, '/api/x/update-gate')), 15)
        check('"Don\'t wait for hub work": only the own job is left, and it drains now', bool(s) and s['drain'], get(port, '/api/x/update-gate'))
        r = post(port, {'action': 'cancel'}); os.remove(os.path.join(tmp, 'ug-test-busy.txt'))
        s = wait(lambda: (lambda j: j if j.get('state') == 'idle' and not j.get('pending') else None)(get(port, '/api/x/update-gate')), 10)
        check('cancelled: idle again, same copy', bool(s) and s.get('pid') == pid0, s)

        # switched off: the gate does not wait for hub work at all
        r = post(port, {'action': 'set', 'update_wait_activity': False})
        check('update_wait_activity off: nothing to wait for', (get(port, '/api/x/activity').get('gate_waits_for')) == [] and r.get('settings', {}).get('update_wait_activity') is False, r.get('settings'))
        post(port, {'action': 'set', 'update_wait_activity': True})

        # the next update waits again; when the work ends, it goes in by itself
        r = post(port, {'action': 'apply'})
        s = wait(lambda: (lambda j: j if j.get('state') == 'waiting' and len(j.get('waiting_for') or []) == 2 else None)(get(port, '/api/x/update-gate')), 10)
        check('the next restart waits for the hub work again', bool(s), get(port, '/api/x/update-gate'))
        A.end(rid, dir=adir)
        s = wait(lambda: (lambda j: j if len(j.get('waiting_for') or []) == 1 and 'video checker' in j['waiting_for'][0] else None)(get(port, '/api/x/update-gate')), 15)
        check('the registered job ended: only the video checker is waited for', bool(s) and s.get('pid') == pid0, get(port, '/api/x/update-gate'))
        json.dump([p for p in procs if p['pid'] not in (320, 321)], open(pf, 'w'))
        s = wait(lambda: (lambda j: j if j.get('pid') not in (None, pid0) else None)(get(port, '/api/x/update-gate')), 60)
        check('the video checker ended: the update went in by itself (a new copy answers)', bool(s), get(port, '/api/x/update-gate'))
        if s: pids.append(s['pid'])
        j = wait(lambda: get(port, '/api/x/status').get('pcs'), 20)
        check('the new copy: the hub is idle on the Status page, the always-on line is still there', bool(j) and not [x for x in (j[0].get('jobs') or []) if x.get('source') == 'activity']
              and 'an MCP server' in (wait(lambda: (get(port, '/api/x/status').get('pcs') or [{}])[0].get('services'), 10) or []), j and j[0])
    finally:
        for p in pids + [first.pid]:
            try: os.kill(p, 9)
            except OSError: pass
        try: first.wait(5)
        except Exception: pass
        print('logs: %s' % os.path.join(tmp, 'Logs', 'panel'))
    print('\n%d passed, %d failed' % (len(OK), len(BAD)))
    sys.exit(1 if BAD else 0)


if __name__ == '__main__':
    main()
