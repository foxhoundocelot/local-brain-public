# t_repo_split.py - Nov 27, repo split (audit A94 part 2): scrub_check.py, the code scrub, 87_updates' public repo, Cut-Release.
# Run: python t_repo_split.py [--full]
#   --full also cuts a whole release in a throw-away copy of this repo (temp folders only; keygen, smoke test, sign,
#   commit + tag in a temp "public" folder, answers "no" to the push). Takes a few minutes. Nothing leaves this PC.
import ast, base64, hashlib, io, json, os, re, shutil, subprocess, sys, tempfile, time, types, zipfile, urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))       # the repo (worktree or C:\LocalAI)
TOOLS = os.path.join(ROOT, 'Tools'); PARTS = os.path.join(ROOT, 'Panel', 'parts')
SCRUB = os.path.join(TOOLS, 'scrub_check.py')
PY = sys.executable
B = chr(92)
ok = bad = 0

def check(name, cond, extra=''):
    global ok, bad
    if cond: ok += 1; print('  ok   ' + name)
    else: bad += 1; print('  FAIL ' + name + ('  (' + str(extra)[:4000] + ')' if extra != '' else ''))

def scrub(target, site):
    r = subprocess.run([PY, SCRUB, target, '--site', site, '--max', '500'], capture_output=True, text=True)
    return r.returncode, r.stdout

def funcs(path, *names):
    src = open(path, encoding='utf-8').read(); tree = ast.parse(src)
    return '\n\n'.join(ast.get_source_segment(src, n) for n in tree.body if isinstance(n, (ast.FunctionDef, ast.Assign)) and
                       (getattr(n, 'name', None) in names or any(getattr(t, 'id', None) in names for t in getattr(n, 'targets', []))))

T = tempfile.mkdtemp(prefix='t_repo_split_')
FAKE_SITE = {'owner': {'name': 'Zed Owner', 'account': 'Zed Owner'}, 'hub': {'name': 'Big', 'host': 'DESKTOP-HUB0001'},
             'pcs': {'DESKTOP-HUB0001': {}, 'DESKTOP-ART0002': {}, 'ROBOT BOX': {}},
             'storage': {'brain_mirror': [B * 2 + 'NASBOX' + B + 'Cluster' + B + 'Brain'], 'reference_servers': ['http://REFHOST:8095']},
             'updates': {'source': 'local'}, 'release': {'private_words': ['Zeddy'], 'allow_emails': ['hello@project.org']}}
site_p = os.path.join(T, 'site.json'); json.dump(FAKE_SITE, open(site_p, 'w'))

print('== scrub_check: every rule finds its planted line')
planted = {
    'pc.py': '# runs on DESKTOP-ART0002 at night\n',
    'pc2.txt': 'the ROBOT BOX laptop\n',
    'owner.md': 'Asked by Zed Owner on Monday\n',
    'nick.js': '// Zeddy: put it in its own tab\n',
    'share.ps1': "$o = '" + B * 2 + "NASBOX" + B + "Cluster" + B + "Glia'\n",
    'share2.py': "OUT = r'" + B * 2 + "OTHERPC" + B + "Data'\n",
    'refhost.json': '{"ref": "http://REFHOST:8095"}\n',
    'lan.md': 'the hub is at 192.168.1.20\n',
    'lan10.py': "ADDR = '10.0.5.7'\n",
    'ts.md': 'phone: http://100.64.0.10:8190\n',
    'tsname.md': 'https://mybox.tail1234.ts.net/\n',
    'home.ps1': "$p = 'C:" + B + "Users" + B + "user" + B + "Desktop'\n",
    'mail.txt': 'write to someone@gmail.com\n',
    'key.py': "K = 'sk-ant-" + 'a' * 30 + "'\n",
    'ph.txt': 'Business use: email <PROJECT-' + 'EMAIL>.\n',
}
kinds = {'pc.py': 'names this cluster', 'pc2.txt': 'names this cluster', 'owner.md': 'names this cluster', 'nick.js': 'names this cluster',
         'share.ps1': 'share path', 'share2.py': 'share path', 'refhost.json': 'names this cluster', 'lan.md': 'LAN address',
         'lan10.py': 'LAN address', 'ts.md': 'Tailscale address', 'tsname.md': 'Tailscale name', 'home.ps1': 'a user folder',
         'mail.txt': 'e-mail address', 'key.py': 'looks like a key', 'ph.txt': 'placeholder not filled in'}
