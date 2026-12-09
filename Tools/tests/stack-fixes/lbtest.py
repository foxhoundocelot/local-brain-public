# Loads the panel parts (not 95_main) into a namespace with LOCALAI_ROOT pointed at a temp folder, in demo mode.
# Usage: from lbtest import load; ns = load(root, prepare=fn)
import os, sys, tempfile, json
PANEL = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', 'Panel')
def load(root=None, prepare=None, stop_before='95_'):
    root = root or tempfile.mkdtemp(prefix='lbt_')
    os.environ['LOCALAI_ROOT'] = root
    for d in ('Panel', 'Neuron/Neuron', 'Old/settings', 'Keys'): os.makedirs(os.path.join(root, d), exist_ok=True)
    if prepare: prepare(root)
    # repo split (Nov 27): this cluster's PCs moved from the code's defaults into site.json. Tests get the same values the
    # maker's hub gets from Tools\repo_split_site.py (only the keys a test's own site.json does not set).
    sp = os.path.join(root, 'Panel', 'site.json')
    try: site = json.load(open(sp, encoding='utf-8-sig')) if os.path.isfile(sp) else {}
    except ValueError: site = None
    if isinstance(site, dict):
        rs = {'__file__': os.path.join(PANEL, '..', 'Tools', 'repo_split_site.py')}; exec(open(os.path.join(PANEL, '..', 'Tools', 'repo_split_site.py'), encoding='utf-8').read().split('def get(')[0], rs)
        for k, v in rs['WANT'].items():
            if not (k.startswith('cluster.') or k == 'storage.unity_inbox'): continue
            d = site; ks = k.split('.')
            for x in ks[:-1]: d = d.setdefault(x, {})
            d.setdefault(ks[-1], v)
        with open(sp, 'w', encoding='utf-8') as f: json.dump(site, f, indent=1)
    sys.argv = [os.path.join(PANEL, 'panel.py'), '--demo', '--port', '8399']
    if PANEL not in sys.path: sys.path.insert(0, PANEL)
    ns = {'__file__': os.path.join(PANEL, 'panel.py'), '__name__': 'lbtest'}
    parts = os.path.join(PANEL, 'parts')
    for f in sorted(os.listdir(parts)):
        if not f.endswith('.py') or f >= stop_before: continue
        p = os.path.join(parts, f)
        exec(compile(open(p, encoding='utf-8').read(), p, 'exec'), ns)
    ns['_ROOT'] = root
    return ns
