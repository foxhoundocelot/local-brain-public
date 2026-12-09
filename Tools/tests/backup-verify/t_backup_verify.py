# t_backup_verify.py - tests the Backup Checker (Panel\parts\94wd_backupverify.py) on throw-away folders: a fake LocalAI folder,
# a real nightly backup made by the panel's own backup_run(), then hand-made broken backups. Never touches the real install.
# Run: python Tools\tests\backup-verify\t_backup_verify.py
import os, sys, json, time, shutil, zipfile, struct, hashlib, tempfile, threading
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'stack-fixes'))
from lbtest import load
R = []
def ok(name, cond, extra=''): R.append(bool(cond)); print(('PASS ' if cond else 'FAIL ') + name + (('  ' + str(extra)[:400]) if (extra and not cond) else ''))
J = os.path.join

ns = load()
ROOT = ns['ROOT']; CFG = ns['CFG']
ns['port_open'] = lambda *a, **k: False          # never ask the real ComfyUI / services on this PC
TARGET = tempfile.mkdtemp(prefix='lbt_bvtarget_')


def wr(rel, data, base=None):
    p = J(base or ROOT, *rel.split('/')); os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'wb') as f: f.write(data if isinstance(data, bytes) else data.encode())
    return p


def tree_sig(base):
    out = {}
    for dp, dns, fns in os.walk(base):
        for fn in fns:
            p = J(dp, fn); st = os.stat(p)
            out[os.path.relpath(p, base)] = (st.st_size, st.st_mtime, hashlib.sha256(open(p, 'rb').read()).hexdigest())
    return out


def wait_idle(sec=30):
    t = time.time()
    while (ns['BV']['running'] or ns['BV']['job']) and time.time() - t < sec: time.sleep(0.05)


# ---- a fake LocalAI folder: scripts, chats, assets, and things that must never be opened
for i in range(8): wr('Tools/script%d.py' % i, 'print(%d)\n' % i * (i + 1))
for i in range(5): wr('Chats/chat%d.json' % i, json.dumps({'n': i, 'text': 'hello ' * 50}))
wr('Library/notes/readme.md', '# notes\n' * 40)
for i in range(6): wr('Assets/Set1/thing%d/model.glb' % i, os.urandom(3000 + i))
wr('Panel/keys-notes.txt', 'never open me')
wr('Panel/secrets/token.txt', 'never open me')
wr('Tools/backup.lbkey', 'never open me')
wr('Panel/remote.json', '{"never": 1}')
os.makedirs(J(TARGET, '_Keys-Backup'), exist_ok=True); wr('_Keys-Backup/Keys-2026.lbkey', 'sealed', TARGET)

# ---- registration
ok('runner tool + routes + page script registered', 'backupverify' in ns['EXT']['runner'] and ('GET', '/api/x/backupverify') in ns['EXT']['routes']
   and ('POST', '/api/x/backupverify') in ns['EXT']['routes'] and '/x/backup-verify.js' in ns['EXT']['scripts'])
ok('the page script file exists', os.path.isfile(J(ns['HERE'], 'ui', 'x_backup-verify.js')))
ro = ns['RUNNER_READ_ONLY']['backupverify']
ok('state / history are read-only for the runner, run is not', ro({'action': 'state'}) and ro({'action': 'history'}) and not ro({'action': 'run'}))
w = ns['workload_get']('backup-verify')
ok('workload entry: id, kind backup, ok/start/status', w and w['kind'] == 'backup' and all(callable(w.get(k)) for k in ('ok', 'start', 'status')))
ok('bv_ loop + busy check registered', ns['bv_loop'] in ns['EXT']['bg'] and ns['_bv_busy'] in ns['EXT']['busy'])
sj = json.load(open(J(ns['HERE'], 'staff', 'jobs.d', 'backup-verify.json'), encoding='utf-8'))
ok('staff job file: Backup Checker on the backup-verify workload', sj['jobs'][0]['title'] == 'Backup Checker' and sj['jobs'][0]['workload'] == 'backup-verify'
   and 'backupverify' in sj['jobs'][0]['tools'] and sj['departments'][0]['id'] == 'operations')