for f, txt in planted.items():
    d = os.path.join(T, 'p_' + f.replace('.', '_')); os.makedirs(d)
    open(os.path.join(d, f), 'w', encoding='utf-8').write(txt)
    rc, out = scrub(d, site_p)
    check('%-12s -> %s' % (f, kinds[f]), rc == 1 and kinds[f] in out, out)
rc, out = scrub(os.path.join(T, 'p_key_py'), site_p)
check('a key is never printed in full', 'a' * 20 not in out, out)

print('== scrub_check: what is allowed stays allowed')
clean = os.path.join(T, 'clean'); os.makedirs(os.path.join(clean, 'sub'))
open(os.path.join(clean, 'ok.py'), 'w', encoding='utf-8').write('\n'.join([
    "TAIL = '100.64.0.0/10'  # the Tailscale range", "s.connect(('10.254.254.254', 9))", "if ip.startswith('192.168.'): pass",
    "NET = '192.168.0.0'", "URL = 'https://example.ts.net'", "x = 'noreply@anthropic.com'; y = 'hello@project.org'",
    "PATH = r'C:" + B + "Users" + B + "Public" + B + "x'", "SHARE = '" + B * 2 + "STORAGE-PC" + B + "Cluster'",
    "start = '{root}" + B * 2 + "ComfyUI_windows_portable" + B * 2 + "python.exe'", "Built by exampleuser.", "PC-NAME, HUB-PC",
    "d = 'D:" + B * 2 + "TripoSG" + B * 2 + "jobs'"]) + '\n')
open(os.path.join(clean, 'sub', 'pic.png'), 'wb').write(b'\x89PNG' + b'DESKTOP-ART0002' * 3)
rc, out = scrub(clean, site_p)
check('clean folder passes (and binaries are skipped)', rc == 0, out)

print('== scrub_check: zips, private files, Brain, a missing site.json')
z = os.path.join(T, 'rel.zip')
with zipfile.ZipFile(z, 'w') as zf:
    zf.writestr('payload/Panel/ok.py', 'x = 1\n'); zf.writestr('payload/Panel/site.json', '{}'); zf.writestr('payload/Brain/a.md', 'hi\n')
    zf.writestr('payload/Tools/x.ps1', '# on DESKTOP-HUB0001\n')
rc, out = scrub(z, site_p)
check('zip: private file name', 'site.json  private file' in out, out)
check('zip: Brain folder', 'from Brain' in out, out)
check('zip: a PC name inside the zip', 'payload/Tools/x.ps1:1' in out, out)
rc, out = scrub(clean, os.path.join(T, 'nope.json'))
check('a --site that does not exist is an error (exit 2), not a silent pass', rc == 2, out)
rc, out = scrub(os.path.join(clean, 'ok.py'), site_p)
check('a single file can be checked', rc == 0 and 'clean' in out, out)
check('scrub_check.py holds no PC names itself', not re.search(r'(DESKTOP|LAPTOP)-[A-Z0-9]{7}', open(SCRUB, encoding='utf-8').read()))

print('== the code scrub: shipped parts name no PC of this cluster (Glia scrubbed Nov 30)')
shipped = [os.path.join(PARTS, f) for f in os.listdir(PARTS) if f.endswith('.py')] + \
          [os.path.join(ROOT, 'Panel', 'ui', f) for f in os.listdir(os.path.join(ROOT, 'Panel', 'ui')) if f.endswith('.js')] + \
          [os.path.join(ROOT, *p.split('/')) for p in ('Panel/panel.html', 'Panel/lb_extras.py', 'Tools/Sync-Assets.ps1', 'Tools/localbrain_mcp.py',
                                                     'Neuron/NEURON-SPEC.md', 'Neuron/Neuron/neuron.py', 'Neuron/Neuron/users.html',
                                                     'Panel/Manual/GUIDE-public.md', 'Panel/Manual/Install.md')]
