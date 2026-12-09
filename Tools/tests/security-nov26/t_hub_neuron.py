# Hub + Neuron security leftovers (Nov 26), worktree code on temp folders only (a demo panel namespace, copies of neuron.py):
#   A18 admin-helper door: results only from the PC a command went to; a PC without a Neuron is held to its first address
#   A43 a neuron.ini copied from another PC gets a new node id;  A45 an unreadable hub_pub.json is never re-paired
#   A96 the panel never reports a cut-off update swap as healthy
# Run: python Tools\tests\security-nov26\t_hub_neuron.py
import os, sys, json, time, shutil, tempfile, importlib.util, platform, io, contextlib
HERE = os.path.dirname(os.path.abspath(__file__))
WT = os.path.normpath(os.path.join(HERE, '..', '..', '..'))
sys.path.insert(0, os.path.join(WT, 'Tools', 'tests', 'stack-fixes'))
import lbtest
lbtest.PANEL = os.path.join(WT, 'Panel')
R = []
def ok(name, cond, extra=''): R.append(bool(cond)); print(('PASS ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra else ''))
def raises(fn, exc=Exception):
    try: fn(); return False
    except exc: return True

# ---------------------------------------------------------------- A96 (panel side): prepare pending.json before the parts load
VER = {}
def prep_swapping(root):
    os.makedirs(os.path.join(root, 'Updates'), exist_ok=True)
    json.dump({'from': '1.0', 'to': 'WILL-BE-SET', 'state': 'swapping'}, open(os.path.join(root, 'Updates', 'pending.json'), 'w'))
ns = lbtest.load(prepare=prep_swapping)
root = ns['_ROOT']; UPD = os.path.join(root, 'Updates')
ok('A96: a "swapping" pending.json is NOT marked healthy at start', os.path.isfile(os.path.join(UPD, 'pending.json')))
src = open(os.path.join(WT, 'Panel', 'parts', '87_updates.py'), encoding='utf-8').read()
i_sw, i_copy, i_done = src.find("state='swapping'"), src.find("shutil.copy2(J(rr, f), t + '.new')"), src.find("state='swapped'")
ok('A96: pending.json written before the first file is replaced, "swapped" after', 0 < i_sw < i_copy < i_done)
# a normal finished update (to == this version, no state) is still marked healthy: run the start block again
json.dump({'from': '1.0', 'to': ns['LB_VERSION']}, open(os.path.join(UPD, 'pending.json'), 'w'))
blk = src[src.index('# the update that just started'):]
exec(compile(blk, '87_tail', 'exec'), ns)
ok('A96: a finished update still reports healthy (pending -> installed-<v>.json)', not os.path.isfile(os.path.join(UPD, 'pending.json')) and os.path.isfile(os.path.join(UPD, 'installed-%s.json' % ns['LB_VERSION'])))

# ---------------------------------------------------------------- A18
ns['hub_addresses'] = lambda: ['192.168.1.10']
ns['signed'] = lambda b: {'body': json.dumps(b), 'sig': 'x'}
me = (__import__('socket').gethostname() or '').upper()
poll, report = ns['admin_poll'], ns['admin_report']
r = poll('192.168.1.50', 'SHOPPC')
ok('A18: a PC without a Neuron checks in (first address pinned)', r['ok'] and json.load(open(ns['ADMIN_PIN_FILE']))['SHOPPC']['ip'] == '192.168.1.50')
ok('A18: another LAN device posing as that PC is refused', raises(lambda: poll('192.168.1.66', 'SHOPPC'), PermissionError))
# a fake PC (no Neuron, its own name) can't post results for a command meant for SHOPPC
import threading
res = {}
th = threading.Thread(target=lambda: res.update(r=ns['node_admin']('SHOPPC', 'pl_restore', {'gpu': 0}, wait=6))); th.start()
time.sleep(0.6)
cid = [c for c, p in ns['ADMIN_ISSUED'].items() if p == 'SHOPPC'][-1]
poll('192.168.1.77', 'FAKEPC')
report('192.168.1.77', {'node': 'FAKEPC', 'results': [{'cid': cid, 'ok': True, 'note': 'power limit restored'}]})
ok('A18: a result for SHOPPC\'s command from FAKEPC is ignored', cid not in ns['ADMIN_RESULTS'])
report('192.168.1.50', {'node': 'SHOPPC', 'results': [{'cid': cid, 'ok': True, 'note': 'restored for real'}]})
th.join()
ok('A18: the real PC\'s result is taken', res.get('r', {}).get('note') == 'restored for real', res.get('r'))
report('192.168.1.50', {'node': 'SHOPPC', 'results': [{'cid': cid, 'ok': False, 'note': 'replayed'}]})
ok('A18: the same result can\'t be posted twice', ns['ADMIN_RESULTS'].get(cid, {}).get('note') != 'replayed')
# pin survives a restart (file) and moves after a quiet day
ns['ADMIN_STATUS'].clear()
ok('A18: the pin is kept on disk (refused after a restart too)', raises(lambda: poll('192.168.1.66', 'SHOPPC'), PermissionError))
pins = json.load(open(ns['ADMIN_PIN_FILE'])); pins['SHOPPC']['seen'] = time.time() - 25 * 3600; json.dump(pins, open(ns['ADMIN_PIN_FILE'], 'w'))
ok('A18: after a quiet day a new address is accepted (DHCP)', poll('192.168.1.66', 'SHOPPC')['ok'] and json.load(open(ns['ADMIN_PIN_FILE']))['SHOPPC']['ip'] == '192.168.1.66')
ok('A18: the hub\'s own helper still works from 127.0.0.1', poll('127.0.0.1', me)['ok'])
ok('A18: the pin file is git-ignored', 'Panel/admin-helpers.json' in open(os.path.join(WT, '.gitignore')).read())

# ---------------------------------------------------------------- A43 / A45 on copies of neuron.py
NEU = os.path.join(WT, 'Neuron', 'Neuron', 'neuron.py')
host = (platform.node() or '').lower()
def neuron_with(ini_text=None, pub=None):
    d = tempfile.mkdtemp(prefix='lbn43_'); shutil.copy(NEU, d)
    if ini_text is not None: open(os.path.join(d, 'neuron.ini'), 'w', encoding='utf-8').write(ini_text)
    if pub is not None: open(os.path.join(d, 'hub_pub.json'), 'w', encoding='utf-8').write(pub)
    spec = importlib.util.spec_from_file_location('neuron_t%d' % int(time.time() * 1e6), os.path.join(d, 'neuron.py'))
    m = importlib.util.module_from_spec(spec)
    with contextlib.redirect_stdout(io.StringIO()): spec.loader.exec_module(m)
    return d, m
def ini_of(d):
    import configparser; c = configparser.ConfigParser(); c.read(os.path.join(d, 'neuron.ini'), encoding='utf-8'); return c['neuron']
d, m = neuron_with()
ok('A43: Neuron is 2.11.1 or newer (2.11.2: per-card keep_chat)', tuple(int(x) for x in m.VERSION.split('.')) >= (2, 11, 1))
ok('A43: a new ini is bound to this PC', ini_of(d).get('id_host') == host and ini_of(d).get('id'))
d, m = neuron_with('[neuron]\nid = keep-me-1234\nname = MYPC\n')
ok('A43: an ini from before 2.11.1 keeps its id and is bound to this PC', ini_of(d)['id'] == 'keep-me-1234' and ini_of(d)['id_host'] == host)
d, m = neuron_with('[neuron]\nid = dell-id-5678\nname = OLD-HUB-PC\nid_host = old-hub-pc\nhub = 192.168.1.10\n')
s = ini_of(d)
if host != 'old-hub-pc':
    ok('A43: an ini copied from another PC gets a NEW id on this PC', s['id'] != 'dell-id-5678' and len(s['id']) == 36 and s['id_host'] == host)
    ok('A43: the copied PC name is replaced by this PC\'s, other settings kept', s['name'] == host.upper() and s['hub'] == '192.168.1.10')
    ok('A43: the change is logged at start', m._REHOSTED and m._REHOSTED[0][0] == 'old-hub-pc')
else:
    ok('A43 (same host name): its own ini keeps its id', s['id'] == 'dell-id-5678')
d, m = neuron_with('[neuron]\nid = same-9\nname = X\nid_host = %s\n' % host)
ok('A43: same PC -> id unchanged', ini_of(d)['id'] == 'same-9')
d, m = neuron_with('[neuron]\nid = n1\nname = X\nid_host = other-pc\nprofile = shop\n')
ok('A43: a custom name is kept when the id is renewed', ini_of(d)['name'] == 'X' and ini_of(d)['id'] != 'n1' and ini_of(d)['profile'] == 'shop')
# A45
d, m = neuron_with(pub='{not json')
calls = []
m.http_json = lambda *a, **k: calls.append(a) or {'n': 'AAAA'}
m.HUB['addr'] = '192.168.1.99'
m.pair_fetch()
ok('A45: unreadable hub_pub.json -> no new pairing request, nothing pending', not calls and not os.path.isfile(os.path.join(d, 'hub_pub.pending.json')))
open(os.path.join(d, 'hub_pub.pending.json'), 'w').write(json.dumps({'n': 'AQAB', 'e': 65537}))
m.pair_pin({'accepted': True, 'pair': m.pair_state()['code'] or 'x'})
ok('A45: an accepted pairing never replaces an unreadable hub_pub.json', open(os.path.join(d, 'hub_pub.json')).read() == '{not json')
d, m = neuron_with()
ok('A45: no hub_pub.json at all -> normal pairing still allowed', not m.pub_broken())
print('%d/%d passed' % (sum(R), len(R))); sys.exit(0 if all(R) else 1)