# ---- no backup location yet (the "missing tool" case): plain words, nothing crashes
CFG.pop('backup_target', None)
okv, why = w['ok']()
ok('ok() says plainly there is no backup location', not okv and 'Backups card' in why, why)
r = ns['bv_run'](5)
ok('a check with no location records an error, not a crash', r['outcome'] == 'error' and 'No backup location' in r['text'], r['text'])
CFG['backup_target'] = J(TARGET, 'not-there', 'x')
okv, why = w['ok']()
ok('ok() says when the location cannot be reached', not okv and 'Cannot reach' in why, why)
r = ns['bv_run'](5)
ok('a check on an unreachable location records an error', r['outcome'] == 'error' and 'Cannot reach' in r['text'], r['text'])
ok('an error is not a red alert on the status tile', 'Backup check FAILED' not in str(ns['st_hub']().get('error') or ''))
r = ns['_wl_runner']({'action': 'start', 'id': 'backup-verify'})
ok('workloads start refuses while ok() is false', not r.get('ok') and 'cannot run yet' in r.get('error', ''), r)

# ---- a real nightly backup made by the panel's own backup code, then a clean check
CFG['backup_target'] = TARGET
ns['backup_run']('test')
zips = ns['_backup_zips'](J(TARGET, 'daily'))
ok('the panel made a nightly zip + mirror to check', len(zips) == 1 and os.path.isdir(J(TARGET, 'mirror', 'Assets')), zips)
okv, why = w['ok']()
ok('ok() is fine once the location is there', okv, why)
before_t, before_s = tree_sig(TARGET), tree_sig(ROOT)
made = []
_mk = tempfile.mkdtemp
ns['tempfile'] = type('T', (), {'mkdtemp': staticmethod(lambda **k: made.append(_mk(**k)) or made[-1])})
r = ns['bv_run'](200)
ns['tempfile'] = tempfile
odd = [x['name'] for x in r['items'] if x['result'] != 'match']
# backup-status.json is written by the backup itself AFTER its zip, so its zip copy is older than the file here: readable, never failed
ok('clean backup: every picked file is the same as the source', r['outcome'] == 'pass' and r['failed'] == 0 and r['checked'] >= 15
   and all(n.endswith('backup-status.json') for n in odd), (r['text'], odd))
ok('zip and mirror files were both checked', {x['set'].split('/')[0] for x in r['items']} == {'daily', 'mirror'}, {x['set'] for x in r['items']})
names = ' '.join(x['name'] for x in r['items']).lower()
ok('never opened: keys / secrets / .lbkey / private settings files', not any(s in names for s in ('keys-notes', 'secrets/', '.lbkey', 'remote.json', 'panel-config.json')), names[:300])
ok('the keys folder next to the backups is listed as skipped, by name', '_Keys-Backup' in r['skipped_sets'] and 'Never opened' in r['text'], r['skipped_sets'])
ok('the temp folder is gone afterwards', made and not any(os.path.exists(m) for m in made) and r.get('temp_removed'), made)
ok('the temp folder was outside the backup and the source', all(not os.path.abspath(m).startswith(os.path.abspath(TARGET)) and not os.path.abspath(m).startswith(os.path.abspath(ROOT)) for m in made))
ok('nothing in the backup was written or touched', tree_sig(TARGET) == before_t)
after_s = tree_sig(ROOT); after_s = {k: v for k, v in after_s.items() if not k.startswith('Logs') and not k.startswith('Callosum')}
before_s = {k: v for k, v in before_s.items() if not k.startswith('Logs') and not k.startswith('Callosum')}
ok('nothing in the source folder was written (only the Logs history)', after_s == before_s, set(after_s) ^ set(before_s))
h = ns['bv_data']()['runs']
ok('history kept in Logs\\backup-verify.json', os.path.isfile(ns['BV_FILE']) and h[-1]['id'] == r['id'] and len(h) == 3)
ok('no red after a clean check', 'Backup check FAILED' not in str(ns['st_hub']().get('error') or ''))

