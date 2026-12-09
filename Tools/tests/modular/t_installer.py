# t_installer.py - modular-core phase 6 (Dec 4 2026): the 3-style installer. Install-Hub.ps1 -NoSystem -NoStart from a small
# stand-in setup folder (temp): style, add-ons (and an unknown one skipped), the exe copied, a NAS storage path kept as 'nas', no
# admin, nothing started. Setup.ps1: parses, has the style picker and add-on boxes, and no helper function is shadowed by a
# PowerShell alias (the 'R' / Invoke-History bug that hid every "What should this PC be?" choice). The exe's Stop on a test port.
import os, sys, json, shutil, subprocess, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
SETUP = os.path.join(REPO, 'Local-Brain-Setup')
ok = bad = 0
def check(name, cond, extra=''):
    global ok, bad
    if cond: ok += 1
    else: bad += 1; print('FAIL', name, extra)
def ps(args, timeout=300):
    return subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass'] + args, capture_output=True, text=True, timeout=timeout)

print('== Setup.ps1')
src = open(os.path.join(SETUP, 'setup', 'Setup.ps1'), encoding='utf-8-sig').read()
r = ps(['-Command', "$e=$null; [void][System.Management.Automation.Language.Parser]::ParseFile('%s', [ref]$null, [ref]$e); $e.Count" % os.path.join(SETUP, 'setup', 'Setup.ps1')])
check('parses', r.stdout.strip() == '0', r.stdout + r.stderr)
import re
fns = re.findall(r'(?m)^function ([\w-]+)', src)
r = ps(['-Command', "@(%s) | ForEach-Object { if (Get-Alias $_ -ErrorAction SilentlyContinue) { $_ } }" % ','.join("'%s'" % f for f in fns)])
check('no helper function has the name of a built-in alias (%s)' % ', '.join(fns), not r.stdout.strip(), r.stdout)
check('style picker, add-on boxes, passed to Install-Hub', "'-Style', $st" in src and "'-Addons'" in src and "'game-playtest'" in src and '$pStyle' in src)
check('the style radios are in their own panel (not in the hub / Neuron group)', '$pStyle.Controls.Add($r)' in src)

print('== Install-Hub.ps1 -NoSystem -NoStart')
t = tempfile.mkdtemp(prefix='lbinst_')
setup = os.path.join(t, 'setup-folder'); shutil.copytree(SETUP, setup)
pl = os.path.join(setup, 'payload', 'Panel', 'plugins', 'voxel-studio'); os.makedirs(pl)
json.dump({'id': 'voxel-studio', 'api': 2}, open(os.path.join(pl, 'plugin.json'), 'w'))
os.makedirs(os.path.join(setup, 'payload', 'Panel', 'parts')); open(os.path.join(setup, 'payload', 'Panel', 'panel.py'), 'w').write('#')
open(os.path.join(setup, 'Local-Brain.exe'), 'wb').write(b'MZ stand-in')
root = os.path.join(t, 'install')
r = ps(['-File', os.path.join(setup, 'setup', 'Install-Hub.ps1'), '-Root', root, '-Port', '8396', '-Test', '-NoSystem', '-NoStart',
        '-Style', 'home', '-Addons', 'voxel-studio,nope', '-Storage', os.path.join(t, 'store')], timeout=600)
out = r.stdout + r.stderr
site = json.load(open(os.path.join(root, 'Panel', 'site.json'), encoding='utf-8-sig')) if os.path.isfile(os.path.join(root, 'Panel', 'site.json')) else {}
check('ran without errors', 'Exception' not in out and 'ParserError' not in out and r.returncode == 0, out[-1500:])
check('style saved', (site.get('install') or {}).get('profile') == 'home', site)
check('the picked add-on on, the unknown one skipped and said', (site.get('plugins') or {}) == {'voxel-studio': True} and 'no add-on called nope' in out)
check('Local-Brain.exe copied', os.path.isfile(os.path.join(root, 'Local-Brain.exe')))
check('first run still to do', site.get('first_run_done') is False)
check('nothing started, no task, no firewall', '-NoStart: not started' in out and '-NoSystem: no sign-in task' in out)
r2 = ps(['-File', os.path.join(setup, 'setup', 'Install-Hub.ps1'), '-Root', os.path.join(t, 'install2'), '-Port', '8396', '-Test', '-NoSystem', '-NoStart',
         '-Storage', '\\\\127.0.0.1\\lbtest-none'], timeout=600)        # a share that is not there, on this PC (no network lookup)
s2 = json.load(open(os.path.join(t, 'install2', 'Panel', 'site.json'), encoding='utf-8-sig'))
check('default style is solo, a NAS path is kept as nas', s2['install']['profile'] == 'solo' and s2['storage']['where'] == 'nas' and s2['storage']['root'] == '\\\\127.0.0.1\\lbtest-none', s2.get('storage'))

print('== the exe stops only its own panel on a test port')
app = open(os.path.join(REPO, 'Tools', 'desktop', 'local_brain_app.py'), encoding='utf-8').read()
check('stop-all only for port 8190', 'if PORT != 8190: return _stop_panel()' in app)
shutil.rmtree(t, ignore_errors=True)
print('%d ok, %d failed' % (ok, bad))
sys.exit(1 if bad else 0)
