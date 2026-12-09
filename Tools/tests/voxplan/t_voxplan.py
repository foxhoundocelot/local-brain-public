"""t_voxplan.py - tests for Panel\\parts\\89zt_voxplan.py without restarting Local-Brain.
The part is loaded on its own with small stand-ins for the panel's helpers. The writer is a stand-in too (no tokens
spent); node_run goes through the LIVE task runner (Claude-Tasks\\in -> out), so the build test really builds on the Z440.

    python Tools\\tests\\voxplan\\t_voxplan.py [--no-build] [--on msi|z440]
"""
import os, sys, json, time, re, types, tempfile, shutil, threading, subprocess

ROOT = os.environ.get('LOCALAI_ROOT', r'C:\LocalAI')
HERE = os.path.dirname(os.path.abspath(__file__))
PART = os.path.normpath(os.path.join(HERE, '..', '..', '..', 'Panel', 'plugins', 'voxel-studio', 'parts', '89zt_voxplan.py'))
TMP = tempfile.mkdtemp(prefix='t_voxplan_')
RESULTS = []

GOOD = {"plan": "config", "name": "TVoxplan_Van", "builder": "cars.van", "settings": {"colour": "white"}, "note": "all as asked"}
BAD = {"plan": "config", "name": "TVoxplan Van", "builder": "cars.vann", "settings": {"colour": "whte"}}


def runner_node_run(node, script, timeout=120, wait=0):
    """stand-in for the panel's node_run: the same request through the live task runner"""
    tag = 't-voxplan-%d' % (int(time.time() * 1000) % 100000000)
    tin, tout = os.path.join(ROOT, 'Claude-Tasks', 'in'), os.path.join(ROOT, 'Claude-Tasks', 'out')
    with open(os.path.join(tin, tag + '.tmp'), 'w', encoding='utf-8') as f:
        json.dump({'tool': 'node_run', 'node': node, 'script': script, 'timeout': timeout, 'wait': wait}, f)
    os.replace(os.path.join(tin, tag + '.tmp'), os.path.join(tin, tag + '.json'))
    t0 = time.time()
    while time.time() - t0 < timeout + 120:
        p = os.path.join(tout, tag + '.json')
        if os.path.isfile(p):
            time.sleep(1)
            return json.load(open(p, encoding='utf-8'))
        time.sleep(3)
    return {'ok': False, 'err': 'runner did not answer'}


def site(path, default=None):
    """as the panel's site(): a key of the hub's Panel\\site.json (this checkout's, else the live one: a worktree has none,
    the file is not in git). This test builds on the real cluster, so it needs the real share and build PCs."""
    for p in (os.path.join(HERE, '..', '..', '..', 'Panel', 'site.json'), r'C:\LocalAI\Panel\site.json'):
        if os.path.isfile(p):
            v = json.load(open(p, encoding='utf-8'))
            for k in path.split('.'):
                if not isinstance(v, dict) or k not in v: v = None; break
                v = v[k]
            if v is not None: return v
            break
    # not in site.json yet (Tools\repo_split_site.py adds it): this cluster's values from that script
    sys.path.insert(0, os.path.join(HERE, '..', '..'))
    try:
        import repo_split_site
        return repo_split_site.WANT.get(path, default)
    except ImportError:
        return default


def load_part(replies):
    """the part in a namespace with stand-ins; replies = the stand-in writer's answers, in order"""
    g = {'__name__': 'voxplan_test', 'J': os.path.join, 'ROOT': TMP, 'CFG': {}, 'os': os, 'json': json, 'time': time,
         'save_json': lambda p, o: json.dump(o, open(p, 'w', encoding='utf-8'), indent=1),
         'load_json': lambda p, d: json.load(open(p, encoding='utf-8')) if os.path.isfile(p) else d,
         'claude_ready': lambda: True, 'node_run': runner_node_run,
         'ext_runner_tool': lambda n, f: g.setdefault('_tools', {}).__setitem__(n, f),
         'ext_busy_check': lambda f: g.setdefault('_busy', []).append(f),
         'site': site}                                                  # the hub's site.json (modular merge: NameError before)
    it = iter(replies)
    g['chat_once'] = g['claude_once'] = lambda msgs, **k: next(it)
    os.makedirs(os.path.join(TMP, 'Logs'), exist_ok=True)
    exec(compile(open(PART, encoding='utf-8').read(), PART, 'exec'), g)
    return g


