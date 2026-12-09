# t_localweb_service.py - Dec 1 (localweb-startup branch). The local web as a panel service (Panel\parts\90p_localweb_service.py):
# it joins START_ORDER once, its command rebuilds the book list and starts a kiwix-serve that answers searches, and "off" /
# another PC's URL / no kiwix-serve give a plain message instead of a start.
# Runs the part with stand-ins for the panel's globals and a throw-away KIWIX_HOME, drop folder and Library, on a spare port:
# never touches the real library.xml or the running kiwix-serve. Needs D:\LocalAI-Data\kiwix\bin and the NHS .zim in
# D:\LocalAI-Data\Reference.
import os, shutil, subprocess, sys, tempfile, threading, time, urllib.parse, urllib.request, importlib.util
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
KHOME, REF, PORT = r'D:\LocalAI-Data\kiwix', r'D:\LocalAI-Data\Reference', 8199
ok = bad = 0
def check(name, cond, extra=''):
    global ok, bad
    if cond: ok += 1; print('  ok   ' + name)
    else: bad += 1; print('  FAIL ' + name + ('  (' + str(extra)[:300] + ')' if extra else ''))

tmp = tempfile.mkdtemp(prefix='lb-localweb-svc-')
home, root, drop = os.path.join(tmp, 'kiwix'), os.path.join(tmp, 'root'), os.path.join(tmp, 'share', 'Intranet')
os.makedirs(os.path.join(tmp, 'share')); os.makedirs(root)
shutil.copytree(os.path.join(KHOME, 'bin'), os.path.join(home, 'bin'))
zims = os.path.join(tmp, 'zims'); os.makedirs(zims)
nhs = [f for f in os.listdir(REF) if f.startswith('nhs.uk_en_medicines') and f.endswith('.zim')]
shutil.copy(os.path.join(REF, nhs[0]), zims)                         # 15 MB: a book of our own, so the real list is never read
os.environ.update(KIWIX_HOME=home, KIWIX_ZIMS=zims, LOCALAI_ROOT=root, INTRANET_DIR=drop)

spec = importlib.util.spec_from_file_location('intranet', os.path.join(REPO, 'Tools', 'Kiwix', 'intranet.py'))
I = importlib.util.module_from_spec(spec); spec.loader.exec_module(I); I.ROOT = root
CFG = {'local_web_url': 'http://127.0.0.1:%d' % PORT}
def local_web_url():
    u = str(CFG.get('local_web_url') or 'http://127.0.0.1:8194').strip().rstrip('/')
    return '' if u.lower() in ('off', 'no', 'false', '0', 'none') else u
scans = []
def intranet_scan(force=False): scans.append(force); return I.scan(force=force, site={})
G = {'__builtins__': __builtins__, 'os': os, 'urllib': urllib, 'J': os.path.join, 'PLOGS': tmp, 'CFG': CFG,
     'SERVICES': {}, 'START_ORDER': ('hwmon', 'llama', 'reference', 'embed'), 'local_web_url': local_web_url,
     'intranet_mod': lambda: I, 'intranet_scan': intranet_scan}
part = os.path.join(REPO, 'Panel', 'parts', '90p_localweb_service.py')
code = compile(open(part, encoding='utf-8').read(), part, 'exec')
exec(code, G)
check('joins the start-up list, last', G['START_ORDER'][-1] == 'localweb' and G['START_ORDER'].count('localweb') == 1, G['START_ORDER'])
exec(code, G)
check('loading twice does not add it twice', G['START_ORDER'].count('localweb') == 1, G['START_ORDER'])
s = G['SERVICES'].get('localweb') or {}
check('service row: port from the setting', s.get('port') == PORT, s.get('port'))
check('service row: title and log', s.get('title', '').startswith('Local web') and s.get('log', '').endswith('localweb-console.log'))

srv = None
try:
    spec_, err = s['cmd']()
    check('command made, no error', spec_ and not err, err)
    check('book list rebuilt first (forced scan)', scans == [True], scans)
    check('library.xml has the book', os.path.isfile(os.path.join(home, 'library.xml')) and
          'nhs.uk' in open(os.path.join(home, 'library.xml'), encoding='utf-8', errors='replace').read())
    args, cwd, env = spec_
    check('this PC only, live reload, right port', '--monitorLibrary' in args and args[args.index('--address') + 1] == '127.0.0.1'
          and args[args.index('--port') + 1] == str(PORT), args)
    srv = subprocess.Popen(args, cwd=cwd, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    page = ''
    for _ in range(30):
        try:
            with urllib.request.urlopen('http://127.0.0.1:%d/search?pattern=ibuprofen&books.filter.lang=eng' % PORT, timeout=3) as r:
                page = r.read().decode('utf-8', 'replace'); break
        except Exception: time.sleep(0.5)
    check('kiwix-serve started by the service answers a search', 'ibuprofen' in page.lower(), page[:200])
finally:
    if srv: srv.kill(); srv.wait(10)

CFG['local_web_url'] = 'off'
check('"off": not started, says so', G['localweb_cmd']() == (None, 'The local web is turned off (panel setting local_web_url = off).'))
CFG['local_web_url'] = 'http://192.168.1.50:8194'
r = G['localweb_cmd'](); check('another PC: left alone', r[0] is None and 'not this PC' in r[1], r)
CFG['local_web_url'] = 'http://127.0.0.1:%d' % PORT
shutil.rmtree(os.path.join(home, 'bin'))
r = G['localweb_cmd'](); check('no kiwix-serve: plain message', r[0] is None and 'not installed' in r[1], r)

shutil.rmtree(tmp, ignore_errors=True)
print('\n%d ok, %d failed' % (ok, bad))
sys.exit(1 if bad else 0)