# ---- the source changed since the backup / a file is gone: "source changed, archive readable"
time.sleep(1.2)
wr('Tools/script3.py', 'changed after the backup\n'); os.remove(J(ROOT, 'Chats', 'chat2.json'))
wr('Assets/Set1/thing1/model.glb', os.urandom(5000))
r = ns['bv_run'](200)
ch = {x['name']: x for x in r['items']}
ok('changed source in a zip: readable, not failed', ch.get('Tools/script3.py', {}).get('result') == 'readable' and 'source changed, archive readable' in ch['Tools/script3.py']['why'], ch.get('Tools/script3.py'))
ok('removed source: readable, not failed', ch.get('Chats/chat2.json', {}).get('result') == 'readable', ch.get('Chats/chat2.json'))
ok('changed source in the mirror: readable', ch.get('Set1/thing1/model.glb', {}).get('result') == 'readable', ch.get('Set1/thing1/model.glb'))
ok('still a pass overall', r['outcome'] == 'pass' and r['readable'] >= 3, r['text'])

# ---- corrupted backups: a damaged zip entry, a zip that does not open, a mirror copy with other bytes
def stored_zip(path, rels):
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_STORED) as z:
        for rel in rels: z.write(J(ROOT, *rel.split('/')), rel)
good = J(TARGET, 'daily', 'LocalAI-2099-01-01_0100.zip')
stored_zip(good, ['Tools/script5.py', 'Tools/script6.py', 'Library/notes/readme.md'])
with zipfile.ZipFile(good) as z: info = z.getinfo('Tools/script6.py')
with open(good, 'r+b') as f:
    f.seek(info.header_offset + 26); nl, xl = struct.unpack('<HH', f.read(4))
    pos = info.header_offset + 30 + nl + xl + 2; f.seek(pos); b = f.read(1); f.seek(pos); f.write(bytes([b[0] ^ 0xFF]))
with open(J(TARGET, 'daily', 'LocalAI-2001-01-01_0000.zip'), 'wb') as f: f.write(b'PK\x03\x04 this is not a whole zip')
mp = J(TARGET, 'mirror', 'Assets', 'Set1', 'thing4', 'model.glb'); st = os.stat(mp)
data = bytearray(open(mp, 'rb').read()); data[100] ^= 0xFF; open(mp, 'wb').write(bytes(data)); os.utime(mp, (st.st_atime, st.st_mtime))
ns['HB']['alerts'] = []
r = ns['bv_run'](200)
bad = {(x['set'], x['name']): x for x in r['items'] if x['result'] == 'FAILED'}
ok('damaged zip entry: FAILED (stored checksum wrong)', ('daily/LocalAI-2099-01-01_0100.zip', 'Tools/script6.py') in bad, list(bad))
ok('the other entries of that zip still pass', any(x['set'].endswith('2099-01-01_0100.zip') and x['result'] == 'match' for x in r['items']))
ok('a zip that does not open: FAILED for the whole zip', ('daily/LocalAI-2001-01-01_0000.zip', '(the whole zip)') in bad, list(bad))
ok('mirror copy with other bytes than an unchanged source: FAILED', ('mirror/Assets', 'Set1/thing4/model.glb') in bad and 'DIFFERENT' in bad[('mirror/Assets', 'Set1/thing4/model.glb')]['why'], list(bad))
ok('the run is a fail with a count', r['outcome'] == 'fail' and r['failed'] == 3 and 'FAILED' in r['text'], r['text'])
ok('alert: a service alert line', any('Backup check FAILED' in a['text'] for a in ns['HB']['alerts']), ns['HB']['alerts'])
try: hub = ns['st_hub']()
except Exception as e: hub = {'error': 'st_hub crashed: %s' % e}
ok('alert: red on the hub status tile', 'Backup check FAILED' in str(hub.get('error') or ''), hub.get('error'))
ex = ns['phone_extras']()
ok('alert: the wall board Backups tile goes red with a line', ex.get('backup', {}).get('ok') is False and 'Backup check failed' in ex['backup'].get('error', '') and ex['backup_check']['outcome'] == 'fail', ex.get('backup'))
ok('workload status of a failed run says failed', ns['bv_wl_status'](r['id'])['state'] == 'failed')

# ---- a secrets mirror set is skipped by name, never opened
ns['BACKUP_MIRROR'] = list(ns['BACKUP_MIRROR']) + [('Keys', 'Keys-Copy', None)]
os.makedirs(J(TARGET, 'mirror', 'Keys-Copy'), exist_ok=True)
sets, skipped = ns['bv_sets'](TARGET)
ok('a keys mirror set is skipped, not checked', 'mirror/Keys-Copy' in skipped and not any('Keys' in s['name'] for s in sets), skipped)
ok('bv_secret rules', ns['bv_secret']('Panel/panel-config.json') and ns['bv_secret']('a/_Keys-Backup/x') and ns['bv_secret']('x.lbkey')
   and ns['bv_secret']('my-secrets.txt') and not ns['bv_secret']('Tools/hotkeys.py') and not ns['bv_secret']('Assets/monkeys/a.glb'))

