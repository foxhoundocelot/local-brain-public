# modular_merge_prep.py - run once on an existing hub after the modular-core branch is merged, before the panel restart.
# The code no longer carries this hub's own owner id or agents folder; this writes them into site.json so nothing changes:
#   owner.id         = the account users.json marks as the owner (the code would find it by itself too; this pins it)
#   room.agents_dir  = the npm folder that holds the codex command, if one is found (<drive>:\Tools\agents or <Root>\agents)
# It never changes a value that is already set, keeps a copy of site.json first, and touches no other file.
#   python modular_merge_prep.py [Local-Brain root]           (default: the folder above Tools)
import os, sys, json, time, shutil, string
ROOT = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
SITE = os.path.join(ROOT, 'Panel', 'site.json')
USERS = os.path.join(ROOT, 'Brain', 'users.json')
def say(m): print('  ' + m)
print('Local-Brain merge prep (modular-core) for', ROOT)
try: site = json.load(open(SITE, encoding='utf-8-sig')) if os.path.isfile(SITE) else {}
except ValueError: print('  site.json does not read as JSON: nothing changed. Fix it first.'); sys.exit(1)
changed = False
if not (site.get('owner') or {}).get('id'):
    try: u = json.load(open(USERS, encoding='utf-8-sig'))
    except (OSError, ValueError): u = {}
    own = [k for k, v in (u or {}).items() if isinstance(v, dict) and v.get('owner')]
    if len(own) == 1: site.setdefault('owner', {})['id'] = own[0]; changed = True; say('owner.id set to the owner account in users.json')
    else: say('owner.id: no single owner account in users.json; left as it is (a new install uses "owner")')
else: say('owner.id already set')
if not (site.get('room') or {}).get('agents_dir'):
    cands = [os.path.join(ROOT, 'agents')] + [os.path.join('%s:\\' % d, 'Tools', 'agents') for d in string.ascii_uppercase if d not in 'AB']
    hit = next((c for c in cands if os.path.isfile(os.path.join(c, 'node_modules', '.bin', 'codex.cmd'))), '')
    if hit: site.setdefault('room', {})['agents_dir'] = hit; changed = True; say('room.agents_dir set to ' + hit)
    else: say('room.agents_dir: no codex command found in a Tools\\agents folder; the panel looks in <Root>\\agents and on PATH')
else: say('room.agents_dir already set')
if site.get('install', {}).get('profile'): say('install style already set: ' + site['install']['profile'])
else: say('install style: not set = studio (every page shows, as before)')
if changed:
    bak = SITE + '.before-modular-' + time.strftime('%Y%m%d-%H%M%S')
    if os.path.isfile(SITE): shutil.copy2(SITE, bak); say('copy kept: ' + os.path.basename(bak))
    with open(SITE, 'w', encoding='utf-8', newline='') as f: json.dump(site, f, indent=1)
    say('site.json saved')
else: say('nothing to change')
# the maker's hub only: its own cluster values that moved out of the shipped code (incl. the add-ons' share, build PCs and Eyes PC)
rs = os.path.join(ROOT, 'Tools', 'repo_split_site.py')
if os.path.isfile(rs):
    import subprocess
    say('running repo_split_site.py (adds only what is missing):')
    subprocess.run([sys.executable, rs], env=dict(os.environ, LOCALAI_ROOT=ROOT))
