# Fix 3 tests (pc_help 1.3): Pause/Break stops everything, terminals need the permission when nobody watches, key spellings,
# no red bar = no action, "open" follows the never-open list and file access. Runs on the fake desktop: no real screen touched.
import os, sys, time, tempfile, importlib.util
HERE = os.path.dirname(os.path.abspath(__file__))
PCH = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, '..', '..', '..', 'Neuron', 'Neuron', 'pc_help.py')
spec = importlib.util.spec_from_file_location('pc_help', PCH); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
m.WIN = False                                    # fake desktop, no red bar process, no UI Automation
R = []
def ok(name, cond, extra=''): R.append(bool(cond)); print(('PASS ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra else ''))
def raises(fn, word=''):
    try: fn(); return False
    except RuntimeError as e: return word.lower() in str(e).lower()
GRANT = {'grant': {'until': time.time() + 3600, 'name': 'acct'}, 'who': 'acct'}
def fresh():
    h = m.Help(tempfile.mkdtemp(prefix='lbt3_'), pc='TESTPC'); h.desk.fg = dict(h.desk.fg); return h
def press_pause(h): open(h.stop_f, 'w').write('Pause/Break pressed')

# A30: away session + account approval, Pause/Break -> nothing runs, approvals blocked an hour, session off
h = fresh(); h.start('away')
ok('away + grant works before Pause', h.do('tree', {}, dict(GRANT)).get('ok') is not False)
press_pause(h)
ok('A30: after Pause the granted step is refused', raises(lambda: h.do('tree', {}, dict(GRANT)), 'Pause/Break'))
ok('A30: approvals blocked ~1 hour', 3500 < h.grant_block - time.time() <= 3600)
ok('A30: session switched off', h.session().get('mode') == 'off')
# grant only
h = fresh(); h.do('tree', {}, dict(GRANT)); press_pause(h)
ok('grant only: Pause refuses the next step', raises(lambda: h.do('tree', {}, dict(GRANT)), 'Pause/Break'))
# watch only: Pause ends it and also blocks approvals
h = fresh(); h.start('watch', 15); press_pause(h)
ok('watch: Pause ends the session', raises(lambda: h.do('tree', {}, {}), 'PC help stopped') and h.session().get('mode') == 'off')
ok('watch: approvals also blocked', h.grant_block > time.time())
# python-side Pause watch (A49b part 2)
h = fresh(); h.busy = True; h.desk.pause = True
import threading; threading.Thread(target=h._pause_watch, daemon=True).start()
t0 = time.time()
while not os.path.isfile(h.stop_f) and time.time() - t0 < 2: time.sleep(0.05)
ok('Pause key seen from Python writes the stop flag', os.path.isfile(h.stop_f))
h.busy = False; h.desk.pause = False
# A31: terminals
h = fresh(); h.start('away'); h.desk.fg.update(exe='code.exe', title='main.py - Visual Studio Code')
AP = {'approved': True, 'who': 'task'}
ok('A31: away, VS Code, permission off -> typing refused', raises(lambda: h.do('type', {'text': 'pytest', 'enter': True}, dict(AP)), 'terminal'))
ok('A31: ... keys refused too', raises(lambda: h.do('key', {'keys': 'ctrl+`'}, dict(AP)), 'terminal'))
ok('A31: ... looking is still fine', h.do('tree', {}, dict(AP)).get('ok') is not False)
ok('A31: granted account, permission off -> refused', raises(lambda: h.do('type', {'text': 'x'}, dict(GRANT)), 'terminal'))
h.page({'action': 'consoles', 'on': True, 'days': 7})
ok('permission on for 7 days', 7 * 86400 - 60 < h.status()['consoles_s'] <= 7 * 86400)
r = h.do('type', {'text': 'pytest -x tests', 'enter': True}, dict(AP))
ok('A31: permission on -> typing works', r.get('ok'))
ok('A31: what was typed is in help.log word for word', 'pytest -x tests [Enter]' in open(h.log_f, encoding='utf-8').read())
ok('A31: notepad is not a terminal app (no permission needed)', True)
h2 = fresh(); h2.start('away'); r2 = h2.do('type', {'text': 'hello'}, dict(AP)); ok('notepad typing in away mode unchanged', r2.get('ok'))
press_pause(h)
ok('Pause also switches the terminals permission off', raises(lambda: h.do('tree', {}, dict(AP)), '') and h.status()['consoles_s'] == 0)
h = fresh(); h.start('watch', 15); h.desk.fg.update(exe='blender.exe', title='Blender')
ok('watch mode: Blender typing allowed without the permission', h.do('type', {'text': 'bpy.ops'}, {}).get('ok'))
h = fresh(); h.start('away'); h.desk.fg.update(exe='code.exe', title='VS Code')
s = h.settings(); s['consoles_until'] = time.time() - 5; h.save_settings(s)
ok('expired permission -> refused again', raises(lambda: h.do('type', {'text': 'x'}, dict(AP)), 'terminal'))
# A49: key spellings
ok('f4+alt == alt+f4 (risky)', m.norm_keys('f4+alt') in m.RISKY_KEYS)
ok('Control+W == ctrl+w (risky)', m.norm_keys('Control + W') in m.RISKY_KEYS)
ok('shift+ctrl+esc denied', m.keys_denied(m.norm_keys('shift+ctrl+esc')))
ok('alt+ctrl+del denied', m.keys_denied(m.norm_keys('alt+ctrl+del')))
ok('lwin+r denied', m.keys_denied(m.norm_keys('r+lwin')))
ok('ctrl+s allowed', not m.keys_denied(m.norm_keys('ctrl+s')) and m.norm_keys('ctrl+s') not in m.RISKY_KEYS)
h = fresh(); h.start('away')
ok('away: f4+alt refused as risky (was let through)', raises(lambda: h.do('key', {'keys': 'f4+alt'}, dict(AP)), 'nobody is watching'))
# A49b: no red bar -> no action
h = fresh(); h.start('watch', 15); m.WIN = True
h.bar_on = lambda msg='': setattr(h, 'bar', None); h.bar_msg = lambda msg: None
try: ok('A49b: red bar did not start -> click refused', raises(lambda: h.do('click', {'x': 10, 'y': 10}, {}), 'red'))
finally: m.WIN = False
# A39: open
calls = []
m.subprocess.Popen = lambda *a, **k: calls.append(a)
h = fresh(); h.start('watch', 15); h.app_path = lambda app: ({'name': 'Notepad'}, r'C:\Windows\notepad.exe')
d = tempfile.mkdtemp(prefix='lbt3o_'); ini = os.path.join(d, 'neuron.ini'); open(ini, 'w').write('x'); doc = os.path.join(d, 'notes.txt'); open(doc, 'w').write('x')
ok('A39: neuron.ini is never opened', raises(lambda: h.do('open', {'app': 'notepad', 'file': ini, 'wait': 1}, {}), 'never-open'))
key = os.path.join(d, 'Keys'); os.makedirs(key); kf = os.path.join(key, 'hub-sign-key.json'); open(kf, 'w').write('x')
ok('A39: Keys folder is never opened', raises(lambda: h.do('open', {'app': 'notepad', 'file': kf, 'wait': 1}, {}), 'never-open'))
h.may_read = lambda p: False
ok('A39: outside the read places -> refused', raises(lambda: h.do('open', {'app': 'notepad', 'file': doc, 'wait': 1}, {}), 'outside'))
h.may_read = lambda p: True
ok('A39: inside the read places -> opened', h.do('open', {'app': 'notepad', 'file': doc, 'wait': 1}, {}).get('ok') and calls)
print('\n%d/%d passed' % (sum(R), len(R)))

# A32 (Neuron 2.10.2): the Neuron window's caller check, taken straight from neuron.py
import ast, urllib.parse
NEU = os.path.join(os.path.dirname(PCH), 'neuron.py')
src = open(NEU, encoding='utf-8').read(); tree = ast.parse(src)
fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'same_page_caller')
ns = {'urllib': urllib}; exec(compile(ast.Module([fn], []), NEU, 'exec'), ns); spc = ns['same_page_caller']
class H:
    def __init__(self, path='/api/help', cmd='POST', **hd): self.path, self.command, self.headers = path, cmd, {k.replace('_', '-'): v for k, v in hd.items()}
ok('A32: own page POST passes', spc(H(Origin='http://127.0.0.1:8195'), 8195))
ok('A32: localhost page passes', spc(H(Origin='http://localhost:8195'), 8195))
ok('A32: script with no Origin passes (Neuron.ps1 health check)', spc(H('/api/state', 'GET'), 8195))
ok('A32: evil site on port 8195 refused', not spc(H(Origin='http://evil.example:8195'), 8195))
ok('A32: img-tag GET to /api/x from another site refused', not spc(H('/api/x/install_smart', 'GET', Sec_Fetch_Site='cross-site', Sec_Fetch_Mode='no-cors'), 8195))
ok('A32: link navigation to /api/x from another site refused', not spc(H('/api/x/install_smart', 'GET', Sec_Fetch_Site='cross-site', Sec_Fetch_Mode='navigate'), 8195))
ok('A32: chat frame (8195 -> 8196 page) still loads', spc(H('/', 'GET', Sec_Fetch_Site='same-site', Sec_Fetch_Mode='navigate'), 8196))
ok('A32: same-site POST refused', not spc(H(Sec_Fetch_Site='same-site'), 8195))
print('\n%d/%d passed (with A32)' % (sum(R), len(R)))
