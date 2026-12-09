"""t_voxplan_page.py - tests for Panel\\plugins\\voxel-studio\\parts\\89zu_voxplan_page.py (the "Voxel plans" tab) without restarting Local-Brain.
Loads 89zt_voxplan.py and 89zu_voxplan_page.py together with small stand-ins for the panel's helpers; nothing is built
(vp_make is a stand-in) and no tokens are spent.

    python Tools\\tests\\voxplan\\t_voxplan_page.py
"""
import re, threading
import os, sys, json, time, re, tempfile, threading, subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
PANEL = os.path.normpath(os.path.join(HERE, '..', '..', '..', 'Panel'))
PARTS = os.path.join(PANEL, 'plugins', 'voxel-studio', 'parts')          # Dec 5: the page is part of the voxel-studio add-on
TMP = tempfile.mkdtemp(prefix='t_voxplan_page_')
RESULTS = []


def site(path, default=None):
    """the panel's site() over the hub's site.json; keys not there yet come from Tools\\repo_split_site.py (this cluster)"""
    for p in (os.path.join(PANEL, 'site.json'), r'C:\LocalAI\Panel\site.json'):
        if os.path.isfile(p):
            v = json.load(open(p, encoding='utf-8'))
            for k in path.split('.'):
                if not isinstance(v, dict) or k not in v: v = None; break
                v = v[k]
            if v is not None: return v
            break
    sys.path.insert(0, os.path.join(HERE, '..', '..'))
    try:
        import repo_split_site
        return repo_split_site.WANT.get(path, default)
    except ImportError:
        return default


def load(owner=True):
    routes = {}
    g = {'__name__': 'voxplan_page_test', 'J': os.path.join, 'ROOT': TMP, 'HERE': PANEL, 'CFG': {}, 'os': os, 'json': json, 'time': time,
         'save_json': lambda p, o: json.dump(o, open(p, 'w', encoding='utf-8'), indent=1),
         'load_json': lambda p, d: json.load(open(p, encoding='utf-8')) if os.path.isfile(p) else d,
         'claude_ready': lambda: True, 'node_run': lambda *a, **k: {}, 'chat_once': None, 'claude_once': None,
         'ext_runner_tool': lambda n, f: None, 'ext_busy_check': lambda f: None,
         'ext_route': lambda m, p, f: routes.__setitem__((m, p), f), 'ext_page_script': lambda p: routes.__setitem__(('PAGE', p), True),
         'is_owner': lambda: owner, 'plog': lambda *a: None, 'threading': threading, 're': re,
         'site': site}
    os.makedirs(os.path.join(TMP, 'Logs'), exist_ok=True)
    for f in ('89zt_voxplan.py', '89zu_voxplan_page.py'):
        p = os.path.join(PARTS, f)
        exec(compile(open(p, encoding='utf-8').read(), p, 'exec'), g)
    return g, routes


def test(fn):
    try: msg = fn(); ok = True
    except AssertionError as e: ok, msg = False, str(e)
    except Exception as e: ok, msg = False, '%s: %s' % (type(e).__name__, e)
    RESULTS.append(ok); print('%s  %-22s %s' % ('PASS' if ok else 'FAIL', fn.__name__, msg or ''), flush=True)


def t_compiles():
    for f in ('89zu_voxplan_page.py',):
        subprocess.run([sys.executable, '-m', 'py_compile', os.path.join(PARTS, f)], check=True)
    g, r = load()
    need = {('GET', '/api/x/voxplan'), ('POST', '/api/x/voxplan'), ('GET', '/api/x/voxplan/sheet'), ('GET', '/x/voxplan.js'), ('PAGE', '/x/voxplan.js')}
    assert need <= set(r), 'missing routes: %s' % (need - set(r))
    assert os.path.isfile(os.path.join(PANEL, 'ui', 'x_voxplan.js')), 'ui\\x_voxplan.js missing'
    js = open(os.path.join(PANEL, 'ui', 'x_voxplan.js'), encoding='utf-8').read()
    html = open(os.path.join(PANEL, 'panel.html'), encoding='utf-8').read()
    ids = set(re.findall(r"""\$e\('([A-Za-z][\w-]*)'\)|card\('([A-Za-z][\w-]*)'\)|id="([A-Za-z][\w-]*)\"""", js))
    ids = {x for t in ids for x in t if x}
    clash = sorted(i for i in ids if re.search(r'id="%s"' % re.escape(i), html))
    assert not clash, 'ids already used in panel.html: %s' % ', '.join(clash)
    pj = json.load(open(os.path.join(PARTS, '..', 'plugin.json'), encoding='utf-8'))
    assert '89zu_voxplan_page.py' in pj['parts'], 'the page is not in the add-on\'s plugin.json parts'
    assert not os.path.isfile(os.path.join(PANEL, 'parts', '89zu_voxplan_page.py')), 'a copy is still in Panel\\parts'
    return 'compiles, 4 routes + page script, ui\\x_voxplan.js there, listed in the add-on'


