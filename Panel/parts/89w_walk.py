# ----------------------------------------------------------------------------- guided setup (block F11-W)
# "Set up phone access": one button on the Neurons page opens a list of steps. Steps Local-Brain can do itself show a
# progress line; steps only the owner can do open a "Your turn" window (ui/f_walk.js) with plain numbered steps and a
# Ready button that runs the step's live check. Progress is kept in site.json (phone.setup), so a closed page or a
# restart picks up where it was. "Things to finish" is the same idea for the one-off jobs before a public release.
import subprocess as _sp

WALK = {'jobs': {}, 'fw': [0, None], 'ts': [0, None], 'demo': {}}
TS_EXE = os.path.join(os.environ.get('ProgramFiles', r'C:\Program Files'), 'Tailscale', 'tailscale.exe')
FW_NAME = 'Local-Brain phone door'
TS_MSI = {'AMD64': 'https://pkgs.tailscale.com/stable/tailscale-setup-latest-amd64.msi',
          'ARM64': 'https://pkgs.tailscale.com/stable/tailscale-setup-latest-arm64.msi',
          'x86': 'https://pkgs.tailscale.com/stable/tailscale-setup-latest-x86.msi'}


# ---- QR code (byte mode, error correction M, versions 1-10: up to 213 bytes). No library: the phone's camera reads it.
_QR_TOTAL = [0, 26, 44, 70, 100, 134, 172, 196, 242, 292, 346]
_QR_ECC_M = [0, 10, 16, 26, 18, 24, 16, 18, 22, 22, 26]
_QR_BLOCKS_M = [0, 1, 1, 1, 2, 2, 4, 4, 4, 5, 5]
_QR_ALIGN = [[], [], [6, 18], [6, 22], [6, 26], [6, 30], [6, 34], [6, 22, 38], [6, 24, 42], [6, 26, 46], [6, 28, 50]]
def _gf_mul(x, y):
    z = 0
    for i in range(7, -1, -1):
        z = (z << 1) ^ ((z >> 7) * 0x11d); z ^= ((y >> i) & 1) * x
    return z & 0xff
def _rs_divisor(deg):
    r = [0] * (deg - 1) + [1]; root = 1
    for _ in range(deg):
        for j in range(deg):
            r[j] = _gf_mul(r[j], root)
            if j + 1 < deg: r[j] ^= r[j + 1]
        root = _gf_mul(root, 0x02)
    return r
def _rs_remainder(data, div):
    r = [0] * len(div)
    for b in data:
        f = b ^ r.pop(0); r.append(0)
        for i, c in enumerate(div): r[i] ^= _gf_mul(c, f)
    return r
