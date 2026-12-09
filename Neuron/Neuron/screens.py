# screens.py - this PC's half of Local-Brain "Screens" (Parsec-style remote desktop), Dec 9 2026. Loaded by neuron.py by its
# path (like activity.py). Standard library only.
#
# Sunshine (free, GPL-3) streams this PC's screen, encoded on this PC's own card. It is installed and locked down once by
# Screens-Setup-This-PC.bat (next to this file; asks Windows for admin once), which also writes the login Neuron uses to
# talk to Sunshine's own page on this PC (https://127.0.0.1:47990, this PC only) into logs\screens-credential.json.
#
# What Local-Brain can ask (SIGNED commands only, kind 'screens', same key + replay rules as its run_ps commands):
#   pair       {pin, name}  type the hub gateway's 4-digit pairing code into Sunshine (only a request from the hub's address)
#   notice     {text}       show a "someone is viewing this screen" notice on this PC
#   unpair_all              forget every paired viewer
#   status                  what the heartbeat says, right now
# neuron.ini "screens = no" switches all of it off on this PC (the heartbeat then says "off" and every command is refused).
import base64, json, os, re, shutil, ssl, subprocess, threading, time, urllib.request, urllib.error

SC_VERSION = '1.0'
WIN = os.name == 'nt'
NOWIN = 0x08000000 if WIN else 0
API = 'https://127.0.0.1:47990'
if re.match(r'^https?://127\.0\.0\.1:\d+$', os.environ.get('LB_SCREENS_API', '')): API = os.environ['LB_SCREENS_API']     # tests only (this PC only)
_CACHE = {'t': 0.0, 'v': None}


def _cred_file(here): return os.path.join(here, 'logs', 'screens-credential.json')


def _creds(here):
    try:
        with open(_cred_file(here), encoding='utf-8') as f: c = json.load(f)
        if c.get('user') and c.get('pass'): return c
    except (OSError, ValueError): pass
    return None


def _sunshine_exe():
    if WIN:
        for base in (os.environ.get('ProgramFiles', r'C:\Program Files'), os.environ.get('ProgramFiles(x86)', r'C:\Program Files (x86)')):
            p = os.path.join(base, 'Sunshine', 'sunshine.exe')
            if os.path.isfile(p): return p
        return ''
    return shutil.which('sunshine') or ('/usr/bin/sunshine' if os.path.isfile('/usr/bin/sunshine') else '')


def _api(here, method, path, body=None, timeout=20):
    """Sunshine's own API on this PC. Its certificate is its own self-made one, and the address is 127.0.0.1, so the
    certificate is not checked (nothing leaves this PC). No Origin / Referer header: Sunshine needs no CSRF token then."""
    c = _creds(here)
    if not c: raise RuntimeError('no Sunshine login yet (run Screens-Setup-This-PC.bat on this PC)')
    ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
    auth = base64.b64encode(('%s:%s' % (c['user'], c['pass'])).encode()).decode()
    req = urllib.request.Request(API + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={'Authorization': 'Basic ' + auth, 'Content-Type': 'application/json'})
    op = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=ctx))
    with op.open(req, timeout=timeout) as r: raw = r.read()
    try: return json.loads(raw.decode('utf-8') or 'null')
    except ValueError: return raw.decode('utf-8', 'replace')


def _running():
    try:
        if WIN:
            r = subprocess.run(['tasklist', '/FI', 'IMAGENAME eq sunshine.exe', '/NH'], capture_output=True, text=True, timeout=10, creationflags=NOWIN)
            return 'sunshine.exe' in (r.stdout or '').lower()
        r = subprocess.run(['pgrep', '-x', 'sunshine'], capture_output=True, text=True, timeout=10)
        return r.returncode == 0
    except Exception: return False


