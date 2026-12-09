# t_neuron_214.py - Neuron 2.14 (Nov 27): power reporting + audit A45 part 2. Worktree code on temp folders only.
#   Neuron: 'ac' and its own watts in the heartbeat (CPU guess by CPU type x load, or LibreHardwareMonitor's package reading,
#           neuron.ini overrides, + the cards' watts); a PC that once pinned the hub key never re-pairs when hub_pub.json
#           becomes unreadable or goes missing (logs\hub-pinned.json), and says so; the pairing code shows on the Neuron window.
#   Hub:    the heartbeat cleaner keeps ac / power / pair.broken; Glia's energy uses the reported watts, the GLIA_WATTS guess only
#           for older Neurons; Wh and cost land in tokens-log.json; the Neurons page has a Power tile.
# Run: python Tools\tests\neuron-214\t_neuron_214.py
import os, sys, json, time, shutil, tempfile, importlib.util, io, contextlib, base64, random, re, subprocess
HERE = os.path.dirname(os.path.abspath(__file__))
WT = os.path.normpath(os.path.join(HERE, '..', '..', '..'))
NN = os.path.join(WT, 'Neuron', 'Neuron')
R = []
def ok(name, cond, extra=''): R.append(bool(cond)); print(('PASS ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra and not cond else ''))

# ---------------------------------------------------------------- Neuron, on copies of neuron.py
def neuron_with(ini_text=None, pub=None):
    d = tempfile.mkdtemp(prefix='n214_'); shutil.copy(os.path.join(NN, 'neuron.py'), d)
    if ini_text is not None: open(os.path.join(d, 'neuron.ini'), 'w', encoding='utf-8').write(ini_text)
    if pub is not None: open(os.path.join(d, 'hub_pub.json'), 'w', encoding='utf-8').write(pub)
    spec = importlib.util.spec_from_file_location('neuron_t%d' % int(time.time() * 1e6), os.path.join(d, 'neuron.py'))
    m = importlib.util.module_from_spec(spec)
    with contextlib.redirect_stdout(io.StringIO()): spec.loader.exec_module(m)
    return d, m

d, m = neuron_with()
ok('Neuron is 2.14.0 or newer', tuple(int(x) for x in m.VERSION.split('.')) >= (2, 14, 0), m.VERSION)

# CPU types of the cluster's helper PCs
cls = lambda n, lap=False: m.cpu_class(n, lap)[2]
ok('Z440 Xeon E5-1650 v3 -> workstation Xeon', cls('Intel(R) Xeon(R) CPU E5-1650 v3 @ 3.50GHz') == 'workstation Xeon')
ok('AM5 Ryzen 5 9600X -> unlocked desktop', cls('AMD Ryzen 5 9600X 6-Core Processor') == 'desktop CPU (unlocked)')
ok('MSI Thin i5-10300H -> gaming laptop CPU', cls('Intel(R) Core(TM) i5-10300H CPU @ 2.50GHz', True) == 'gaming laptop CPU')
ok('shop laptop Ryzen 7 5700U -> low-power laptop CPU', cls('AMD Ryzen 7 5700U with Radeon Graphics', True) == 'low-power laptop CPU')
ok('Surface Snapdragon -> ARM laptop', cls('Snapdragon(R) X Elite - X1E78100 - Qualcomm(R) Oryon(TM) CPU', True) == 'ARM laptop')
ok('unknown CPU: a laptop (has a battery) vs a desktop', cls('Mystery CPU', True) == 'laptop' and cls('Mystery CPU', False) == 'desktop CPU')

# watts: rest of PC + CPU (a tenth at idle, full at 100 %) + cards
hw = {'cpu_name': 'AMD Ryzen 5 9600X 6-Core Processor', 'cpu': 0, 'battery': None, 'ac': True, 'gpus': [{'watts': 20.5}, {'watts': None}]}
base, full, _ = m.cpu_class(hw['cpu_name'], False)
p0 = m.power_now(hw)
ok('idle desktop: rest + 10% CPU + cards', abs(p0['watts'] - (base + full * 0.1 + 20.5)) < 0.11 and p0['src'] == 'est' and p0['ac'] is True, p0)
p1 = m.power_now(dict(hw, cpu=100))
ok('full load: rest + full CPU + cards', abs(p1['watts'] - (base + full + 20.5)) < 0.11 and p1['cpu_w'] == full, p1)
p2 = m.power_now(dict(hw, cpu_w_lhm=33.3))
ok('LibreHardwareMonitor package watts win over the guess', p2['cpu_w'] == 33.3 and p2['cpu_src'] == 'lhm', p2)
p3 = m.power_now(dict(hw, cpu=50), 20, 60)
ok('neuron.ini idle_watts / cpu_watts override the guess', abs(p3['watts'] - (20 + 60 * 0.55 + 20.5)) < 0.11 and p3['src'] == 'ini', p3)
p4 = m.power_now({'cpu_name': 'Intel(R) Core(TM) i5-10300H CPU', 'cpu': 'x', 'battery': 80, 'ac': False, 'gpus': [{'watts': 'bad'}]})
ok('laptop on battery: ac False, bad numbers ignored', p4['ac'] is False and p4['gpu_w'] == 0 and p4['watts'] > 0, p4)
ok('power is JSON-clean (goes in the heartbeat)', json.loads(json.dumps(p4)) == p4)

d2, m2 = neuron_with('[neuron]\nid = t1\nname = T\nidle_watts = 42\ncpu_watts = junk\n')
ok('neuron.ini numbers read; junk ignored', m2._ini_num('idle_watts') == 42.0 and m2._ini_num('cpu_watts') is None and m2._ini_num('nope') is None)

# read_power on this PC (Windows): three values, ac a bool or None
if os.name == 'nt':
    r = m.read_power()
    ok('read_power gives (battery, on_battery, ac); ac is a bool or None', len(r) == 3 and (r[2] is None or isinstance(r[2], bool)), r)
    ok('a desktop or a plugged-in laptop: on_battery agrees with ac', not (r[1] and r[2] is True), r)

# the heartbeat carries ac and power
m.pagefile_gb = lambda: 8.0
m.HW.update(cpu_name='AMD Ryzen 5 9600X', cpu=10, ac=True, gpus=[{'name': 'RTX 5060', 'watts': 15}])
b = m.beat_body()
ok('heartbeat: hw.ac and hw.power.watts', b['hw'].get('ac') is True and isinstance(b['hw'].get('power'), dict) and b['hw']['power']['watts'] > 15, b['hw'].get('power'))
ok('heartbeat: pair state included', isinstance(b.get('pair'), dict))

# ---- A45 part 2: once pinned, never re-paired
rnd = random.Random(7); n_int = rnd.getrandbits(2048) | (1 << 2047) | 1
pub = json.dumps({'n': base64.b64encode(n_int.to_bytes(256, 'big')).decode(), 'e': 65537, 'id': 'testkey1'})
d, m = neuron_with(pub=pub)
calls = []
m.http_json = lambda *a, **k: calls.append(a) or {'n': 'AAAA'}
m.HUB['addr'] = '192.168.1.99'
st = m.pair_state()
ok('readable key: pinned, code shown', st['pinned'] and re.match(r'^\d{3} \d{3}$', st['code']), st)
mark = os.path.join(d, 'logs', 'hub-pinned.json')
ok('pinning is remembered in logs\\hub-pinned.json with the code', os.path.isfile(mark) and json.load(open(mark))['code'] == st['code'])
os.remove(os.path.join(d, 'hub_pub.json'))
ok('hub_pub.json gone after pinning -> "missing"', m.pub_broken() == 'missing')
with contextlib.redirect_stdout(io.StringIO()): m.pair_fetch()
ok('missing key on a pinned PC: no new pairing request, nothing pending', not calls and not os.path.isfile(os.path.join(d, 'hub_pub.pending.json')))
st2 = m.pair_state()
ok('pair state says broken and which code it had', st2.get('broken') == 'missing' and st2.get('was') == st['code'] and not st2['pinned'], st2)
open(os.path.join(d, 'hub_pub.pending.json'), 'w').write(pub)        # even a pending key + an "accepted" reply ...
with contextlib.redirect_stdout(io.StringIO()): m.pair_pin({'accepted': True, 'pair': st['code'], 'hub': 'evil'})
ok('... never pins over a lost key', not os.path.isfile(os.path.join(d, 'hub_pub.json')))
os.remove(os.path.join(d, 'hub_pub.pending.json'))
open(os.path.join(d, 'hub_pub.json'), 'w').write('{broken')
ok('unreadable key -> "unreadable"', m.pub_broken() == 'unreadable' and m.pair_state().get('broken') == 'unreadable')
open(os.path.join(d, 'hub_pub.json'), 'w').write(pub)
time.sleep(0.05); os.utime(os.path.join(d, 'hub_pub.json'), (time.time() + 5, time.time() + 5))
ok('key put back (Neuron-Setup) -> pinned again, nothing broken', m.pub_broken() == '' and m.pair_state()['pinned'])
log_txt = '\n'.join(m.LOGLINES) if hasattr(m, 'LOGLINES') else ''
ok('the log says it is waiting and why', 'NOT pairing again' in log_txt and 'missing' in log_txt, log_txt[-300:])

# a new PC (never pinned) still pairs normally, and the mark is written when it pins
d, m = neuron_with()
ok('new PC: nothing broken, pairing allowed', m.pub_broken() == '' and not os.path.isfile(os.path.join(d, 'logs', 'hub-pinned.json')))
m.HUB['addr'] = '192.168.1.99'
m.http_json = lambda *a, **k: json.loads(pub)
with contextlib.redirect_stdout(io.StringIO()): m.pair_fetch()
code = m.pair_state()['code']
ok('new PC: pending key, code shown before it is accepted', os.path.isfile(os.path.join(d, 'hub_pub.pending.json')) and code and not m.pair_state()['pinned'])
with contextlib.redirect_stdout(io.StringIO()): m.pair_pin({'accepted': True, 'pair': code, 'hub': 'hub-pc'})
ok('new PC: accepted with the same code -> pinned and remembered', m.pair_state()['pinned'] and os.path.isfile(os.path.join(d, 'logs', 'hub-pinned.json')))
ok('updates can never write the mark (logs\ is off-limits to packages)', not m.upd_safe('logs/hub-pinned.json') and m.upd_safe('neuron.py'))

# ---- the Neuron window shows the code in every state, and the broken key
html = open(os.path.join(NN, 'neuron.html'), encoding='utf-8').read()
fn = re.search(r'function pairLine\(p\) \{.*?\n\}\n', html, re.S)
ok('neuron.html has pairLine and drawHub uses it for every hub state', fn and 'pairLine(h.pair || {})' in html)
NODE = shutil.which('node')
if fn and NODE:
    js = ("const esc = s => String(s).replace(/[&<>\"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','\"':'&quot;'})[c]);\n" + fn.group(0) +
          "console.log(JSON.stringify([pairLine({code:'123 456', pinned:false}), pairLine({code:'123 456', pinned:true}), pairLine({broken:'missing', was:'111 222'}), pairLine({})]));")
    out = json.loads(subprocess.run([NODE, '-e', js], capture_output=True, text=True, timeout=30).stdout)
    ok('window: pending code shown big with "only if the same code"', '123 456' in out[0] and 'same code' in out[0])
    ok('window: pinned code shown', 'Paired' in out[1] and '123 456' in out[1])
    ok('window: missing key said plainly, with the old code and the fix', 'missing' in out[2] and '111 222' in out[2] and 'Neuron-Setup' in out[2] and 'NOT pair' in out[2])
    ok('window: nothing when there is no pairing info', out[3] == '')
else: ok('node.js found to run the window check', False)

# ---------------------------------------------------------------- hub
sys.path.insert(0, os.path.join(WT, 'Tools', 'tests', 'stack-fixes'))
import lbtest
lbtest.PANEL = os.path.join(WT, 'Panel')
with contextlib.redirect_stdout(io.StringIO()): ns = lbtest.load()
root = ns['_ROOT']
nb = {'name': 'THIN-LAPTOP', 'hw': {'cpu': 50, 'ac': False, 'battery': 70, 'on_battery': True,
      'power': {'ac': False, 'watts': 61.2, 'cpu_w': 30, 'gpu_w': 21.2, 'base_w': 10, 'src': 'est', 'cpu_src': 'est', 'class': 'gaming laptop CPU<script>'}},
      'pair': {'code': '', 'pinned': False, 'broken': 'missing'}}
c = ns['node_clean'](nb)
ok('hub keeps ac and power from the heartbeat', c['hw']['ac'] is False and c['hw']['power']['watts'] == 61.2 and c['hw']['power']['cpu_w'] == 30, c['hw'].get('power'))
ok('hub keeps pair.broken', c['pair']['broken'] == 'missing')
old = ns['node_clean']({'name': 'X', 'hw': {'cpu': 5}})
ok('older Neuron: power None, ac None', old['hw']['power'] is None and old['hw']['ac'] is None)
bad = ns['node_clean']({'name': 'X', 'hw': {'ac': 'yes', 'power': {'watts': 'lots', 'ac': 1}}, 'pair': {'broken': 'x'}})
ok('junk is dropped (ac not a bool, watts not a number, unknown broken reason)', bad['hw']['ac'] is None and bad['hw']['power'] is None and bad['pair']['broken'] == '')

ok('Glia: reported watts used', ns['glia_pc_power']('THIN-LAPTOP', c['hw']) == (61.2, 'reported'))
idle, cw = ns['glia_watts_of']('THIN-LAPTOP')
w, src = ns['glia_pc_power']('THIN-LAPTOP', {'cpu': 50, 'gpus': [{'watts': 10}]})
ok('Glia: an older Neuron falls back to the GLIA_WATTS guess', src == 'guess' and abs(w - (idle + cw * 0.5 + 10)) < 0.11, (w, src))
ok('Glia: glia_pc_watts follows the report', ns['glia_pc_watts']('THIN-LAPTOP', c['hw']) == 61.2)

# energy of a running part from the reported watts, landing in tokens-log.json (the Token log money table)
GL, NODES = ns['GL'], ns['NODES']
NODES['n3'] = {'beat': {'name': 'THIN-LAPTOP', 'hw': c['hw']}, 't': time.time(), 'ip': '10.0.0.3'}
GL['jobs']['j1'] = {'id': 'j1', 'kind': 'test-hello', 'title': 't', 'at': '', 'created': time.time(), 'by': 't'}
GL['parts']['p1'] = {'id': 'p1', 'job': 'j1', 'name': 'p1', 'idx': 0, 'state': 'running', 'pc': 'THIN-LAPTOP', 'nid': 'n3', 'token': 'tok1',
                     'start': time.time() - 60, 'last_pt': time.time() - 60, 'wh': 0.0}
GL['tokens']['tok1'] = 'p1'
ns['glia_power_tick']()
p = GL['parts']['p1']
ok('Glia part: W is the reported 61.2, 1 min = ~1.02 Wh', p['w'] == 61.2 and abs(p['wh'] - 61.2 / 60) < 0.02, (p['w'], p['wh']))
try:
    with contextlib.redirect_stdout(io.StringIO()): ns['glia_finish']('p1', 'tok1', True, 'ok')
    tl = json.load(open(os.path.join(root, 'Panel', 'tokens-log.json')))
    day = tl['glia'][time.strftime('%Y-%m-%d')]
    ok('tokens-log.json: Glia Wh and cost from the reported watts', abs(day['wh'] - round(61.2 / 60, 2)) < 0.02 and abs(day['usd'] - day['wh'] / 1000 * ns['glia_kwh']()) < 0.0002, day)
except Exception as e: ok('glia_finish ran', False, repr(e))
ns['nodes_saved'] = lambda: {'n3': {'approved': True}}
st = ns['glia_state'](True)
row = next((x for x in st['pcs'] if x['name'] == 'THIN-LAPTOP'), {})
ok('Jobs page row says reported / on battery', row.get('w_src') == 'reported' and row.get('w') == 61.2 and row.get('ac') is False, row)

# Neurons page: the Power tile
ph = open(os.path.join(WT, 'Panel', 'panel.html'), encoding='utf-8').read()
pt = re.search(r'  const powerTile = \(h, tk\) => \{.*?\n  \};\n', ph, re.S)
ok('panel.html: Power tile defined and used on the Neurons page', pt and '${powerTile(h, tk)}' in ph)
ok('panel.html: a broken key shows on the Neurons page', 'n.pair && n.pair.broken' in ph)
if pt and NODE:
    js = ("const esc = s => String(s).replace(/[&<>\"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','\"':'&quot;'})[c]);\n"
          "function amps(w) { return w == null ? '' : (w / 120).toFixed(2) + ' A'; }\n"
          "const tk = (lb, vl, sb) => `[${lb}|${vl}|${sb}]`;\n" + pt.group(0) +
          "console.log(JSON.stringify([powerTile(%s, tk), powerTile({}, tk), powerTile({ac: true}, tk)]));" % json.dumps(c['hw']))
    r = subprocess.run([NODE, '-e', js], capture_output=True, text=True, timeout=30)
    out = json.loads(r.stdout or 'null') or ['', '', '']
    ok('tile: 61 W, on battery, CPU / cards / rest split', '61<small>W' in out[0] and 'on battery' in out[0] and 'CPU 30' in out[0] and 'cards 21' in out[0], out[0] or r.stderr[-300:])
    ok('tile: class name is escaped', '<script>' not in out[0])
    ok('tile: nothing for an older Neuron; AC only when no watts', out[1] == '' and 'on AC' in out[2])
for f in ('70_nodes.py', '89zzzzz_glia.py'):
    try: compile(open(os.path.join(WT, 'Panel', 'parts', f), encoding='utf-8').read(), f, 'exec'); ok('compiles: ' + f, True)
    except SyntaxError as e: ok('compiles: ' + f, False, e)
print('%d/%d passed' % (sum(R), len(R))); sys.exit(0 if all(R) else 1)