left = {}
for p in shipped:
    t = open(p, encoding='utf-8', errors='ignore').read()
    n = len(re.findall(r'(DESKTOP|LAPTOP)-[A-Z0-9]{7}|\bOwner\b|Owner|100\.91\.', t))
    if n: left[os.path.relpath(p, ROOT)] = n
check('no shipped file names the cluster PCs or the owner', not left, left)
check('Build-Setup-Folder has no hard-coded PC list any more', 'DESKTOP-' not in open(os.path.join(TOOLS, 'Build-Setup-Folder.ps1'), encoding='utf-8-sig').read())
bsf = open(os.path.join(TOOLS, 'Build-Setup-Folder.ps1'), encoding='utf-8-sig').read()
check('Build-Setup-Folder runs scrub_check.py, ships it, ships release_pub.json and the public GUIDE',
      'scrub_check.py" $Out' in bsf and "'scrub_check.py')" in bsf and "'release_pub.json'" in bsf and 'GUIDE-public.md" "$P' + B + 'Panel' + B + 'GUIDE.md"' in bsf)
p85 = open(os.path.join(PARTS, '85_portable.py'), encoding='utf-8').read()
check('85_portable: contact e-mail emptied (placeholder comment)', "'contact': ''" in p85 and 'PLACEHOLDER' in p85 and '@gmail' not in p85)
check('installer files carry the placeholder, not the old address',
      all('@gmail' not in open(os.path.join(ROOT, 'Local-Brain-Setup', *f.split('/')), encoding='utf-8-sig').read()
          for f in ('LICENSE.md', 'README.txt', 'setup/Install-Hub.ps1')))

print('== the parts read this cluster from site.json')
SITE = {}
def site(path, default=None):
    v = SITE
    for k in path.split('.'):
        if not isinstance(v, dict) or k not in v: return default
        v = v[k]
    return v
ns = {'site': site, 'CFG': {}, 're': re}
exec(funcs(os.path.join(PARTS, '..', 'plugins', '3d-asset-pipeline', 'parts', '89v_mvpaint.py'), 'MV_PAINTERS', 'mv_painters', 'mv_default_pc'), ns)
check('mv_painters: empty without site.json', ns['mv_painters']() == [] and ns['mv_default_pc']() == '')
SITE.update({'cluster': {'paint_pcs': ['pc-a', 'pc-b']}})
check('mv_painters: from site.json cluster.paint_pcs', ns['mv_painters']() == ['PC-A', 'PC-B'] and ns['mv_default_pc']() == 'PC-A')
SITE['cluster']['paint_pc'] = 'PC-B'
check('mv_default_pc: cluster.paint_pc wins', ns['mv_default_pc']() == 'PC-B')
ns['CFG']['mvpaint'] = {'painters': ['pc-c']}
check('mv_painters: the panel setting still wins over site.json', ns['mv_painters']() == ['PC-C'])
exec(funcs(os.path.join(PARTS, '89zzzz_callosum.py'), 'CB_PCS', 'cb_pc'), ns)
SITE['cluster']['callosum_names'] = {'desktop-x1': 'dell'}
check('cb_pc: short names from site.json', ns['cb_pc']('DESKTOP-X1') == 'dell' and ns['cb_pc']('DESKTOP-ZZ9') == 'zz9')
for f, key in (('89z_triposg.py', "('node', site('cluster.triposg_pc', ''))"), ('89t_shape3d.py', "('trellis2_pcs', list(site('cluster.trellis2_pcs', None) or []))")):
    check('%s default comes from site.json' % f, key in open(os.path.join(PARTS, '..', 'plugins', '3d-asset-pipeline', 'parts', f), encoding='utf-8').read())   # Dec 4: an add-on now

print('== 87_updates: only the public release repo')
src87 = open(os.path.join(PARTS, '87_updates.py'), encoding='utf-8').read()
LOG = []; asked = []
def fake_gh(url, raw=False, timeout=60):
    asked.append(url); raise urllib.error.HTTPError(url, 404, 'Not Found', {}, None)
n87 = {'site': site, 'project': lambda k: {'github': 'someone', 'repo': 'elsewhere'}[k], 'plog': LOG.append, 'CFG': {'online': True},
       'J': os.path.join, 'ROOT': T, 're': re, 'json': json, 'time': time, 'urllib': urllib, 'threading': __import__('threading'),
       'LB_VERSION': '50.0', 'HERE': T, 'os': os, 'glob': __import__('glob'), 'load_json': lambda p, d=None: d}