def _firewall(here):
    """what Screens-Setup-This-PC.bat wrote when it locked the firewall to the hub (re-checked on Windows)"""
    try:
        with open(os.path.join(here, 'logs', 'screens-setup.json'), encoding='utf-8') as f: j = json.load(f)
    except (OSError, ValueError): return 'unknown'
    if not WIN: return 'locked' if j.get('firewall') == 'locked' else 'unknown'
    try:
        r = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command',
                            "(Get-NetFirewallRule -DisplayName 'Local-Brain Screens (hub only)*' -ErrorAction SilentlyContinue | Measure-Object).Count;"
                            "(Get-NetFirewallRule -ErrorAction SilentlyContinue | Where-Object { $_.Enabled -eq 'True' -and $_.Direction -eq 'Inbound' -and $_.Action -eq 'Allow' -and $_.DisplayName -like '*Sunshine*' -and $_.DisplayName -notlike 'Local-Brain*' } | Measure-Object).Count"],
                           capture_output=True, text=True, timeout=25, creationflags=NOWIN)
        n = [int(x) for x in re.findall(r'\d+', r.stdout or '')]
        if len(n) >= 2: return 'locked' if n[0] > 0 and n[1] == 0 else 'open'
    except Exception: pass
    return 'unknown'


def status(here, ini, force=False):
    """for the heartbeat: never waits (tasklist / PowerShell / Sunshine run in a helper thread at most once a minute)"""
    if force: return _compute(here, ini)
    off = str(ini('screens', 'yes')).strip().lower() in ('no', 'off', '0', 'false')
    if off: return {'v': SC_VERSION, 'os': 'windows' if WIN else 'linux', 'sunshine': 'off', 'version': '', 'firewall': 'unknown', 'note': ''}
    if time.time() - _CACHE['t'] > 60 and not _CACHE.get('busy'):
        _CACHE['busy'] = True
        def work():
            try: _compute(here, ini)
            except Exception: _CACHE['t'] = time.time()
            finally: _CACHE['busy'] = False
        threading.Thread(target=work, daemon=True).start()
    if _CACHE['v']: return _CACHE['v']
    return {'v': SC_VERSION, 'os': 'windows' if WIN else 'linux', 'sunshine': 'installed' if _sunshine_exe() else 'missing', 'version': '', 'firewall': 'unknown', 'note': 'checking...'}


def _compute(here, ini):
    v = {'v': SC_VERSION, 'os': 'windows' if WIN else 'linux', 'sunshine': 'missing', 'version': '', 'firewall': 'unknown', 'note': ''}
    if str(ini('screens', 'yes')).strip().lower() in ('no', 'off', '0', 'false'):
        v.update(sunshine='off')
    elif _sunshine_exe():
        v['sunshine'] = 'installed'
        if _running():
            v['sunshine'] = 'running'
            if not _creds(here): v['note'] = 'Sunshine runs, but Local-Brain has no login for it: run Screens-Setup-This-PC.bat again.'
            else:
                try:
                    cfg = _api(here, 'GET', '/api/config', timeout=8) or {}
                    v['version'] = str(cfg.get('version') or '')[:30] if isinstance(cfg, dict) else ''
                    v['sunshine'] = 'ready'
                except urllib.error.HTTPError as e:
                    v['note'] = 'Sunshine refused Local-Brain\'s login (%s): run Screens-Setup-This-PC.bat again.' % e.code
                except Exception as e:
                    v['note'] = 'Sunshine does not answer yet (%s).' % str(e)[:80]
        else: v['note'] = 'Sunshine is installed but not running (it starts with Windows; or run Screens-Setup-This-PC.bat again).'
        v['firewall'] = _firewall(here)
    _CACHE.update(t=time.time(), v=v)
    return v