# ---- a later clean pass clears the red (remove the broken ones)
os.remove(good); os.remove(J(TARGET, 'daily', 'LocalAI-2001-01-01_0000.zip')); shutil.copy2(J(ROOT, 'Assets', 'Set1', 'thing4', 'model.glb'), mp)
r = ns['bv_run'](200)
ok('after the fix the check passes again', r['outcome'] == 'pass', r['text'])
ok('and the red is gone', 'Backup check FAILED' not in str(ns['st_hub']().get('error') or '') and ns['phone_extras']().get('backup', {}).get('ok') is not False)

# ---- runner tool + workloads start/status (background thread)
r = ns['_bv_runner']({'action': 'run', 'files': 4})
ok('runner run starts a check', r.get('ok') and r.get('job', '').startswith('bv-'), r)
wait_idle()
st = ns['_bv_runner']({'action': 'state'})
ok('runner state shows the finished run', st.get('ok') and st['last']['id'] == r['job'] and st['last']['checked'] == 4 and not st['running'], st.get('last'))
hs = ns['_bv_runner']({'action': 'history'})
ok('runner history lists runs newest first with text', hs.get('ok') and hs['runs'][0]['id'] == r['job'] and 'PASS' in hs['text'])
ok('runner cannot change settings', not ns['_bv_runner']({'action': 'settings', 'files': 99}).get('ok'))
ok('unknown action refused', not ns['_bv_runner']({'action': 'zap'}).get('ok'))
time.sleep(1.1)
r = ns['workloads_action']({'action': 'start', 'id': 'backup-verify', 'goal': 'check 3 files'})
ok('workloads start runs a check with the number from the goal', r.get('ok') and r.get('id', '').startswith('bv-') and '3' in r.get('text', ''), r)
wait_idle()
s = ns['workloads_action']({'action': 'status', 'id': 'backup-verify', 'job': r['id']})
ok('workloads status: done', s.get('state') == 'done' and 'Checked 3 files' in s.get('text', ''), s)
ok('workloads status of an unknown id: failed, plain words', ns['bv_wl_status']('bv-nope')['state'] == 'failed')
ok('history holds the newest runs, file lists only on the newest', all('items' not in x for x in ns['bv_data']()['runs'][:-ns['BV_KEEP_ITEMS']]))

# ---- settings (page)
ns['bv_settings']({'files': 500, 'from': 23, 'to': 4, 'on': True})
c = ns['bv_cfg']()
ok('settings are clamped and saved', c == {'on': True, 'files': 200, 'from': 23, 'to': 4}, c)