SITE.clear(); SITE.update({'updates': {'source': 'local'}})
exec(src87.split('def upd_say')[0], n87)
check('start-up note on the maker hub without a cluster block', any('repo_split_site.py' in m for m in LOG), LOG)
exec('def upd_say' + src87.split('def upd_say', 1)[1].split('\ndef _gh(')[0], n87)
exec('def update_check' + src87.split('def update_check', 1)[1].split('\ndef update_install')[0], n87)
n87['_gh'] = fake_gh; n87['release_pub'] = lambda: (1, 65537); n87['UPDATE'] = {'checking': False, 'busy': '', 'latest': None, 'checked': '', 'error': '', 'log': []}
SITE.clear(); SITE.update({'updates': {'source': 'github'}})
check('default repo is the public one, not project.repo', n87['update_repo']() == 'exampleuser/Local-Brain')
try: n87['update_check']()
except RuntimeError as e: msg = str(e)
else: msg = ''
check('it asks api.github.com/repos/exampleuser/Local-Brain/releases/latest',
      asked == ['https://api.github.com/repos/exampleuser/Local-Brain/releases/latest'], asked)
check('a 404 says "not found or not public"', 'not public' in msg, msg)
for r in ('exampleuser/local-brain-backup', 'https://github.com/exampleuser/local-brain-backup', 'someone/my-private-stuff'):
    SITE['updates']['repo'] = r
    st = n87['upd_settings']()
    check('refused: %s' % r, st['repo'] == '' and 'private / backup' in st['repo_error'], st)
SITE['updates'] = {'source': 'github', 'repo': 'friend/Local-Brain-fork', 'never': ['friend/local-brain-fork']}
check('updates.never refuses a named repo (any case)', n87['upd_settings']()['repo'] == '')
SITE['updates'] = {'source': 'github', 'repo': 'friend/Local-Brain-fork'}
check('another public fork is allowed by updates.repo', n87['upd_settings']()['repo'] == 'friend/Local-Brain-fork')
SITE['updates'] = {'source': 'github', 'repo': 'exampleuser/local-brain-backup'}; asked.clear()
try: n87['update_check'](); msg = ''
except RuntimeError as e: msg = str(e)
check('update_check never asks GitHub for the backup', asked == [] and 'backup' in msg, (asked, msg))

print('== repo_split_site.py (on a copy, never the real site.json)')
fr = os.path.join(T, 'fakeroot'); os.makedirs(os.path.join(fr, 'Panel'))
sp = os.path.join(fr, 'Panel', 'site.json')
open(sp, 'w', encoding='utf-8').write(json.dumps({'updates': {'source': 'local'}, 'storage': {'asset_sync': ['N:' + B + 'x']}, 'cluster': {'paint_pc': 'KEEP'}}, indent=1))
env = dict(os.environ, LOCALAI_ROOT=fr)
r = subprocess.run([PY, os.path.join(TOOLS, 'repo_split_site.py')], capture_output=True, text=True, env=env)
j = json.load(open(sp, encoding='utf-8'))
check('adds the missing keys, keeps what was there', r.returncode == 0 and j['cluster']['paint_pc'] == 'KEEP' and j['cluster']['triposg_pc']
      and j['storage']['asset_sync'] == ['N:' + B + 'x'] and j['storage']['unity_inbox'] and j['updates']['never'] == ['exampleuser/local-brain-backup'], r.stdout + r.stderr)
check('keeps a copy of the old file', any(f.startswith('site.json.before-repo-split-') for f in os.listdir(os.path.join(fr, 'Panel'))))
r2 = subprocess.run([PY, os.path.join(TOOLS, 'repo_split_site.py')], capture_output=True, text=True, env=env)
check('second run changes nothing', 'Nothing changed' in r2.stdout, r2.stdout)
open(sp, 'w').write(json.dumps({'updates': {'source': 'github'}}))
r3 = subprocess.run([PY, os.path.join(TOOLS, 'repo_split_site.py')], capture_output=True, text=True, env=env)
check('refuses on a hub that is not the maker\'s', r3.returncode == 1 and json.load(open(sp)) == {'updates': {'source': 'github'}}, r3.stdout)