def _notice(text):
    text = re.sub(r'[^\w .,:()/@+-]', '', str(text or ''))[:160] or 'Someone is viewing this screen through Local-Brain Screens.'
    if WIN:
        ps = ("Add-Type -AssemblyName System.Windows.Forms; $n = New-Object System.Windows.Forms.NotifyIcon; "
              "$n.Icon = [System.Drawing.SystemIcons]::Information; $n.Visible = $true; "
              "$n.ShowBalloonTip(15000, 'Local-Brain Screens', '%s', 'Info'); Start-Sleep -Seconds 16; $n.Dispose()" % text.replace("'", ''))
        subprocess.Popen(['powershell.exe', '-NoProfile', '-NonInteractive', '-WindowStyle', 'Hidden', '-Command', ps], creationflags=NOWIN,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    elif shutil.which('notify-send'):
        subprocess.Popen(['notify-send', '-u', 'normal', 'Local-Brain Screens', text], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return 'notice shown'


def _pair(here, b, hub_ips):
    pin = str(b.get('pin') or '')
    if not re.match(r'^\d{4}$', pin): raise RuntimeError('the pairing code must be 4 digits')
    if not hub_ips: raise RuntimeError('this PC does not know the hub\'s address yet')
    name = re.sub(r'[^\w .-]', '', str(b.get('name') or 'Local-Brain'))[:40] or 'Local-Brain'
    deadline, foreign = time.time() + 30, False
    while time.time() < deadline:                    # the gateway's request reaches Sunshine a moment after the hub's command
        try: pend = _api(here, 'GET', '/api/pin', timeout=8)
        except urllib.error.HTTPError as e:
            if e.code in (404, 405):                 # older Sunshine: no list, the PIN goes straight in
                r = _api(here, 'POST', '/api/pin', {'pin': pin, 'name': name}, timeout=40)
                if isinstance(r, dict) and r.get('status') in (True, 'true'): return 'paired with %s' % name
                raise RuntimeError('Sunshine did not accept the code (%s)' % str(r)[:120])
            raise
        rows = ((pend or {}).get('pairings') or []) if isinstance(pend, dict) else []
        mine = [p for p in rows if _addr(p.get('address')) in hub_ips]
        if mine:
            r = _api(here, 'POST', '/api/pin', {'pairing_id': mine[0]['id'], 'pin': pin, 'name': name}, timeout=40)
            if isinstance(r, dict) and r.get('status') in (True, 'true'): return 'paired with %s' % name
            raise RuntimeError('Sunshine did not accept the code (%s)' % str(r)[:120])
        if rows: foreign = True
        time.sleep(1.5)
    if foreign: raise RuntimeError('a pairing request is waiting, but not from the hub\'s address: refused')
    raise RuntimeError('no pairing request from the hub reached Sunshine in 30 s (is the firewall rule for the hub there?)')


def _addr(a):
    """'::ffff:192.168.1.10', '192.168.1.10:51234' or '[::ffff:192.168.1.10]:51234' -> '192.168.1.10'"""
    a = str(a or '').strip().strip('[')
    a = re.sub(r'\]:\d+$', '', a).rstrip(']')
    if a.lower().startswith('::ffff:'): a = a[7:]
    if a.count(':') == 1: a = a.split(':')[0]
    return a


def _hub_set(hub_ips):
    """the hub's addresses as Sunshine sees them. When the hub IS this PC (the Dell sharing its own screen), the gateway
    reaches Sunshine over 127.0.0.1, so loopback counts then, and only then."""
    out = set()
    for h in hub_ips or []:
        h = _addr(h)
        if h.lower() == 'localhost': h = '127.0.0.1'
        if h: out.add(h)
    mine = {'127.0.0.1', '::1'}
    try:
        import socket
        mine |= set(socket.gethostbyname_ex(socket.gethostname())[2])
    except Exception: pass
    if any(h.startswith('127.') or h == '::1' or h in mine for h in out): out |= {'127.0.0.1', '::1'}
    return out


def handle(here, ini, body, hub_ips):
    """one checked, signed command (neuron.py already checked the signature, node, expiry and replay). Returns text."""
    if str(ini('screens', 'yes')).strip().lower() in ('no', 'off', '0', 'false'): raise RuntimeError('Screens is switched off on this PC (neuron.ini: screens = no)')
    op = str(body.get('op') or '')
    if op == 'status': return json.dumps(status(here, ini, force=True))
    if op == 'notice': return _notice(body.get('text'))
    if op == 'pair': r = _pair(here, body, _hub_set(hub_ips)); _CACHE['t'] = 0; return r
    if op == 'unpair_all':
        _api(here, 'POST', '/api/clients/unpair-all', None); return 'every viewer unpaired'
    raise RuntimeError('unknown Screens command')
