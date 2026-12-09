# Status panel (kiosk) tests, Dec 6 (worktree code, temp folders through lbtest): a no-lock key only pairs with a status-panel
# code; a panel is view-only (PANEL_OPS allow-list, checked in the real encrypted /lb2 path); the hub's remote-control
# commands are a fixed list, only for panels, and ride back on the panel's own poll; revoking clears them; panels get the lite APK.
import os, sys, json, time, base64
HERE = os.path.dirname(os.path.abspath(__file__))
WT = os.environ.get('LB_WT', os.path.abspath(os.path.join(HERE, '..', '..', '..')))
sys.path.insert(0, os.path.join(WT, 'Tools', 'tests', 'stack-fixes'))
import lbtest
lbtest.PANEL = os.path.join(WT, 'Panel')
R = []
def ok(name, cond, extra=''): R.append(bool(cond)); print(('PASS ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra else ''))
def raises(fn, word=''):
    try: fn(); return False
    except Exception as e: return word.lower() in str(e).lower()
ns = lbtest.load()
ns['phone_where'] = lambda ip: 'home'
LOG = []; ns['rlog_remote'] = lambda m: LOG.append(m)
def phone_key():
    k, H = ns['ecdh_new'](); return base64.b64encode(ns['p256_raw'](H)).decode()
def pair(panel, lock, name='Board'):
    code = ns['phone_code_new'](name, panel)['code'].replace('-', ''); pub = phone_key()
    b = {'name': name, 'pub': pub, 'mac': ns['_pair_mac'](code, 'lb2-pair', name, pub)}
    if lock is not None: b['lock'] = lock
    return ns['phone_pair2'](b, '192.168.1.60')
# pairing rules
ok('a no-lock key with a normal phone code is refused', raises(lambda: pair(False, False), 'no screen lock'))
r = pair(True, False); pid = r['device']; rec = ns['phone_data']()['devices'][pid]
ok('a no-lock key pairs with a status-panel code', pid.startswith('q') and r.get('view_only') is True)
ok('  ...and the hub stores it view-only, lock False', rec.get('view_only') is True and rec.get('lock') is False)
r2 = pair(True, True, 'Tablet'); rec2 = ns['phone_data']()['devices'][r2['device']]
ok('a locked device with a panel code is still view-only (the code decides, not the device)', rec2.get('view_only') is True and rec2.get('lock') is False)
ns['CFG']['phone_v1'] = True
pc = ns['phone_code_new']('old', True)['code']
ok('Fable #3: the old v1 pairing never takes a panel code', raises(lambda: ns['phone_pair'](pc, 'old', '192.168.1.61'), 'new app'))
ns['CFG']['phone_v1'] = False
r3 = pair(False, None, 'Pixel'); phid = r3['device']; rec3 = ns['phone_data']()['devices'][phid]
ok('an old app (no lock field) with a normal code pairs as a normal phone', not rec3.get('view_only') and rec3.get('lock') is True and not r3.get('view_only'))
ok('a status-panel code is single use and expires like a phone code', ns['phone_code_new']('x', True)['minutes'] == 10)
# the real encrypted path: build a session by hand and call PhoneHandler._lb2
H = ns['PhoneHandler']
def lb2(did, op, args=None, where='home'):
    sid = base64.urlsafe_b64encode(os.urandom(15)).decode(); c2s, s2c = os.urandom(32), os.urandom(32)
    ns['PHONE']['sessions'][sid] = {'did': did, 'c2s': c2s, 's2c': s2c, 'ctr': 0, 'exp': time.time() + 600}
    body = ns['aead_seal'](c2s, ns['lb2_nonce'](1), json.dumps({'op': op, 'args': args or {}}).encode(), sid.encode())
    h = H.__new__(H); out = {}
    h.send = lambda code, b: out.update(code=code, body=b)
    h._lb2({'sid': sid, 'n': 1, 'c': base64.b64encode(body).decode()}, '192.168.1.60', where)
    if out.get('code') != 200: return {'http': out.get('code')}
    return json.loads(ns['aead_open'](s2c, ns['lb2_nonce'](1), base64.b64decode(out['body']['c']), (sid + '/r').encode()))['res']
called = []
real_op = ns['phone_op']
ns['phone_op'] = lambda did, op, a: (called.append(op), {'ok': op})[1]
for op in ('chat', 'queue_add', 'queue_pause', 'review', 'browser_do', 'workspaces', 'room_do', 'search', 'glia_do', 'house', 'made_pic', 'limits_set'):
    res = lb2(pid, op)
    ok('panel: %s is refused before phone_op runs' % op, res.get('error') == 'This is a view-only status panel.' and op not in called, res)
for op in ('status', 'sensors', 'gwork', 'queue', 'assets', 'thumb', 'hello'):
    res = lb2(pid, op); ok('panel: %s is allowed' % op, res.get('ok') == op, res)
ok('a normal phone can still chat', lb2(phid, 'chat').get('ok') == 'chat')
ok('Fable #1: a panel is refused away from home', 'home network only' in str(lb2(pid, 'status', where='tailscale')))
ok('  ...a phone is not', lb2(phid, 'status', where='tailscale').get('ok') == 'status')
ns['phone_op'] = lambda did, op, a: {'hub': 'h', 'away': '100.1.2.3', 'away_mode': 'tailscale', 'home': ['192.168.1.2']}
hp = lb2(pid, 'hello'); hq = lb2(phid, 'hello')
ok('Fable #5: hello hides the away address from a panel only', 'away' not in hp and 'away_mode' not in hp and hq.get('away') == '100.1.2.3', (hp, hq))
ns['phone_op'] = lambda did, op, a: (called.append(op), {'ok': op})[1]
LOG.clear(); lb2(pid, 'panel_poll'); lb2(pid, 'status')
ok('Fable #6: polls are not logged, other ops are', not any('panel_poll' in m for m in LOG) and any(' status' in m for m in LOG), LOG)
ok('a normal phone cannot use panel_poll', 'not a status panel' in str(lb2(phid, 'panel_poll')))
ns['phone_op'] = real_op
# remote control
ok('commands only for panels', raises(lambda: ns['panel_cmd'](phid, 'reload', {}), 'not a status panel'))
ok('unknown commands are refused', raises(lambda: ns['panel_cmd'](pid, 'shell', {'cmd': 'rm'}), 'unknown'))
ok('page must be one of the view pages', raises(lambda: ns['panel_cmd'](pid, 'page', {'page': 'chat'}), 'page must'))
ns['panel_cmd'](pid, 'reload', {}); ns['panel_cmd'](pid, 'reload', {}); ns['panel_cmd'](pid, 'page', {'page': 'queue', 'evil': 1})
st = [d for d in ns['phone_state']()['devices'] if d['id'] == pid][0]
ok('phone_state shows the panel and what waits (one of each kind)', st['view_only'] and sorted(st['waiting']) == ['page', 'reload'], st['waiting'])
res = lb2(pid, 'panel_poll', {'status': {'app': '2.7.8', 'page': 'status', 'screen': 'on', 'battery': 81, 'junk': 'x' * 999}})
cmds = res.get('cmds') or []
seen = ns['PANEL']['seen'][pid]
ok('the panel picks up the commands on its encrypted poll', [c['cmd'] for c in cmds] == ['reload', 'page'], cmds)
ok('extra args are dropped (page only)', cmds[1]['args'] == {'page': 'queue'}, cmds[1])
ok('commands are handed out once', lb2(pid, 'panel_poll').get('cmds') == [])
ok('the panel status is kept, unknown keys dropped', seen.get('battery') == '81' and 'junk' not in seen, seen)
ns['panel_cmd'](pid, 'screen_off', {})
ns['_phone_api'](None, {'action': 'revoke', 'id': pid})
ok('revoke clears waiting commands and cuts the panel off', pid not in ns['PANEL']['cmds'] and lb2(pid, 'panel_poll').get('http') == 401)
# lite APK for panels
ad = os.path.join(ns['ROOT'], 'Android'); os.makedirs(ad, exist_ok=True)
open(os.path.join(ad, 'Local-Brain.apk'), 'wb').write(b'F' * 1000); open(os.path.join(ad, 'Local-Brain-lite.apk'), 'wb').write(b'L' * 300)
json.dump({'code': 19, 'name': '2.7.8'}, open(os.path.join(ad, 'app.json'), 'w'))
ok('Fable #8: no app-lite.json = the panel gets the full APK (no stale lite)', ns['phone_app_info'](ns['_phone_lite'](r2['device']))['size'] == 1000)
json.dump({'code': 19, 'name': '2.7.8'}, open(os.path.join(ad, 'app-lite.json'), 'w'))
ok('a panel is offered the lite APK (with app-lite.json)', ns['phone_app_info'](ns['_phone_lite'](r2['device']))['size'] == 300)
ok('a phone is offered the full APK', ns['phone_app_info'](ns['_phone_lite'](phid))['size'] == 1000)
print('\n%d/%d passed' % (sum(R), len(R)))