def t_state():
    g, r = load()
    rid = '20261204-050000-a-black-hearse'
    d = os.path.join(g['VP_WORK'], rid); os.makedirs(d, exist_ok=True)
    json.dump({'id': rid, 'request': 'a black hearse', 'writer': 'opus', 'check': True, 'seconds': 21.5, 'note': 'all as asked',
               'rounds': [{}], 'built': {'status': 'PASS', 'sheet': os.path.join(d, 'sheet.png')}}, open(os.path.join(d, 'result.json'), 'w'))
    open(os.path.join(d, 'sheet.png'), 'wb').write(b'\x89PNG\r\n')
    s = r[('GET', '/api/x/voxplan')](None, {})
    assert s['writers'] == ['local', 'opus'] or set(s['writers']) == {'local', 'opus'}, s['writers']
    assert 'msi' in s['build_pcs'] and 'z440' in s['build_pcs'], s['build_pcs']
    it = s['recent'][0]
    assert it['has_sheet'] and it['built'] == 'PASS', it
    f = r[('GET', '/api/x/voxplan/sheet')](None, {'id': [rid]})
    assert isinstance(f, tuple) and f[0] == 'FILE' and f[1].endswith('sheet.png'), f
    bad = r[('GET', '/api/x/voxplan/sheet')](None, {'id': ['..\\..\\Keys']})
    assert isinstance(bad, dict) and bad.get('_status') == 404, bad
    return 'state lists writers, build PCs, recent with sheet; sheet served; a path trick refused'


def t_make():
    g, r = load()
    calls = []
    def fake_make(req, writer, build, parts, on, page=False):
        calls.append((req, writer, on)); time.sleep(0.3); return {}
    g['vp_make'] = fake_make
    post = r[('POST', '/api/x/voxplan')]
    out = post(None, {'request': 'a beat-up blue pickup', 'writer': 'local', 'on': 'z440'})
    assert 'Making' in out['message'], out
    try:
        post(None, {'request': 'another one', 'writer': 'opus'}); raise AssertionError('a second make while busy was not refused')
    except RuntimeError as e:
        assert 'already' in str(e), e
    time.sleep(0.8)
    assert calls == [('a beat-up blue pickup', 'local', 'z440')], calls
    assert g['VP_PAGE']['running'] is None, g['VP_PAGE']
    for bad, why in (({'request': 'ab'}, 'Say what'), ({'request': 'a cow', 'writer': 'antigravity'}, 'Writer'),
                     ({'request': 'a cow', 'on': 'am5'}, 'No build PC'), ({'request': 'x' * 601}, 'under 600')):
        try: post(None, bad); raise AssertionError('accepted %s' % bad)
        except RuntimeError as e: assert why in str(e), e
    return 'runs vp_make in the background with writer + PC; busy, short, too long, bad writer, bad PC refused'


def t_owner_only():
    g, r = load(owner=False)
    try:
        r[('POST', '/api/x/voxplan')](None, {'request': 'a cow'}); raise AssertionError('a guest could make plans')
    except PermissionError:
        pass
    return 'only the owner can make'


def t_error_shown():
    g, r = load()
    def boom(*a, **k): raise RuntimeError('Opus needs Hybrid mode')
    g['vp_make'] = boom
    r[('POST', '/api/x/voxplan')](None, {'request': 'a cow', 'writer': 'opus'})
    time.sleep(0.4)
    s = r[('GET', '/api/x/voxplan')](None, {})
    assert 'Hybrid' in s['error'] and s['running'] is None, s
    return 'a failed make shows its error on the page'



def t_one_at_a_time():
    g, r = load()
    g['VP_STATE']['busy'] = 'a hearse (opus)'
    try:
        g['vp_make']('a cow', 'local'); raise AssertionError('vp_make started a second plan')
    except RuntimeError as e:
        assert 'already' in str(e), e
    g['VP_STATE']['busy'] = ''
    g['VP_PAGE']['running'] = 'a pickup (local)'
    g['vp_context'] = lambda *a, **k: (_ for _ in ()).throw(AssertionError('got past the busy check'))
    try:
        g['vp_make']('a cow', 'local'); raise AssertionError('vp_make ran beside the page')
    except RuntimeError as e:
        assert 'already' in str(e), e
    return 'vp_make refuses a second plan (runner busy, or the page making one)'


if __name__ == '__main__':
    for t in (t_compiles, t_state, t_make, t_owner_only, t_error_shown, t_one_at_a_time): test(t)
    print('%d/%d PASS' % (sum(RESULTS), len(RESULTS)))
    sys.exit(0 if all(RESULTS) else 1)
