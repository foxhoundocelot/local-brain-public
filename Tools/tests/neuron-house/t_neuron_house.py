# t_neuron_house.py - Neuron 2.15 house runner (Nov 30). neuron.py on temp copies (ping, router, Windows notice faked),
# then a round trip through the REAL hub part (parts\89zzzzzzz_house.py via lbtest): heartbeat out -> reply in.
#   off by default (no extra.watch); quiet hours; hub down only after 3 misses AND 3 x watch_every_s AND the router answering;
#   "panel" vs "dell" by ping; one notice per outage, a "back" notice, outages kept in logs\house-watch.json, sent, dropped
#   when acked; quiet hours hold the notice and one notice goes out at the end; chores (pings, share); the window line.
# Run: python Tools\tests\neuron-house\t_neuron_house.py
import os, sys, json, time, shutil, tempfile, importlib.util, io, contextlib, re, subprocess
HERE = os.path.dirname(os.path.abspath(__file__))
WT = os.path.normpath(os.path.join(HERE, '..', '..', '..'))
NN = os.path.join(WT, 'Neuron', 'Neuron')
R = []
def ok(name, cond, extra=''): R.append(bool(cond)); print(('PASS ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra and not cond else ''))

def neuron_with(ini_text):
    d = tempfile.mkdtemp(prefix='nhouse_'); shutil.copy(os.path.join(NN, 'neuron.py'), d)
    open(os.path.join(d, 'neuron.ini'), 'w', encoding='utf-8').write(ini_text)
    spec = importlib.util.spec_from_file_location('neuron_h%d' % int(time.time() * 1e6), os.path.join(d, 'neuron.py'))
    m = importlib.util.module_from_spec(spec)
    with contextlib.redirect_stdout(io.StringIO()): spec.loader.exec_module(m)
    return d, m

def fake(m, router=True, dell=True, quiet=False):
    T = []
    m.toast = lambda t, b: T.append((t, b)) or True
    m.default_gateway = lambda: '192.168.1.1'
    m.ping_ok = lambda ip, ms=1500: (router if ip == '192.168.1.1' else dell)
    m.in_quiet = lambda t=None: quiet
    return T

# ---------------------------------------------------------------- off by default
d, m = neuron_with('[neuron]\nname = TESTPC\n')
ok('Neuron is 2.15.0 or newer', tuple(int(x) for x in m.VERSION.split('.')) >= (2, 15, 0), m.VERSION)      # Dec 8: 2.16.0 added work_loop
ok('off by default: no extra.watch, extra kept as it was', m.watch_extra() is None and m._with_watch({'a': 1}) == {'a': 1} and m._with_watch(None) == {})
ok('off: window says off', m.watch_ui() == {'on': False})
T = fake(m); m.HUB['last_ok'] = time.time() - 9999
for _ in range(5): m.watch_on_miss()
ok('off: misses never alarm', not T and m.WATCH['down'] is None)

# ---------------------------------------------------------------- quiet hours
d, m = neuron_with('[neuron]\nname = SURFACE\nhouse_runner = yes\nwatch_every_s = 60\n')
lt = lambda h, mi=0: time.mktime((2026, 11, 30, h, mi, 0, 0, 0, -1))
ok('quiet 23:00-07:00: 23:30 and 06:59 in, 07:00 and 12:00 out', m.in_quiet(lt(23, 30)) and m.in_quiet(lt(6, 59)) and not m.in_quiet(lt(7)) and not m.in_quiet(lt(12)))
m.WATCH['health'] = {'quiet': '09:00-17:00'}
ok('quiet hours from the hub (09:00-17:00, no wrap)', m.in_quiet(lt(12)) and not m.in_quiet(lt(8, 59)) and not m.in_quiet(lt(17)))
m.WATCH['health'] = {'quiet': 'nonsense'}
ok('a bad value -> 23:00-07:00', m.watch_quiet() == '23:00-07:00')
m.WATCH['health'] = None

# ---------------------------------------------------------------- on: the heartbeat part
w = m.watch_extra()
ok('on: extra.watch on, every 60 s, no outages yet', w == {'on': True, 'every_s': 60, 'outages': []}, w)
ok('on: _with_watch adds it next to the plug-in status', m._with_watch({'plug': 1}) == {'plug': 1, 'watch': w})

# ---------------------------------------------------------------- missed beats
T = fake(m)
m.HUB['last_ok'] = time.time() - 30
for _ in range(5): m.watch_on_miss()
ok('5 misses but only 30 s silent: no alarm yet (a panel restart)', not T and m.WATCH['down'] is None)
m.HUB['last_ok'] = time.time() - 200; m.WATCH['misses'] = 0
m.watch_on_miss(); m.watch_on_miss()
ok('200 s silent but only 2 misses: no alarm yet', not T and m.WATCH['down'] is None)
m.watch_on_miss()
ok('3rd miss, 200 s silent, router answers, Dell pings: "panel" down, one notice', m.WATCH['down'] and m.WATCH['down']['what'] == 'panel' and len(T) == 1 and 'Local-Brain' in T[0][1], (m.WATCH['down'], T))
for _ in range(10): m.watch_on_miss()
ok('more misses: still one notice', len(T) == 1)
ok('down state saved in logs\\house-watch.json', json.load(open(os.path.join(d, 'logs', 'house-watch.json'), encoding='utf-8'))['down']['what'] == 'panel')
u = m.watch_ui()
ok('window: down, since, house runner on', u['on'] and u['down']['what'] == 'panel' and u['alarm'])

# ---------------------------------------------------------------- back
T.clear()
reply = {'accepted': True, 'house': {'health': {'services': {'comfy': {'up': True}}, 'quiet': '23:00-07:00'}, 'ack': [],
                                     'chores': {'ping': [{'pc': 'BIGPC', 'ip': '10.0.0.5'}], 'every_s': 300, 'share': '\\\\SHAREPC\\Cluster'}}}
m.HUB['addr'] = '10.0.0.1'
m.watch_on_reply(reply)
ok('reply: down closed, "back" notice', m.WATCH['down'] is None and len(T) == 1 and 'is back' in T[0][1], T)
ok('reply: outage kept with from + to + what', len(m.WATCH['outages']) == 1 and m.WATCH['outages'][0]['to'] and m.WATCH['outages'][0]['what'] == 'panel', m.WATCH['outages'])
ok('reply: hub health and chores stored, hub address remembered for the ping test', m.WATCH['health'] and m.WATCH['chores']['share'] and m.WATCH['hub_ip'] == '10.0.0.1')
fr = m.WATCH['outages'][0]['from']
ok('next heartbeat carries the outage', [o['from'] for o in m.watch_extra()['outages']] == [fr])
m.watch_on_reply({'house': {'ack': ['1999-01-01 00:00']}})
ok('an ack for something else drops nothing', len(m.WATCH['outages']) == 1)
m.watch_on_reply({'house': {'ack': [fr]}})
ok('acked: dropped, and from the file too', m.WATCH['outages'] == [] and json.load(open(os.path.join(d, 'logs', 'house-watch.json'), encoding='utf-8'))['outages'] == [])

# ---------------------------------------------------------------- router silent / Dell silent
T = fake(m, router=False); m.HUB['last_ok'] = time.time() - 400; m.WATCH['misses'] = 5
m.watch_on_miss()
ok('router silent too: own network, no alarm, note', not T and m.WATCH['down'] is None and m.WATCH['note'] == 'own network')
T = fake(m, router=True, dell=False)
m.watch_on_miss()
ok('router answers, the Dell does not: "dell" down', m.WATCH['down'] and m.WATCH['down']['what'] == 'dell' and 'Dell' in T[0][1], T)
m.watch_on_reply({'house': {}})

# ---------------------------------------------------------------- quiet hours hold the notice
T = fake(m, quiet=True); m.HUB['last_ok'] = time.time() - 400; m.WATCH['misses'] = 5
m.watch_on_miss()
ok('quiet hours: no notice now, held', not T and len(m.WATCH['held']) == 1 and m.WATCH['down'])
m.watch_tick()                                  # still quiet: nothing goes out
ok('still quiet: still nothing', not T)
m.in_quiet = lambda t=None: False
m.watch_tick()
ok('quiet over, still down: ONE "still down" notice, held list empty', len(T) == 1 and 'still down' in T[0][0].lower() and m.WATCH['held'] == [], T)
m.in_quiet = lambda t=None: True
m.watch_on_reply({'house': {}})                 # back during quiet hours: held too
ok('back during quiet hours: held, no notice', len(T) == 1 and len(m.WATCH['held']) == 1)
m.watch_tick(); m.in_quiet = lambda t=None: False; m.watch_tick()
ok('morning: one overnight summary', len(T) == 2 and 'overnight' in T[1][0].lower(), T)

# ---------------------------------------------------------------- chores
pinged = []
m.ping_ok = lambda ip, ms=1500: pinged.append(ip) or ip != '10.0.0.6'
m.WATCH['chores'] = {'ping': [{'pc': 'BIGPC', 'ip': '10.0.0.5'}, {'pc': 'OFFPC', 'ip': '10.0.0.6'}], 'every_s': 300, 'share': '\\\\SHAREPC\\Cluster'}
m.WATCH['chores_at'] = 0
_du = m.shutil.disk_usage
m.shutil.disk_usage = lambda p: (_ for _ in ()).throw(OSError('no share')) if 'SHAREPC' not in p else type('U', (), {'free': 812.4e9})()
m.watch_tick()
m.shutil.disk_usage = _du
c = m.WATCH['chores_res']
ok('chores: both Neurons pinged, the silent one marked', pinged == ['10.0.0.5', '10.0.0.6'] and [p['ok'] for p in c['pings']] == [True, False], c)
ok('chores: share free space', c['share_free_gb'] == 812.4 and c['share_ok'] is True, c)
ok('chores: go out in extra.watch', m.watch_extra()['chores'] == c)
pinged.clear(); m.watch_tick()
ok('chores not again before every_s', pinged == [])

# ---------------------------------------------------------------- real helpers on this PC (harmless)
d2, m2 = neuron_with('[neuron]\nname = X\n')
ok('ping_ok: 127.0.0.1 answers', m2.ping_ok('127.0.0.1') is True)
ok('ping_ok: a bad address is refused (no shell tricks)', m2.ping_ok('1.2.3.4 & calc') is None)
gw = m2.default_gateway()
ok('default_gateway: an address from route print (or empty)', gw == '' or re.match(r'^\d+\.\d+\.\d+\.\d+$', gw), gw)
d3, m3 = neuron_with('[neuron]\nname = X\nwatch_router = 10.9.9.9\n')
ok('neuron.ini watch_router wins', m3.default_gateway() == '10.9.9.9')
ok('the toast script takes its text from the environment, not the script', '$env:NEURON_TOAST_T' in m2._TOAST_PS and '{' not in m2._TOAST_PS.split('InnerText = ')[1][:30])

# ---------------------------------------------------------------- window
html = open(os.path.join(NN, 'neuron.html'), encoding='utf-8').read()
ok('window: watchLine drawn under the hub line', 'function watchLine(w)' in html and "watchLine(S.watch || {})" in html)
st_src = open(os.path.join(NN, 'neuron.py'), encoding='utf-8').read()
ok("state() carries 'watch', watch_loop starts with the others", "'watch': watch_ui()}" in st_src and re.search(r'apps_loop, (work_loop, )?watch_loop\)', st_src))
ok('beat_loop calls the hooks (reply, miss x2)', st_src.count('_safe(watch_on_miss)') == 2 and st_src.count('_safe(watch_on_reply, j)') == 1)

# ---------------------------------------------------------------- round trip through the real hub part
sys.path.insert(0, os.path.join(WT, 'Tools', 'tests', 'stack-fixes'))
from lbtest import load
ns = load(); ns['CFG']['nodes_on'] = True; ns['CFG']['nodes_ask'] = False
d, m = neuron_with('[neuron]\nname = SURFACE\nhouse_runner = yes\n')
T = fake(m); m.HUB['last_ok'] = time.time() - 400; m.WATCH['misses'] = 5; m.watch_on_miss()
m.HUB['addr'] = '10.0.0.1'
def beat(): return {'id': m.ini('id'), 'name': 'SURFACE', 'neuron': m.VERSION, 'hw': {}, 'roles': [], 'actions': [], 'extra': m._with_watch({})}
r1 = ns['node_beat']('10.0.0.12', beat())       # first beat after the outage: the "back" happens on this reply
m.watch_on_reply(r1)
ok('hub reply: health + chores reach the Neuron', m.WATCH['health'] and 'services' in m.WATCH['health'] and isinstance(m.WATCH['chores'], dict))
ok('hub: SURFACE is a house runner now', ns['node_is_house'](m.ini('id')))
r2 = ns['node_beat']('10.0.0.12', beat())       # carries the closed outage
ok('hub logged the outage and acked it', len(ns['house_state']()['outages']) == 1 and r2['house']['ack'], r2['house'].get('ack'))
m.watch_on_reply(r2)
ok('Neuron dropped it after the ack', m.WATCH['outages'] == [])
r3 = ns['node_beat']('10.0.0.12', beat())
ok('next beat: nothing new on the hub', len(ns['house_state']()['outages']) == 1)

print('\n%d of %d passed' % (sum(R), len(R)))
sys.exit(0 if all(R) else 1)