# ---- the night: window, once per night, idle only, Callosum hold
ns['bv_settings']({'files': 3, 'from': 1, 'to': 6})
tm = lambda h, d=9: time.localtime(time.mktime((2026, 12, d, h, 30, 0, 0, 0, -1)))
ok('window 1-6: 0:30 is outside, 2:30 inside', not ns['bv_in_window'](0, 1, 6) and ns['bv_in_window'](2, 1, 6))
ok('window 22-5 crosses midnight', ns['bv_in_window'](23, 22, 5) and ns['bv_in_window'](3, 22, 5) and not ns['bv_in_window'](12, 22, 5))
ok('night key: 3:00 in a 22-5 window belongs to the night before', ns['bv_night_key'](tm(3), 22) == '2026-12-08' and ns['bv_night_key'](tm(23), 22) == '2026-12-09')
ok('tick outside the window does nothing', ns['bv_tick'](tm(12)) == 'outside window')
real_rs = ns['runner_state']
ns['runner_state'] = lambda: {'busy': 'main: a task', 'lanes': [{'lane': 'main', 'busy': 'a task'}]}
ok('waits while the runner has tasks', ns['bv_tick'](tm(2)) == 'busy' and 'runner' in ns['BV']['waiting'], ns['BV']['waiting'])
ns['runner_state'] = real_rs
ns['GL']['parts']['zz'] = {'state': 'running', 'pc': 'PC1', 'job': 'j'}
ok('waits while a Glia part runs', ns['bv_tick'](tm(2)) == 'busy' and 'Glia' in ns['BV']['waiting'], ns['BV']['waiting'])
ns['GL']['parts'].pop('zz')
hub = ns['bv_hub']()
ns['CBM'].post('some-chat', ['%s:cpu' % hub], 'a test hold', ns['CBM'].now_dt() + __import__('datetime').timedelta(minutes=30), 'x', '', ns['CB_DIR'])
ok('waits while a chat holds a part of the hub on the board', ns['bv_tick'](tm(2)) == 'busy' and 'some-chat' in ns['BV']['waiting'], ns['BV']['waiting'])
ns['CBM'].release('some-chat', root=ns['CB_DIR'])
ns['BK']['running'] = True
ok('waits while the nightly backup runs', ns['bv_tick'](tm(2)) == 'busy' and 'backup' in ns['BV']['waiting'])
ns['BK']['running'] = False
CFG['bv_board_in_demo'] = True
seen = []
_ck = ns['bv_check']
def spy(*a):
    seen.append(ns['cb_panel_holds']().get('lb-backupcheck')); seen.append((ns['CBM'].read_chat('lb-backupcheck', ns['CB_DIR']) or {}).get('holds'))
    seen.append(ns['_bv_busy']())
    return _ck(*a)
ns['bv_check'] = spy
ok('runs when idle inside the window', ns['bv_tick'](tm(2)) == 'ran' and ns['bv_last']()['why'] == 'nightly')
ns['bv_check'] = _ck
ok('while running it holds <hub>:cpu on the board (lb-backupcheck)', seen and seen[0][0] == ['%s:cpu' % hub] and seen[1] == ['%s:cpu' % hub], seen[:2])
ok('while running a safe restart waits (busy check)', seen and seen[2] and 'backup check' in seen[2][0], seen[2:3])
ok('after the run the hold is let go', not (ns['CBM'].read_chat('lb-backupcheck', ns['CB_DIR']) or {}).get('holds') and ns['cb_panel_holds']()['lb-backupcheck'] == ([], ''))
ok('only once per night', ns['bv_tick'](tm(4)) == 'done tonight')
ok('the next night runs again', ns['bv_tick'](tm(2, 10)) == 'ran')
CFG['bv_on'] = False
ok('switched off: no nightly check', ns['bv_tick'](tm(2, 11)) == 'off')
CFG['bv_on'] = True
CFG.pop('bv_board_in_demo', None)

# ---- one check at a time
ns['BV']['lock'].acquire()
try:
    try: ns['bv_run'](2); twice = False
    except RuntimeError as e: twice = 'already running' in str(e)
finally: ns['BV']['lock'].release()
ok('a second check at the same time is refused', twice)


# ======== agy review fixes (Dec 8) ========
# agy 2: two quick clicks -> one check; unique job ids
gate = threading.Event()
_ck2 = ns['bv_check']
ns['bv_check'] = lambda *a: (gate.wait(10), _ck2(*a))[1]
j1 = ns['bv_start'](2)
ok('bv_start marks the check running before its thread starts', ns['BV']['running'] and ns['BV']['job'] == j1)
try: ns['bv_start'](2); second = 'no error'
except RuntimeError as e: second = str(e)
ok('a second start while one runs is refused at once', 'already running' in second, second)
r2 = ns['_bv_runner']({'action': 'run', 'files': 2})
ok('the runner gets a plain refusal too', not r2.get('ok') and 'already running' in r2.get('error', ''), r2)
gate.set(); wait_idle(); ns['bv_check'] = _ck2
ok('the first check finished under its own id', ns['bv_wl_status'](j1)['state'] == 'done', ns['bv_wl_status'](j1))
ok('job ids never collide in the same second', len({ns['bv_job_id']() for _ in range(5)}) == 5)

