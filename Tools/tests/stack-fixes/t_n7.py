# Neuron 2.10.4 + hub signing tests: hub signs commands (cmd_sign) and the update version; a copy of the worktree neuron.py
# (in a temp folder) checks them. Nothing touches a real Neuron.
import os, sys, json, time, shutil, tempfile, importlib.util, hashlib
HERE = os.path.dirname(os.path.abspath(__file__))
WT = os.environ.get('LB_WT') or os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
sys.path.insert(0, os.path.join(WT, 'Tools', 'tests', 'stack-fixes'))
import lbtest
lbtest.PANEL = os.path.join(WT, 'Panel')
R = []
def ok(name, cond, extra=''): R.append(bool(cond)); print(('PASS ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra else ''))
def raises(fn, word=''):
    try: fn(); return False
    except Exception as e: return word.lower() in str(e).lower()
ns = lbtest.load(); hroot = ns['_ROOT']
ns['sign_pub_publish']()
pub = os.path.join(hroot, 'Neuron', 'Neuron', 'hub_pub.json')
def neuron():
    d = tempfile.mkdtemp(prefix='lbn_'); shutil.copy(os.path.join(WT, 'Neuron', 'Neuron', 'neuron.py'), d); shutil.copy(pub, d)
    return d
def load(d):
    spec = importlib.util.spec_from_file_location('neuron_t%d' % int(time.time() * 1000), os.path.join(d, 'neuron.py'))
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    m.ini = lambda k, dflt='': 'NODE1' if k == 'id' else dflt
    return m
nd = neuron(); m = load(nd)
ok('Neuron is 2.10.4', m.VERSION == '2.10.4')
args = {'job': 'j1', 'name': 'rprop_x', 'workflow': {'1': {'class_type': 'UNETLoader', 'inputs': {'unet_name': 'q.safetensors'}}}}
c = ns['cmd_sign']('nid1', {'id': 'NODE1'}, {'cmd': 'c100', 'action': 'draw_picture', 'args': args})
ok('hub: plain commands get a csig', 'csig' in c)
ok('A33: a signed command passes', m.cmd_check(c).get('action') == 'draw_picture')
ok('A33: the same command again is refused (replay)', raises(lambda: m.cmd_check(c), 'already run'))
c2 = ns['cmd_sign']('nid1', {'id': 'NODE1'}, {'cmd': 'c101', 'action': 'draw_picture', 'args': args}); c2['args'] = dict(args, name='evil')
ok('A33: changed arguments are refused', raises(lambda: m.cmd_check(c2), 'changed'))
c3 = ns['cmd_sign']('nid1', {'id': 'OTHER'}, {'cmd': 'c102', 'action': 'draw_picture', 'args': args})
ok('A33: a command signed for another PC is refused', raises(lambda: m.cmd_check(c3), 'another node'))
c4 = ns['cmd_sign']('nid1', {'id': 'NODE1'}, {'cmd': 'c103', 'action': 'set_pause', 'args': {}}); c4['action'] = 'quit'
ok('A33: swapping the action is refused', raises(lambda: m.cmd_check(c4), 'another action'))
ok('A33: an unsigned command is refused', raises(lambda: m.cmd_check({'cmd': 'c104', 'action': 'draw_picture', 'args': args}), 'not a signed'))
signed_cmd = {'cmd': 'r1', 'action': 'run', 'args': {'signed': {'body': '{}', 'sig': 'x'}}, 'csig': 'keep'}
ok('hub: commands that already carry a signature are left as they are', ns['cmd_sign']('nid1', {'id': 'NODE1'}, signed_cmd) is signed_cmd or ns['cmd_sign']('nid1', {'id': 'NODE1'}, signed_cmd).get('csig') == 'keep')
# A44: the seen list survives a restart
m2 = load(nd)
ok('A44: after a restart the old command is still refused', raises(lambda: m2.cmd_check(c), 'already run'))
ok('A44: seen list file exists', os.path.isfile(os.path.join(nd, 'logs', 'seen-commands.json')))
# A35: the update version is signed together with the files
man = {'neuron.py': 'aa', 'pc_help.py': 'bb'}
vsig = ns['sign_bytes'](json.dumps({'files': man, 'version': '2.10.5'}, sort_keys=True, separators=(',', ':')).encode('utf-8'))
good = json.dumps({'files': man, 'version': '2.10.5'}, sort_keys=True, separators=(',', ':')).encode('utf-8')
bad = json.dumps({'files': man, 'version': '9.9.9'}, sort_keys=True, separators=(',', ':')).encode('utf-8')
ok('A35: the signed version checks out', m.sig_ok(good, vsig))
ok('A35: a faked higher version does not', not m.sig_ok(bad, vsig))
# A46 / A48 / A37 bits
lf = os.path.join(nd, 'logs', 'big.log'); open(lf, 'wb').write(b'x' * (6 * 1048576)); m.log_rotate(lf)
ok('A46: a 6 MB Neuron log becomes .old', os.path.isfile(lf + '.old') and not os.path.isfile(lf))
ok('A48: engine_loop restarts its inner loop', hasattr(m, '_engine_loop_inner') and 'while True' in open(os.path.join(nd, 'neuron.py'), encoding='utf-8').read().split('def engine_loop')[1][:400])
h = m.UPD_HELPER
ok('A36/A37: helper waits for the process, swaps atomically, rolls back if the new one does not answer',
   'wait_pid(pid' in h and "dst + '.new'" in h and 'putting the old files back' in h)
print('\n%d/%d passed' % (sum(R), len(R)))
