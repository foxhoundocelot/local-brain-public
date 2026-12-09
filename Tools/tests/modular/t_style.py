# t_style.py - modular-core phase 1 (Dec 4 2026): install style (solo / home / studio), owner id from data not code, the agents
# folder default, Board Room seats that are not set up here, Connect your plans. Demo panel parts in temp folders.
import os, sys, json
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'stack-fixes'))
from lbtest import load
ok = bad = 0
def check(name, cond):
    global ok, bad
    if cond: ok += 1
    else: bad += 1; print('FAIL', name)

def site_prep(d):
    def prep(root):
        with open(os.path.join(root, 'Panel', 'site.json'), 'w', encoding='utf-8') as f: json.dump(d, f)
    return prep

print('== style: nothing saved = studio (an existing cluster keeps every page)')
ns = load()
check('default style is studio', ns['install_style']() == 'studio' and ns['style_pages_hidden']() == [])
check('studio adds nothing to the Features hides', set(ns['navuse_state']()['hidden']) == set(ns['features_pages_hidden']()))
r = ns['style_set']({'style': 'solo'})
check('solo saved in site.json', json.load(open(ns['SITE_FILE'], encoding='utf-8'))['install']['profile'] == 'solo' and r['style'] == 'solo')
h = set(ns['navuse_state']()['hidden'])
check('solo hides cluster and studio pages', {'neurons', 'files', 'status', 'queue', 'cards', 'jobs', 'make', 'night', 'engines3d'} <= h)
check('solo keeps chat, rooms, library, handoffs', not set(ns['style_pages_hidden']()) & {'chat', 'room', 'library', 'handoffs', 'models', 'agents'})
ns['style_set']({'style': 'home'}); h = set(ns['navuse_state']()['hidden'])
check('home shows Neurons / Files / Status, hides studio pages', not h & {'neurons', 'files', 'status'} and {'queue', 'jobs', 'cards'} <= h)
check('style_at_least', ns['style_at_least']('home') and not ns['style_at_least']('studio'))
try: ns['style_set']({'style': 'huge'}); check('a bad style is refused', False)
except RuntimeError: check('a bad style is refused', True)
check('features page hides still work with a style', isinstance(ns['features_pages_hidden'](), list))

print('== owner id: from data, never from the code')
check('new install: owner', ns['OWNER_ID'] == 'owner')
page = ns['ext_page'](b'<html><body>x</body></html>').decode()
check('page gets window.LB_OWNER_ID', 'window.LB_OWNER_ID="owner"' in page and page.index('LB_OWNER_ID') < page.index('</body>'))
def users_prep(root):
    os.makedirs(os.path.join(root, 'Brain'), exist_ok=True)
    json.dump({'sam': {'name': 'Sam', 'owner': True}, 'kid': {'name': 'Kid'}}, open(os.path.join(root, 'Brain', 'users.json'), 'w'))
ns2 = load(prepare=users_prep)
check('existing install: the account users.json marks as owner', ns2['OWNER_ID'] == 'sam')
check('no second owner made', sorted(ns2['users_load']()) == ['kid', 'sam'])
ns3 = load(prepare=site_prep({'owner': {'id': 'Chief!'}}))
check('site.json owner.id wins (cleaned)', ns3['OWNER_ID'] == 'chief')
src = ''.join(open(os.path.join(HERE, '..', '..', '..', 'Panel', 'parts', f), encoding='utf-8').read() for f in ('90s_room.py', '90u_board.py', '90x_room_tools.py')) + open(os.path.join(HERE, '..', '..', '..', 'Panel', 'plugins', 'game-playtest', 'parts', '90w_room_pull.py'), encoding='utf-8').read()
check("no 'owner' id left in the room parts", "'owner'" not in src and "'Owner'" not in src)

print('== agents folder')
check('default is <Root>\\agents', ns['rt_agents_dir']() == os.path.join(ns['_ROOT'], 'agents'))
ns4 = load(prepare=site_prep({'room': {'agents_dir': 'X:\\npm'}}))
check('site.json room.agents_dir is used', ns4['rt_agents_dir']() == 'X:\\npm')

print('== Board Room seats that are not set up here')
ns['is_owner'] = lambda: True
ns['DEMO'] = False
ns['claude_code_exe'] = lambda: None
ns['agy_path'] = lambda: None
ns['rt_bin'] = lambda n: None
check('claude seat not installed', not ns['room_seat_installed']('claude') and not ns['room_seat_installed']('gpt') and not ns['room_seat_installed']('carbon'))
ns['room_api_post'](None, {'action': 'new', 'new': 'st-room', 'preset': ''})
R = ns['room_get']('st-room')
ids = [s['id'] for s in ns['room_view'](R)['seats']]
check('uninstalled plan seats are left out of the list', not {'claude', 'opus', 'gpt', 'carbon', 'agy-opus'} & set(ids))
R['checked'].append('opus')
check('a seat the room already ticked stays listed', 'opus' in [s['id'] for s in ns['room_view'](R)['seats']])
ns['plans_post']({'action': 'show_all', 'on': True})
check('Show every seat lists them all', {'claude', 'gpt', 'carbon'} <= set(s['id'] for s in ns['room_view'](R)['seats']))
ns['plans_post']({'action': 'show_all', 'on': False})
ns['claude_code_exe'] = lambda: 'C:\\x\\claude.exe'
check('installed claude seat is listed again', 'claude' in [s['id'] for s in ns['room_view'](R)['seats']])
P = {p['id']: p for p in ns['plans_state']()['plans']}
check('plans: claude installed, codex and agy not', P['claude']['installed'] and not P['codex']['installed'] and not P['agy']['installed'])
try: ns['plans_post']({'action': 'login', 'id': 'codex'}); check('login refused when not installed', False)
except RuntimeError: check('login refused when not installed', True)
ns['DEMO'] = True

print('%d ok, %d failed' % (ok, bad))
sys.exit(1 if bad else 0)