# agy 5: never while the nightly backup runs (it prunes zips and copies mirror files)
ns['BK']['running'] = True
try: ns['bv_start'](2); during = 'started'
except RuntimeError as e: during = str(e)
ok('a check by hand waits while the backup runs', 'backup is running' in during, during)
try: ns['bv_run'](2); during = 'started'
except RuntimeError as e: during = str(e)
ok('bv_run itself refuses too, and frees its lock', 'backup is running' in during and ns['BV']['lock'].acquire(False))
ns['BV']['lock'].release()
r = ns['_wl_runner']({'action': 'start', 'id': 'backup-verify', 'goal': 'check 2 files'})
ok('workloads start says so plainly', not r.get('ok') and 'backup is running' in r.get('error', ''), r)
ns['BK']['running'] = False

# agy 1: the night is stamped only after a real result; an unreachable location tries again later
CFG['backup_target'] = J(TARGET, 'asleep')
d12 = lambda h, m=30: time.localtime(time.mktime((2026, 12, 12, h, m, 0, 0, 0, -1)))
ok('location asleep at the start of the window: error, not stamped', ns['bv_tick'](d12(1, 10)) == 'error' and ns['bv_data']().get('last_night') != '2026-12-12', ns['BV']['waiting'])
ok('no red for an error', 'Backup check FAILED' not in str(ns['st_hub']().get('error') or ''))
ok('it waits before trying again', ns['bv_tick'](d12(1, 20)) == 'retry later')
CFG['backup_target'] = TARGET
ok('once the location is back (30 min later) the night still gets its check', ns['bv_tick'](d12(1, 45)) == 'ran' and ns['bv_data']()['last_night'] == '2026-12-12')
ns['BV']['lock'].acquire()
try: res = ns['bv_tick'](time.localtime(time.mktime((2026, 12, 13, 2, 0, 0, 0, 0, -1))))
finally: ns['BV']['lock'].release()
ok('a check by hand holding the lock: the night waits, not stamped', res == 'busy' and ns['bv_data']()['last_night'] == '2026-12-12', res)
empty = tempfile.mkdtemp(prefix='lbt_bvempty_'); CFG['backup_target'] = empty
r = ns['bv_run'](3)
ok('empty backup location: error with plain words', r['outcome'] == 'error' and 'No backup files found' in r['text'], r['text'])
CFG['backup_target'] = TARGET; shutil.rmtree(empty, ignore_errors=True)

# agy 1: the history file is changed under one lock (two writers keep both changes)
ths = [threading.Thread(target=ns['bv_record'], args=({'id': 'race%d' % i, 'outcome': 'pass', 'text': 'x', 'checked': 0, 'failed': 0, 'items': []},)) for i in range(8)]
ths.append(threading.Thread(target=lambda: ns['bv_update'](lambda d: d.__setitem__('last_night', '2026-12-30'))))
[t.start() for t in ths]; [t.join() for t in ths]
d = ns['bv_data']()
ok('parallel writes: every run and the night stamp survive', all(any(x['id'] == 'race%d' % i for x in d['runs']) for i in range(8)) and d['last_night'] == '2026-12-30')

# agy 6: zip names that point outside, long mirror paths
zp = J(TARGET, 'odd.zip')
with zipfile.ZipFile(zp, 'w') as z:
    for n in ('/abs.txt', '../up.txt', 'C:/drive.txt', 'dir/', 'fine/ok.txt'): z.writestr(n, 'x')
ents, err = ns['bv_zip_entries']({'path': zp})
ok('zip entries that point outside the folder (or are folders) are never picked', ents == ['fine/ok.txt'], ents)
os.remove(zp)
deep = '/'.join(['d%02d_' % i + 'x' * 20 for i in range(12)]) + '/deep.glb'
srcp = J(ROOT, 'Assets', *deep.split('/')); mirp = J(TARGET, 'mirror', 'Assets', *deep.split('/'))
L = ns['_backup_long']
os.makedirs(L(os.path.dirname(srcp)), exist_ok=True); open(L(srcp), 'wb').write(os.urandom(2222))
os.makedirs(L(os.path.dirname(mirp)), exist_ok=True); shutil.copy2(L(srcp), L(mirp))
mset = [x for x in ns['bv_sets'](TARGET)[0] if x['name'] == 'mirror/Assets'][0]
lst = ns['bv_mirror_files'](mset, __import__('random').Random(1))
dk = [x for x in lst if x.replace('\\', '/').endswith('deep.glb')]
ok('a mirrored file deeper than 260 characters is listed', len(mirp) > 260 and dk, (len(mirp), len(lst)))
it = ns['bv_check'](mset, dk[0], tempfile.mkdtemp(), 0) if dk else {}
ok('and checks out against its long-path original', it.get('result') == 'match', it)
shutil.rmtree(L(J(ROOT, 'Assets', 'd00_' + 'x' * 20)), ignore_errors=True); shutil.rmtree(L(J(TARGET, 'mirror', 'Assets', 'd00_' + 'x' * 20)), ignore_errors=True)