def test(fn):
    try: msg = fn(); ok = True
    except AssertionError as e: ok, msg = False, str(e)
    except Exception as e: ok, msg = False, '%s: %s' % (type(e).__name__, e)
    RESULTS.append(ok); print('%s  %-22s %s' % ('PASS' if ok else 'FAIL', fn.__name__, msg or ''), flush=True)


def t_compiles():
    subprocess.run([sys.executable, '-m', 'py_compile', PART], check=True)
    g = load_part([])
    assert 'voxplan' in g['_tools'], 'runner tool not registered'
    return 'compiles, registers runner tool voxplan + a busy check'


def t_context():
    g = load_part([])
    c = g['_tools']['voxplan']({'action': 'context', 'request': 'a black hearse'})
    assert not c.get('error'), c.get('error')
    assert 'hearse' in c['user'].lower() and 'cabin.hearse_panel' in c['user'] and 'Choosing' in c['system'], 'context is missing something'
    return 'finder + builders + parts given (%d characters, prompt v%s)' % (len(c['user']), c.get('prompt_v'))


def t_check():
    g = load_part([])
    ok = g['_tools']['voxplan']({'action': 'check', 'plan': GOOD})
    bad = g['_tools']['voxplan']({'action': 'check', 'plan': BAD})
    assert ok.get('ok') and not ok.get('problems'), ok
    assert not bad.get('ok') and len(bad['problems']) == 2, bad
    return 'good plan OK; bad plan -> %d sentences: %s' % (len(bad['problems']), bad['problems'][0][:80])


def t_loop_no_build():
    g = load_part(['Sure! ```json\n' + json.dumps(BAD) + '\n```', json.dumps(GOOD)])
    r = g['_tools']['voxplan']({'action': 'make', 'request': 'a white van', 'writer': 'opus', 'build': False})
    assert not r.get('error'), r.get('error')
    assert r['check'] and len(r['rounds']) == 2 and len(r['rounds'][0]['problems']) == 2, r
    d = os.path.join(TMP, 'Workspace', 'voxplan', r['id'])
    assert os.path.isfile(os.path.join(d, 'final_plan.json')) and os.path.isfile(os.path.join(d, 'round1_reply.txt')), 'files missing'
    return 'round 1 refused (%d problems), round 2 accepted; files in Workspace\\voxplan\\%s' % (len(r['rounds'][0]['problems']), r['id'])


def t_antigravity_writer():
    g = load_part([])
    r = g['_tools']['voxplan']({'action': 'make', 'request': 'a white van', 'writer': 'antigravity'})
    assert 'MCP tools' in (r.get('error') or ''), r
    return 'refused with the hint to use the MCP tools'


def t_routing():
    g = load_part([])
    assert g['vp_node']({'plan': 'set'}, 'msi')[0] == 'z440', 'a set plan must build on the Z440'
    assert g['vp_node'](GOOD)[0] == g['CFG']['voxplan_build_on'] and g['vp_node'](GOOD, 'z440')[0] == 'z440'
    return 'set plans -> z440; others -> %s unless "on" says otherwise' % g['CFG']['voxplan_build_on']


ON = sys.argv[sys.argv.index('--on') + 1] if '--on' in sys.argv else None


def t_build():
    g = load_part([])
    r = g['_tools']['voxplan']({'action': 'build', 'plan': GOOD, 'on': ON})
    assert not r.get('error'), r.get('error')
    assert r.get('status') == 'PASS', '%s\n%s' % (r.get('status'), r.get('text', '')[-600:])
    assert r.get('sheet') and os.path.isfile(r['sheet']), 'no sheet: %s' % r.get('sheet')
    return 'built on %s: QA PASS, sheet %s' % (r.get('on'), r['sheet'])


if __name__ == '__main__':
    tests = [t_compiles, t_context, t_check, t_loop_no_build, t_antigravity_writer, t_routing] + ([] if '--no-build' in sys.argv else [t_build])
    for t in tests: test(t)
    keep = os.path.join(ROOT, 'Claude-Tasks', 'voxpipe-read', 'voxplan-test')
    shutil.rmtree(keep, ignore_errors=True)
    shutil.copytree(TMP, keep, dirs_exist_ok=True)                # the test's own files, for a look
    shutil.rmtree(TMP, ignore_errors=True)
    print('%d/%d PASS' % (sum(RESULTS), len(RESULTS)))
    sys.exit(0 if all(RESULTS) else 1)
