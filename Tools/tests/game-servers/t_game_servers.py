# game-servers (Dec 8): parts\94wg_gameservers.py on the real panel functions, temp folders, fake heartbeats, node_run faked.
# Server types load (a broken one is left out), only checked port / map / maxplayers fill the args, builds come only from the
# builds folder (or a checked path on the PC), only idle PCs host (paused, battery, board, offline, busy refused), start posts
# the lb-gameservers hold, stop kills the pid and lets go, the watch stops on no players / owner active / time limit / offline,
# the workloads entry, the runner tool and the page route answer. Last: the PowerShell scripts parse, and the probe / start /
# stop scripts run on this PC against a harmless ping.exe (no game server, no other PC).
# Run: python Tools\tests\game-servers\t_game_servers.py
import os, sys, json, time, shutil, tempfile, subprocess
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'stack-fixes'))
from lbtest import load
R = []
def ok(name, cond, extra=''): R.append(bool(cond)); print(('PASS ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra else ''))
def raises(fn, *words):
    try: fn(); return False
    except Exception as e: return all(w.lower() in str(e).lower() for w in words) or str(e)
J = os.path.join
ns = load(); root = ns['_ROOT']
ns['DEMO'] = False
ns['port_open'] = lambda port: False
CFG, NODES, GS = ns['CFG'], ns['NODES'], ns['GS']
CFG['nodes_on'] = True
ns['gs_ts_name'] = lambda name: 'pc-a.example.ts.net' if name == 'PC-A' else ''

ok('route, page script, runner tool and workload registered',
   ('GET', '/api/x/gameservers') in ns['EXT']['routes'] and ('POST', '/api/x/gameservers') in ns['EXT']['routes'] and '/x/gameservers.js' in ns['EXT']['scripts']
   and 'gameservers' in ns['EXT']['runner'] and ns['workload_get']('game-servers') and ns['workload_get']('game-servers')['kind'] == 'game-server')
ok('runner: reads are read-only, start / stop are not',
   ns['RUNNER_READ_ONLY']['gameservers']({'action': 'types'}) and ns['RUNNER_READ_ONLY']['gameservers']({'action': 'preview'})
   and not ns['RUNNER_READ_ONLY']['gameservers']({'action': 'start'}) and not ns['RUNNER_READ_ONLY']['gameservers']({'action': 'stop'}))
rs = ns['gs_recipes']()
ok('the shipped dedicated-exe type loads', 'dedicated-exe' in rs and rs['dedicated-exe']['protocol'] == 'udp' and set(rs['dedicated-exe']['uses']) == {'port', 'map', 'maxplayers'}, rs.get('dedicated-exe'))

# ---- recipes in a temp folder: the shipped one, a tcp one, broken ones
rdir = tempfile.mkdtemp(); shutil.copy(J(ns['GS_RECIPES'], 'dedicated-exe.json'), rdir); ns['GS_RECIPES'] = rdir
json.dump({'title': 'TCP game', 'args': '+port {port} +maxp {maxplayers}', 'protocol': 'tcp', 'port': 27015, 'gpu_choice': False}, open(J(rdir, 'zz-tcp.json'), 'w'))
json.dump({'title': 'bad', 'args': '-x {cmd}'}, open(J(rdir, 'zz-bad1.json'), 'w'))
json.dump({'title': 'bad', 'args': '-port {port} & calc.exe'}, open(J(rdir, 'zz-bad2.json'), 'w'))
json.dump({'title': 'bad', 'args': '-port {port}', 'protocol': 'icmp'}, open(J(rdir, 'zz-bad3.json'), 'w'))
rs = ns['gs_recipes']()
ok('a type with an unknown blank, an unsafe word or a bad protocol is left out and named',
   set(rs) == {'dedicated-exe', 'zz-tcp'} and all(x in GS['recipe_error'] for x in ('zz-bad1', 'zz-bad2', 'zz-bad3')), GS['recipe_error'])

# ---- args: only the three checked blanks
r = rs['dedicated-exe']
ok('args filled from checked values', ns['gs_args'](r['args'], {'port': 7790, 'map': 'arena', 'maxplayers': 4}) == ['-batchmode', '-nographics', '-port', '7790', '-map', 'arena', '-maxplayers', '4'])
ok('an empty map drops "-map" with it', ns['gs_args'](r['args'], {'port': 7790, 'map': '', 'maxplayers': 4}) == ['-batchmode', '-nographics', '-port', '7790', '-maxplayers', '4'])
v = lambda **b: ns['gs_values'](r, b)
ok('defaults come from the type', v() == {'port': 7777, 'map': '', 'maxplayers': 8})
ok('bad port refused (80, 70000, words)', raises(lambda: v(port=80), 'port') is True and raises(lambda: v(port=70000), 'port') is True and raises(lambda: v(port='7777; calc'), 'port') is True)
ok('bad max players refused', raises(lambda: v(maxplayers=999), 'maxplayers') is True and raises(lambda: v(maxplayers=0), 'maxplayers') is True)
ok('a map with symbols or .. refused', raises(lambda: v(map='a;b'), 'map') is True and raises(lambda: v(map='a b'), 'map') is True
   and raises(lambda: v(map='..'), 'map') is True and raises(lambda: v(map='"x"'), 'map') is True)

# ---- builds folder
bdir = J(root, 'share', 'GameServers'); os.makedirs(J(bdir, 'MyGame'))
open(J(bdir, 'MyGame', 'Server.exe'), 'wb').write(b'MZ'); open(J(bdir, 'MyGame', 'readme.txt'), 'w').write('x')
CFG['gs_builds'] = J(root, 'nope')
ok('a builds folder the hub cannot reach is said plainly', 'cannot be reached' in ns['gs_builds']('dedicated-exe')['note'])
CFG['gs_builds'] = bdir
bl = ns['gs_builds']('dedicated-exe')
ok('the builds list shows only the type\'s files', [f['file'] for f in bl['files']] == [J('MyGame', 'Server.exe')], bl)
bp = lambda **b: ns['gs_build_path'](r, b)
ok('a picked build resolves inside the folder', bp(build=J('MyGame', 'Server.exe')) == (J(bdir, 'MyGame', 'Server.exe'), 'share'))
ok('a build outside the folder is refused', raises(lambda: bp(build='..\\..\\x.exe'), 'inside') is True)
ok('a non-.exe build is refused', raises(lambda: bp(build=J('MyGame', 'readme.txt')), '.exe') is True)
ok('a missing build is refused', raises(lambda: bp(build='Nope.exe'), 'not found') is True)
ok('a path on the PC is checked (symbols, .., type, both given)',
   bp(pc_path='D:\\Servers\\G\\Server.exe') == ('D:\\Servers\\G\\Server.exe', 'pc') and raises(lambda: bp(pc_path='D:\\S\\x.exe" & calc'), 'path') is True
   and raises(lambda: bp(pc_path='D:\\S\\..\\x.exe'), 'path') is True and raises(lambda: bp(pc_path='D:\\S\\x.bat'), '.exe') is True
   and raises(lambda: bp(pc_path='D:\\S\\x.exe', build='MyGame\\Server.exe'), 'not both') is True)

# ---- fake PCs
def beat(name, cpu=5, battery=False, roles=None, gpus=None):
    return {'name': name, 'id': name, 'neuron': '2.14', 'hw': {'cpu': cpu, 'on_battery': battery, 'ram_total': 32, 'ram_used': 8, 'gpus': gpus or []}, 'roles': roles or [], 'actions': []}
def put(nid, name, ip, **kw): NODES[nid] = {'beat': beat(name, **kw), 't': time.time(), 'ip': ip}
put('na', 'PC-A', '10.0.0.11', gpus=[{'name': 'GeForce RTX 2060 SUPER'}]); put('nb', 'PC-B', '10.0.0.12'); put('nc', 'PC-C', '10.0.0.13', battery=True)
put('nd', 'PC-D', '10.0.0.14', roles=[{'role': 'chat', 'state': 'paused', 'note': 'Taking no work: Steam.exe.'}]); put('ne', 'PC-E', '10.0.0.15'); NODES['ne']['t'] = time.time() - 3600
put('nh', ns['socket'].gethostname().upper(), '10.0.0.1'); put('nf', 'PC-F', '10.0.0.16', cpu=95)
ns['nodes_saved'] = lambda: {k: {'approved': True} for k in ('na', 'nb', 'nc', 'nd', 'ne', 'nh', 'nf')}
CBM, CB_DIR = ns['CBM'], ns['CB_DIR']
sb = ns['cb_pc']('PC-B')
CBM.post('other-chat', ['%s:cpu' % sb], 'unity build', CBM.now_dt() + ns['_cb_dt'].timedelta(minutes=60), 'x', '', CB_DIR); ns['CB']['cache'] = (0, None)
pcs = {p['name']: p for p in ns['gs_pcs']()}
ok('the hub itself is never offered', ns['socket'].gethostname().upper() not in pcs)
ok('only the idle PC is idle', [n for n, p in pcs.items() if p['idle']] == ['PC-A'], {n: p['why'] for n, p in pcs.items()})
ok('busy PCs say why (board, battery, paused, offline, CPU)', 'other-chat holds' in pcs['PC-B']['why'] and pcs['PC-C']['why'] == 'on battery'
   and 'paused' in pcs['PC-D']['why'] and pcs['PC-E']['why'] == 'offline' and 'CPU busy' in pcs['PC-F']['why'], {n: p['why'] for n, p in pcs.items()})

# ---- fake node_run
CALLS, FAKE = [], {'start': {'ok': True, 'pid': 4242, 'path': J(bdir, 'MyGame', 'Server.exe')}, 'stop': {'ok': True, 'was': 'stopped'},
                   'probe': {'alive': True, 'tcp': 0, 'udp': 1, 'io': 1000, 'idle_s': -1}, 'raise': None}
def fake_run(who, script, timeout=120, wait=150):
    kind = 'start' if 'Start-Process' in script else 'stop' if 'taskkill' in script else 'probe' if 'Get-NetUDPEndpoint -LocalPort $port -ErrorAction SilentlyContinue | Where' in script else '?'
    CALLS.append((who, kind, script))
    if FAKE['raise']: raise RuntimeError(FAKE['raise'])
    if FAKE.get('during'): FAKE.pop('during')()
    return {'ok': True, 'out': json.dumps(FAKE[kind]) if kind in FAKE else ''}
ns['node_run'] = fake_run
def board(chat='lb-gameservers'): return (CBM.read_chat(chat, CB_DIR) or {}).get('holds') or []
sa = ns['cb_pc']('PC-A')
req = {'type': 'dedicated-exe', 'build': J('MyGame', 'Server.exe'), 'pc': 'PC-A', 'port': 7790, 'map': 'arena', 'maxplayers': 4}

# ---- preview, refusals
pv = ns['gs_action'](dict(req, action='preview'))
ok('preview shows the whole command, PC and holds, and starts nothing', pv['ok'] and pv['command'].endswith('-port 7790 -map arena -maxplayers 4') and pv['pc'] == 'PC-A'
   and pv['holds'] == ['%s:cpu' % sa] and not pv['why'] and not CALLS, pv)
ok('start on a PC held on the board is refused (nothing sent)', raises(lambda: ns['gs_start'](dict(req, pc='PC-B')), 'cannot host', 'other-chat') is True and not CALLS)
ok('start on a paused / battery / offline PC is refused', all(raises(lambda p=p: ns['gs_start'](dict(req, pc=p)), 'cannot host') is True for p in ('PC-C', 'PC-D', 'PC-E')) and not CALLS)
ok('bad args are refused before anything is sent', raises(lambda: ns['gs_start'](dict(req, port='1')), 'port') is True and raises(lambda: ns['gs_start'](dict(req, map='x&y')), 'map') is True and not CALLS)
ok('an unknown type is refused', raises(lambda: ns['gs_start'](dict(req, type='nope')), 'no server type') is True)
CFG['nodes_on'] = False
ok('Neurons switched off: no start', raises(lambda: ns['gs_start'](req), 'switched off') is True); CFG['nodes_on'] = True

# ---- start
s = ns['gs_start'](req, 'test')
sc = [c for c in CALLS if c[1] == 'start']
ok('start runs one signed script on that PC', len(sc) == 1 and sc[0][0] == 'PC-A', CALLS)
ok("the script passes each word single-quoted, with the checked values", "'-port', '7790', '-map', 'arena', '-maxplayers', '4'" in sc[0][2] and "$port = 7790" in sc[0][2])
ok('the server is running with its pid', s['state'] == 'running' and GS['servers'][s['id']]['pid'] == 4242, s)
ok('address = LAN ip:port, plus the Tailscale name', s['address'] == '10.0.0.11:7790' and s['ts_address'] == 'pc-a.example.ts.net:7790', s)
ok('the board shows lb-gameservers holding the PC', board() == ['%s:cpu' % sa], board())
ok('the PC is no longer offered (one server per PC)', not {p['name']: p for p in ns['gs_pcs']()}['PC-A']['idle'] and raises(lambda: ns['gs_start'](req), 'already hosts') is True)
ok('state survives a restart (saved)', s['id'] in (json.load(open(ns['GS_STATE'])).get('servers') or {}))

# ---- stop
CALLS.clear()
st = ns['gs_action']({'action': 'stop', 'id': s['id']}, 'test')
stc = [c for c in CALLS if c[1] == 'stop']
ok('stop kills that pid on that PC (only when it is still the same program)', st['ok'] and len(stc) == 1 and '$id = 4242' in stc[0][2] and '-ne $exe' in stc[0][2], st)
ok('stop lets go of the hold and lands in history', board() == [] and not GS['servers'] and GS['history'][-1]['state'] == 'stopped', board())

# ---- start failing on the PC
FAKE['start'] = {'ok': False, 'error': 'port 7790 (udp) is already in use on this PC'}
ok('a start the PC refuses is reported, recorded as failed, hold released',
   raises(lambda: ns['gs_start'](req), 'already in use') is True and GS['history'][-1]['state'] == 'failed' and board() == [] and not GS['servers'])
FAKE['start'] = {'ok': True, 'pid': 4243, 'path': ''}

# ---- GPU box: holds the cards
s = ns['gs_start'](dict(req, gpu=True))
ok('the GPU box holds the PC\'s cards too', set(board()) == {'%s:cpu' % sa, '%s:2060s' % sa}, board())
ns['gs_stop'](s['id'], 'test')

# ---- watch: no players
s = ns['gs_start'](req); rec = GS['servers'][s['id']]; t0 = time.time()
ns['gs_watch_tick'](t0)
ok('watch: first probe keeps it running', rec['state'] == 'running' and rec['players'] == 'none' and s['id'] in GS['servers'])
FAKE['probe'] = dict(FAKE['probe'], io=1000 + 10 * 1024 * 1024)
ns['gs_watch_tick'](t0 + 60)
ok('UDP traffic counts as players and resets the idle clock', rec['players'] == 'traffic' and rec['last_active'] == t0 + 60, rec.get('players'))
ns['gs_watch_tick'](t0 + 60 + 21 * 60)
ok('auto-stop after 20 min without players', s['id'] not in GS['servers'] and 'no players' in GS['history'][-1]['note'] and board() == [], GS['history'][-1]['note'])

# ---- watch: tcp players
CFG['gs_builds'] = bdir
s = ns['gs_start'](dict(req, type='zz-tcp', map=None)); rec = GS['servers'][s['id']]
FAKE['probe'] = dict(FAKE['probe'], tcp=3)
ns['gs_watch_tick'](time.time() + 30 * 60)
ok('TCP: established connections are the player count (and keep it up)', rec['players'] == 3 and s['id'] in GS['servers'], rec.get('players'))
ns['gs_stop'](s['id']); FAKE['probe'] = dict(FAKE['probe'], tcp=0)

# ---- watch: the owner starts using the PC
s = ns['gs_start'](req)
NODES['na']['beat']['roles'] = [{'role': 'chat', 'state': 'paused', 'note': 'Taking no work: Steam.exe.'}]
CALLS.clear(); ns['gs_watch_tick']()
ok('auto-stop when the PC owner starts a program it pauses for', s['id'] not in GS['servers'] and 'owner' in GS['history'][-1]['note'] and any(c[1] == 'stop' for c in CALLS), GS['history'][-1]['note'])
NODES['na']['beat']['roles'] = []
s = ns['gs_start'](req); NODES['na']['beat']['hw']['on_battery'] = True; ns['gs_watch_tick']()
ok('auto-stop when the PC goes on battery', s['id'] not in GS['servers'] and 'battery' in GS['history'][-1]['note']); NODES['na']['beat']['hw']['on_battery'] = False
s = ns['gs_start'](req)
CBM.post('later-chat', ['%s:*' % sa], 'needs the PC', CBM.now_dt() + ns['_cb_dt'].timedelta(minutes=60), 'x', '', CB_DIR); ns['CB']['cache'] = (0, None)
ns['gs_watch_tick']()
ok('auto-stop when a chat takes the PC on the board', s['id'] not in GS['servers'] and 'later-chat' in GS['history'][-1]['note'], GS['history'][-1]['note'])
CBM.release('later-chat', root=CB_DIR); ns['CB']['cache'] = (0, None)
CFG['gs_stop_on_input'] = True
s = ns['gs_start'](req); GS['servers'][s['id']]['started'] -= 600
FAKE['probe'] = dict(FAKE['probe'], idle_s=5)
CALLS.clear(); ns['gs_watch_tick']()
ok('setting on: keyboard / mouse use on the PC stops it (the probe asks for it)', s['id'] not in GS['servers'] and 'keyboard' in GS['history'][-1]['note']
   and any('GetLastInputInfo' in c[2] for c in CALLS if c[1] == 'probe'), GS['history'][-1]['note'])
CFG['gs_stop_on_input'] = False; FAKE['probe'] = dict(FAKE['probe'], idle_s=-1)

# ---- watch: time limit, ended, offline, a stop that fails
s = ns['gs_start'](req); GS['servers'][s['id']]['started'] -= 7 * 3600; ns['gs_watch_tick']()
ok('auto-stop at the time limit', s['id'] not in GS['servers'] and 'limit' in GS['history'][-1]['note'])
s = ns['gs_start'](req); FAKE['probe'] = dict(FAKE['probe'], alive=False); ns['gs_watch_tick']()
ok('a server that closed by itself is marked ended, hold released', GS['history'][-1]['state'] == 'ended' and board() == [])
FAKE['probe'] = dict(FAKE['probe'], alive=True)
s = ns['gs_start'](req); rec = GS['servers'][s['id']]; NODES['na']['t'] = time.time() - 3600; t0 = time.time()
ns['gs_watch_tick'](t0)
ok('PC offline: kept a while (hold stays)', s['id'] in GS['servers'] and board() == ['%s:cpu' % sa])
ns['gs_watch_tick'](t0 + 11 * 60)
ok('offline over 10 min: marked lost and the hold released', GS['history'][-1]['state'] == 'lost' and board() == [])
NODES['na']['t'] = time.time()
s = ns['gs_start'](req); FAKE['raise'] = 'PC-A is offline.'
ok('a stop that does not reach the PC says so and keeps the server listed', raises(lambda: ns['gs_stop'](s['id']), 'could not stop') is True and s['id'] in GS['servers'])
FAKE['raise'] = None; ns['gs_watch_tick']()
ok('the watch tries the stop again', s['id'] not in GS['servers'] and GS['history'][-1]['state'] == 'stopped')

# ---- workloads entry, runner tool, page route
wl = {w['id']: w for w in ns['workloads_list']()}['game-servers']
ok('workload ok() is true with a type, a PC and the builds folder', wl['ok'] and wl['can_start'] and wl['has_status'], wl)
r1 = ns['_wl_runner']({'action': 'start', 'id': 'game-servers', 'goal': 'dedicated-exe port=7801'})
ok('workload start: names a type, picks the newest build and the idle PC', r1.get('ok') and '10.0.0.11:7801' in r1.get('text', ''), r1)
r2 = ns['_wl_runner']({'action': 'status', 'id': 'game-servers', 'job': r1.get('id')})
ok('workload status: running', r2.get('ok') and r2.get('state') == 'running', r2)
ns['gs_stop'](r1['id'])
ok('workload status after stop: done', ns['_wl_runner']({'action': 'status', 'id': 'game-servers', 'job': r1['id']}).get('state') == 'done')
ok('workload start with a bad port is refused', not ns['_wl_runner']({'action': 'start', 'id': 'game-servers', 'goal': 'dedicated-exe port=22'}).get('ok'))
run = ns['EXT']['runner']['gameservers']
ok('runner types / pcs / builds / state answer', run({'action': 'types'})['ok'] and run({'action': 'pcs'})['ok'] and run({'action': 'builds', 'type': 'dedicated-exe'})['files'] and run({'action': 'state'})['history'])
r3 = run(dict(req, action='start'))
ok('runner start + stop', r3.get('ok') and run({'action': 'stop', 'id': r3['id']}).get('ok'), r3)
ok('runner refuses an unknown action and a busy PC', not run({'action': 'exec'}).get('ok') and 'cannot host' in run(dict(req, action='start', pc='PC-B')).get('error', ''))
_own = ns['is_owner']; ns['is_owner'] = lambda: False
rp = ns['gs_route_post'](None, dict(req, action='start'))
ok('page: someone other than the owner cannot start', rp.get('_status') == 403 and not GS['servers'])
ok('page: anyone may preview / read', ns['gs_route_post'](None, dict(req, action='preview')).get('ok') and 'files' in ns['gs_route_get'](None, {'builds': ['dedicated-exe']}))
ns['is_owner'] = _own
ok('settings: a builds folder with symbols is refused', 'error' in ns['gs_route_post'](None, {'action': 'settings', 'builds': 'C:\\x" & calc'}))
ns['save_json'] = lambda *a, **k: None
st = ns['gs_settings']({'idle_min': 5, 'max_hours': 2, 'stop_on_input': False})
ok('settings: idle minutes and hours apply to the next start', st['settings']['idle_min'] == 5 and ns['gs_plan'](req)['idle_min'] == 5 and ns['gs_plan'](req)['max_hours'] == 2)

# ---- agy review fixes (Dec 8)
# 1. Local-Brain's own schedulers respect a hosting PC (the lb-gameservers file is a panel job, which cb_chat_holder skips)
s = ns['gs_start'](req)
ok('a hosting PC takes no Glia part', ns['glia_pc_why']('na', 'PC-A') == 'hosts a game server')
ok('a hosting PC takes no Blender build / script job', 'PC-A' in ns['bh_busy_pcs']())
ok('without the GPU box its cards still take pictures', ns['pic_hold']('na', {'job': 'p1', 'name': 'x'}) and ns['pic_release']('na', 'p1'))
ns['gs_stop'](s['id'])
ok('after Stop the PC is back for Glia / Blender', ns['glia_pc_why']('na', 'PC-A') != 'hosts a game server' and 'PC-A' not in ns['bh_busy_pcs']())
s = ns['gs_start'](dict(req, gpu=True))
ok('with the GPU box no picture / card job lands on its cards', not ns['pic_hold']('na', {'job': 'p2', 'name': 'x'}) and not ns['card_hold']('na', 1, {'job': 'p3', 'name': 'x'}))
ns['gs_stop'](s['id'])
ok('after Stop its cards are free again', ns['pic_hold']('na', {'job': 'p4', 'name': 'x'}) and ns['pic_release']('na', 'p4'))
# 2. a restart in the middle of a start
json.dump({'servers': {'gsx': {'id': 'gsx', 'type': 'dedicated-exe', 'pc': 'PC-A', 'nid': 'na', 'state': 'starting', 'pid': 0, 'holds': ['%s:cpu' % sa], 'port': 7790},
                       'gsy': {'id': 'gsy', 'type': 'dedicated-exe', 'pc': 'PC-B', 'nid': 'nb', 'state': 'running', 'pid': 77, 'holds': ['x:cpu'], 'port': 7791}}, 'history': []},
          open(ns['GS_STATE'], 'w'))
ns['gs_load']()
ok('after a restart a half-started server goes to history (checked by hand), the PC is free', 'gsx' not in GS['servers'] and GS['history'][-1]['id'] == 'gsx'
   and GS['history'][-1]['state'] == 'failed' and 'restarted' in GS['history'][-1]['note'] and {p['name']: p for p in ns['gs_pcs']()}['PC-A']['idle'])
ok('a running one with its pid is kept (holds and watch go on)', 'gsy' in GS['servers'])
GS['servers'].pop('gsy')
s = ns['gs_start'](req); GS['servers'][s['id']].update(state='starting', pid=0)
ok('a stuck "starting" one can be cleared (Stop without a pid)', ns['gs_stop'](s['id']).get('state') == 'stopped' and not GS['servers'])
FAKE['during'] = lambda: GS['servers'].clear(); CALLS.clear()
ok('cleared while starting: the program is stopped again', raises(lambda: ns['gs_start'](req), 'cleared') is True and any(c[1] == 'stop' for c in CALLS) and not GS['servers'])
# 3. two starts for one PC at once; ids never repeat
s = ns['gs_start'](req); _why = ns['gs_pc_why']; ns['gs_pc_why'] = lambda nid, name: ''
ok('a second start that slipped past the free check is refused under the lock', raises(lambda: ns['gs_start'](req), 'already hosts') is True and len(GS['servers']) == 1)
ns['gs_pc_why'] = _why; ns['gs_stop'](s['id'])
ids = set()
for i in range(5): ids.add(ns['gs_start'](req)['id']); ns['gs_stop'](list(GS['servers'])[0])
ok('server ids never repeat, even started in the same millisecond', len(ids) == 5, ids)
ns['save_json'] = lambda p, d: json.dumps(d)
GS['servers']['zz'] = {'id': 'zz', 'state': 'running', 'odd': object()}
ns['gs_save'](); ok('saving works on a copy (an odd value never breaks it)', 'could not save' not in GS['error'], GS['error']); GS['servers'].pop('zz')
ns['save_json'] = lambda *a, **k: None
# 4. a caller's stop reason never decides how it ends
s = ns['gs_start'](req); FAKE['raise'] = 'PC-A is offline.'
raises(lambda: ns['gs_stop'](s['id'], 'ended playtest', 'runner')); FAKE['raise'] = None; CALLS.clear(); ns['gs_watch_tick']()
ok('a failed stop whose reason starts with "ended" is still stopped on the PC', any(c[1] == 'stop' for c in CALLS) and GS['history'][-1]['state'] == 'stopped' and not GS['servers'])
# 5. a malformed type never breaks the list
json.dump({'title': 'odd', 'args': '-port {port}', 'udp_active_kb_min': 'lots', 'maps': 'arena', 'maxplayers': 500, 'maxplayers_cap': 5000}, open(J(rdir, 'zz-odd1.json'), 'w'))
json.dump({'title': 'odd', 'args': '-port {port}', 'maps': 'arena', 'maxplayers': 500, 'maxplayers_cap': 5000, 'build': {'ext': '.exe'}}, open(J(rdir, 'zz-odd2.json'), 'w'))
rs = ns['gs_recipes']()
ok('a bad number in a type leaves only that type out, named', 'zz-odd1' not in rs and 'zz-odd1' in GS['recipe_error'] and 'dedicated-exe' in rs, GS['recipe_error'])
ok('players are clamped to the clamped cap; odd maps / ext are ignored', rs['zz-odd2']['maxplayers_cap'] == 1000 and rs['zz-odd2']['maxplayers'] == 500 and rs['zz-odd2']['maps'] == [] and rs['zz-odd2']['ext'] == ['.exe'], rs.get('zz-odd2'))
os.remove(J(rdir, 'zz-odd1.json')); os.remove(J(rdir, 'zz-odd2.json'))
# 9. more rules and paths
for k, fn, word in (('glia_running_on', lambda n, h=None: [1], 'Glia'), ('bh_busy_pcs', lambda: {'PC-A'}, 'Blender'),
                    ('_lane_busy', lambda n: 'unity build', 'runner'), ('pc_busy', lambda nid: True, 'graphics card')):
    old = ns[k]; ns[k] = fn
    ok('a PC busy with %s work is not offered' % word, word in ns['gs_pc_why']('na', 'PC-A'), ns['gs_pc_why']('na', 'PC-A'))
    ns[k] = old
r1 = ns['gs_wl_start'](json.dumps({'type': 'dedicated-exe', 'pc_path': 'D:\\Srv\\Server.exe', 'pc': 'PC-A', 'gpu': True}), 'test')
ok('workload start takes a JSON goal (path on the PC, GPU box)', GS['servers'][r1['id']]['src'] == 'pc' and GS['servers'][r1['id']]['gpu'], r1)
ns['gs_stop'](r1['id'])
r1 = ns['gs_wl_start']('dedicated-exe pc_path=D:\\Srv\\Server.exe gpu=yes', 'test')
ok('workload start takes pc_path= and gpu=yes words', GS['servers'][r1['id']]['exe'] == 'D:\\Srv\\Server.exe' and GS['servers'][r1['id']]['gpu'])
ns['gs_stop'](r1['id'])
NODES['na']['beat']['hw']['on_battery'] = True
ok('workload start with no idle PC says so', raises(lambda: ns['gs_wl_start']('dedicated-exe', 'test'), 'no PC is idle') is True)
NODES['na']['beat']['hw']['on_battery'] = False
_ub = ns['user_bind']; ns['user_bind'] = lambda *a: (_ for _ in ()).throw(PermissionError('Wrong PIN for the owner.'))
ok('page: a wrong PIN is refused before anything starts', raises(lambda: ns['gs_route_post'](None, dict(req, action='start')), 'PIN') is True and not GS['servers'])
ns['user_bind'] = _ub

# ---- missing pieces
ns['GS_RECIPES'] = tempfile.mkdtemp()
wl = {w['id']: w for w in ns['workloads_list']()}['game-servers']
ok('no server types: ok() says so plainly', not wl['ok'] and 'no server types' in wl['why'], wl)
ns['GS_RECIPES'] = rdir; ns['nodes_saved'] = lambda: {}
wl = {w['id']: w for w in ns['workloads_list']()}['game-servers']
ok('no accepted PC: ok() says so plainly', not wl['ok'] and 'Neuron' in wl['why'], wl)
ns['nodes_saved'] = lambda: {k: {'approved': True} for k in ('na', 'nb')}

# ---- the PowerShell scripts: parse, then run on this PC against ping.exe (harmless, local)
if os.name == 'nt':
    tmp = tempfile.mkdtemp()
    ping = J(os.environ.get('SystemRoot', 'C:\\Windows'), 'System32', 'PING.EXE')
    rec = {'exe': ping, 'port': 47913, 'protocol': 'udp', 'args': ['-n', '40', '127.0.0.1'], 'pid': 1, 'path': ''}
    scripts = {'start': ns['gs_start_ps'](rec), 'stop': ns['gs_stop_ps'](rec), 'probe': ns['gs_probe_ps'](rec, True)}
    bad = []
    for k, sc in scripts.items():
        p = J(tmp, k + '.ps1'); open(p, 'w', encoding='utf-8-sig').write(sc)
        o = subprocess.run(['powershell', '-NoProfile', '-Command', "$e=$null; [void][System.Management.Automation.Language.Parser]::ParseFile('%s',[ref]$null,[ref]$e); $e.Count" % p],
                           capture_output=True, text=True, timeout=60)
        if o.stdout.strip() != '0': bad.append((k, o.stdout.strip(), o.stderr[:200]))
    ok('start / stop / probe scripts parse', not bad, bad)
    def ps(sc):
        p = J(tmp, 'run.ps1'); open(p, 'w', encoding='utf-8-sig').write(sc)
        o = subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', p], capture_output=True, text=True, timeout=90)
        return ns['gs_json_out']({'out': o.stdout, 'error': o.stderr})
    d = ps(scripts['start'])
    ok('start script runs a program on this PC and gives its pid', d.get('ok') and int(d.get('pid') or 0) > 0, d)
    if d.get('ok'):
        rec.update(pid=int(d['pid']), path=d.get('path') or '')
        pr = ps(ns['gs_probe_ps'](rec, True))
        ok('probe script: alive, counts, traffic and keyboard idle seconds', pr.get('alive') is True and 'tcp' in pr and 'io' in pr and isinstance(pr.get('idle_s'), int), pr)
        st = ps(ns['gs_stop_ps'](dict(rec, path='C:\\Other\\prog.exe')))
        ok('stop script leaves a pid that now belongs to another program alone', st.get('was') == 'other', st)
        st = ps(ns['gs_stop_ps'](rec))
        ok('stop script kills it', st.get('ok') and st.get('was') == 'stopped', st)
        pr = ps(ns['gs_probe_ps'](rec))
        ok('probe after stop: not alive', pr.get('alive') is False, pr)
    d = ps(ns['gs_start_ps'](dict(rec, exe='C:\\NoSuch\\Server.exe')))
    ok('start script: a missing build says so', d.get('ok') is False and 'not there' in d.get('error', ''), d)
print('%d/%d passed' % (sum(R), len(R)))
sys.exit(0 if all(R) else 1)