# agy 7: numbers are clamped; a date in a goal is not a file count; same hour twice = any hour
r = ns['bv_wl_start']('check 2026-12-08 backups', 'test'); wait_idle()
ok('a date in the goal is not read as a file count', 'Checking 3 random' in r['text'], r['text'])
r = ns['bv_wl_start']('please check 4 files', 'test'); wait_idle()
ok('"4 files" in the goal is', 'Checking 4 random' in r['text'] and ns['bv_last']()['checked'] == 4, r['text'])
r = ns['_bv_runner']({'action': 'run', 'files': 'lots'}); wait_idle()
ok('runner files that is not a number: the setting', r.get('ok') and '(3 files)' in r['text'], r)
r = ns['_bv_runner']({'action': 'run', 'files': 99999}); wait_idle()
ok('runner files too big: clamped to 200', r.get('ok') and '(200 files)' in r['text'], r)
ns['bv_settings']({'from': 4, 'to': 4})
ok('same hour twice is shown as any hour', 'at any hour' in ns['bv_state']()['plan'])
sv = ns['bv_action']({'action': 'settings', 'from': 1, 'to': 6})
ok('Save answers with what it saved', 'between 1:00 and 6:00' in sv.get('text', ''), sv)

# agy 4 + 8: the page's POST: reads need no PIN, changes need the owner; run details by GET
binds = []
ns['_f_bind'] = lambda h, b, post: binds.append(1)
ns['is_owner'] = lambda: False
ok('POST history / state read without workspace / PIN', ns['_bv_post'](None, {'action': 'history'}).get('ok') and ns['_bv_post'](None, {'action': 'state'}).get('ok') and not binds)
r = ns['_bv_post'](None, {'action': 'run'})
ok('POST run by someone who is not the owner: 403', r.get('_status') == 403 and binds, r)
r = ns['_bv_post'](None, {'action': 'settings', 'files': 7})
ok('POST settings by someone who is not the owner: 403, nothing saved', r.get('_status') == 403 and ns['bv_cfg']()['files'] == 3)
ns['is_owner'] = lambda: True
ok('the owner may change settings', ns['_bv_post'](None, {'action': 'settings', 'files': 3}).get('ok'))
get = ns['EXT']['routes'][('GET', '/api/x/backupverify')]
last = ns['bv_last']()
dr = get(None, {'run': [last['id']]})
ok('GET ?run=<id> gives that run with its files', dr.get('ok') and dr['run']['id'] == last['id'] and 'items' in dr['run'])
ok('GET with no run gives the page state', 'plan' in get(None, {}))
js = open(J(ns['HERE'], 'ui', 'x_backup-verify.js'), encoding='utf-8').read()
ok('page: run details come by GET, the file list redraws only on a new run', "?run=" in js and "drawnItems" in js and "action: 'history'" not in js)

# agy 8: the history keeps 60 runs, file lists on the newest 10
for i in range(70): ns['bv_record']({'id': 'fill%d' % i, 'outcome': 'pass', 'text': 'x', 'checked': 1, 'failed': 0, 'items': [{'name': 'a'}]})
d = ns['bv_data']()['runs']
ok('history is cut to the newest 60 runs', len(d) == ns['BV_KEEP_RUNS'] and d[-1]['id'] == 'fill69')
ok('only the newest 10 keep their file lists', sum(1 for x in d if 'items' in x) == ns['BV_KEEP_ITEMS'] and 'items' in d[-1] and 'items' not in d[-11])

# ---- the page state
s = ns['bv_state']()
ok('page state: plan says which folders and that nothing is written', TARGET in s['plan'] and 'only read' in s['plan'] and 'keys' in s['never'].lower())
ok('page state history has no file lists (kept small)', all('items' not in x for x in s['history']))

shutil.rmtree(TARGET, ignore_errors=True)
print('%d/%d passed' % (sum(R), len(R)))
sys.exit(0 if all(R) else 1)