print('== Cut-Release.ps1 parses; Build-Release passes on to it')
ps = subprocess.run(['powershell', '-NoProfile', '-Command', "$e=$null; foreach ($f in 'Cut-Release.ps1','Build-Release.ps1','Build-Setup-Folder.ps1') { "
                     "[void][System.Management.Automation.Language.Parser]::ParseFile((Join-Path '%s' $f),[ref]$null,[ref]$e); if ($e) { $f + ': ' + $e[0].Message } }" % TOOLS],
                    capture_output=True, text=True)
check('the three scripts parse', ps.stdout.strip() == '', ps.stdout + ps.stderr)

if '--full' in sys.argv:
    print('== --full: a whole release in a throw-away copy (temp folders only, nothing pushed)')
    W = os.path.join(T, 'repo'); PUB = os.path.join(T, 'public'); OUT = os.path.join(T, 'releases')
    subprocess.run(['git', 'clone', '-q', ROOT, W], check=True)
    br = 'release-test'; subprocess.run(['git', '-C', W, 'checkout', '-q', '-b', br], check=True)
    for k, v in (('user.name', 'release-test'), ('user.email', 'release-test@example.org')): subprocess.run(['git', '-C', W, 'config', k, v], check=True)
    real_site = os.path.join(ROOT, 'Panel', 'site.json')
    sj = json.load(open(real_site, encoding='utf-8-sig')); sj.setdefault('release', {})['private_words'] = ['Owner', 'user']
    sj['release']['allow_emails'] = ['releases@project-test.org']
    json.dump(sj, open(os.path.join(W, 'Panel', 'site.json'), 'w', encoding='utf-8'), indent=1)
    # stand-ins for the two things Owner / the Glia job still owe: the project e-mail and the Glia scrub
    g = os.path.join(W, 'Panel', 'parts', '89zzzzz_glia.py'); t = open(g, encoding='utf-8').read()
    t = t.replace('STORAGE-PC', 'STORAGE-PC')          # the share host
    for i, pc in enumerate(sorted(set(re.findall(r'(?:DESKTOP|LAPTOP)-[A-Z0-9]{7}', t)))): t = t.replace(pc, 'PC-NAME-%d' % i)
    t = re.sub(r'\bOwner\b', 'the owner', t).replace('Owner', 'the owner')
    open(g, 'w', encoding='utf-8', newline='').write(t)
    # Run-Queue.ps1 has uncommitted live changes, so the branch could not touch it: its 3 nickname comments are a stand-in too
    rq = os.path.join(W, 'Tools', 'Run-Queue.ps1'); raw = open(rq, 'rb').read(); bom = raw.startswith(b'\xef\xbb\xbf')
    open(rq, 'w', encoding='utf-8-sig' if bom else 'utf-8', newline='').write(re.sub(r'\bOwner\b', 'the owner', raw.decode('utf-8-sig')))
    for f in ('Local-Brain-Setup/LICENSE.md', 'Local-Brain-Setup/README.txt', 'Local-Brain-Setup/setup/Install-Hub.ps1', 'Panel/parts/85_portable.py'):
        p = os.path.join(W, *f.split('/')); raw = open(p, 'rb').read(); bom = raw.startswith(b'\xef\xbb\xbf'); s = raw.decode('utf-8-sig')
        s = s.replace('<PROJECT-' + 'EMAIL>', 'releases@project-test.org').replace("'contact': ''", "'contact': 'releases@project-test.org'")
        open(p, 'w', encoding='utf-8-sig' if bom else 'utf-8', newline='').write(s)
    subprocess.run(['git', '-C', W, 'add', '-A'], check=True)
    subprocess.run(['git', '-C', W, '-c', 'user.name=t', '-c', 'user.email=t@example.org', 'commit', '-q', '-m', 'test stand-ins'], check=True)
    envw = dict(os.environ, LOCALAI_ROOT=W)
    def cut(*extra, stdin=None):
        r = subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', os.path.join(W, 'Tools', 'Cut-Release.ps1'),
                            '-Version', '50.0', '-Notes', 'test', '-Branch', br, '-PublicDir', PUB, '-Out', OUT, '-PublicRepo', 'example/Local-Brain'] + list(extra),
                           capture_output=True, text=True, env=envw, input=stdin, timeout=1500)
        return r.returncode, r.stdout + r.stderr
    rc, out = cut('-DryRun')
    check('dry run: builds, smoke-tests, scrubs, fills the public folder, commits nothing', rc == 0 and 'DRY RUN done' in out
          and os.path.isfile(os.path.join(PUB, 'Setup.bat')) and os.path.isfile(os.path.join(PUB, 'README.md')), out[-2500:])
    check('dry run: no commit in the public folder', subprocess.run(['git', '-C', PUB, 'rev-parse', '-q', '--verify', 'HEAD'], capture_output=True).returncode != 0)
    gp = os.path.join(PUB, 'payload', 'Panel', 'GUIDE.md')
    check('public folder: the generic GUIDE, not the owner\'s', os.path.isfile(gp) and 'Local-Brain guide' in open(gp, encoding='utf-8').read())
    r = subprocess.run([PY, SCRUB, PUB, '--site', os.path.join(W, 'Panel', 'site.json')], capture_output=True, text=True)
    check('public folder passes scrub_check (real PC names + owner words)', r.returncode == 0, r.stdout)
    rc, out = cut()
    check('first real run makes the key, then stops to have release_pub.json committed', rc == 1 and 'release key was just made' in out
          and os.path.isfile(os.path.join(W, 'Keys', 'release-key.json')) and os.path.isfile(os.path.join(W, 'Panel', 'release_pub.json')), out[-1500:])
    subprocess.run(['git', '-C', W, 'add', 'Panel/release_pub.json'], check=True)
    subprocess.run(['git', '-C', W, '-c', 'user.name=t', '-c', 'user.email=t@example.org', 'commit', '-q', '-m', 'release key'], check=True)
    rc, out = cut(stdin='no\n')
    check('real run: signed, committed, tagged, NOT published on "no"', rc == 0 and 'Not published' in out, out[-2500:])
    tags = subprocess.run(['git', '-C', PUB, 'tag'], capture_output=True, text=True).stdout.split()
    check('public tag v50.0 + private tag release-50.0', tags == ['v50.0'] and 'release-50.0' in subprocess.run(['git', '-C', W, 'tag'], capture_output=True, text=True).stdout.split(), tags)
    check('nothing was pushed (the temp public folder has no remote branch)', subprocess.run(['git', '-C', PUB, 'branch', '-r'], capture_output=True, text=True).stdout.strip() == '')
    rel = os.path.join(OUT, '50.0')
    if not os.path.isfile(os.path.join(rel, 'manifest.json')):
        shutil.rmtree(T, ignore_errors=True); print('\n%d ok, %d failed (no signed release, the rest skipped)' % (ok, bad + 1)); sys.exit(1)
    body =open(os.path.join(rel, 'manifest.json'), 'rb').read(); sig = open(os.path.join(rel, 'manifest.sig')).read().strip()
    pub = json.load(open(os.path.join(W, 'Panel', 'release_pub.json')))
    n = int.from_bytes(base64.b64decode(pub['n']), 'big'); e = int(pub['e']); kl = (n.bit_length() + 7) // 8
    t = bytes.fromhex('3031300d060960864801650304020105000420') + hashlib.sha256(body).digest()
    good = pow(int.from_bytes(base64.b64decode(sig), 'big'), e, n).to_bytes(kl, 'big') == b'\x00\x01' + b'\xff' * (kl - len(t) - 3) + b'\x00' + t
    check('the manifest signature checks out with the shipped public key', good)
    man = json.loads(body)
    with zipfile.ZipFile(os.path.join(rel, man['zip'])) as zf: names = zf.namelist()
    check('the zip ships release_pub.json and scrub_check.py', 'payload/Panel/release_pub.json' in names and 'payload/Tools/scrub_check.py' in names)
    rc, out = cut(stdin='no\n')
    check('the same version again is refused', rc == 1 and 'must be higher' in out, out[-800:])

shutil.rmtree(T, ignore_errors=True)
print('\n%d ok, %d failed' % (ok, bad))
sys.exit(1 if bad else 0)
