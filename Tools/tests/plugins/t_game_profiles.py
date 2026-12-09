# t_game_profiles.py [folder ...] - checks Game test loop profiles without running them: valid JSON, known step kinds, every
# {placeholder} filled once the inputs are given, board parts well formed, warned steps off by default, scripts/commands present.
# Default folders: the plug-in's own profiles, <root>\Plugins\*\test-profiles and <root>\Staged\plugins\*\files\test-profiles.
import os, sys, re, json, glob
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from fakeapi import load_plugin, Checker
check = Checker()
REPO = os.path.realpath(os.path.join(HERE, '..', '..', '..'))
PLUG = os.path.join(REPO, 'Panel', 'plugins', 'unity-test-loop')
LIVE = os.environ.get('LOCALAI_ROOT') or r'C:\LocalAI'
folders = sys.argv[1:] or [os.path.join(PLUG, 'profiles')] + glob.glob(os.path.join(LIVE, 'Plugins', '*', 'test-profiles')) + glob.glob(os.path.join(LIVE, 'Staged', 'plugins', '*', 'files', 'test-profiles'))
api, meta, ns = load_plugin(PLUG, cfg={'root': LIVE})
fill, kinds = ns['fill'], ns['STEP_KINDS']
n = 0
for d in folders:
    for f in sorted(glob.glob(os.path.join(d, '*.json'))):
        n += 1; name = os.path.relpath(f, LIVE)
        try: p = json.load(open(f, encoding='utf-8-sig'))
        except ValueError as e: check(name + ' is JSON', False, e); continue
        check(name + ' id', bool(re.match(r'^[a-z0-9][a-z0-9-]{1,40}$', p.get('id', ''))))
        vars_ = {'python': 'py', 'root': LIVE, 'video_check': 'vc.py', 'comment_check': 'cc.py', 'run': 'x-1208-000000', 'pack': 'packdir', 'plugin_tools': 'tools'}
        vars_.update({k: str(v) for k, v in (p.get('vars') or {}).items()})
        for i in p.get('inputs') or []: vars_[i['id']] = i.get('default') or 'given'
        for k in list(vars_): vars_[k] = fill(vars_[k], vars_)
        left = set()
        for s in p.get('steps') or []:
            check('%s/%s kind' % (name, s.get('id')), s.get('kind', 'node') in kinds, s.get('kind'))
            if s.get('warn'): check('%s/%s warned step is off by default' % (name, s['id']), s.get('default') is False)
            k = s.get('kind', 'node')
            if k == 'node': check('%s/%s has a script' % (name, s['id']), bool(s.get('script')))
            if k == 'hub': check('%s/%s has a command' % (name, s['id']), bool(s.get('cmd')))
            texts = [s.get('script', ''), s.get('pc', ''), s.get('path', '')] + list(s.get('cmd') or []) + [x for pr in s.get('items') or [] for x in pr]
            for t in texts: left |= set(re.findall(r'\{([a-z_][a-z0-9_]*)/?\}', fill(t, vars_)))
        for h in p.get('holds') or []:
            check('%s hold %s' % (name, h), bool(re.match(r'^[a-z0-9][a-z0-9_.:-]{1,40}$', fill(h, vars_))))
        left |= set(re.findall(r'\{([a-z_][a-z0-9_]*)/?\}', fill((p.get('results') or {}).get('folder', ''), vars_)))
        check('%s: every placeholder is filled' % name, not left, left)
check('found some profiles', n >= 2, folders)
print('%d profiles checked' % n)
check.done('t_game_profiles')
