# t_desktop.py - modular-core phase 5 (Dec 4 2026): Local-Brain.exe's logic without opening a window: which Local-Brain folder it
# uses (--root, LOCALAI_ROOT, its own folder or one above), the port and window title, the start command (Start-Panel.ps1
# -NoWindow), and Start-Panel.ps1 handing the shortcut and the window to the exe only when one is there.
import os, sys, tempfile, importlib, subprocess
HERE = os.path.dirname(os.path.abspath(__file__))
APPDIR = os.path.join(HERE, '..', '..', 'desktop')
sys.path.insert(0, APPDIR)
ok = bad = 0
def check(name, cond, extra=''):
    global ok, bad
    if cond: ok += 1
    else: bad += 1; print('FAIL', name, extra)
def mk():
    r = tempfile.mkdtemp(prefix='lbdesk_'); os.makedirs(os.path.join(r, 'Panel')); open(os.path.join(r, 'Panel', 'panel.py'), 'w').write('#'); return r
def app(argv, env=None):
    sys.argv = ['Local-Brain.exe'] + argv
    old = os.environ.get('LOCALAI_ROOT'); os.environ.pop('LOCALAI_ROOT', None)
    if env: os.environ['LOCALAI_ROOT'] = env
    try:
        if 'local_brain_app' in sys.modules: return importlib.reload(sys.modules['local_brain_app'])
        import local_brain_app; return local_brain_app
    finally:
        os.environ.pop('LOCALAI_ROOT', None)
        if old: os.environ['LOCALAI_ROOT'] = old

a, b = mk(), mk()
m = app(['--root', a])
check('--root is used', m.ROOT == os.path.abspath(a) and m.PORT == 8190 and m.URL == 'http://127.0.0.1:8190/')
m = app([], env=b)
check('LOCALAI_ROOT is used', m.ROOT == os.path.abspath(b))
m = app(['--root', os.path.join(a, 'nope'), '--port', '8391'], env=b)
check('a --root without Panel falls back to LOCALAI_ROOT; port read', m.ROOT == os.path.abspath(b) and m.PORT == 8391)
m = app([])
check('no root given: the folder above Tools\\desktop (this checkout) is found', os.path.isfile(os.path.join(m.ROOT, 'Panel', 'panel.py')))
src = open(os.path.join(APPDIR, 'local_brain_app.py'), encoding='utf-8').read()
check('the hub is started through Start-Panel.ps1 -NoWindow', "'Start-Panel.ps1'" in src and "'-NoWindow'" in src)
check('closing hides to the tray, the hub is not stopped by the X', 'def on_closing' in src and 'hide()' in src)
check('external links open in the browser, storage kept per port', "OPEN_EXTERNAL_LINKS_IN_BROWSER" in src and "'window-%d' % PORT" in src)
check('the start page escapes nothing it should not', '<h1>Starting' in m.page('Starting', 'x'))
ps = open(os.path.join(HERE, '..', '..', '..', 'Panel', 'Start-Panel.ps1'), encoding='utf-8').read()
check('Start-Panel: shortcut and window use the exe only when it is there', "Test-Path $exe" in ps and ps.count('Test-Path $exe') == 2 and "Local-Brain.bat" in ps)
r = subprocess.run(['powershell', '-NoProfile', '-Command', "$e=$null; [void][System.Management.Automation.Language.Parser]::ParseFile('%s', [ref]$null, [ref]$e); $e.Count" %
                    os.path.abspath(os.path.join(HERE, '..', '..', '..', 'Panel', 'Start-Panel.ps1'))], capture_output=True, text=True, timeout=60)
check('Start-Panel.ps1 parses', r.stdout.strip() == '0', r.stdout + r.stderr)
print('%d ok, %d failed' % (ok, bad))
sys.exit(1 if bad else 0)
