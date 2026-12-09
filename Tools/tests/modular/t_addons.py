# t_addons.py - modular-core phase 3 (Dec 4 2026): the owner's pipelines as built-in add-ons (Panel\plugins\<id>). A hub from
# before the styles (nothing saved) keeps all three on; a new install (a style saved) starts with them off and the core still works
# on the fallbacks (93_addon_fallbacks.py); one add-on turned on brings back exactly its parts. Demo panel parts, temp folders.
import os, sys, json
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'stack-fixes'))
from lbtest import load
ok = bad = 0
def check(name, cond, extra=''):
    global ok, bad
    if cond: ok += 1
    else: bad += 1; print('FAIL', name, extra)
def site(d):
    def prep(root): json.dump(d, open(os.path.join(root, 'Panel', 'site.json'), 'w'))
    return prep
ADDONS = ('3d-asset-pipeline', 'game-playtest', 'voxel-studio')

print('== a hub from before the styles: every add-on on, as before')
ns = load()
P = ns['PLUGINS']
check('all three built-in add-ons found', all(a in P and P[a]['builtin'] for a in ADDONS), sorted(P))
check('all three on and loaded', all(P[a]['on'] and P[a]['loaded'] and not P[a]['error'] for a in ADDONS), {a: P[a]['error'] for a in ADDONS if a in P})
check('PULL / LIST commands are back', ns['room_pull_cmds']('PULL NOTES kc') == [('PULL', 'NOTES kc')])
check('Eyes seat and Bug Fix preset are back', 'eyes' in ns['ROOM_SEATS'] and 'bugfix' in ns['ROOM_PRESETS'])
check('the real Eyes state (not the fallback)', 'game-playtest' not in ns['room_eyes_state']()[1])
check('voxel plans runner tool', 'voxplan' in ns['EXT']['runner'])
check('3D: the real tsg_is_prop and shape page script', ns['tsg_is_prop'].__code__.co_filename.endswith('89z_triposg.py') and any('shape3d' in s for s in ns['EXT']['scripts']))
check('unity loop state', 'unity_loop_state' in ns)

print('== a new solo install: add-ons off, the core runs on the fallbacks')
ns = load(prepare=site({'install': {'profile': 'solo'}, 'first_run_done': True}))
P = ns['PLUGINS']
check('all three off', all(a in P and not P[a]['on'] and not P[a]['loaded'] for a in ADDONS))
check('no PULL command, no help text about it', ns['room_pull_cmds']('PULL NOTES kc') == [] and 'PULL' not in ns['room_pull_help']({'checked': []}, 'minerva'))
check('no Eyes seat, no Bug Fix preset', 'eyes' not in ns['ROOM_SEATS'] and 'bugfix' not in ns['ROOM_PRESETS'] and 'eyes' not in ns['ROOM_ORDER'])
check('Eyes fallback answers', ns['room_eyes_node']() is None and ns['room_eyes_state']()[0] is False)
check('3D fallbacks answer', ns['s3d_jobs_txt']() == {} and ns['tsg_is_prop']('x') is False)
check('no voxel runner tool, no 3D page script', 'voxplan' not in ns['EXT']['runner'] and not any('shape3d' in s or 'mvpaint' in s for s in ns['EXT']['scripts']))
check('no unity loop', 'unity_loop_state' not in ns)
R = ns['room_get']('solo-room'); ns['room_api_post'](None, {'action': 'say', 'room': 'solo-room', 'text': 'hello'})
import time
for _ in range(100):
    if any(x['from'] == 'minerva' for x in R['lines']): break
    time.sleep(0.05)
check('a Board Room still answers', any(x['from'] == 'minerva' for x in R['lines']), [x['text'][:60] for x in R['lines']])
r = ns['room_prompt'](R, 'minerva')
check('a seat prompt still builds (doorway sizes from the fallback)', isinstance(r, list) and r)
try: ns['early_tick'](); check('the card-slot early start runs with no 3D add-on', True)
except Exception as e: check('the card-slot early start runs with no 3D add-on', False, repr(e))
class _H:
    def local_only(self): return True
    client_address = ('127.0.0.1', 0); headers = {}
try: r = ns['pch_state_pub'](_H()); check('PC help state without the unity loop (no unity key)', isinstance(r, dict) and 'unity' not in r, sorted(r)[:5])
except Exception as e: check('PC help state without the unity loop', False, repr(e))

print('== the same install with game-playtest turned on')
ns = load(prepare=site({'install': {'profile': 'solo'}, 'first_run_done': True, 'plugins': {'game-playtest': True}}))
P = ns['PLUGINS']
check('only game-playtest loaded', P['game-playtest']['loaded'] and not P['voxel-studio']['loaded'] and not P['3d-asset-pipeline']['loaded'])
check('its command and seat are back', ns['room_pull_cmds']('LIST SHOTS') == [('LIST', 'SHOTS')] and 'eyes' in ns['ROOM_SEATS'])

print('== studio install: still off until turned on (a new install picks its add-ons)')
ns = load(prepare=site({'install': {'profile': 'studio'}, 'first_run_done': True}))
check('off', not any(ns['PLUGINS'][a]['loaded'] for a in ADDONS))
check('the Plugins page lists them as built-in, off', all(any(p['id'] == a and p['builtin'] and not p['on'] for p in ns['plugins_state']()['plugins']) for a in ADDONS))

print('%d ok, %d failed' % (ok, bad))
sys.exit(1 if bad else 0)
