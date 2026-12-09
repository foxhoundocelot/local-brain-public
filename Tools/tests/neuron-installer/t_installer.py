"""Tests for LocalBrain-Setup (Neuron\\Make-LocalBrain-Setup.bat + Neuron\\LocalBrain-Install.bat). Installs nothing.
Builds the installer into a temp folder, checks what is inside (no secrets, the right files), then dry-runs the .exe and
the zip copy and reads the install log. Run: python Tools\\tests\\neuron-installer\\t_installer.py"""
import os, sys, io, re, json, shutil, zipfile, tempfile, subprocess

NEURON = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', 'Neuron'))
ok = bad = 0
def check(name, cond, extra=''):
    global ok, bad
    if cond: ok += 1; print('  ok   ', name)
    else: bad += 1; print('  FAIL ', name, extra)

tmp = tempfile.mkdtemp(prefix='lbsetup-test-')
out = os.path.join(tmp, 'out')
env = dict(os.environ, MK_NOPAUSE='1', MK_OUT=out)
r = subprocess.run(['cmd', '/c', os.path.join(NEURON, 'Make-LocalBrain-Setup.bat')], env=env, capture_output=True, text=True, timeout=600)
print(r.stdout[-1500:])
exe, zp = os.path.join(out, 'LocalBrain-Setup.exe'), os.path.join(out, 'LocalBrain-Setup.zip')
check('builder made the .exe', os.path.isfile(exe))
check('builder made the .zip', os.path.isfile(zp))
check('builder copied the how-to', os.path.isfile(os.path.join(out, 'LocalBrain-Setup-HowTo.txt')))

z = zipfile.ZipFile(zp)
check('zip holds installer, package, how-to', sorted(z.namelist()) == ['LocalBrain-Install.bat', 'LocalBrain-Setup-HowTo.txt', 'neuron-package.zip'], z.namelist())
pkg = zipfile.ZipFile(io.BytesIO(z.read('neuron-package.zip')))
names = [n.replace('\\', '/') for n in pkg.namelist()]
for need in ('Neuron-Setup.bat', 'Neuron-Tailscale.bat', 'Fix-Neuron-PC.bat', 'Neuron/neuron.py', 'Neuron/Neuron.bat', 'Neuron/hub.json',
             'Neuron/hub_pub.json', 'Neuron/profiles/guest-lmstudio/profile.json'):
    check('package has ' + need, need in names)
check('no neuron.ini (the Dell\'s own node id) in the package', not any(n.endswith('neuron.ini') for n in names))
check('no logs / unpacked python in the package', not any(re.search(r'(^|/)(logs|__pycache__|amd64|arm64)/', n) for n in names))
check('no secret-looking files', not any(re.search(r'panel-config|remote\.json|nodes\.json|Keys/|\.pem$|\.key$|\.pfx$', n) for n in names))
hub = json.loads(pkg.read('Neuron/hub.json'))
check('hub.json names the Dell, port 8191', 'hub-pc' in hub.get('names', []) and hub.get('port') == 8191, hub)
pub = json.loads(pkg.read('Neuron/hub_pub.json'))
check('hub_pub.json is a public key only (n, no d)', 'n' in pub and 'd' not in pub)
prof = json.loads(pkg.read('Neuron/profiles/guest-lmstudio/profile.json'))
check('guest profile: LM Studio chat on 1234', prof['roles'][0]['engine'] == 'lmstudio' and prof['roles'][0]['port'] == 1234)

# dry run of the .exe (IExpress) and of the unzipped copy
for label, run in (('exe', lambda e: subprocess.run([exe], env=e, timeout=300)),
                   ('zip', None)):
    unpack = os.path.join(tmp, 'unpack-' + label)
    e = dict(os.environ, LB_DRYRUN='1', LB_UNPACK_TO=unpack)
    if label == 'exe': run(e)
    else:
        zdir = os.path.join(tmp, 'z'); z.extractall(zdir)
        subprocess.run(['cmd', '/c', os.path.join(zdir, 'LocalBrain-Install.bat')], env=e, capture_output=True, timeout=300)
    logf = os.path.join(unpack, 'LocalBrain-Install-Log.txt')
    log = open(logf, encoding='utf-8', errors='replace').read() if os.path.isfile(logf) else ''
    check(label + ': unpacked and ran the dry run', 'DRY RUN done.' in log, log[-400:])
    check(label + ': found Local-Brain', 'Found it' in log, log[-400:])
    check(label + ': picked the guest profile', 'Profile: guest-lmstudio' in log)
    check(label + ': no MISSING files', 'MISSING' not in log)

shutil.rmtree(tmp, ignore_errors=True)
print('\n%d ok, %d failed' % (ok, bad))
sys.exit(1 if bad else 0)
