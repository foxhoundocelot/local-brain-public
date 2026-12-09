# t_update_gate.py - end-to-end test of the update gate (Panel\parts\94z_update_gate.py). Never touches the real install:
# copies Panel + Tools into a throw-away LOCALAI_ROOT and runs the panel there in --demo on a spare port (LB_UG_TEST=1 turns
# the gate on in demo, fast). Run:  python Tools\tests\update_gate\t_update_gate.py [Panel folder]
import threading
import json, os, shutil, socket, subprocess, sys, tempfile, time, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
SRC_ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
SRC_PANEL = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(SRC_ROOT, 'Panel')
OK, BAD = [], []


def check(name, cond, extra=''):
    (OK if cond else BAD).append(name); print(('PASS ' if cond else 'FAIL ') + name + ('' if cond else '  ' + str(extra)[:600]))


def free_port():
    for p in range(8590, 8890, 3):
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
    tmp = tempfile.mkdtemp(prefix='lb_ugate_')
    pan = os.path.join(tmp, 'Panel')
    shutil.copytree(SRC_PANEL, pan, ignore=shutil.ignore_patterns('Old', 'output', 'Manual', '__pycache__', '*.zip'))
    for f in ('panel-config.json', 'site.json', 'nodes.json'):
        try: os.remove(os.path.join(pan, f))
        except OSError: pass
    os.makedirs(os.path.join(tmp, 'Tools'))
    shutil.copy(os.path.join(os.path.dirname(SRC_PANEL), 'Tools', 'callosum.py'), os.path.join(tmp, 'Tools', 'callosum.py'))
    sys.path.insert(0, os.path.join(tmp, 'Tools')); import callosum as cbm
    port = free_port()
    env = dict(os.environ, LOCALAI_ROOT=tmp, PYTHONIOENCODING='utf-8', LB_UG_TEST='1')
    log = open(os.path.join(tmp, 'first.log'), 'w')
    first = subprocess.Popen([sys.executable, os.path.join(pan, 'panel.py'), '--demo', '--nodes', '--port', str(port)], cwd=pan, env=env, stdout=log, stderr=subprocess.STDOUT)
    pids = []
    try:
        s = wait(lambda: (lambda j: j if 'pid' in j else None)(get(port, '/api/x/update-gate')))
        check('the gate answers', bool(s), s); pid0 = s['pid']; pids.append(pid0)
        check('idle at start', s['state'] == 'idle' and not s['pending'], s)

        # 1. a chat holds a part of the HUB on the board: a restart waits, and does NOT drain (that wait could be hours).
        #    Gate 2: a chat holding a part of another PC (am5:5060) does not hold updates up and is not named.
        hub = s.get('hub') or 'hub'
        check('the gate says the hub\'s board name', bool(s.get('hub')), s)
        mins30 = cbm.now_dt() + __import__('datetime').timedelta(minutes=30)
        cbm.post('test-chat', ['%s:p40' % hub], 'testing a build', mins30, hub, '', os.path.join(tmp, 'Callosum'))
        cbm.post('game-chat', ['am5:5060', 'am5:unity'], 'Unity test on the AM5', mins30, 'am5', '', os.path.join(tmp, 'Callosum'))
        r = post(port, {'action': 'apply'})
        check('restart asked while a chat holds a hub card -> waits', 'waits for' in (r.get('message') or ''), r)
        s = wait(lambda: (lambda j: j if j.get('state') == 'waiting' else None)(get(port, '/api/x/update-gate')), 10)
        check('waiting names the hub hold', bool(s) and any('test-chat' in w for w in s['waiting_for']), s)
        check('a hold on another PC (am5) is not waited for', bool(s) and not any('game-chat' in w for w in s['waiting_for']), s)
        check('no drain for a chat hold', bool(s) and not s['drain'], s)
        time.sleep(2); check('still the same copy after waiting', get(port, '/api/x/update-gate').get('pid') == pid0)

        # 2. the hold goes, but a job of Local-Brain's own runs: still waits, and drains now
        open(os.path.join(tmp, 'ug-test-busy.txt'), 'w').write('x')
        cbm.release('test-chat', root=os.path.join(tmp, 'Callosum'))
        cbm.release('game-chat', root=os.path.join(tmp, 'Callosum'))
        s = wait(lambda: (lambda j: j if j.get('waiting_for') == ['a test job'] else None)(get(port, '/api/x/update-gate')), 15)
        check('waits for an own job once the chat let go', bool(s), get(port, '/api/x/update-gate'))
        check('drains while only own jobs run', bool(s) and s['drain'], s)

        # 3. the owner's hold beats everything: no restart while held, even with nothing running
        r = post(port, {'action': 'hold', 'hours': 1}); check('hold set', 'held until' in (r.get('message') or ''), r)
        os.remove(os.path.join(tmp, 'ug-test-busy.txt'))
        time.sleep(3); s = get(port, '/api/x/update-gate')
        check('held: waits for "you are testing", same copy, no drain', s.get('pid') == pid0 and any('you are testing' in w for w in s.get('waiting_for', [])) and not s.get('drain'), s)

        # 4. lift the hold: handoff to a new copy (and measure how long the page does not answer)
        gap = {'run': True, 'last_ok': time.time(), 'max': 0.0}
        def watch():
            while gap['run']:
                ok = '_err' not in get(port, '/api/x/update-gate')
                if ok: gap['max'] = max(gap['max'], time.time() - gap['last_ok']); gap['last_ok'] = time.time()
                time.sleep(0.1)
        __import__('threading').Thread(target=watch, daemon=True).start()
        post(port, {'action': 'unhold'})
        s = wait(lambda: (lambda j: j if j.get('pid') not in (None, pid0) else None)(get(port, '/api/x/update-gate')), 40)
        check('hold lifted -> handed over to a new copy', bool(s), get(port, '/api/x/update-gate'))
        pid1 = s['pid'] if s else pid0; pids.append(pid1)
        time.sleep(1); gap['run'] = False
        print('     (the page did not answer for at most %.1f s during the handoff)' % gap['max'])
        check('the new copy is idle and serves the page', s and s['state'] == 'idle' and '_err' not in get(port, '/api/state'), s)
        rd = [f for f in os.listdir(os.path.join(tmp, 'Logs', 'panel')) if f.endswith('.ready')]
        check('the new copy left its ready mark', bool(rd), rd)

        # 5. a broken update (a part that raises as it loads): the old copy stays and says why
        bad = os.path.join(pan, 'parts', '93y_broken_test.py')
        open(bad, 'w').write('raise RuntimeError("boom from the test part")\n')
        s = wait(lambda: (lambda j: j if j.get('error') else None)(get(port, '/api/x/update-gate')), 60)
        check('broken update -> handoff failed, reported', bool(s) and 'boom from the test part' in s['error'], s or get(port, '/api/x/update-gate'))
        check('broken update -> the running copy kept going', get(port, '/api/x/update-gate').get('pid') == pid1)
        time.sleep(4); check('a broken update is not retried in a loop', get(port, '/api/x/update-gate').get('pid') == pid1 and not get(port, '/api/x/update-gate').get('pending'))

        # 6. the fix lands on disk: picked up by itself, handed over
        os.remove(bad)
        s = wait(lambda: (lambda j: j if j.get('pid') not in (None, pid1) else None)(get(port, '/api/x/update-gate')), 60)
        check('a fixed update on disk goes in by itself', bool(s), get(port, '/api/x/update-gate'))
        if s: pids.append(s['pid'])

        # 7. a part that does not compile: refused before anything starts
        bad2 = os.path.join(pan, 'parts', '93z_syntax_test.py')
        open(bad2, 'w').write('def broken(:\n')
        s = wait(lambda: (lambda j: j if 'compile' in (j.get('error') or '') else None)(get(port, '/api/x/update-gate')), 30)
        check('a part that does not compile is refused, copy keeps running', bool(s) and s['pid'] == pids[-1], s or get(port, '/api/x/update-gate'))
        time.sleep(1); n1 = sum(1 for l in get(port, '/api/x/update-gate').get('log', []) if 'REFUSED' in l); time.sleep(4)
        n2 = sum(1 for l in get(port, '/api/x/update-gate').get('log', []) if 'REFUSED' in l)
        check('a refused update is not retried in a loop', n1 == n2 == 1, (n1, n2))
        os.remove(bad2)
        # 8. cancel: an update on disk that waits can be cancelled
        open(os.path.join(tmp, 'ug-test-busy.txt'), 'w').write('x')
        with open(os.path.join(pan, 'parts', '94e_voice.py'), 'a') as f: f.write('\n# touched by the test\n')
        s = wait(lambda: (lambda j: j if j.get('pending') and j['pending']['kind'] == 'disk' else None)(get(port, '/api/x/update-gate')), 30)
        check('a change on disk becomes a pending update', bool(s), get(port, '/api/x/update-gate'))
        r = post(port, {'action': 'cancel'}); time.sleep(3)
        s = get(port, '/api/x/update-gate')
        check('cancel clears it and it does not come back', not s.get('pending') and s.get('pid') == pids[-1], s)
        # 9. restart now skips the wait
        post(port, {'action': 'apply'})
        time.sleep(2); r = post(port, {'action': 'now'})
        s = wait(lambda: (lambda j: j if j.get('pid') not in (None, pids[-1]) else None)(get(port, '/api/x/update-gate')), 40)
        check('Restart now hands over even with a job running', bool(s), get(port, '/api/x/update-gate'))
        if s: pids.append(s['pid'])

        # 10. a queued git merge (Merge-When-Idle): waits at the gate, then merges and hands over
        if shutil.which('git'):
            g = lambda *a: subprocess.run(['git', '-C', tmp] + list(a), capture_output=True, text=True)
            g('init', '-q'); g('config', 'user.email', 't@t'); g('config', 'user.name', 't')
            open(os.path.join(tmp, '.gitignore'), 'w').write('Logs/\nCallosum/\n__pycache__/\n*.ready\nug-test-busy.txt\n*.log\n')
            g('add', '-A'); g('commit', '-qm', 'base')
            g('checkout', '-qb', 'feature')
            open(os.path.join(pan, 'parts', '94y_feature_test.py'), 'w').write('FEATURE_TEST = 1\n')
            g('add', '-A'); g('commit', '-qm', 'feature'); g('checkout', '-q', '-')
            time.sleep(3)                                         # the checkout back put the files as they were: settle
            s0 = get(port, '/api/x/update-gate'); post(port, {'action': 'cancel'}); base_pid = s0.get('pid')
            r = post(port, {'action': 'merge', 'branch': 'feature'})
            check('a merge is queued and waits for the running job', 'waits for' in (r.get('message') or '') and not os.path.isfile(os.path.join(pan, 'parts', '94y_feature_test.py')), r)
            os.remove(os.path.join(tmp, 'ug-test-busy.txt'))
            s = wait(lambda: (lambda j: j if j.get('pid') not in (None, base_pid) else None)(get(port, '/api/x/update-gate')), 40)
            check('then merged and handed over', bool(s) and os.path.isfile(os.path.join(pan, 'parts', '94y_feature_test.py')), get(port, '/api/x/update-gate'))
            if s: pids.append(s['pid'])
            r = post(port, {'action': 'merge', 'branch': 'nope; rm -rf'}); check('a bad branch name is refused', 'branch' in r.get('_err', ''), r)

            # 10b. (Fable B1) a merged branch whose code does not compile: refused, the gate goes back to idle and the runner
            #      keeps taking requests (gate 2 pauses the runner while 'merging')
            g('checkout', '-qb', 'badfeature')
            open(os.path.join(pan, 'parts', '94y_bad_test.py'), 'w').write('def broken(:\n')
            g('add', '-A'); g('commit', '-qm', 'bad'); g('checkout', '-q', '-')
            time.sleep(3); post(port, {'action': 'cancel'}); base_pid = get(port, '/api/x/update-gate').get('pid')
            r = post(port, {'action': 'merge', 'branch': 'badfeature'})
            s = wait(lambda: (lambda j: j if 'compile' in (j.get('error') or '') else None)(get(port, '/api/x/update-gate')), 30)
            check('B1: a merge that does not compile is refused, same copy', bool(s) and s['pid'] == base_pid, s or get(port, '/api/x/update-gate'))
            time.sleep(2); s = get(port, '/api/x/update-gate'); tk = post(port, {'action': 'take'}, '/api/x/ug-test')
            check('B1: ...the gate is idle again and the runner takes requests', s.get('state') == 'idle' and tk.get('taken') is True, (s.get('state'), tk))
            g('rm', '-q', os.path.join('Panel', 'parts', '94y_bad_test.py')); g('commit', '-qm', 'fix')
            s = wait(lambda: (lambda j: j if j.get('pid') not in (None, base_pid) else None)(get(port, '/api/x/update-gate')), 60)
            check('B1: once fixed on disk it goes in by itself', bool(s), get(port, '/api/x/update-gate'))
            if s: pids.append(s['pid'])

        # 11. gate 2: game work keeps running through an update. A chat holds a PC that is not the hub, and two runner jobs
        #     wait on a Neuron (node_run on another PC): neither holds the update up; both go over to the new copy, which
        #     finishes them (one with its result, one at its deadline) - never "cut off".
        T = lambda: post(port, {'action': 'state'}, '/api/x/ug-test')
        try: os.remove(os.path.join(tmp, 'ug-test-busy.txt'))
        except OSError: pass
        cbm.post('game-chat', ['am5:unity', 'am5:2060s'], 'Unity build on the AM5', cbm.now_dt() + __import__('datetime').timedelta(minutes=30), 'am5', '', os.path.join(tmp, 'Callosum'))
        c1 = post(port, {'action': 'carry', 'tag': 'ugcarry1', 'cmd_for': 'fakenode1'}, '/api/x/ug-test')
        c2 = post(port, {'action': 'carry', 'tag': 'ugcarry2', 'wait': 30}, '/api/x/ug-test')
        check('test hook: two carryable runner jobs made', bool(c1.get('cid')) and bool(c2.get('cid')), (c1, c2))
        st = T()
        check('busy_jobs still lists the waiting lane (Restart button unchanged)', any('TESTPC' in b for b in st.get('busy', [])), st)
        check('the gate does not count a lane that only waits on a Neuron', not any('TESTPC' in b for b in st.get('gate_busy', [])), st)
        cbm.post('hub-chat', ['dell:runner'], 'a hub build', cbm.now_dt() + __import__('datetime').timedelta(minutes=30), hub, '', os.path.join(tmp, 'Callosum'))
        base_pid = get(port, '/api/x/update-gate').get('pid'); post(port, {'action': 'cancel'})
        r = post(port, {'action': 'apply'})
        s = wait(lambda: (lambda j: j if j.get('state') == 'waiting' else None)(get(port, '/api/x/update-gate')), 10)
        check('S2: the board convention dell:runner counts as the hub whatever its PC name (%s)' % hub, bool(s) and any('hub-chat' in w for w in s['waiting_for']), s)
        check('with game work running, only the hub hold is waited for', bool(s) and s['waiting_for'] and all('hub-chat' in w for w in s['waiting_for']), s or get(port, '/api/x/update-gate'))
        cbm.release('hub-chat', root=os.path.join(tmp, 'Callosum'))
        s = wait(lambda: (lambda j: j if j.get('pid') not in (None, base_pid) else None)(get(port, '/api/x/update-gate')), 40)
        check('hub hold gone -> handed over while the AM5 hold and the runner jobs carry on', bool(s), get(port, '/api/x/update-gate'))
        if s: pids.append(s['pid'])
        st = wait(lambda: (lambda j: j if j.get('carry') else None)(T()), 10) or T()
        byt = {x['tag']: x for x in st.get('carry', [])}
        check('the new copy took both jobs over (same cid, marked carried)', byt.get('ugcarry1', {}).get('cid') == c1.get('cid') and byt.get('ugcarry1', {}).get('carried')
              and byt.get('ugcarry2', {}).get('cid') == c2.get('cid'), st)
        check('the unfetched command went over too', c1.get('cid') in (st.get('node_cmds') or {}).get('fakenode1', []), st)
        check('the carry file was taken and deleted', not os.path.isfile(os.path.join(tmp, 'Logs', 'panel', 'handoff-carry.json')))
        post(port, {'action': 'recover'}, '/api/x/ug-test')          # what runner_loop does at start (demo runs no runner loop)
        out1 = os.path.join(tmp, 'Claude-Tasks', 'out', 'ugcarry1.json')
        check('runner_recover did not mark the carried jobs cut off', not os.path.isfile(out1) and os.path.isfile(os.path.join(tmp, 'Claude-Tasks', 'in', 'running', 'ugcarry1.json')))
        post(port, {'action': 'result', 'cid': c1.get('cid'), 'out': 'built ok'}, '/api/x/ug-test')
        a1 = wait(lambda: (lambda p: json.load(open(p, encoding='utf-8')) if os.path.isfile(p) else None)(out1), 10)
        check('carried job answered: ok, its output, carried_over, not cut off', bool(a1) and a1.get('ok') and a1.get('out') == 'built ok' and a1.get('carried_over') is True
              and not a1.get('cut_off') and a1.get('cid') == c1.get('cid') and a1.get('request') == 'ugcarry1', a1)
        check('its request went to in\\done', os.path.isfile(os.path.join(tmp, 'Claude-Tasks', 'in', 'done', 'ugcarry1.json')))
        out2 = os.path.join(tmp, 'Claude-Tasks', 'out', 'ugcarry2.json')
        a2 = wait(lambda: (lambda p: json.load(open(p, encoding='utf-8')) if os.path.isfile(p) else None)(out2), 45)
        check('a carried job with no result ends "pending" at its deadline (as node_run does), carried_over', bool(a2) and a2.get('pending') and a2.get('carried_over') is True and not a2.get('cut_off'), a2)
        st = T()
        check('the lanes are free again and nothing is left carried', not any('TESTPC' in b for b in st.get('busy', [])) and not st.get('carry'), st)
        cbm.release('game-chat', root=os.path.join(tmp, 'Callosum'))

        # 12. the real path: a node_run request through run_task for a (fake) Neuron that has not fetched its command yet.
        #     The signed command goes over to the new copy, the Neuron fetches it there, its result comes back there.
        def beat(results=()):
            body = {'id': 'fakeneuron-ug1', 'name': 'UGTESTPC', 'neuron': '2.15.0', 'os': 'test', 'roles': [], 'hw': {}, 'results': list(results)}
            req = urllib.request.Request('http://127.0.0.1:%d/neuron/beat' % (port + 1), data=json.dumps(body).encode(), headers={'Content-Type': 'application/json'})
            try:
                with urllib.request.urlopen(req, timeout=10) as r: return json.loads(r.read())
            except Exception as e: return {'_err': str(e)}
        beat(); post(port, {'action': 'approve', 'nid': 'fakeneuron-ug1'}, '/api/x/ug-test'); b0 = beat()
        check('a fake Neuron checks in at the node door', b0.get('ok') and b0.get('accepted'), b0)
        r = post(port, {'action': 'run', 'tag': 'ugreal1', 'request': {'tool': 'node_run', 'node': 'UGTESTPC', 'script': 'echo hi', 'timeout': 60}}, '/api/x/ug-test')
        st = wait(lambda: (lambda j: j if any(x['tag'] == 'ugreal1' and x.get('cid') and x.get('phase') == 'waiting' for x in j.get('carry', [])) else None)(T()), 10) or T()
        cid = next((x['cid'] for x in st.get('carry', []) if x['tag'] == 'ugreal1'), None)
        check('run_task + node_run recorded the job as carryable (real wrappers), "waiting" once its command is queued', bool(cid), st)
        check('...and the gate does not wait for it', not any('UGTESTPC' in w for w in st.get('gate_busy', [])) and any('UGTESTPC' in w for w in st.get('busy', [])), st)
        base_pid = get(port, '/api/x/update-gate').get('pid')
        post(port, {'action': 'apply'})
        s = wait(lambda: (lambda j: j if j.get('pid') not in (None, base_pid) else None)(get(port, '/api/x/update-gate')), 40)
        check('handed over with the real job waiting', bool(s), get(port, '/api/x/update-gate'))
        if s: pids.append(s['pid'])
        post(port, {'action': 'recover'}, '/api/x/ug-test')
        b1 = wait(lambda: (lambda j: j if j.get('commands') else None)(beat()), 15) or {}
        got = [c for c in b1.get('commands') or [] if c.get('cmd') == cid]
        check('the new copy hands the Neuron the same signed command', bool(got) and ((got[0].get('args') or {}).get('signed') or {}).get('sig'), b1)
        beat([{'cmd': cid, 'ok': True, 'note': 'exit 0', 'out': 'hi from the neuron', 'code': 0, 'secs': 1}])
        outr = os.path.join(tmp, 'Claude-Tasks', 'out', 'ugreal1.json')
        a = wait(lambda: (lambda p: json.load(open(p, encoding='utf-8')) if os.path.isfile(p) else None)(outr), 10)
        check('the real job is answered by the new copy: ok, output, carried_over', bool(a) and a.get('ok') and a.get('out') == 'hi from the neuron' and a.get('carried_over') is True
              and a.get('node') and a.get('lane') == 'UGTESTPC', a)

        # 12b. the release updater waiting AT the gate must not keep the gate shut (gate 1 counted it: it never opened)
        post(port, {'action': 'update_busy', 'busy': 'waiting to install: checking'}, '/api/x/ug-test'); st = T()
        check('a release update waiting at the gate does not block it', any('waiting to install' in b for b in st['busy']) and not any('an update' in b for b in st['gate_busy']), st)
        post(port, {'action': 'update_busy', 'busy': 'installing 9.9'}, '/api/x/ug-test'); st = T()
        check('...but its file swap does', any('installing' in b for b in st['gate_busy']), st)
        post(port, {'action': 'update_busy', 'busy': ''}, '/api/x/ug-test')

        # 13. the old copy's last second ("leaving"): it takes no result of a carried job any more (it goes in the carry
        #     file), turns heartbeats away (a Neuron keeps its results and sends them again) and the workers' uploads.
        #     (node_admin is not carried any more - Fable S1 - so the admin helpers' polls are not turned away.)
        post(port, {'action': 'run', 'tag': 'ugleave', 'request': {'tool': 'node_run', 'node': 'UGTESTPC', 'script': 'echo hi', 'timeout': 60}}, '/api/x/ug-test')
        st = wait(lambda: (lambda j: j if any(x['tag'] == 'ugleave' and x.get('cid') for x in j.get('carry', [])) else None)(T()), 10) or T()
        c3 = {'cid': next((x['cid'] for x in st.get('carry', []) if x['tag'] == 'ugleave'), None)}
        post(port, {'action': 'leaving', 'on': True}, '/api/x/ug-test')
        post(port, {'action': 'result', 'cid': c3.get('cid')}, '/api/x/ug-test')
        time.sleep(1.5)
        pp = post(port, {'action': 'pop', 'cid': c3.get('cid')}, '/api/x/ug-test')      # as node_run's own loop would
        check('leaving: node_run does not take a carried job result (it stays for the carry file)', pp.get('still_there') and not pp.get('popped') and not os.path.isfile(os.path.join(tmp, 'Claude-Tasks', 'out', 'ugleave.json')), pp)
        bl = beat()
        check('leaving: heartbeats are turned away (the Neuron sends its results again)', '500' in str(bl.get('_err')), bl)
        req = urllib.request.Request('http://127.0.0.1:%d/neuron/g/glres?t=x' % (port + 1), data=b'x', headers={'Content-Type': 'text/plain'})
        try:
            with urllib.request.urlopen(req, timeout=5) as r: gs = r.status
        except urllib.error.HTTPError as e: gs = e.code
        check('leaving: Glia result uploads are told to come again', gs == 503, gs)
        post(port, {'action': 'leaving', 'on': False}, '/api/x/ug-test')
        out3 = os.path.join(tmp, 'Claude-Tasks', 'out', 'ugleave.json')
        a3 = wait(lambda: (lambda p: json.load(open(p, encoding='utf-8')) if os.path.isfile(p) else None)(out3), 10)
        check('not leaving any more: the result is taken as usual', bool(a3) and a3.get('ok') and not a3.get('carried_over') and a3.get('cid') == c3.get('cid'), a3)
        check('heartbeats welcome again', beat().get('ok') is True)

        # 14. (Fable B2) a slow leave (a task stuck 'finishing' for 40 s) is cut at the leave budget: the new copy still finds
        #     the carry file, finishes the carried job, and its node door is open
        c4 = post(port, {'action': 'carry', 'tag': 'ugslow', 'cmd_for': 'fakenode4'}, '/api/x/ug-test')
        post(port, {'action': 'slow_leave', 'secs': 40}, '/api/x/ug-test')
        base_pid = get(port, '/api/x/update-gate').get('pid'); post(port, {'action': 'cancel'}); t0 = time.time()
        post(port, {'action': 'apply'})
        s = wait(lambda: (lambda j: j if j.get('pid') not in (None, base_pid) else None)(get(port, '/api/x/update-gate')), 90)
        took = time.time() - t0
        check('B2: a slow leave still hands over, cut at the budget (%.0f s)' % took, bool(s) and took < 30, get(port, '/api/x/update-gate'))
        if s: pids.append(s['pid'])
        st = wait(lambda: (lambda j: j if any(x['tag'] == 'ugslow' for x in j.get('carry', [])) else None)(T()), 10) or T()
        check('B2: ...the new copy took the job and its command over', any(x['tag'] == 'ugslow' and x.get('carried') for x in st.get('carry', []))
              and c4.get('cid') in (st.get('node_cmds') or {}).get('fakenode4', []), st)
        check('B2: ...its node door is open', (st.get('node_door') or {}).get('tcp') and beat().get('ok') is True, st.get('node_door'))
        post(port, {'action': 'recover'}, '/api/x/ug-test')
        post(port, {'action': 'result', 'cid': c4.get('cid'), 'out': 'slow ok'}, '/api/x/ug-test')
        o4 = os.path.join(tmp, 'Claude-Tasks', 'out', 'ugslow.json')
        a4 = wait(lambda: (lambda p: json.load(open(p, encoding='utf-8')) if os.path.isfile(p) else None)(o4), 10)
        check('B2: ...and answers it, carried_over, not cut off', bool(a4) and a4.get('ok') and a4.get('carried_over') is True and not a4.get('cut_off'), a4)
        plog_txt = open(os.path.join(tmp, 'Logs', 'panel', 'panel.log'), encoding='utf-8', errors='replace').read() if os.path.isfile(os.path.join(tmp, 'Logs', 'panel', 'panel.log')) else ''
        check('B2: ...the log says the budget was reached', 'leave budget reached' in plog_txt)

        # 15. (Fable re-check R1) a release update has swapped its files: the restart goes in straight away, even with a hub hold
        #     and the owner's hold (they were waited for BEFORE the swap; Rollback-Update.ps1 would kill the panel at 45 min)
        cbm.post('p40-chat', ['dell:p40'], 'a picture test', cbm.now_dt() + __import__('datetime').timedelta(minutes=30), 'dell', '', os.path.join(tmp, 'Callosum'))
        post(port, {'action': 'hold', 'hours': 1})
        base_pid = get(port, '/api/x/update-gate').get('pid'); post(port, {'action': 'cancel'}); t0 = time.time()
        r = post(port, {'action': 'release_swapped'}, '/api/x/ug-test')
        s = wait(lambda: (lambda j: j if j.get('pid') not in (None, base_pid) else None)(get(port, '/api/x/update-gate')), 40)
        check('R1: after a release swap it hands over at once, holds or not (%.0f s)' % (time.time() - t0), bool(s) and time.time() - t0 < 30, (r, get(port, '/api/x/update-gate')))
        if s: pids.append(s['pid'])
        s = get(port, '/api/x/update-gate')
        check('R1: ...the owner hold is still set in the new copy (it holds the NEXT update)', bool(s.get('hold_until')), s)
        post(port, {'action': 'unhold'}); cbm.release('p40-chat', root=os.path.join(tmp, 'Callosum'))

        # 16. (Antigravity blocker) "Restart now" clicked twice at once, with a carried job: exactly one new copy, and the job
        #     ends carried_over (two copies: the second found no carry file and cut it off)
        c6 = post(port, {'action': 'carry', 'tag': 'ugdouble', 'cmd_for': 'fakenode6'}, '/api/x/ug-test')
        ldir = os.path.join(tmp, 'Logs', 'panel')
        logs0 = {f for f in os.listdir(ldir) if f.startswith('handoff-') and f.endswith('.log')}
        base_pid = get(port, '/api/x/update-gate').get('pid'); post(port, {'action': 'cancel'})
        answers = []
        ths = [threading.Thread(target=lambda: answers.append(post(port, {'action': 'now'}))) for _ in range(3)]
        for t in ths: t.start()
        for t in ths: t.join(20)
        s = wait(lambda: (lambda j: j if j.get('pid') not in (None, base_pid) else None)(get(port, '/api/x/update-gate')), 40)
        if s: pids.append(s['pid'])
        time.sleep(3)
        new_logs = {f for f in os.listdir(ldir) if f.startswith('handoff-') and f.endswith('.log')} - logs0
        check('three "Restart now" at once: handed over, ONE new copy started (%d)' % len(new_logs), bool(s) and len(new_logs) == 1,
              ([a.get('message') for a in answers], sorted(new_logs)))
        st = wait(lambda: (lambda j: j if any(x['tag'] == 'ugdouble' for x in j.get('carry', [])) else None)(T()), 10) or T()
        post(port, {'action': 'recover'}, '/api/x/ug-test')
        post(port, {'action': 'result', 'cid': c6.get('cid'), 'out': 'double ok'}, '/api/x/ug-test')
        o6 = os.path.join(tmp, 'Claude-Tasks', 'out', 'ugdouble.json')
        a6 = wait(lambda: (lambda p: json.load(open(p, encoding='utf-8')) if os.path.isfile(p) else None)(o6), 10)
        check('...the carried job ends carried_over, not cut off', bool(a6) and a6.get('ok') and a6.get('carried_over') is True and not a6.get('cut_off'), a6)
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