def qr_matrix(text):
    data = text.encode('utf-8')
    for ver in range(1, 11):
        ncw = _QR_TOTAL[ver] - _QR_ECC_M[ver] * _QR_BLOCKS_M[ver]
        cbits = 8 if ver < 10 else 16
        if 4 + cbits + len(data) * 8 <= ncw * 8: break
    else: raise ValueError('too long for a QR code here')
    bits = [int(c) for c in '0100'] + [(len(data) >> i) & 1 for i in range(cbits - 1, -1, -1)]
    for b in data: bits += [(b >> i) & 1 for i in range(7, -1, -1)]
    bits += [0] * min(4, ncw * 8 - len(bits)); bits += [0] * (-len(bits) % 8)
    cw = [int(''.join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8)]
    pad = 0xEC
    while len(cw) < ncw: cw.append(pad); pad ^= 0xEC ^ 0x11
    # split into blocks, add Reed-Solomon, interleave
    nb = _QR_BLOCKS_M[ver]; eclen = _QR_ECC_M[ver]; raw = _QR_TOTAL[ver]; short = nb - raw % nb; slen = raw // nb
    div = _rs_divisor(eclen); blocks, k = [], 0
    for i in range(nb):
        dl = slen - eclen + (0 if i < short else 1); d = cw[k:k + dl]; k += dl
        blocks.append((d, _rs_remainder(d, div)))
    out = []
    for i in range(max(len(b[0]) for b in blocks)):
        for d, _ in blocks:
            if i < len(d): out.append(d[i])
    for i in range(eclen):
        for _, e in blocks: out.append(e[i])
    size = ver * 4 + 17
    M = [[0] * size for _ in range(size)]; F = [[False] * size for _ in range(size)]
    def setf(x, y, v): M[y][x] = 1 if v else 0; F[y][x] = True
    for i in range(size): setf(6, i, i % 2 == 0); setf(i, 6, i % 2 == 0)
    for cx, cy in ((3, 3), (size - 4, 3), (3, size - 4)):
        for dy in range(-4, 5):
            for dx in range(-4, 5):
                x, y = cx + dx, cy + dy
                if 0 <= x < size and 0 <= y < size: setf(x, y, max(abs(dx), abs(dy)) not in (2, 4))
    al = _QR_ALIGN[ver]
    for i, ax in enumerate(al):
        for j, ay in enumerate(al):
            if (i == 0 and j == 0) or (i == 0 and j == len(al) - 1) or (i == len(al) - 1 and j == 0): continue
            for dy in range(-2, 3):
                for dx in range(-2, 3): setf(ax + dx, ay + dy, max(abs(dx), abs(dy)) != 1)
    def draw_format(mask):
        d = (0 << 3) | mask                                   # ECC M = 00
        r = d
        for _ in range(10): r = (r << 1) ^ ((r >> 9) * 0x537)
        b = ((d << 10) | r) ^ 0x5412
        for i in range(6): setf(8, i, (b >> i) & 1)
        setf(8, 7, (b >> 6) & 1); setf(8, 8, (b >> 7) & 1); setf(7, 8, (b >> 8) & 1)
        for i in range(9, 15): setf(14 - i, 8, (b >> i) & 1)
        for i in range(8): setf(size - 1 - i, 8, (b >> i) & 1)
        for i in range(8, 15): setf(8, size - 15 + i, (b >> i) & 1)
        setf(8, size - 8, 1)
    draw_format(0)
    if ver >= 7:
        r = ver
        for _ in range(12): r = (r << 1) ^ ((r >> 11) * 0x1F25)
        b = (ver << 12) | r
        for i in range(18):
            bt = (b >> i) & 1; a, c = size - 11 + i % 3, i // 3
            setf(a, c, bt); setf(c, a, bt)
    # data, zig-zag from the bottom right
    allbits = [(out[i >> 3] >> (7 - (i & 7))) & 1 for i in range(len(out) * 8)]; i = 0
    right = size - 1
    while right >= 1:
        if right == 6: right = 5
        for vert in range(size):
            for j in range(2):
                x = right - j; up = ((right + 1) & 2) == 0; y = size - 1 - vert if up else vert
                if not F[y][x] and i < len(allbits): M[y][x] = allbits[i]; i += 1
        right -= 2
    masks = [lambda x, y: (x + y) % 2 == 0, lambda x, y: y % 2 == 0, lambda x, y: x % 3 == 0, lambda x, y: (x + y) % 3 == 0,
             lambda x, y: (x // 3 + y // 2) % 2 == 0, lambda x, y: x * y % 2 + x * y % 3 == 0,
             lambda x, y: (x * y % 2 + x * y % 3) % 2 == 0, lambda x, y: ((x + y) % 2 + x * y % 3) % 2 == 0]
    def apply(m):
        for y in range(size):
            for x in range(size):
                if not F[y][x] and masks[m](x, y): M[y][x] ^= 1
    def penalty():
        p = 0
        for rows in (M, [list(c) for c in zip(*M)]):
            for row in rows:
                run, prev = 0, -1
                for v in row:
                    if v == prev: run += 1
                    else:
                        if run >= 5: p += run - 2
                        run, prev = 1, v
                if run >= 5: p += run - 2
                s = ''.join(map(str, row))
                p += 40 * (s.count('10111010000') + s.count('00001011101'))
        for y in range(size - 1):
            for x in range(size - 1):
                if M[y][x] == M[y][x + 1] == M[y + 1][x] == M[y + 1][x + 1]: p += 3
        dark = sum(map(sum, M)); p += abs(dark * 20 - size * size * 10) // (size * size) * 10
        return p
    best = None
    for m in range(8):
        apply(m); draw_format(m); pe = penalty()
        if best is None or pe < best[0]: best = (pe, m)
        apply(m)
    apply(best[1]); draw_format(best[1])
    return M
def qr_svg(text, px=6):
    M = qr_matrix(text); n = len(M); q = 4; w = (n + 2 * q) * px
    rects = ''.join('<rect x="%d" y="%d" width="%d" height="%d"/>' % ((x + q) * px, (y + q) * px, px, px) for y in range(n) for x in range(n) if M[y][x])
    return '<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d"><rect width="100%%" height="100%%" fill="#fff"/><g fill="#000">%s</g></svg>' % (w, w, w, w, rects)


# ---- small helpers that run Windows tools
def _ps_admin(script, tag):
    """runs a PowerShell script elevated: Windows shows its "Do you want to allow..." prompt and the owner clicks Yes.
    The result lands in Panel\\walk-<tag>.txt so the page can show what happened."""
    out = J(PANEL_DIR, 'walk-%s.txt' % tag)
    try: os.remove(out)
    except OSError: pass
    full = "$ErrorActionPreference='Stop'; try { %s; 'OK' | Out-File -Encoding utf8 '%s' } catch { ('FAIL ' + $_.Exception.Message) | Out-File -Encoding utf8 '%s' }" % (script, out, out)
    enc = base64.b64encode(full.encode('utf-16-le')).decode()
    outer = "Start-Process powershell -Verb RunAs -WindowStyle Hidden -ArgumentList '-NoProfile','-ExecutionPolicy','Bypass','-EncodedCommand','%s'" % enc
    WALK['jobs'][tag] = {'started': time.time(), 'file': out}
    _sp.Popen(['powershell', '-NoProfile', '-Command', outer], creationflags=getattr(_sp, 'CREATE_NO_WINDOW', 0))
def _job_result(tag):
    j = WALK['jobs'].get(tag)
    if not j: return None
    try: t = open(j['file'], encoding='utf-8-sig').read().strip()
    except OSError: return {'state': 'waiting', 'secs': int(time.time() - j['started'])}
    return {'state': 'ok' if t.startswith('OK') else 'failed', 'text': t[5:] if t.startswith('FAIL') else ''}
def walk_fw_ok():
    if DEMO or not WIN: return bool(WALK['demo'].get('firewall'))
    if time.time() - WALK['fw'][0] > 4:
        WALK['fw'][0] = time.time()
        try:
            r = _sp.run(['netsh', 'advfirewall', 'firewall', 'show', 'rule', 'name=' + FW_NAME], capture_output=True, text=True, timeout=10, creationflags=getattr(_sp, 'CREATE_NO_WINDOW', 0))
            WALK['fw'][1] = r.returncode == 0 and FW_NAME in (r.stdout or '')
        except (OSError, _sp.SubprocessError): WALK['fw'][1] = None
    return WALK['fw'][1]
def ts_status():
    """{'installed', 'state', 'ip', 'auth_url', 'name'} from `tailscale status --json` (cached 3 s)"""
    if DEMO or not WIN:
        d = WALK['demo']
        return {'installed': bool(d.get('ts_installed')), 'state': 'Running' if d.get('ts_in') else ('NeedsLogin' if d.get('ts_installed') else ''),
                'ip': '100.101.102.103' if d.get('ts_in') else '', 'auth_url': 'https://login.tailscale.com/a/demo' if d.get('ts_up') and not d.get('ts_in') else '', 'name': 'hub',
                'dns': 'hub.example.ts.net' if d.get('ts_in') else ''}
    if time.time() - WALK['ts'][0] < 3 and WALK['ts'][1]: return WALK['ts'][1]
    st = {'installed': os.path.isfile(TS_EXE), 'state': '', 'ip': '', 'auth_url': '', 'name': '', 'dns': ''}
    if st['installed']:
        try:
            r = _sp.run([TS_EXE, 'status', '--json'], capture_output=True, text=True, timeout=10, creationflags=getattr(_sp, 'CREATE_NO_WINDOW', 0))
            j = json.loads(r.stdout or '{}')
            st['state'] = j.get('BackendState') or ''; st['auth_url'] = j.get('AuthURL') or ''
            ips = [x for x in (j.get('TailscaleIPs') or (j.get('Self') or {}).get('TailscaleIPs') or []) if '.' in x]
            st['ip'] = ips[0] if ips and st['state'] == 'Running' else ''
            st['name'] = ((j.get('Self') or {}).get('HostName') or '')
            st['dns'] = ((j.get('Self') or {}).get('DNSName') or '').rstrip('.') if st['ip'] else ''      # MagicDNS name (Nov 25: hub.json)
        except Exception as e: st['error'] = str(e)[:120]
    WALK['ts'] = [time.time(), st]
    return st


# ---- the phone-access steps. Each: id, title, who ('me' = Local-Brain does it, 'you' = the owner), optional, check
def _setup(): return dict(site('phone.setup', {}) or {})
def _setup_set(k, v):
    s = _setup(); s[k] = v; site_set('phone.setup', s)
def _hub_lan(): return [a for a in hub_addresses() if not a.startswith('100.')]
def walk_link(code, panel=False):
    q = urllib.parse.urlencode(dict({'c': re.sub(r'[^A-Z0-9]', '', code.upper()), 'h': ','.join(_hub_lan()[:3]), 'p': PHONE_PORT, 'n': hub_name()}, **({'k': 1} if panel else {})))
    return 'localbrain://pair?' + q
def walk_steps():
    ts = ts_status(); st = _setup(); d = phone_data()['devices']
    v2 = {k: v for k, v in d.items() if v.get('v') == 2 and not v.get('revoked')}
    away_seen = any(v.get('last_where') in ('tailscale', 'internet') and (v.get('last_t') or 0) > float(st.get('away_test_from') or 0) for v in v2.values())
    acl = ts_acl(ts.get('ip') or '100.x.y.z')
    steps = [
        {'id': 'door', 'title': 'Turn on the phone door', 'who': 'me', 'ok': bool(PHONE['srv']),
         'say': 'Opens port %d for paired phones only. Every request must be signed by a paired phone and is encrypted.' % PHONE_PORT, 'button': 'Turn it on'},
        {'id': 'firewall', 'title': 'Let phones through the Windows firewall', 'who': 'you', 'ok': bool(walk_fw_ok()),
         'say': 'Adds one firewall rule for port %d, only for your home network and Tailscale (not the whole internet).' % PHONE_PORT, 'button': 'Add the rule',
         'your_turn': ['Windows asks "Do you want to allow this app to make changes to your device?" (it may blink in the taskbar).',
                       'Check it says <b>Windows PowerShell</b>, then click <b>Yes</b>.', 'Come back here and press <b>Ready</b>.'],
         'job': _job_result('firewall')},
        {'id': 'ts_install', 'title': 'Install Tailscale on this PC', 'who': 'you', 'optional': True, 'ok': bool(ts.get('installed')),
         'say': 'Free. Lets your phones reach this hub from anywhere without opening anything on your router. Downloaded from tailscale.com.', 'button': 'Install Tailscale',
         'skip_cost': 'Without it the phone app works on your home Wi-Fi only (or through a router port you set up yourself).',
         'your_turn': ['Windows asks for permission to install: click <b>Yes</b>.', 'Wait about a minute while it downloads and installs (no windows open).',
                       'Press <b>Ready</b>. If it says not yet, wait a little and press it again.'],
         'job': _job_result('ts_install')},
        {'id': 'ts_signin', 'title': 'Sign in to Tailscale', 'who': 'you', 'optional': True, 'ok': bool(ts.get('ip')), 'needs': 'ts_install',
         'say': 'Joins this PC to your Tailscale account. Its address is saved for the phone app by itself.', 'button': 'Start sign-in', 'auth_url': ts.get('auth_url') or '',
         'your_turn': ['Press <b>Open the sign-in page</b> below (it opens Tailscale\'s own website).',
                       'Sign in or make a free account (Google, Microsoft, GitHub or email all work). Use the same account on your phones later.',
                       'When the page says this device is connected, come back and press <b>Ready</b>.']},
        {'id': 'acl', 'title': 'Lock down Tailscale (devices reach only this hub)', 'who': 'you', 'optional': True, 'ok': st.get('acl') == 'done', 'needs': 'ts_signin', 'manual': True,
         'say': 'Optional extra safety: your devices can reach only Local-Brain on this PC (panel with PIN, Neuron door, phone door), and this PC can reach only the AI engines of Neurons on your other PCs. Local-Brain cannot check this one: it lives in your Tailscale account.',
         'skip_cost': 'Skipping it is fine: the phone door still checks every phone\'s key. This only adds a second lock.',
         'snippet': acl, 'admin_url': 'https://login.tailscale.com/admin/acls/file', 'button': 'Show me how',
         'your_turn': ['Press <b>Copy</b> to copy the rules below.', 'Press <b>Open the access page</b> (Tailscale\'s website, your account).',
                       'Select everything in the editor, paste over it, and press <b>Save</b>.',
                       'Note: this blocks every other Tailscale connection between your devices. If you use Tailscale for other things, skip this step.',
                       'Press <b>Ready</b> (Local-Brain cannot see your account, so Ready just ticks this step).']},
        {'id': 'phone', 'title': 'Add a phone', 'who': 'you', 'ok': bool(v2), 'needs': 'door', 'button': 'Add a phone',
         'say': 'Pairs one phone. Do it with the phone on your home Wi-Fi.', 'phones': [v.get('name') for v in v2.values()],
         'your_turn': ['Install <b>Local-Brain.apk</b> on the phone (Settings may ask to allow installs from your file app: allow it once).',
                       'Point the phone\'s camera at the QR code below and tap the link it shows. Or open the app and type the code.',
                       'The app asks for your fingerprint or PIN and shows a 6-digit hub code: check it matches <b>%s</b>.' % pair_code(),
                       'Press <b>Ready</b> when the app says it is paired.']},
        {'id': 'away_test', 'title': 'Test from outside the house', 'who': 'you', 'optional': True, 'ok': away_seen, 'needs': 'phone', 'button': 'Test now',
         'say': 'Proves the phone reaches the hub away from home.', 'skip_cost': 'You can test this any time later.',
         'your_turn': ['On the phone, install the <b>Tailscale</b> app (the Local-Brain app has a button for it) and sign in with the same account.',
                       'Turn the phone\'s <b>Wi-Fi off</b> (mobile data on).', 'Open Local-Brain on the phone and pull down / tap the hub name to connect.',
                       'Press <b>Ready</b> here.']},
    ]
    for s in steps:
        s['state'] = 'done' if s['ok'] else ('skipped' if st.get(s['id']) == 'skipped' else 'todo')
        if s.get('needs'):
            n = next(x for x in steps if x['id'] == s['needs'])
            if n['state'] == 'skipped' and s['state'] == 'todo': s['state'] = 'blocked'
    nxt = next((s['id'] for s in steps if s['state'] == 'todo'), '')
    return {'steps': steps, 'next': nxt, 'all_done': not nxt, 'hub_code': pair_code(), 'away': phone_away_mode(), 'ts': ts, 'demo': DEMO}
NEURON_ENGINE_PORTS = (1234, 8080, 8188)          # LM Studio, llama.cpp, ComfyUI: what the hub calls on a Neuron (profiles' "port")
def ts_acl(hub_ip):
    """Nov 25: your devices reach the hub's panel (8190, PIN), node door (8191) and phone door (8193); the hub reaches the
    Neuron engine ports on your other PCs (an off-site Neuron). Nothing else between devices."""
    return json.dumps({'hosts': {'local-brain-hub': hub_ip},
                       'acls': [{'action': 'accept', 'src': ['autogroup:member'], 'dst': ['local-brain-hub:%d,%d,%d' % (PORT, NODE_PORT, PHONE_PORT)]},
                                {'action': 'accept', 'src': ['local-brain-hub'], 'dst': ['*:' + ','.join(str(x) for x in NEURON_ENGINE_PORTS)]}]}, indent=2)
def walk_do(b):
    sid = str(b.get('step') or ''); act = str(b.get('action') or 'do')
    if act == 'skip': _setup_set(sid, 'skipped'); return {'message': 'Skipped.'}
    if act == 'unskip': _setup_set(sid, ''); return {'message': 'Back on the list.'}
    if act == 'ready':
        if sid == 'acl': _setup_set('acl', 'done')
        s = next((x for x in walk_steps()['steps'] if x['id'] == sid), None)
        if not s: raise RuntimeError('Unknown step.')
        if s['ok']: return {'ok': True, 'message': 'Done.'}
        return {'ok': False, 'why': walk_why(sid)}
    if DEMO or not WIN:                                                      # demo: pretend each job works, so the walk-through can be shown
        dm = WALK['demo']
        if sid == 'door': CFG['phone_on'] = True; phone_start() if not DEMO else PHONE.update(srv=PHONE['srv'] or 'demo')
        elif sid == 'firewall': dm['firewall'] = True
        elif sid == 'ts_install': dm['ts_installed'] = True
        elif sid == 'ts_signin': dm['ts_up'] = True; threading.Timer(4, lambda: dm.update(ts_in=True)).start()
        elif sid == 'phone': return dict(walk_phone_code(b), demo=True)
        elif sid == 'away_test': _setup_set('away_test_from', time.time())
        return {'message': 'Started (demo).'}
    if sid == 'door':
        CFG['phone_on'] = True; save_json(CFG_FILE, CFG); phone_start()
        return {'message': 'Phone door on.' if PHONE['srv'] else 'Could not open the door: %s' % PHONE['error']}
    if sid == 'firewall':
        _ps_admin("Get-NetFirewallRule -DisplayName '%s' -ErrorAction SilentlyContinue | Remove-NetFirewallRule; "
                  "New-NetFirewallRule -DisplayName '%s' -Direction Inbound -Action Allow -Protocol TCP -LocalPort %d -RemoteAddress LocalSubnet,100.64.0.0/10 -Profile Any | Out-Null"
                  % (FW_NAME, FW_NAME, PHONE_PORT), 'firewall')
        WALK['fw'][0] = 0; return {'message': 'Windows is asking for permission.'}
    if sid == 'ts_install':
        if os.path.isfile(TS_EXE): return {'message': 'Tailscale is already installed.'}
        arch = os.environ.get('PROCESSOR_ARCHITECTURE', 'AMD64').upper(); url = TS_MSI.get(arch, TS_MSI['AMD64'])
        tmp = 'D:\\LocalAI-Staging' if os.path.isdir('D:\\LocalAI-Staging') else os.environ.get('TEMP', ROOT)
        msi = os.path.join(tmp, 'tailscale-setup.msi')
        _ps_admin("[Net.ServicePointManager]::SecurityProtocol = 'Tls12'; Invoke-WebRequest -Uri '%s' -OutFile '%s' -UseBasicParsing; "
                  "$p = Start-Process msiexec.exe -ArgumentList '/i','\"%s\"','/quiet','/norestart','TS_UNATTENDEDMODE=always','TS_NOLAUNCH=true' -Wait -PassThru; "
                  "Remove-Item '%s' -ErrorAction SilentlyContinue; if ($p.ExitCode -ne 0 -and $p.ExitCode -ne 3010) { throw ('the installer stopped with code ' + $p.ExitCode) }"
                  % (url, msi, msi, msi), 'ts_install')
        return {'message': 'Windows is asking for permission to install Tailscale.'}
    if sid == 'ts_signin':
        if not os.path.isfile(TS_EXE): raise RuntimeError('Install Tailscale first.')
        _sp.Popen([TS_EXE, 'up', '--unattended'], stdout=_sp.DEVNULL, stderr=_sp.DEVNULL, creationflags=getattr(_sp, 'CREATE_NO_WINDOW', 0))
        WALK['ts'][0] = 0; return {'message': 'Asking Tailscale for a sign-in page...'}
    if sid == 'phone': return walk_phone_code(b)
    if sid == 'away_test':
        _setup_set('away_test_from', time.time()); return {'message': 'Waiting for the phone to come in from outside.'}
    raise RuntimeError('Unknown step.')
def walk_phone_code(b):
    if not PHONE['srv'] and not DEMO: raise RuntimeError('Turn the phone door on first.')
    r = phone_code_new(b.get('name'), bool(b.get('panel')))
    link = walk_link(r['code'], r['panel'])
    return dict(r, link=link, qr=qr_svg(link))
def walk_why(sid):
    ts = ts_status()
    if sid == 'firewall':
        j = _job_result('firewall')
        if j and j['state'] == 'failed': return 'Windows said: %s' % j['text']
        return 'No firewall rule yet. If the Windows prompt did not show, press the step\'s button again and look for it in the taskbar.'
    if sid == 'ts_install':
        j = _job_result('ts_install')
        if j and j['state'] == 'failed': return 'The install stopped: %s' % j['text']
        if j and j['state'] == 'waiting': return 'Still installing (%d s so far). Press Ready again in a moment.' % j['secs']
        return 'Tailscale is not installed yet.'
    if sid == 'ts_signin':
        if not ts.get('installed'): return 'Tailscale is not installed yet.'
        if ts.get('auth_url'): return 'Tailscale is installed but not signed in yet. Use the sign-in page, then press Ready.'
        return 'Tailscale is installed but not connected yet (%s).' % (ts.get('state') or 'starting')
    if sid == 'phone': return 'No phone has paired yet. In the app, finish the steps until it says it is paired.'
    if sid == 'away_test': return 'The hub has not seen the phone from outside yet. Is the phone\'s Wi-Fi off and Tailscale on in the phone?'
    if sid == 'door': return 'The phone door is not open: %s' % (PHONE['error'] or 'press the button')
    return 'Not done yet.'
def walk_tick():
    """keeps the saved away address and away mode in step with Tailscale (runs with the panel's loops)"""
    seen = None
    while True:
        try:
            ts = ts_status(); ip = ts.get('ip') or ''
            if (ip, ts.get('dns') or '') != seen:                       # Nov 25: Tailscale came up or changed: hub.json names it for Neurons
                if seen is not None or ip: threading.Thread(target=sign_pub_publish, daemon=True).start()
                seen = (ip, ts.get('dns') or '')
            if ip and site('phone.away_addr', '') != ip: site_set('phone.away_addr', ip)
            if ip and phone_away_mode() == 'off' and not (site('phone.setup', {}) or {}).get('away_set_by_hand'): site_set('phone.away', 'tailscale')
        except Exception as e: plog('walk: %r' % e)
        time.sleep(20)


# ---- "Things to finish": one-off jobs before sharing Local-Brain. Live check where Local-Brain can see it, a tick where not.
def finish_items():
    done = dict(site('finish', {}) or {})
    try: bk_ok = bool(backup_target())
    except Exception: bk_ok = False
    items = [
        {'id': 'backup', 'title': 'Pick a backup location', 'ok': bk_ok, 'check': True,
         'steps': ['Open the <b>Backups</b> card (Tools page).', 'Pick a folder on another drive or PC (not C:).', 'Press <b>Ready</b>.']},
        {'id': 'apk_key', 'title': 'Back up the Android signing key', 'ok': done.get('apk_key') == 'done', 'check': False,
         'steps': ['Copy the folder <b>C:\\LocalAI\\Keys</b> to a USB stick or your offsite backup.',
                   'Every update of the phone app must be signed with this key. Lose it and every phone has to remove and reinstall the app.', 'Press <b>Ready</b>.']},
        {'id': 'hub_key', 'title': 'Back up this hub\'s signing key', 'ok': done.get('hub_key') == 'done' and os.path.isfile(HUB_KEY_FILE), 'check': False,
         'steps': ['Local-Brain made its own signing key on this PC: <b>C:\\LocalAI\\Keys\\hub-sign-key.json</b>. Every Neuron and phone trusts only this key.',
                   'Copy the folder <b>C:\\LocalAI\\Keys</b> to a USB stick (not to the cluster share, not to GitHub). Lose the key and every Neuron and phone must be paired again.',
                   'Press <b>Ready</b>.']},
        {'id': 'release_key', 'title': 'Make the release key (for signed updates)', 'ok': os.path.isfile(J(ROOT, 'Keys', 'release-key.json')), 'check': True,
         'steps': ['Double-click <b>Tools\\Build-Release.ps1</b> (right-click > Run with PowerShell) on this PC.',
                   'It makes <b>Keys\\release-key.json</b> the first time. Back it up with the Android key; never upload it.', 'Press <b>Ready</b>.']},
        {'id': 'donate', 'title': 'Add your Ko-fi link', 'ok': bool(site('project.donate_url')), 'check': True, 'input': 'donate_url', 'placeholder': 'https://ko-fi.com/...',
         'steps': ['Paste your Ko-fi page address in the box.', 'Press <b>Ready</b>.']},
        {'id': 'github', 'title': 'Create the GitHub repo', 'ok': bool(site('project.repo_url')), 'check': True, 'input': 'repo_url', 'placeholder': 'https://github.com/exampleuser/...',
         'steps': ['On github.com (account <b>exampleuser</b>) make the <b>public</b> release repository <b>Local-Brain</b>, empty (no README, licence or .gitignore): Panel\\PLAN-repo-split.md has the clicks. Your private backup is a different repo.', 'Paste its address in the box.', 'Press <b>Ready</b>.']},
        {'id': 'rehearsal', 'title': 'Test install on the Surface', 'ok': done.get('rehearsal') == 'done', 'check': False,
         'steps': ['Copy the <b>Local-Brain-Setup</b> folder to the Surface.', 'Run <b>Setup.bat</b> and follow it as a new user would.',
                   'Note anything confusing, then press <b>Ready</b>.']},
    ]
    # Dec 4 (modular-core): everything but the backup is the maker's own release checklist (signing keys, Ko-fi, GitHub repo, the
    # test install): only on the hub that cuts releases (site.json "release", written there by Tools\repo_split_site.py)
    if not site('release'): items = [i for i in items if i['id'] == 'backup']
    return {'items': [i for i in items if not i['ok']], 'done': sum(1 for i in items if i['ok']), 'total': len(items)}
def finish_ready(b):
    iid = str(b.get('id') or ''); it = next((i for i in finish_items()['items'] if i['id'] == iid), None)
    if not it: return {'ok': True}
    if it.get('input'):
        v = str(b.get('value') or '').strip()
        if not re.match(r'^https://[^\s<>"]+$', v): return {'ok': False, 'why': 'That does not look like a web address (it starts with https://).'}
        p = dict(site('project', {}) or {}); p[it['input']] = v; site_set('project', p); return {'ok': True}
    if not it['check']:
        f = dict(site('finish', {}) or {}); f[iid] = 'done'; site_set('finish', f); return {'ok': True}
    return {'ok': False, 'why': 'Not done yet: ' + {'backup': 'no backup location is set.', 'release_key': 'Keys\\release-key.json is not there yet.'}.get(iid, 'try again.')}


ext_route('GET', '/api/f/walk', lambda h, q: walk_steps())
ext_route('POST', '/api/f/walk', lambda h, b: walk_do(b))
ext_route('GET', '/api/f/finish', lambda h, q: finish_items())
ext_route('POST', '/api/f/finish', lambda h, b: finish_ready(b))
ext_route('GET', '/f/walk.js', lambda h, q: ('FILE', J(PANEL_DIR, 'ui', 'f_walk.js')))
ext_page_script('/f/walk.js')
ext_background(walk_tick)
