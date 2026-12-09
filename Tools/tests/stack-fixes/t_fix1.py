# Fix 1 tests: damaged config restore, backup guard, users.json, signing key move / refuse / new hub, concurrent saves.
import os, sys, json, threading, time, base64, shutil
sys.path.insert(0, os.path.dirname(__file__))
from lbtest import load
R = []
def ok(name, cond, extra=''): R.append((name, bool(cond))); print(('PASS ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra else ''))

# 1. zero-byte config with a good backup -> restored, broken copy kept, CFG has the backup's values
def prep1(root):
    open(os.path.join(root, 'Panel', 'panel-config.json'), 'wb').write(b'\x00' * 500)
    json.dump({'mode': 'free', 'marker': 'good-old'}, open(os.path.join(root, 'Old', 'settings', 'panel-config.json.20261101-000000'), 'w'))
    json.dump({'mode': 'free', 'marker': 'good-new'}, open(os.path.join(root, 'Old', 'settings', 'panel-config.json.20261102-000000'), 'w'))
    open(os.path.join(root, 'Old', 'settings', 'panel-config.json.20261103-000000'), 'w').write('')        # a zero-byte backup must be skipped
ns = load(prepare=prep1)
ok('zero-byte config restored from newest GOOD backup', ns['CFG'].get('marker') == 'good-new' and ns['CFG_RESTORED'] == '20261102-000000', ns['CFG_RESTORED'])
ok('broken copy kept aside', any(f.startswith('panel-config.broken-') for f in os.listdir(os.path.join(ns['_ROOT'], 'Old', 'settings'))))
ok('not flagged lost', not ns['CFG_LOST'])

# 2. half-written JSON, no backup -> defaults, flagged lost
ns = load(prepare=lambda r: open(os.path.join(r, 'Panel', 'panel-config.json'), 'w').write('{"mode": "fr'))
ok('half JSON, no backup -> CFG_LOST', ns['CFG_LOST'] and ns['CFG'].get('mode') in ('offline', 'hybrid'))

# 3. backup guard: a damaged file is never backed up
root = ns['_ROOT']; f = os.path.join(root, 'Panel', 'presets.json'); open(f, 'w').write('')
ns['_BK_LAST'].clear(); ns['settings_backup'](f)
ok('empty file not backed up', not any(x.startswith('presets.json.') for x in os.listdir(os.path.join(root, 'Old', 'settings'))))
json.dump({'a': 1}, open(f, 'w')); ns['_BK_LAST'].clear(); ns['settings_backup'](f)
ok('good file backed up', any(x.startswith('presets.json.') for x in os.listdir(os.path.join(root, 'Old', 'settings'))))

# 4. 20 threads saving the config at once -> valid JSON, no temp files left
errs = []
def w(i):
    try:
        for k in range(15): ns['CFG']['t%d' % i] = k; ns['save_json'](ns['CFG_FILE'], ns['CFG'])
    except Exception as e: errs.append(repr(e))
ts = [threading.Thread(target=w, args=(i,)) for i in range(20)]; [t.start() for t in ts]; [t.join() for t in ts]
ok('concurrent saves: no errors', not errs, errs[:2])
ok('concurrent saves: valid JSON', ns['json_file_ok'](ns['CFG_FILE']))
ok('concurrent saves: no temp files left', not [x for x in os.listdir(os.path.join(root, 'Panel')) if x.endswith('.tmp')])

# 5. users.json damaged, no backup -> owner gets pin_lost, bind refused; setting the PIN clears it
open(ns['USERS_FILE'], 'w').write('{"own')
u = ns['users_load'](); oid = ns['OWNER_ID']
ok('damaged users.json, no backup -> owner pin_lost', u[oid].get('pin_lost') is True)
try: ns['user_bind']('', ''); ok('bind refused while pin_lost', False)
except PermissionError: ok('bind refused while pin_lost', True)
ns['user_set'](oid, pin='1234'); ns['user_bind']('', '1234'); ok('PIN set again -> bind works', True)

# 5b. users.json damaged WITH a good backup -> restored, accounts kept
def prep5(r):
    json.dump({'owner-x': {'name': 'X'}}, open(os.path.join(r, 'Old', 'settings', 'users.json.20261101-000000'), 'w'))
ns = load(prepare=prep5); open(ns['USERS_FILE'], 'w').write('')
u = ns['users_load'](); ok('damaged users.json restored from backup', 'owner-x' in u and not u[ns['OWNER_ID']].get('pin_lost'))

# 6. signing key
ns = load(); root = ns['_ROOT']
n, e, d = ns['sign_key'](); kf = os.path.join(root, 'Keys', 'hub-sign-key.json')
ok('new hub: key made in Keys', os.path.isfile(kf) and n.bit_length() == 2048)
ns['sign_pub_publish'](); pubid = ns['sign_pub']()['id']
ok('hub_pub.json published', os.path.isfile(os.path.join(root, 'Neuron', 'Neuron', 'hub_pub.json')))
sig = ns['sign_bytes'](b'hello'); ok('signature verifies', ns['sign_check'](b'hello', sig))
# move from config: new process where the key is only in panel-config.json
key = json.load(open(kf))
def prep6(r):
    os.makedirs(os.path.join(r, 'Neuron', 'Neuron'), exist_ok=True)
    shutil.copy(os.path.join(root, 'Neuron', 'Neuron', 'hub_pub.json'), os.path.join(r, 'Neuron', 'Neuron', 'hub_pub.json'))
    json.dump({'mode': 'free', 'node_sign_key': key}, open(os.path.join(r, 'Panel', 'panel-config.json'), 'w'))
ns2 = load(prepare=prep6); r2 = ns2['_ROOT']
ok('move: same public key id', ns2['sign_pub']()['id'] == pubid)
ok('move: key file written, removed from config', os.path.isfile(os.path.join(r2, 'Keys', 'hub-sign-key.json')) and 'node_sign_key' not in json.load(open(os.path.join(r2, 'Panel', 'panel-config.json'))))
ok('move: old signature still verifies', ns2['sign_check'](b'hello', sig))
# key lost but hub_pub.json published -> refuse, never a new key
def prep7(r):
    os.makedirs(os.path.join(r, 'Neuron', 'Neuron'), exist_ok=True)
    shutil.copy(os.path.join(root, 'Neuron', 'Neuron', 'hub_pub.json'), os.path.join(r, 'Neuron', 'Neuron', 'hub_pub.json'))
ns3 = load(prepare=prep7); r3 = ns3['_ROOT']
try: ns3['sign_key'](); ok('lost key + pinned pub -> refused', False)
except RuntimeError as ex: ok('lost key + pinned pub -> refused', 'missing' in str(ex))
ok('lost key: no new key file made', not os.path.isfile(os.path.join(r3, 'Keys', 'hub-sign-key.json')))
before = open(os.path.join(r3, 'Neuron', 'Neuron', 'hub_pub.json')).read(); ns3['sign_pub_publish']()
ok('lost key: hub_pub.json NOT overwritten', open(os.path.join(r3, 'Neuron', 'Neuron', 'hub_pub.json')).read() == before)
# wrong key file vs pinned pub -> refused
other = ns3['_keygen'](); json.dump(other, open(os.path.join(r3, 'Keys', 'hub-sign-key.json'), 'w'))
try: ns3['sign_key'](); ok('mismatched key -> refused', False)
except RuntimeError as ex: ok('mismatched key -> refused', 'does not match' in str(ex))
# deliberate new key
r = ns3['hub_new_signing_key']({}); ok('new_signing_key needs confirm', r.get('ok') is False)
r = ns3['hub_new_signing_key']({'confirm': 'yes'}); ok('new_signing_key with confirm', r.get('ok') and ns3['sign_pub']()['id'] != pubid, r.get('id'))
ok('old pub kept in Keys\\old, not in Neuron package', any(x.startswith('hub_pub.') for x in os.listdir(os.path.join(r3, 'Keys', 'old'))) and
   not [x for x in os.listdir(os.path.join(r3, 'Neuron', 'Neuron')) if x != 'hub_pub.json' and x != 'hub.json'])
print('\n%d/%d passed' % (sum(1 for _, c in R if c), len(R)))
