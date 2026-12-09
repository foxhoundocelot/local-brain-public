# ----------------------------------------------------------------------------- Neuron updates, served to the nodes
# The Neuron app folder on this PC (Neuron\Neuron) is the master copy. Each heartbeat reply tells a node the version
# and fingerprint of that folder; a node that differs fetches the list of files (/neuron/manifest), checks which of
# its own files differ, and when Local-Brain says go (it is idle, and auto-update is on or you pressed Update all) it
# downloads the whole set (/neuron/bundle, cumulative: any old version jumps straight to the newest), checks every
# file against the list, test-compiles neuron.py, swaps the files (keeping a copy of the old ones in _prev) and
# restarts itself. Never sent: neuron.ini (each PC's own settings), logs, and the Python runtime (it doesn't change).
NEURON_SRC = J(ROOT, 'Neuron', 'Neuron')
NEURON_SKIP_DIRS = {'logs', 'python', '__pycache__', '_update', '_prev'}
NEURON_SKIP_FILES = {'neuron.ini'}
_BUNDLE = {'key': None, 'at': 0.0, 'zip': b'', 'manifest': {}, 'sha': '', 'version': '', 'error': ''}
NODE_UPDATE_NOW = set()          # nodes you pressed "Update all" for (go even with auto-update off)
CFG.setdefault('neuron_auto_update', True)
def neuron_bundle():
    """the current Neuron files as a zip + manifest {path: sha256}; rebuilt only when a file changed (checked every 15 s)"""
    import io
    if time.time() - _BUNDLE['at'] < 15 and _BUNDLE['key'] is not None: return _BUNDLE
    _BUNDLE['at'] = time.time()
    try:
        files = []
        for d, dirs, names in os.walk(NEURON_SRC):
            dirs[:] = sorted(x for x in dirs if x not in NEURON_SKIP_DIRS and not x.startswith('.'))
            for nm in sorted(names):
                if nm in NEURON_SKIP_FILES or nm.endswith(('.pyc', '.tmp', '.log')): continue
                f = J(d, nm); st = os.stat(f)
                files.append((os.path.relpath(f, NEURON_SRC).replace('\\', '/'), st.st_size, int(st.st_mtime)))
        key = tuple(files)
        if key == _BUNDLE['key']: return _BUNDLE
        if not any(x[0] == 'neuron.py' for x in files): raise RuntimeError('neuron.py is missing from %s' % NEURON_SRC)
        buf = io.BytesIO(); man = {}
        with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
            for rel, _, _ in files:
                with open(J(NEURON_SRC, rel), 'rb') as fh: data = fh.read()
                man[rel] = hashlib.sha256(data).hexdigest()
                zi = zipfile.ZipInfo(rel, (2020, 1, 1, 0, 0, 0)); zi.compress_type = zipfile.ZIP_DEFLATED; z.writestr(zi, data)
        with open(J(NEURON_SRC, 'neuron.py'), encoding='utf-8', errors='replace') as fh:
            m = re.search(r"^VERSION\s*=\s*['\"]([^'\"]+)", fh.read(), re.M)
        _BUNDLE.update(key=key, zip=buf.getvalue(), manifest=man, version=m.group(1) if m else '?', error='',
                       sha=hashlib.sha256(json.dumps(man, sort_keys=True).encode()).hexdigest()[:16])
        plog('Neuron update package: version %s, %d files, %d KB, fingerprint %s' % (_BUNDLE['version'], len(man), len(_BUNDLE['zip']) // 1024, _BUNDLE['sha']))
    except Exception as e:
        _BUNDLE['error'] = str(e)[:200]
        if _BUNDLE['key'] is None: _BUNDLE['key'] = ()
    return _BUNDLE
def ver_tuple(v):
    return tuple(int(x) for x in re.findall(r'\d+', str(v or ''))[:4]) or (0,)
def neuron_update_offer(nid, rec, node_ver=''):
    """what a heartbeat reply says about updates. go = this node may update now (idle, and auto-update on or asked).
    Never offered to a node running a NEWER Neuron than the master copy here (e.g. Cortex built on the Z440 before
    its files were copied back): an update would be a downgrade."""
    b = neuron_bundle()
    if not b['sha'] or not rec.get('approved'): return None
    if node_ver and ver_tuple(node_ver) > ver_tuple(b['version']): return None
    idle = not NODE_BUSY.get(nid) and not DISPATCH.get('running') and not any(v.get('running') for v in NODE_SCORE.values()) \
        and not pc_busy(nid)      # never in the middle of a picture, nor of a job on any of its cards (Nov 24)
    return {'version': b['version'], 'sha': b['sha'], 'files': len(b['manifest']),
            'go': bool(idle and (CFG.get('neuron_auto_update') or nid in NODE_UPDATE_NOW))}

# ----------------------------------------------------------------------------- signed commands for the other PCs (v29w)
# Claude (through the task runner) or the panel can send two kinds of commands to the other PCs, and every one is SIGNED
# with a private key that only this panel holds (made once, kept in Keys\hub-sign-key.json on this PC since Nov 22, never sent anywhere):
#   1. "run": a PowerShell script that Neuron 1.9+ runs as the normal user (it refuses while Neuron itself runs as admin,
#      unless that PC's neuron.ini says allow_elevated_run = yes). Goes out with the heartbeat reply, output comes back.
#   2. "admin": one of a FIXED list of actions (ADMIN_ACTIONS) for the admin helper, a small PowerShell service that runs
#      as SYSTEM on each PC (Neuron\Neuron\Install-AdminHelper.bat). It asks the node door for work every 10 s.
# The PCs only hold the PUBLIC key (hub_pub.json, shipped in the Neuron update package), so nothing on the network, and
# no local model, can make a command they will accept. Neuron 1.9 also refuses update packages that are not signed.
ADMIN_ACTIONS = ('ping', 'gpu_query', 'pl_set', 'pl_restore')
ADMIN_CMDS, ADMIN_RESULTS, ADMIN_STATUS = {}, {}, {}   # by PC name (upper case)
# audit A18 (Nov 26): which PC each admin command was sent to (a result is only taken from that PC), and the address each
# admin helper first checked in from (pinned; kept in Panel\admin-helpers.json so a restart doesn't reopen the door).
ADMIN_ISSUED = {}                                        # cid -> PC name
ADMIN_PIN_FILE = J(PANEL_DIR, 'admin-helpers.json')
ADMIN_PIN_QUIET_S = 24 * 3600                            # a PC quiet this long may check in from a new address (DHCP)
NODE_RUN_RESULTS = {}                                    # cid -> result of a signed "run"
SIGN_LOCK = threading.Lock()
_DIGEST_SHA256 = bytes.fromhex('3031300d060960864801650304020105000420')
def _is_prime(n, rounds=40):
    if n < 2: return False
    for p in (2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37, 41, 43, 47, 53, 59, 61, 67, 71, 73, 79, 83, 89, 97):
        if n % p == 0: return n == p
    d, r = n - 1, 0
    while d % 2 == 0: d //= 2; r += 1
    rnd = random.SystemRandom()
    for _ in range(rounds):
        x = pow(rnd.randrange(2, n - 2), d, n)
        if x in (1, n - 1): continue
        for _ in range(r - 1):
            x = pow(x, 2, n)
            if x == n - 1: break
        else: return False
    return True
def _gen_prime(bits):
    rnd = random.SystemRandom()
    while True:
        c = rnd.getrandbits(bits) | (3 << (bits - 2)) | 1          # top two bits set: the product has exactly 2*bits bits
        if _is_prime(c): return c
def _inv(a, m):
    g, x0, x1, r0, r1 = m, 0, 1, m, a % m
    while r1: q = r0 // r1; r0, r1 = r1, r0 - q * r1; x0, x1 = x1, x0 - q * x1
    if r0 != 1: raise ValueError('no inverse')
    return x0 % g
# Audit A3 (Nov 22): the private key lives in its OWN file on this PC, Keys\hub-sign-key.json (next to release-key.json), not in
# panel-config.json, so it is not in the nightly backup zip and a crash-damaged config can't lose it. A new key is made only for a
# brand-new hub (no hub_pub.json published yet) or on purpose ({"tool":"new_signing_key","confirm":"yes"}); never quietly after a
# crash, because every Neuron and phone has the old public key pinned and would refuse everything signed with a new one.
KEY_DIR = J(ROOT, 'Keys')
HUB_KEY_FILE = J(KEY_DIR, 'hub-sign-key.json')
SIGN_STATE = {'key': None, 'problem': ''}
def _key_ok(k): return isinstance(k, dict) and bool(k.get('n')) and bool(k.get('d'))
def _published_n():
    """the modulus every Neuron has pinned (Neuron\\Neuron\\hub_pub.json), or None for a hub that never published one"""
    p = load_json(J(NEURON_SRC, 'hub_pub.json'), None)
    try: return int.from_bytes(base64.b64decode(p['n']), 'big') if isinstance(p, dict) and p.get('n') else None
    except (ValueError, TypeError): return None
def _key_write(k):
    os.makedirs(KEY_DIR, exist_ok=True)
    save_json(HUB_KEY_FILE, k)
    if not _key_ok(load_json(HUB_KEY_FILE, None)): raise RuntimeError('the key file did not read back')
    if WIN and not DEMO:                                  # only Administrators, SYSTEM and this account may read it
        try: subprocess.run(['icacls', HUB_KEY_FILE, '/inheritance:r', '/grant:r', 'Administrators:F', 'SYSTEM:F', '%s:F' % (os.environ.get('USERNAME') or '')],
                            capture_output=True, timeout=20, creationflags=NOWIN)
        except (OSError, subprocess.SubprocessError) as e: plog('signed commands: could not limit who can read the key file: %r' % e)
def _keygen():
    e = 65537
    while True:
        p, q = _gen_prime(1024), _gen_prime(1024)
        phi = (p - 1) * (q - 1)
        if p != q and math.gcd(e, phi) == 1 and (p * q).bit_length() == 2048: break
    return {'v': 1, 'n': '%x' % (p * q), 'e': e, 'd': '%x' % _inv(e, phi), 'made': time.strftime('%Y-%m-%d %H:%M'), 'host': socket.gethostname()}
def sign_key():
    with SIGN_LOCK:
        if SIGN_STATE['key']: return SIGN_STATE['key']
        k = load_json(HUB_KEY_FILE, None)
        old = CFG.get('node_sign_key')
        if not _key_ok(k) and _key_ok(old):                       # one-time move from panel-config.json into Keys
            _key_write(old); k = old
            CFG.pop('node_sign_key', None); save_json(CFG_FILE, CFG)
            plog('signed commands: moved the signing key out of panel-config.json into %s (same key: nothing to re-pair)' % HUB_KEY_FILE)
        elif _key_ok(k) and _key_ok(old):
            if old.get('n') == k.get('n'): CFG.pop('node_sign_key', None); save_json(CFG_FILE, CFG)
            else: plog('signed commands: panel-config.json holds a DIFFERENT old key than Keys - using the Keys file, config copy left alone')
        if not _key_ok(k):
            pub = _published_n()
            if pub is not None:
                SIGN_STATE['problem'] = ('The signing key is missing (%s) but the Neurons have one pinned. Signed commands, updates and phone sign-ins '
                                         'are stopped. Put the key file back from your USB backup of C:\\LocalAI\\Keys (or the "node_sign_key" from an '
                                         'Old\\settings\\panel-config.json backup). Only if it is truly lost: {"tool":"new_signing_key","confirm":"yes"}, '
                                         'then re-pair every Neuron (Fix-Neuron-Key.bat) and phone.' % HUB_KEY_FILE)
                plog('SIGNED COMMANDS STOPPED: ' + SIGN_STATE['problem']); raise RuntimeError(SIGN_STATE['problem'])
            k = _keygen(); _key_write(k)                          # a brand-new hub: nothing has a key pinned yet
            plog('signed commands: made this hub\'s signing key in %s (the PCs get only the public half)' % HUB_KEY_FILE)
        n = int(k['n'], 16); pub = _published_n()
        if pub is not None and pub != n:
            SIGN_STATE['problem'] = ('The signing key in %s does not match the public key the Neurons have pinned (Neuron\\Neuron\\hub_pub.json). '
                                     'Signing is stopped so the pinned key is not overwritten. Put the right key file back.' % HUB_KEY_FILE)
            plog('SIGNED COMMANDS STOPPED: ' + SIGN_STATE['problem']); raise RuntimeError(SIGN_STATE['problem'])
        SIGN_STATE.update(key=(n, int(k['e']), int(k['d'], 16)), problem='')
        return SIGN_STATE['key']
def hub_new_signing_key(req):
    """runner tool new_signing_key: make a NEW key on purpose (the old one is lost). The old file is kept in Keys\\old."""
    if str((req or {}).get('confirm') or '').lower() != 'yes':
        return {'ok': False, 'error': 'This makes a new signing key: every Neuron and phone must be paired again afterwards. Send "confirm": "yes" to go ahead.'}
    with SIGN_LOCK:
        if os.path.isfile(HUB_KEY_FILE):
            od = J(KEY_DIR, 'old'); os.makedirs(od, exist_ok=True)
            os.replace(HUB_KEY_FILE, J(od, 'hub-sign-key.%s.json' % time.strftime('%Y%m%d-%H%M%S')))
        CFG.pop('node_sign_key', None); save_json(CFG_FILE, CFG)
        hp = J(NEURON_SRC, 'hub_pub.json')
        if os.path.isfile(hp): od = J(KEY_DIR, 'old'); os.makedirs(od, exist_ok=True); shutil.copyfile(hp, J(od, 'hub_pub.%s.json' % time.strftime('%Y%m%d-%H%M%S'))); os.remove(hp)
        k = _keygen(); _key_write(k); SIGN_STATE.update(key=None, problem='')
    sign_pub_publish()
    plog('signed commands: NEW signing key made on request; every Neuron and phone must be paired again')
    return {'ok': True, 'message': 'New key in %s, new public key published. Re-pair every Neuron (Fix-Neuron-Key.bat on each PC, or its pairing code) '
                                   'and every phone. Back up C:\\LocalAI\\Keys to a USB stick now.' % HUB_KEY_FILE, 'id': sign_pub()['id']}
ext_runner_tool('new_signing_key', hub_new_signing_key)
_selftest_run_before_keys = selftest_run
def selftest_run(deep=True):
    """audit A3/A4: the self-test also says whether settings came back from a crash and whether the signing key is fine"""
    r = _selftest_run_before_keys(deep)
    notes, ok = [], True
    if CFG_RESTORED: notes.append('panel-config.json was damaged at start and was restored from the backup of %s (later changes lost)' % CFG_RESTORED)
    if CFG_LOST: notes.append('panel-config.json was damaged at start and NO good backup existed: running on defaults'); ok = False
    try: notes.append('signing key %s in Keys\hub-sign-key.json matches what the Neurons have' % sign_pub()['id'])
    except Exception as e: notes.append(str(e)[:300]); ok = False
    ST['results'].append({'name': 'Settings and signing key', 'ok': ok and not CFG_LOST, 'text': '; '.join(notes)})
    return r
def sign_bytes(data):
    n, e, d = sign_key(); kl = (n.bit_length() + 7) // 8
    t = _DIGEST_SHA256 + hashlib.sha256(data).digest()
    em = b'\x00\x01' + b'\xff' * (kl - len(t) - 3) + b'\x00' + t
    return base64.b64encode(pow(int.from_bytes(em, 'big'), d, n).to_bytes(kl, 'big')).decode()
def sign_check(data, sig):
    """the same check the PCs make (used by the self-test)"""
    n, e, _ = sign_key(); kl = (n.bit_length() + 7) // 8
    s = int.from_bytes(base64.b64decode(sig), 'big')
    t = _DIGEST_SHA256 + hashlib.sha256(data).digest()
    return s < n and pow(s, e, n).to_bytes(kl, 'big') == b'\x00\x01' + b'\xff' * (kl - len(t) - 3) + b'\x00' + t
def sign_pub():
    n, e, _ = sign_key(); nb = n.to_bytes((n.bit_length() + 7) // 8, 'big')
    return {'v': 1, 'alg': 'RSA-2048 PKCS1 v1.5 SHA-256', 'n': base64.b64encode(nb).decode(), 'e': e, 'id': hashlib.sha256(nb).hexdigest()[:16]}
def _text_write(f, text):
    """these files ship to every Neuron: temp + fsync + rename, so a crash can't leave a half-written one in the live package"""
    tmp = '%s.%d.tmp' % (f, os.getpid())
    with open(tmp, 'w', encoding='utf-8') as fh: fh.write(text); fh.flush(); os.fsync(fh.fileno())
    os.replace(tmp, f)
def sign_pub_publish():
    """writes the public key into the Neuron package folder (every PC gets it with its next update)"""
    try:
        pub = json.dumps(sign_pub(), indent=1); f = J(NEURON_SRC, 'hub_pub.json')
        old = open(f, encoding='utf-8').read() if os.path.isfile(f) else ''
        if old != pub:
            _text_write(f, pub)
            plog('signed commands: public key %s written to %s' % (json.loads(pub)['id'], f))
        hj = J(NEURON_SRC, 'hub.json')                 # E4: every Neuron updated from this hub learns its name (no name in the code)
        want = json.dumps({'names': hub_json_names(), 'port': NODE_PORT, 'code': pair_code()}, indent=1)
        if (open(hj, encoding='utf-8').read() if os.path.isfile(hj) else '') != want:
            _text_write(hj, want)
    except Exception as e: plog('signed commands: could not write the public key: %r' % e)
def hub_json_names():
    """Nov 25: the names a Neuron tries, in order: this PC's name (home network), then its Tailscale address and MagicDNS name,
    so a Neuron off-site (on the same Tailscale account) finds the hub too. Neurons before 2.11 read the first 4."""
    out = [(socket.gethostname() or '').lower()]
    try:
        ts = ts_status()                                  # 89w_walk.py; empty when Tailscale is not installed or not signed in
        for x in (ts.get('ip') or '', ts.get('dns') or ''):
            x = str(x).strip().rstrip('.').lower()
            if x and x not in out and re.match(r'^[a-z0-9.-]{1,120}$', x): out.append(x)
    except Exception: pass
    return [x for x in out if x][:6]
def pair_code():
    """E4: six digits from the hub's public key. A new Neuron shows the same code on its own screen; the owner accepts it only if they match."""
    try: n = base64.b64decode(sign_pub()['n'])
    except Exception: return ''
    v = int.from_bytes(hashlib.sha256(b'local-brain-pair:' + n).digest()[:8], 'big') % 1000000
    return '%03d %03d' % (v // 1000, v % 1000)
def signed(obj):
    body = json.dumps(obj, separators=(',', ':'), sort_keys=True)
    return {'body': body, 'sig': sign_bytes(body.encode('utf-8'))}
def _cid(p): return '%s%d' % (p, int(time.time() * 1000) % 10 ** 11)
def node_find(who):
    w = str(who or '').strip().lower()
    with NODE_LOCK:
        for nid, live in NODES.items():
            b = live.get('beat') or {}
            if w and w in (nid.lower(), str(b.get('name') or '').lower(), node_label(nid).lower()): return nid, live
        names = ', '.join('%s (%s)' % (node_label(n), (l.get('beat') or {}).get('name', '')) for n, l in NODES.items())
    raise RuntimeError('No Neuron called "%s". Known: %s' % (who, names or 'none'))
def node_run(who, script, timeout=120, wait=150):
    """a signed PowerShell script for one Neuron (runs as that PC's normal user). Waits up to `wait` s for the output."""
    script = str(script or '')
    if not script.strip(): raise RuntimeError('No script given.')
    if len(script) > 20000: raise RuntimeError('The script is too long (20,000 characters at most).')
    nid, live = node_find(who)
    if not node_online(live): raise RuntimeError('%s is offline.' % node_label(nid))
    b = live['beat']
    if ver_tuple(b.get('neuron')) < (1, 9): raise RuntimeError('%s runs Neuron %s; signed commands need 1.9 (it updates itself when idle).' % (node_label(nid), b.get('neuron')))
    with NODE_LOCK:
        if not nodes_saved().get(nid, {}).get('approved'): raise RuntimeError('%s is not accepted on the Neurons page.' % node_label(nid))
    cid = _cid('r'); timeout = max(5, min(3600, int(timeout or 120)))
    cmd = signed({'k': 'run', 'cid': cid, 'node': str(b.get('id') or nid), 'exp': int(time.time()) + 900, 'script': script, 'timeout': timeout})
    with NODE_LOCK: NODE_CMDS.setdefault(nid, []).append({'cmd': cid, 'action': 'run_ps', 'args': {'signed': cmd}})
    plog('signed command %s -> %s: PowerShell, %d characters, up to %d s' % (cid, node_label(nid), len(script), timeout))
    t0, wait = time.time(), max(5, min(3700, int(wait or timeout + 30)))
    while time.time() - t0 < wait:
        r = NODE_RUN_RESULTS.pop(cid, None)
        if r: return dict(r, cid=cid, node=node_label(nid))
        time.sleep(1)
    return {'cid': cid, 'node': node_label(nid), 'ok': False, 'pending': True, 'note': 'No answer after %d s. It may still be running; the output arrives later in the panel log.' % wait}
def admin_pc(who):
    w = str(who or '').strip()
    if w.lower() in ('dell', 'this', 'hub', 'local', 'local-brain'): return (socket.gethostname() or '').upper()
    if w.upper() in ADMIN_STATUS: return w.upper()
    try: return str((node_find(w)[1].get('beat') or {}).get('name') or w).upper()
    except RuntimeError: return w.upper()
def node_admin(who, action, args=None, wait=60):
    """one allow-listed admin action on a PC's admin helper (runs as SYSTEM there)"""
    pc = admin_pc(who)
    if action not in ADMIN_ACTIONS: raise RuntimeError('Not an admin action: %s. Allowed: %s.' % (action, ', '.join(ADMIN_ACTIONS)))
    st = ADMIN_STATUS.get(pc)
    if not st or time.time() - st['t'] > 60:
        raise RuntimeError(_sn('The admin helper on %s has not checked in%s. Install it there: double-click Install-AdminHelper.bat in C:\\Neuron (on ⟨THEHUB⟩: C:\\LocalAI\\Neuron\\Neuron).') % (pc, ' for %d s' % (time.time() - st['t']) if st else ''))
    cid = _cid('a')
    cmd = signed({'k': 'admin', 'cid': cid, 'node': pc, 'exp': int(time.time()) + 600, 'action': action, 'args': args if isinstance(args, dict) else {}})
    ADMIN_ISSUED[cid] = pc
    while len(ADMIN_ISSUED) > 500: ADMIN_ISSUED.pop(next(iter(ADMIN_ISSUED)))
    ADMIN_CMDS.setdefault(pc, []).append(cmd)
    plog('admin action %s -> %s: %s %s' % (cid, pc, action, json.dumps(args or {})[:200]))
    t0, wait = time.time(), max(5, min(600, int(wait or 60)))
    while time.time() - t0 < wait:
        r = ADMIN_RESULTS.pop(cid, None)
        if r: return dict(r, cid=cid, pc=pc)
        time.sleep(0.5)
    return {'cid': cid, 'pc': pc, 'ok': False, 'pending': True, 'note': 'No answer after %d s.' % wait}
def admin_poll(ip, pc):
    pc = str(pc or '').strip().upper()
    if not re.match(r'^[A-Z0-9_.-]{1,40}$', pc): raise ValueError('bad name')
    with NODE_LOCK:     # a PC that also runs Neuron must ask from the address its Neuron uses (or this PC itself)
        known = [l.get('ip') for l in NODES.values() if str((l.get('beat') or {}).get('name') or '').upper() == pc]
    me = (socket.gethostname() or '').upper()
    if pc == me and ip not in ('127.0.0.1', '::1') and ip not in hub_addresses(): raise PermissionError('wrong address')
    if pc != me and known and ip not in known: raise PermissionError('wrong address')
    if pc != me and not known: admin_pin_check(pc, ip)        # audit A18: a PC without a Neuron is held to its first address
    st = ADMIN_STATUS.setdefault(pc, {'t': 0, 'ip': ip, 'status': {}})
    if not st['t']: plog('admin helper: %s checked in from %s' % (pc, ip))
    st.update(t=time.time(), ip=ip)
    cmds = ADMIN_CMDS.pop(pc, [])
    return {'ok': True, 'hub': me, 'cmds': cmds[:10], 'actions': list(ADMIN_ACTIONS)}
def admin_report(ip, b):
    pc = str(b.get('node') or '').strip().upper()
    st = ADMIN_STATUS.get(pc)
    if not st or st.get('ip') != ip: raise PermissionError('ask first')
    st.update(t=time.time())
    if isinstance(b.get('status'), dict): st['status'] = b['status']
    for x in (b.get('results') or [])[:10]:
        if not isinstance(x, dict): continue
        cid = _s(x.get('cid'), 20)
        if ADMIN_ISSUED.get(cid) != pc:     # audit A18: only results for commands sent to THIS PC (no fake "power limit restored")
            plog('admin helper %s: result for %s refused (that command was not sent to %s)' % (pc, cid, pc)); continue
        ADMIN_ISSUED.pop(cid, None)
        r = {'ok': bool(x.get('ok')), 'note': _s(x.get('note'), 600), 'data': x.get('data') if isinstance(x.get('data'), (dict, list)) else None, 'at': now()}
        ADMIN_RESULTS[cid] = r
        plog('admin helper %s: %s %s %s' % (pc, cid, 'ok' if r['ok'] else 'FAILED', r['note'][:160]))
    while len(ADMIN_RESULTS) > 100: ADMIN_RESULTS.pop(next(iter(ADMIN_RESULTS)))
    return {'ok': True}
def admin_pin_check(pc, ip):
    """audit A18: the first address an admin helper checks in from is kept for that PC; another address is refused until
    the PC has been quiet for a day (a new DHCP address) - so a LAN device can't pose as a PC that has no Neuron."""
    with NODE_LOCK:
        pins = load_json(ADMIN_PIN_FILE, {})
        p = pins.get(pc) if isinstance(pins.get(pc), dict) else None
        if p and p.get('ip') != ip:
            if time.time() - float(p.get('seen') or 0) < ADMIN_PIN_QUIET_S:
                plog('admin helper: %s asked from %s but its address is %s - refused (wait a day of quiet, or delete its line in Panel\\admin-helpers.json)' % (pc, ip, p.get('ip')))
                raise PermissionError('wrong address')
            plog('admin helper: %s moved from %s to %s after a quiet day' % (pc, p.get('ip'), ip))
        if not p or p.get('ip') != ip or time.time() - float(p.get('seen') or 0) > 600:
            pins[pc] = {'ip': ip, 'seen': time.time()}
            save_json(ADMIN_PIN_FILE, pins)
def admin_state():
    return {pc: {'seen_s': round(time.time() - st['t']) if st['t'] else None, 'ip': st.get('ip'), 'status': st.get('status') or {}} for pc, st in ADMIN_STATUS.items()}


# ----------------------------------------------------------------------------- power sweep (v29x)
# Measures how much power each card really needs. One card at a time; the others keep working. For each power limit
# (through that PC's admin helper) the card draws the same short test picture (fixed prompt and seed, fewer steps than a
# real picture). Logged per step: time, average and peak watts (amps at 120 V), Wh, temperature. Afterwards the card's old
# limit is put back (the admin helper also does that by itself after 30 minutes, or if this PC goes quiet). Results:
# Panel\power-sweep.json; the recommendation is the lowest limit within SWEEP_KEEP of the fastest time.
SWEEP_FILE = J(PANEL_DIR, 'power-sweep.json')
SWEEP = {'running': False, 'card': '', 'log': [], 'started': '', 'error': '', 'stop': False}
SWEEP_KEEP = 0.04
SWEEP_PROMPT = 'a ceramic coffee mug with a painted fox on it, on a wooden table, soft studio light, product photo, sharp focus'
SWEEP_CARDS = {
    'P40':  {'pc': 'dell', 'gpu': role_label('pictures'), 'pcts': [100, 90, 80, 70, 60], 'steps': 6, 'node': None},     # 'P40' = the hub's pictures card (E2)
}
for _h, _p in (site('pcs', {}) or {}).items():             # E1: the Neurons' cards to sweep come from site.json (pcs.<name>.power_sweep)
    if isinstance(_p, dict) and isinstance(_p.get('power_sweep'), dict):
        SWEEP_CARDS[_p['power_sweep'].get('id') or _h] = dict({'pc': _h.upper(), 'gpu': '', 'pcts': [100], 'steps': 10, 'node': _p.get('nick') or _h}, **_p['power_sweep'])
def sweep_seed(tag): return 100000 + int(hashlib.sha256(('%s-%f' % (tag, time.time())).encode()).hexdigest()[:6], 16)
def sweep_say(m):
    SWEEP['log'].append('%s  %s' % (time.strftime('%H:%M:%S'), m)); del SWEEP['log'][:-300]
    plog('Power sweep: ' + m)
def sweep_wf(steps, prefix, seed=424242):
    with open(J(QUEUE, 'wf_picture.json'), encoding='utf-8-sig') as f: wf = json.load(f)
    wf = {k: v for k, v in wf.items() if k in ('1', '2', '3', '4', '5', '6', '7', '8', '9', '10')}
    wf['5']['inputs']['text'] = SWEEP_PROMPT; wf['6']['inputs']['text'] = 'blurry, text, watermark'
    wf['8']['inputs']['seed'] = int(seed); wf['8']['inputs']['steps'] = int(steps)      # a new seed every run: ComfyUI reuses the result of an identical prompt
    wf['10']['inputs']['filename_prefix'] = prefix
    return wf
def sweep_energy(samples, secs):
    """samples: [(t, watts, temp)] -> avg W, peak W, Wh, max temp"""
    if not samples: return None, None, None, None
    ws = [s[1] for s in samples]; avg = sum(ws) / len(ws)
    temps = [s[2] for s in samples if isinstance(s[2], (int, float))]
    return round(avg, 1), round(max(ws), 1), round(avg * secs / 3600, 3), (max(temps) if temps else None)
def sweep_local_once(steps, tag):
    """one test picture on this PC's ComfyUI (the P40). Time = ComfyUI's own run time, so a queued job ahead of it does not count."""
    pid = http_json(COMFY + '/prompt', {'prompt': sweep_wf(steps, 'bench/%s' % tag, sweep_seed(tag)), 'client_id': CLIENT_ID}, timeout=30)['prompt_id']
    samples, t0, started = [], time.time(), None
    while time.time() - t0 < 40 * 60:
        time.sleep(2)
        if SWEEP['stop']: raise RuntimeError('stopped')
        cq = comfy_queue() or {}
        if pid in (cq.get('running_ids') or []):
            if started is None: started = time.time()
            with LOCK: g = gpu_role('pictures')
            if g and isinstance(g.get('watts'), (int, float)): samples.append((time.time(), float(g['watts']), g.get('temp')))
        try: h = (http_json(COMFY + '/history/' + pid, timeout=6) or {}).get(pid)
        except Exception: h = None
        if not h: continue
        st = h.get('status') or {}
        if st.get('status_str') == 'error': raise RuntimeError('ComfyUI could not draw the test picture')
        if st.get('completed') or st.get('status_str') == 'success':
            ts = {m[0]: m[1].get('timestamp') for m in st.get('messages') or [] if isinstance(m, list) and len(m) > 1 and isinstance(m[1], dict)}
            secs = (ts['execution_success'] - ts['execution_start']) / 1000.0 if ts.get('execution_success') and ts.get('execution_start') else time.time() - (started or t0)
            if secs < 5: raise RuntimeError('ComfyUI answered in %.1f s: it reused an old result, so this step measured nothing' % secs)
            return round(secs, 1), samples
    raise RuntimeError('no test picture after 40 minutes')
def sweep_node_once(nid, steps, tag):
    """one test picture on a Neuron (through its own ComfyUI, like a queue picture). Watts come from its heartbeats."""
    jid = 'bench-%s-%d' % (tag, int(time.time() * 1000) % 10 ** 9)
    os.makedirs(J(PANEL_DIR, 'output'), exist_ok=True)
    ev = threading.Event(); out = J(PANEL_DIR, 'output', 'bench_%s.png' % tag)
    with PIC_LOCK:
        if nid in PIC_NODE: raise RuntimeError('the node is busy')
        EDIT_WAIT[jid] = {'nid': nid, 'out': out, 'ev': ev, 'err': '', 'secs': None}
        PIC_NODE[nid] = {'job': jid, 'name': 'power test', 'node': node_label(nid), 'at': time.time(), 'edit': True}
    try:
        node_cmd(nid, 'draw_picture', {'job': jid, 'name': 'bench_' + re.sub(r'[^\w-]', '', tag)[:40], 'workflow': sweep_wf(steps, 'neuron/bench_%s' % tag, sweep_seed(tag))})
        samples, seen, t0 = [], set(), time.time()
        while not ev.wait(2):
            if SWEEP['stop']: raise RuntimeError('stopped')
            if time.time() - t0 > 30 * 60: raise RuntimeError('no test picture after 30 minutes')
            live = NODES.get(nid) or {}
            if not node_online(live) and time.time() - live.get('t', 0) > 120: raise RuntimeError('the node went offline')
            b = live.get('beat') or {}
            if (b.get('pic') or {}).get('step') == 'drawing' and live.get('t') not in seen:
                seen.add(live.get('t'))
                g = ((b.get('hw') or {}).get('gpus') or [{}])[0]
                if isinstance(g.get('watts'), (int, float)): samples.append((live.get('t'), float(g['watts']), g.get('temp')))
        w = EDIT_WAIT.get(jid) or {}
        if w.get('err'): raise RuntimeError(w['err'])
        secs = round(w.get('secs') or (time.time() - t0), 1)
        if not samples or secs < 5: raise RuntimeError('the node answered in %.0f s with no drawing seen: it reused an old result, so this step measured nothing' % secs)
        return secs, samples
    finally:
        with PIC_LOCK:
            EDIT_WAIT.pop(jid, None); PIC_NODE.pop(nid, None)
        PIC_LAST[nid] = time.time()
def sweep_card(name):
    c = SWEEP_CARDS[name]; pc = admin_pc(c['pc']); SWEEP['card'] = name
    rec = {'card': name, 'pc': pc, 'at': now(), 'steps': c['steps'], 'rows': [], 'note': ''}
    st = ADMIN_STATUS.get(pc)
    if not st or time.time() - st['t'] > 60: rec['note'] = 'admin helper not checked in'; sweep_say('%s skipped: %s' % (name, rec['note'])); return rec
    g = next((x for x in (st.get('status') or {}).get('gpus') or [] if c['gpu'] in str(x.get('name'))), None)
    if not g: rec['note'] = 'GPU not found'; sweep_say('%s skipped: %s' % (name, rec['note'])); return rec
    rec.update(gpu=g.get('name'), default_w=g.get('default_w'), baseline_w=g.get('limit_w'), min_w=g.get('min_w'), max_w=g.get('max_w'))
    if g.get('limit_w') is None or not g.get('default_w'):
        rec['note'] = 'this card\'s power limit cannot be changed (laptop GPU?)'; sweep_say('%s skipped: %s' % (name, rec['note'])); return rec
    floor = int(math.ceil(100.0 * float(g.get('min_w') or 0) / float(g['default_w'])))
    pcts = sorted({max(p, floor) for p in c['pcts']}, reverse=True)
    local = not c.get('node'); nid = None
    # wait (up to 30 min) until the card has no real work, so the test never interrupts a job
    t0 = time.time(); said = 0
    while True:
        if SWEEP['stop']: rec['note'] = 'stopped'; return rec
        if local:       # the P40 is free when ComfyUI has nothing running or queued (the job list itself may hold jobs that never touch it)
            cq = comfy_queue()
            busy = 'ComfyUI is not answering' if cq is None and port_open(8188) else \
                   ('ComfyUI has %d running, %d queued' % (cq['running'], cq['pending']) if cq and (cq['running'] or cq['pending']) else '')
        else:
            nid = node_find(c['node'])[0]; b = (NODES.get(nid) or {}).get('beat') or {}
            busy = 'drawing %s' % ((b.get('pic') or {}).get('name') or (PIC_NODE.get(nid) or {}).get('name') or 'a picture') if nid in PIC_NODE or (b.get('pic') or {}).get('job') \
                else ('offline' if not node_online(NODES.get(nid)) else '')
        if not busy: break
        if time.time() - said > 120: said = time.time(); sweep_say('%s: waiting for the card to be free (%s)' % (name, busy))
        if time.time() - t0 > 30 * 60: rec['note'] = 'the card stayed busy with real work for 30 min'; sweep_say('%s skipped: %s' % (name, rec['note'])); return rec
        time.sleep(20)
    sweep_say('%s: testing %s at %s%% (normal %s W, was %s W, floor %s W); %d-step test picture' % (name, g.get('name'), '/'.join(map(str, pcts)), g['default_w'], g['limit_w'], g.get('min_w'), c['steps']))
    if local:
        GPU['hold'] = True; need_p40(_sn('power test on the ⟨PIC⟩'))
        if not port_open(8188): svc_start('comfy')
        for _ in range(90):
            if port_open(8188): break
            time.sleep(2)
    once = (lambda tag: sweep_local_once(c['steps'], tag)) if local else (lambda tag: sweep_node_once(nid, c['steps'], tag))
    try:
        secs, _ = once('%s_warmup' % name); sweep_say('%s: warm-up done (%.0f s, model loaded)' % (name, secs))
        for p in pcts:
            if SWEEP['stop']: break
            r = node_admin(pc, 'pl_set', {'gpu': c['gpu'], 'pct': p, 'hold_min': 30}, 60)
            if not r.get('ok'): raise RuntimeError('admin helper: %s' % r.get('note'))
            time.sleep(4)
            secs, samples = once('%s_%d' % (name, p))
            avg, peak, wh, tmax = sweep_energy(samples, secs)
            row = {'pct': p, 'limit_w': round(float(g['default_w']) * p / 100), 'secs': secs, 'avg_w': avg, 'peak_w': peak, 'avg_a': round(avg / 120, 2) if avg else None,
                   'wh': wh, 'max_temp': tmax, 'samples': len(samples)}
            rec['rows'].append(row)
            sweep_say('%s at %d%% (%d W): %.0f s, avg %s W (%s A), peak %s W, %s Wh, %s C' % (name, p, row['limit_w'], secs, avg, row['avg_a'], peak, wh, tmax))
    except Exception as e:
        rec['note'] = 'stopped early: %s' % str(e)[:200]; sweep_say('%s %s' % (name, rec['note']))
    finally:
        for _ in range(3):
            try:
                r = node_admin(pc, 'pl_restore', {'gpu': c['gpu']}, 60)
                if r.get('ok'): sweep_say('%s: limit put back (%s)' % (name, r.get('note', '')[:120])); break
            except Exception as e: sweep_say('%s: could not put the limit back yet: %s' % (name, e))
            time.sleep(10)
        if local: GPU['hold'] = False
    rows = [r for r in rec['rows'] if (r.get('secs') or 0) >= 5]
    if rows:
        best = min(r['secs'] for r in rows)
        ok = [r for r in rows if r['secs'] <= best * (1 + SWEEP_KEEP)]
        pick = min(ok, key=lambda r: r['pct'])
        rec['recommend'] = {'pct': pick['pct'], 'limit_w': pick['limit_w'], 'secs': pick['secs'], 'wh': pick['wh'], 'fastest_secs': best,
                            'saves_pct_energy': round(100 * (1 - pick['wh'] / rows[0]['wh']), 1) if pick.get('wh') and rows[0].get('wh') else None}
        sweep_say('%s: best value %d%% (%d W): within %d%% of the fastest time' % (name, pick['pct'], pick['limit_w'], round(SWEEP_KEEP * 100)))
    return rec
def sweep_run(cards):
    SWEEP.update(running=True, started=now(), error='', stop=False, log=[])
    try:
        for name in cards:
            if SWEEP['stop']: break
            rec = sweep_card(name)
            data = load_json(SWEEP_FILE, {'runs': []})
            data.setdefault('runs', []).append(rec); data['runs'] = data['runs'][-60:]
            save_json(SWEEP_FILE, data)
        sweep_say('finished')
    except Exception as e:
        SWEEP['error'] = str(e)[:300]; sweep_say('error: %s' % e)
    finally:
        SWEEP.update(running=False, card='')
def sweep_latest():
    """the newest finished test per card, for the Token page (v29z)"""
    try: runs = load_json(SWEEP_FILE, {'runs': []}).get('runs', [])
    except NameError: return {}
    out = {}
    for r in runs:
        if any((x.get('secs') or 0) >= 5 for x in r.get('rows') or []) or r.get('note'): out[r.get('card')] = r      # 07:22 run measured cached results (0 s): skipped
    return {'cards': list(out.values()), 'running': SWEEP.get('running'), 'now': SWEEP.get('card'), 'log': SWEEP['log'][-3:]}
def sweep_start(cards=None):
    if SWEEP['running']: raise RuntimeError('A power sweep is already running (%s).' % SWEEP['card'])
    cards = [c for c in (cards or list(SWEEP_CARDS)) if c in SWEEP_CARDS]      # E2: every card that has a sweep entry
    if not cards: raise RuntimeError('No known card. Known: %s.' % ', '.join(SWEEP_CARDS))
    threading.Thread(target=sweep_run, args=(cards,), daemon=True).start()
    return {'started': cards}

# ----------------------------------------------------------------------------- KC TCG card builds on this PC (v29z)
# Cards\pipeline\cards_build.py renders a whole batch from the recipe (info_cards_v5.csv) and the art in Cards\art_inbox
# (newest version of each picture; Cards\art_reject.txt skips a picture). It runs in its own Python (Cards\.venv, made by
# Setup-Cards-Dell.bat), never ComfyUI's. Then the vision checker (GTX 1660) looks at every item card it made and
# REVIEW.md lists what it and the builder flagged. A batch with APPROVED.txt is never written to.
CARDS_DIR = J(ROOT, 'Cards'); CARDS_PY = J(CARDS_DIR, '.venv', 'Scripts', 'python.exe')
CARDS = {'running': False, 'last': '', 'log': []}
CARDS_QUESTION = ('This is a trading card for an item called "%s". Look at the picture and the card. Answer exactly three short lines:\n'
                  'TEXT: ok or bad (bad = any words cut off, overlapping or unreadable)\n'
                  'OBJECT: ok or bad (bad = the main object is cut off, or it does not look like a %s)\n'
                  'FACE: ok or bad (ok = the face is part of the object itself; bad = the face is on a separate animal, person or creature, or there is no face)')
CARDS_CHECKED = ('item', 'tech', 'swap', 'shard')     # v29z6: card kinds whose art gets the picture check (handler = a human, no face rule)
CARDS_STYLE_REF = J(CARDS_DIR, 'TGC', 'batch1_en_v7', 'KC1_003_clippie_EN.png')     # The owner's own art: the house style
CARDS_SONNET_Q = ('You check trading card art for the KC trading card game. Picture 1 is a finished card in the house art style: a 2D anime '
                  'cartoon with clean line art, flat cel shading, a simple cute face and a painted background. Picture 2 is a new item card '
                  'called "%s". Reply ONLY with JSON, no other words: {"style": "ok" or "bad", "face": "ok" or "bad", "object": "ok" or "bad", '
                  '"match": "ok" or "bad", "text": "ok" or "bad", "why": "one short sentence"}. style = bad if picture 2 looks like a 3D render, CGI or a '
                  'photo instead of a 2D anime cartoon like picture 1. face = ok only if a clearly visible face (eyes and mouth big enough to see at '
                  'a glance) is part of the object itself; bad if it is tiny, on a separate animal, person or creature, a sticker or print, or missing. '
                  'object = bad if the picture does not clearly read as %s. match = bad if the card\'s rules text describes the item differently from '
                  'the picture (for example the text says a sheet but the picture shows a bottle). text = bad if any words on the card are cut off, '
                  'overlap or are unreadable.')
def _img_part(path, maxpx=768):
    """a picture for a Claude message, shrunk to save tokens"""
    try:
        import io
        from PIL import Image
        im = Image.open(path).convert('RGB'); im.thumbnail((maxpx, maxpx)); bio = io.BytesIO(); im.save(bio, 'JPEG', quality=85)
        data, mime = bio.getvalue(), 'image/jpeg'
    except Exception:
        with open(path, 'rb') as f: data, mime = f.read(), 'image/png'
    return {'type': 'image_url', 'image_url': {'url': 'data:%s;base64,%s' % (mime, base64.b64encode(data).decode())}}
def sonnet_card_check(path, name):
    """Sonnet (the plan's API credits) compares one card with the owner's own art. -> ({style, face, object, text}, why)"""
    content = ([_img_part(CARDS_STYLE_REF)] if os.path.isfile(CARDS_STYLE_REF) else []) + [_img_part(path), {'type': 'text', 'text': CARDS_SONNET_Q % (name, name.lower())}]
    txt = ''
    for _ in range(2):                       # one retry: an answer can come back empty or cut off
        ans = claude_once([{'role': 'user', 'content': content}], model=CLAUDE_MAIN, max_tokens=2000, timeout=180)
        txt = ans if isinstance(ans, str) else json.dumps(ans)
        m = re.search(r'\{.*\}', txt, re.S)
        if m:
            try: j = json.loads(m.group(0)); break
            except ValueError: pass
    else: raise RuntimeError('Sonnet gave no verdict: ' + txt[:120])
    return {k: 'bad' if str(j.get(k, '')).strip().lower() == 'bad' else 'ok' for k in ('style', 'face', 'object', 'match', 'text')}, str(j.get('why') or '')[:200]
def cards_review(out_dir, review, say):
    lines, bad = [], 0
    for c in review.get('cards', []):
        f = J(out_dir, c.get('file') or '')
        verdict = ''
        if c.get('file') and c.get('kind') in CARDS_CHECKED and os.path.isfile(f) and CFG.get('card_checker', 'sonnet') == 'sonnet':
            try:                                    # v29z2: Sonnet is the quality checker (the owner's choice); the vision checker is the fallback
                got, why = sonnet_card_check(f, c['name'])
                verdict = 'Sonnet: ' + ' '.join('%s %s' % (k, v) for k, v in got.items()) + (' (%s)' % why if why and 'bad' in got.values() else '')
                c['check'], c['check_why'] = got, why
                for k, v in got.items():
                    if v == 'bad': c.setdefault('flags', []).append('SONNET: %s (%s)' % (k, why))
            except Exception as e: verdict = 'Sonnet check failed (%s)' % str(e)[:100]
        elif c.get('file') and c.get('kind') in CARDS_CHECKED and os.path.isfile(f):
            try:
                ans = vision_ask(f, CARDS_QUESTION % (c['name'], c['name'].lower()), 120)['answer']      # v29z2: vision_ask returns a dict
                got = {k: ('bad' if re.search(r'%s\s*:\s*bad' % k, ans, re.I) else 'ok' if re.search(r'%s\s*:\s*ok' % k, ans, re.I) else '?') for k in ('TEXT', 'OBJECT', 'FACE')}
                verdict = ' '.join('%s %s' % (k.lower(), v) for k, v in got.items())
                c['vision'] = got
                for k, v in got.items():
                    if v == 'bad': c.setdefault('flags', []).append('VISION: %s looks wrong' % k.lower())
            except Exception as e: verdict = 'vision checker unavailable (%s)' % str(e)[:80]
        if c.get('flags'): bad += 1
        lines.append('| %s | %s | %s | %s |' % (c.get('name'), c.get('art', ''), verdict or '-', '; '.join(c.get('flags') or []) or 'ok'))
    md = ['# %s review' % review.get('batch'), '', 'Built %s from %s. %d card(s) flagged. Nothing here is final until you add APPROVED.txt to this folder.' % (review.get('built'), review.get('recipe'), bad), '',
          'To use the other version of a picture next time, put its file name (for example card_leash.png) on a line in Cards\\art_reject.txt and build again.', '',
          '| Card | Picture used | Checker | Flags |', '|---|---|---|---|'] + lines
    if review.get('copied'): md += ['', 'Copied unchanged from the last batch: ' + ', '.join(review['copied'])]
    with open(J(out_dir, 'REVIEW.md'), 'w', encoding='utf-8') as fh: fh.write('\n'.join(md) + '\n')
    save_json(J(out_dir, 'review.json'), review)
    return bad
def cards_build(batch, src='', only=(), check=True, recipe=''):
    if recipe and not re.match(r'^[\w.-]{3,60}\.csv$', str(recipe)): raise RuntimeError('Bad recipe name (a .csv in Cards\\pipeline).')
    if not re.match(r'^[\w.-]{3,60}$', str(batch or '')): raise RuntimeError('Give a batch name like batch1_en_v8.')
    if src and not re.match(r'^[\w.-]{3,60}$', str(src)): raise RuntimeError('Bad source batch name.')
    if not os.path.isfile(CARDS_PY): raise RuntimeError('The card builder\'s Python is missing: run C:\\LocalAI\\Setup-Cards-Dell.bat once.')
    if CARDS['running']: raise RuntimeError('A card build is already running.')
    out_dir = J(CARDS_DIR, 'TGC', batch)
    if os.path.isfile(J(out_dir, 'APPROVED.txt')): raise RuntimeError('%s is approved; use a new batch name.' % batch)
    CARDS.update(running=True, log=[])
    say = lambda m: (CARDS['log'].append(m), plog('Cards: ' + m))
    try:
        args = [CARDS_PY, J(CARDS_DIR, 'pipeline', 'cards_build.py'), '--batch', batch] + (['--from', src] if src else []) + (['--recipe', recipe] if recipe else []) + (['--only'] + list(only) if only else [])
        r = subprocess.run(args, cwd=J(CARDS_DIR, 'pipeline'), capture_output=True, text=True, timeout=1800, creationflags=0x08000000 if WIN else 0, encoding='utf-8', errors='replace')
        out = (r.stdout or '') + (r.stderr or '')
        if r.returncode != 0: raise RuntimeError('the builder stopped: ' + out.strip()[-600:])
        say(out.strip().splitlines()[-1] if out.strip() else 'built')
        review = load_json(J(out_dir, 'review.json'), {})
        bad = cards_review(out_dir, review, say) if check else review.get('flagged', 0)
        CARDS['last'] = '%s: %s, %d flagged' % (time.strftime('%H:%M'), batch, bad)
        say('%s ready for review: %d card(s) flagged (REVIEW.md)' % (batch, bad))
        return {'batch': batch, 'folder': out_dir, 'flagged': bad, 'builder': out.strip()[-1500:]}
    finally: CARDS['running'] = False

# ============================================================================= v30: the card maker (Cards page)
# The owner fills in a form per card type (built from Cards\pipeline\card_types.json); kc_auto.py works out the stats from
# the rules and checks them; the AI only writes attack names and one short line; the picture is drawn by the queue on
# the 5060 and MSI; the card is built into Cards\TGC\maker and checked (Sonnet for object cards). Records live in
# Cards\pipeline\made_cards.json. Design: Fable, Handoff\OPUS-WORKORDER-cardmaker.md.
MAKER_DIR = J(CARDS_DIR, 'TGC', 'maker'); MAKER_FILE = J(CARDS_DIR, 'pipeline', 'made_cards.json')
MAKER_LOCK = threading.Lock(); MAKER = {'error': ''}
MAKER_WAIT_MIN = 90                                   # a picture that has not arrived after this long fails the card
def _kc():
    p = J(CARDS_DIR, 'pipeline')
    if p not in sys.path: sys.path.insert(0, p)
    try:
        import kc_auto, importlib
        f = J(p, 'kc_auto.py')                                   # v30e: edits to kc_auto.py (stats, prompts) apply without a restart
        if os.path.getmtime(f) != MAKER.get('kc_mtime'):
            if MAKER.get('kc_mtime'): importlib.reload(kc_auto)
            MAKER['kc_mtime'] = os.path.getmtime(f)
        return kc_auto
    except Exception as e:
        raise RuntimeError('The card maker files are missing in Cards\\pipeline (kc_auto.py, card_types.json): %s' % e)
# Nov 20 (Claude): made_cards.json was wiped to an 18-byte empty list three times. Cause: load_json() turns ANY read error into
# {'cards': []} and maker_loop() saved the list back every 20 s, changed or not - so a moment where the file was busy or
# half-written by another program (an edit from the KC chat) became an empty list on disk. Now:
#  - a read is retried for ~5 s; if it still fails it RAISES (MakerLoadError) - nothing is saved, the Cards page shows the error
#    and the cards from the newest good backup (read-only); the unreadable file is left alone (a copy goes to pipeline\Old)
#  - a save never puts fewer cards over more (except a "remove", which says so), never writes over a file it can't read,
#    goes to a temp file first and is then renamed over the real one; a timed backup (every 5 min of saving) is kept
#    (pipeline\Old\made_cards.auto-<time>.json, newest 10)
#  - a missing file (deleted) is restored from the newest good backup
#  - maker_loop saves only when something changed
#  - runner tool {"tool":"cards_selftest"} runs the checks on a scratch copy (also run once at every panel start)
# Nov 25 (Claude): every panel start logged "refused to save 0 cards over the 164 in made_cards.json", "refused to save 161 over
# the 163" and "made_cards.json was missing - restored 164 cards" - it looked like the start-up wiped the list. It did not: those
# were the self-test's own checks (3, 4 and 6 below) on its scratch copy in pipeline\_selftest, which is also named
# made_cards.json, so the lines were word-for-word the same as a real event (the real file was not written since Nov 20).
# Now messages about any file other than the real list say "Cards self-test (scratch copy)", the self-test says when it
# starts, and a 7th check makes sure the real made_cards.json was not emptied, shrunk or removed while it ran.
class MakerLoadError(RuntimeError): pass
MAKER_KEEP = 10
MAKER_BK_EVERY = 300                                  # seconds between timed backups (a shrinking save always backs up first)


def _maker_old(path): return J(os.path.dirname(path), 'Old')


def _maker_log(path, msg):
    """plog a card-list message; one about a scratch copy (the self-test) says so, so it can't be read as the real list"""
    if os.path.normcase(os.path.abspath(path)) == os.path.normcase(os.path.abspath(MAKER_FILE)): plog('Cards: ' + msg)
    else: plog('Cards self-test (scratch copy, the real list is not touched): ' + msg)


def _maker_read(path):
    last = None
    for i in range(8):
        try:
            with open(path, encoding='utf-8-sig') as f: txt = f.read()
            d = json.loads(txt)
            if not isinstance(d, dict) or not isinstance(d.get('cards'), list): raise ValueError('it has no "cards" list')
            return d
        except FileNotFoundError: raise
        except (OSError, ValueError) as e: last = e; time.sleep(0.2 * (i + 1))        # busy or half-written: wait and look again
    raise MakerLoadError('%s could not be read (%s)' % (os.path.basename(path), str(last)[:160]))


def _maker_backups(path):
    """good-looking backups, newest first: our own made_cards.auto-*.json and any made_cards*.json someone put in Old"""
    od = _maker_old(path)
    try: fs = [J(od, n) for n in os.listdir(od) if n.startswith('made_cards') and n.endswith('.json') and '.unreadable-' not in n]
    except OSError: return []
    return sorted(fs, key=lambda f: os.path.getmtime(f), reverse=True)


def _maker_best_backup(path):
    for f in _maker_backups(path):
        try:
            d = _maker_read(f)
            if d['cards']: return f, d
        except Exception: continue
    return None, None


def maker_load(path=None):
    path = path or MAKER_FILE
    try:
        d = _maker_read(path)
        if path == MAKER_FILE: MAKER['load_error'] = ''
        return d
    except FileNotFoundError:
        f, d = _maker_best_backup(path)
        if not d: return {'cards': []}                             # a new install: nothing made yet
        os.makedirs(os.path.dirname(path), exist_ok=True); shutil.copyfile(f, path)   # nothing to lose: the file is gone
        _maker_log(path, '%s was missing - restored %d cards from %s' % (os.path.basename(path), len(d['cards']), os.path.basename(f)))
        return d
    except MakerLoadError as e:
        msg = str(e)
        try:
            od = _maker_old(path); os.makedirs(od, exist_ok=True)
            keep = J(od, 'made_cards.unreadable-%s.json' % time.strftime('%Y-%m-%d-%H%M%S'))
            if not any(n.startswith('made_cards.unreadable-%s' % time.strftime('%Y-%m-%d-%H%M')) for n in os.listdir(od)): shutil.copyfile(path, keep)
        except OSError: pass
        if path == MAKER_FILE:
            if MAKER.get('load_error') != msg: plog('Cards: %s - NOT saving anything until it can be read again' % msg)
            MAKER['load_error'] = msg
        raise


def _maker_backup(path, force=False):
    """copy the list into Old (every MAKER_BK_EVERY s, or now if force); keep the newest MAKER_KEEP"""
    if not os.path.isfile(path): return
    if not force and time.time() - MAKER.get('bk_t', 0) < MAKER_BK_EVERY: return
    od = _maker_old(path); os.makedirs(od, exist_ok=True)
    shutil.copyfile(path, J(od, 'made_cards.auto-%s.json' % time.strftime('%Y-%m-%d-%H%M%S')))
    MAKER['bk_t'] = time.time()
    auto = sorted((n for n in os.listdir(od) if n.startswith('made_cards.auto-') and n.endswith('.json')), reverse=True)
    for n in auto[MAKER_KEEP:]:
        try: os.remove(J(od, n))
        except OSError: pass


def maker_save(d, shrink_ok=0, path=None):
    """shrink_ok: how many cards this save is allowed to drop (a "remove" = 1); anything else that has fewer cards is refused"""
    path = path or MAKER_FILE
    if not isinstance(d, dict) or not isinstance(d.get('cards'), list): raise RuntimeError('Cards: refusing to save a list without "cards"')
    n = len(d['cards'])
    try: on = len(_maker_read(path)['cards'])
    except FileNotFoundError: on = 0
    except MakerLoadError as e: raise MakerLoadError('not saving: the file on disk can\'t be read, so it is left as it is (%s)' % e)
    if n < on - int(shrink_ok):
        msg = 'refused to save %d cards over the %d in %s' % (n, on, os.path.basename(path))
        _maker_log(path, msg); raise RuntimeError('Cards: ' + msg)
    if n < on: _maker_backup(path, force=True)                      # keep what a remove takes away
    tmp = '%s.%d-%d.tmp' % (path, os.getpid(), threading.get_ident())
    try:
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(d, f, indent=1); f.flush(); os.fsync(f.fileno())
        for i in range(10):                                        # Windows: a reader holding the file blocks the rename briefly
            try: os.replace(tmp, path); break
            except PermissionError:
                if i == 9: raise
                time.sleep(0.2 * (i + 1))
        _maker_backup(path)                                            # a timed snapshot of what was just saved
    finally:
        if os.path.exists(tmp):
            try: os.remove(tmp)
            except OSError: pass


def maker_selftest():
    r"""the card-list safety checks, on a scratch copy in Cards\pipeline\_selftest (the real file is not touched)"""
    base = J(CARDS_DIR, 'pipeline', '_selftest'); res = []
    if os.path.isdir(base): shutil.rmtree(base, ignore_errors=True)
    os.makedirs(base, exist_ok=True); f = J(base, 'made_cards.json'); bt = MAKER.get('bk_t', 0)
    plog('Cards: list safety self-test starting on a scratch copy (%s); its "refused" / "missing" lines are expected' % base)
    def live():                                                    # the real list's card count (None = no real list)
        try: return len(_maker_read(MAKER_FILE)['cards'])
        except Exception: return None
    live0 = live()
    def ok(name, cond, extra=''): res.append({'test': name, 'ok': bool(cond), 'note': extra})
    try:
        good = {'cards': [{'id': 'T%03d' % i, 'name': 'Test %d' % i, 'state': 'kept'} for i in range(164)]}
        with open(f, 'w', encoding='utf-8') as fh: json.dump(good, fh, indent=1)
        raw = open(f, 'rb').read()
        # 1. a "restart": load, the loop's pass with nothing to change -> nothing written, still 164
        d = maker_load(f); before = json.dumps(d, sort_keys=True)
        if json.dumps(d, sort_keys=True) != before: maker_save(d, path=f)
        ok('restart keeps 164 cards', len(maker_load(f)['cards']) == 164 and open(f, 'rb').read() == raw)
        # 2. a real change is saved through a temp file + rename, and a backup of the old file is kept
        MAKER['bk_t'] = 0; d['cards'][0]['state'] = 'built'; maker_save(d, path=f)
        ok('change saved, 164 cards, backup made', len(maker_load(f)['cards']) == 164 and _maker_backups(f) and not any(n.endswith('.tmp') for n in os.listdir(base)))
        # 3. an empty list over the full one is refused
        try: maker_save({'cards': []}, path=f); ok('empty list refused', False, 'it was saved')
        except RuntimeError: ok('empty list refused', len(maker_load(f)['cards']) == 164)
        # 4. remove one card is allowed (shrink_ok=1), two is not
        d = maker_load(f); d['cards'] = d['cards'][1:]; maker_save(d, shrink_ok=1, path=f)
        d['cards'] = d['cards'][2:]
        try: maker_save(d, shrink_ok=1, path=f); ok('remove 1 ok, 2 refused', False)
        except RuntimeError: ok('remove 1 ok, 2 refused', len(maker_load(f)['cards']) == 163)
        # 5. a corrupt (half-written) file: load raises, a save is refused, the file is not touched
        with open(f, 'w', encoding='utf-8') as fh: fh.write('{"cards": [{"id": "T000", "na')
        raw = open(f, 'rb').read(); t0 = time.time()
        try: maker_load(f); ok('corrupt file: load fails', False, 'it loaded')
        except MakerLoadError: ok('corrupt file: load fails (after %.0f s of retries)' % (time.time() - t0), True)
        try: maker_save({'cards': [{'id': 'X'}]}, path=f); ok('corrupt file: not overwritten', False, 'it was saved')
        except MakerLoadError: ok('corrupt file: not overwritten', open(f, 'rb').read() == raw)
        # 6. a missing file comes back from the newest good backup
        os.remove(f); d = maker_load(f)
        ok('missing file restored from backup', len(d['cards']) >= 163 and os.path.isfile(f), '%d cards' % len(d['cards']))
    except Exception as e: ok('self-test crashed', False, repr(e)[:200])
    finally:
        MAKER['bk_t'] = bt; shutil.rmtree(base, ignore_errors=True)
    l1 = live()                                 # 7. the real list was not emptied, shrunk or removed (a normal save may add)
    ok('real made_cards.json not touched', live0 is None or (l1 is not None and l1 >= live0), '%s -> %s cards' % (live0, l1))
    allok = all(r['ok'] for r in res)
    plog('Cards: list safety self-test %s (%d checks)%s' % ('passed' if allok else 'FAILED', len(res),
         '' if allok else ': ' + '; '.join(r['test'] for r in res if not r['ok'])))
    return {'ok': allok, 'tests': res}


def _maker_selftest_tool(req):
    out = maker_selftest()
    try: out['live_cards'] = len(maker_load()['cards'])
    except Exception as e: out['live_error'] = str(e)
    return out


ext_runner_tool('cards_selftest', _maker_selftest_tool)
FINAL_DIR = J(ROOT, 'Assets', 'KC TCG Cards')        # v30c: kept / approved cards; Asset sync copies this to the Z440 (N:\Generated\KC TCG Cards)
CARD_DIR_OF = {'creature': 'Creature cards', 'item': 'Item cards', 'tech': 'Tech cards', 'field': 'Field cards', 'handler': 'Creature Handler cards',
               'swap': 'Insta-Swap cards', 'rift': 'Rift Energy cards', 'shard': 'Rift Shard cards', 'divider': 'Pack divider cards'}
OLD_LETTER = {'I': 'item', 'R': 'rift', 'F': 'field', 'T': 'tech', 'H': 'handler', 'S': 'swap', 'D': 'shard', 'X': 'divider'}
def card_kind_of_file(fn):
    """which card type a built card file is: the new names ("Item card - Duct Tape.png") or the old KC1_I_001_... ones"""
    for k, d in CARD_DIR_OF.items():
        if fn.startswith(d[:-1] + ' - '): return k                         # "Item card - "
    m = re.match(r'^KC1_([A-Z])_\d{3}_', fn)
    if m: return OLD_LETTER.get(m.group(1), '')
    return 'creature' if re.match(r'^KC1_\d{3}_', fn) else ''
def card_finalize(png, kind, sub=''):
    r"""copy one finished card into Assets\KC TCG Cards\<Type> cards\ (the Asset sync pushes it on to Cortex)"""
    d = J(FINAL_DIR, *([sub] if sub else []), CARD_DIR_OF.get(kind, 'Other cards')); os.makedirs(d, exist_ok=True)
    shutil.copyfile(png, J(d, os.path.basename(png)))
def cards_push_approved():
    r"""a batch you approve (APPROVED.txt in Cards\TGC\<batch>) is copied once, sorted by type, into Assets\KC TCG Cards\<batch>"""
    tgc = J(CARDS_DIR, 'TGC')
    for b in (os.listdir(tgc) if os.path.isdir(tgc) else []):
        bd = J(tgc, b)
        if b == 'maker' or not os.path.isfile(J(bd, 'APPROVED.txt')) or os.path.isfile(J(bd, '.pushed')): continue
        n = 0
        for fn in os.listdir(bd):
            if fn.lower().endswith('.png') and not fn.startswith('_') and card_kind_of_file(fn):
                card_finalize(J(bd, fn), card_kind_of_file(fn), b); n += 1
        open(J(bd, '.pushed'), 'w').write(time.strftime('%Y-%m-%d %H:%M') + ' %d cards\n' % n)
        plog('Cards: approved batch %s - %d cards copied for Cortex' % (b, n))
def _csv_rows(name):
    f = J(CARDS_DIR, 'pipeline', name)
    if not os.path.isfile(f): return []
    import csv
    with open(f, encoding='utf-8-sig') as fh: return [r for r in csv.DictReader(fh) if (r.get('name') or '').strip()]
def maker_creatures():
    """every creature the form can pick as a base / partner: the set's own (cards_v8.csv) and the ones made here"""
    out = {r['id']: r for r in _csv_rows('cards_v8.csv') if (r.get('kind') or 'creature') == 'creature'}
    for c in maker_load()['cards']:
        if c.get('kind') == 'creature' and c.get('row'): out[c['id']] = c['row']
    return out
def maker_ids():
    ids = {r['id'] for r in _csv_rows('cards_v8.csv')} | {r['id'] for r in _csv_rows('info_cards_v5.csv')}
    return ids | {c['id'] for c in maker_load()['cards']}
def maker_types():
    A = _kc(); import kc_rules_v10 as R
    d = A.resolve(sorted(((k, v.get('name', k)) for k, v in maker_creatures().items()), key=lambda x: x[1].lower()))
    d['type_names'] = R.TYPES
    try: concepts = sorted(f[:-4] for f in os.listdir(J(ROOT, 'Queue', 'Concepts')) if f.lower().endswith('.png'))
    except OSError: concepts = []
    for f in d['types'].get('creature', {}).get('fields', []):      # v31c: his concept art can be a card's picture too
        if f.get('key') == 'art_from' and isinstance(f.get('options'), list):
            f['options'] = f['options'] + [['concept:' + c, 'Concept art: ' + c.replace('_', ' ')] for c in concepts]
    return d
def _maker_required(kind, spec, T):
    """required fields and lengths from card_types.json, checked here too (the page checks them as well)"""
    t = T['types'][kind]; p = []
    fields = [f for f in T['common_fields'] if not (t.get('no_picture') and f['key'] == 'desc')] + t['fields']
    for f in fields:
        if f.get('show_if') and not all(str(spec.get(k, '')) in v for k, v in f['show_if'].items()): continue
        v = spec.get(f['key'])
        need = f.get('required') or (f.get('required_if') and all(str(spec.get(k, '')) in w for k, w in f['required_if'].items()))
        if f['key'] == 'desc' and kind == 'creature' and spec.get('variant') in ('corrupted', 'mutation') and spec.get('base'): need = False   # redrawn from the base picture
        if f['key'] == 'desc' and spec.get('art_from'): need = False                     # v31b: reuses another creature's picture
        if need and not (v.strip() if isinstance(v, str) else v): p.append('fill in "%s"' % f['label'])
        mx = t.get('name_max') if f['key'] == 'name' else f.get('max')
        if mx and isinstance(v, str) and len(v) > mx: p.append('"%s" is longer than %d' % (f['label'], mx))
    return p
def maker_row(kind, spec, with_ai):
    """-> dict(row, problems, notes, type_label, tier_label). with_ai: ask the AI for names / opening line (Make only)."""
    A = _kc(); import kc_rules_v10 as R
    T = maker_types()
    if kind not in T['types']: raise RuntimeError('Unknown card type.')
    spec = {k: v for k, v in (spec or {}).items() if not str(k).startswith('_')}
    probs = _maker_required(kind, spec, T); notes = []; desc = (spec.get('desc') or '').strip()
    cr = maker_creatures(); ids = maker_ids()
    if kind == 'creature':
        row, todo = A.auto_creature(spec, cr.get(spec.get('base') or ''), cr.get(spec.get('partner') or ''))
        if todo and with_ai and not probs: notes = A.apply_text(row, todo, maker_ai(A.text_request(row, todo, desc)))
        problems = A.check_creature(row, ids)
        if not with_ai and todo: problems = [x for x in problems if x not in ('missing atk1_name', 'missing atk2_name')]
    else:
        sig = cr.get(spec.get('signature_for') or '') if kind == 'item' else None
        row, todo = A.auto_info(kind, spec, sig)
        if todo and with_ai and not probs: notes = A.apply_info_text(row, todo, maker_ai(A.info_text_request(row, todo, desc)))
        problems = A.check_info(row, ids)
        if not with_ai and 'atk_name' in todo: problems = [x for x in problems if x != 'missing the attack name']
    seen = set(); allp = [x for x in probs + problems if not (x in seen or seen.add(x))]
    return {'row': row, 'problems': allp, 'notes': notes, 'type_label': T['types'][kind]['label'],
            'tier_label': R.TIERS.get(int(row.get('tier') or 0), ('',))[0] if kind == 'creature' else ''}
def maker_ai(question):
    """the local chat model first, Claude (fast) as the backup. kc_auto checks the answer, so a bad one only means fallback names."""
    if not question: return {}
    msgs = [{'role': 'user', 'content': question}]
    for how in ('local', 'claude'):
        try:
            ans = chat_once(msgs, timeout=90, max_tokens=300) if how == 'local' else claude_once(msgs, model=CLAUDE_FAST, max_tokens=300, timeout=60)
            if ans and '{' in str(ans): return ans if isinstance(ans, (str, dict)) else str(ans)
        except Exception as e: plog('Cards: %s writer unavailable (%s)' % (how, str(e)[:80]))
    return {}
def maker_queue_art(c):
    A = _kc()
    desc = (c['spec'].get('desc') or '').strip()
    base = maker_creatures().get(c['spec'].get('base') or '') if c['kind'] == 'creature' else None
    if base:                                  # no Neuron could redraw it from the base picture: describe the base instead
        what = '%s (%s)' % (base.get('name', ''), base.get('name_meaning', '')) if base.get('name_meaning') else base.get('name', '')
        extra = ', in its bigger and stronger Rift form with armoured details and glowing purple rift energy' if c['spec'].get('variant') == 'mutation' else ''
        desc = (what + extra + ('. ' + desc if desc else '')).strip()
    line = A.art_job(c['row'], desc or c['row']['name'], c.get('art_version') or 1)
    with open(J(QUEUE, 'Inbox', 'panel-%s-card-%s.txt' % (time.strftime('%Y%m%d-%H%M%S'), c['id'])), 'w', encoding='ascii', errors='replace', newline='') as f:
        f.write('set = KC_CardArt\r\n%s\r\n' % line)
    c.update(state='art_queued', why='', queued_at=time.time())
def maker_base_art(cid):
    """the picture of a creature the form picked as the base (the set's own art, or a made card's newest picture)"""
    if str(cid or '').startswith('concept:'):                      # v31c: a picture from Queue\Concepts
        f = J(ROOT, 'Queue', 'Concepts', os.path.basename(cid[8:]) + '.png')
        return f if os.path.isfile(f) else ''
    row = maker_creatures().get(cid or '') or {}
    if not row and cid and any(x['id'] == cid for x in maker_load()['cards']): row = {'art_file': 'inbox'}   # v32d: a made item / field card too
    a = (row.get('art_file') or '').strip()
    if a.lower() == 'inbox':
        try: names = os.listdir(J(CARDS_DIR, 'art_inbox'))
        except OSError: names = []
        vers = sorted((int(m.group(1)), n) for n in names for m in [re.match(r'^card_%s_v(\d+)\.png$' % re.escape(cid), n, re.I)] if m)
        for nm in [n for _, n in reversed(vers)] + ['card_%s.png' % cid]:
            if os.path.isfile(J(CARDS_DIR, 'art_inbox', nm)): return J(CARDS_DIR, 'art_inbox', nm)
        return ''
    if not a: return ''
    f = a if os.path.isabs(a) else J(CARDS_DIR, 'pipeline', a)
    return f if os.path.isfile(f) else ''
def maker_start_art(c):
    """v30b: a Corrupted / Mutation creature is redrawn FROM its base creature's picture on a Neuron with Qwen-Image-Edit
    (the owner: "the local AI will look at the normal version and make the adaptations"). Anything else, or no edit-capable
    Neuron, or the edit fails -> the queue draws it from the description. Call with MAKER_LOCK held; saves nothing itself."""
    A = _kc(); var = (c.get('spec') or {}).get('variant') or ''
    prompt = A.edit_prompt(var, (c.get('spec') or {}).get('desc') or '', maker_creatures().get((c.get('spec') or {}).get('base') or '')) if c['kind'] == 'creature' else ''
    ref = maker_base_art((c.get('spec') or {}).get('base')) if prompt else ''
    if prompt and ref and edit_capable():
        v = int(c.get('art_version') or 1)
        out = J(CARDS_DIR, 'art_inbox', 'card_%s%s.png' % (c['id'], '_v%d' % v if v > 1 else ''))
        c.update(state='art_queued', why='', queued_at=time.time(), how='edit')
        threading.Thread(target=_maker_edit, args=(c['id'], prompt, ref, out, 'card_%s_v%d' % (c['id'], v)), kwargs={'strength': A.edit_strength(var)}, daemon=True).start()
    else:
        maker_queue_art(c); c['how'] = 'queue'
def edit_capable():
    """online, approved Neurons that have Qwen-Image-Edit, busy or not (a redraw waits for one to be free)"""
    if not CFG.get('node_edit', True) or not CFG.get('nodes_on'): return []
    with NODE_LOCK:
        saved = nodes_saved()
        return [nid for nid, live in NODES.items() if (saved.get(nid) or {}).get('approved') and node_online(live)
                and 'qwen-image-edit' in (next((x for x in live['beat'].get('roles', []) if x.get('engine') == 'comfyui'), {}).get('models') or [])]
def _maker_edit(cid, prompt, ref, out, label, wait_min=40, strength=1.0, fallback=True):
    who = None; t0 = time.time()
    while not who and time.time() - t0 < wait_min * 60 and edit_capable():       # v30c: wait for a free editing PC
        try: who = node_edit(prompt, ref, out, label, lambda m: plog('Cards: ' + m), denoise=strength)
        except Exception as e: plog('Cards: edit for %s failed (%s)' % (cid, str(e)[:120])); break
        if not who: time.sleep(30)
    if who: plog('Cards: %s redrew %s from its base picture' % (who, cid)); return
    with MAKER_LOCK:                                           # no Neuron could do it: the queue draws it instead
        d = maker_load(); c = next((x for x in d['cards'] if x['id'] == cid), None)
        if c and c.get('state') == 'art_queued':
            if fallback: maker_queue_art(c); c['how'] = 'queue'
            else: c.update(state='failed', why='no editing PC was free to fix the picture; try Fix again later')    # a fix needs the old picture: never redrawn from scratch
            maker_save(d)
def maker_make(kind, spec):
    r = maker_row(kind, spec, True)
    if r['problems']: return r
    row = r['row']
    c = {'id': row['id'], 'kind': kind, 'name': row['name'], 'type_label': r['type_label'], 'spec': spec, 'row': row, 'notes': r['notes'],
         'art_version': 1, 'made_at': time.strftime('%Y-%m-%d %H:%M'), 'png': ''}
    with MAKER_LOCK:
        d = maker_load()
        if any(x['id'] == c['id'] for x in d['cards']): r['problems'] = ['a card called %s already exists' % c['id']]; return r
        src = maker_base_art(spec.get('art_from')) if spec.get('art_from') and row.get('art_file') == 'inbox' else ''
        if spec.get('art_from') and row.get('art_file') == 'inbox' and not src: r['problems'] = ['%s has no picture yet' % spec.get('art_from')]; return r
        if src:                                                        # v31b: reuse another creature's picture (e.g. a Tag Team from a Mutation's art)
            os.makedirs(J(CARDS_DIR, 'art_inbox'), exist_ok=True)
            c.update(state='art_in', why='', queued_at=time.time() - 1, how='reused')
            shutil.copyfile(src, J(CARDS_DIR, 'art_inbox', 'card_%s.png' % c['id']))     # copyfile: a fresh file time, so the builder takes it
        elif row.get('art_file') == 'inbox': maker_start_art(c)
        else: c.update(state='art_in', queued_at=time.time())          # no picture to draw (the pack divider)
        d['cards'].append(c); maker_save(d)
    plog('Cards: made %s (%s), %s' % (c['name'], kind, c['state']))
    return r
def maker_spec(cid):
    """v32d: a made card's form values, so the Cards page can load it for Edit or Variant"""
    c = next((x for x in maker_load()['cards'] if x['id'] == cid), None)
    if not c: raise RuntimeError('No such card.')
    return {'id': cid, 'kind': c['kind'], 'name': c['name'], 'spec': c.get('spec') or {}}
def maker_edit(cid, spec):
    """v32d: change a made card's name, stats, moves or text and rebuild it with the SAME picture (no redraw)"""
    with MAKER_LOCK:
        d = maker_load(); c = next((x for x in d['cards'] if x['id'] == cid), None)
        if not c: raise RuntimeError('No such card.')
        spec = dict(spec or {}); old_af = (c.get('spec') or {}).get('art_from')
        if old_af and not spec.get('art_from'): spec['art_from'] = old_af
        r = maker_row(c['kind'], spec, False)
        r['problems'] = [x for x in r['problems'] if x != 'a card called %s already exists' % cid]       # itself
        if r['problems']: return r
        row = dict(r['row']); row['id'] = cid; row['art_file'] = c['row'].get('art_file', row.get('art_file'))
        for k in ('art_w', 'art_x', 'art_y'):                     # keep how the picture sits in the frame
            if c['row'].get(k): row[k] = c['row'][k]
        if row.get('name') != c['row'].get('name') and c.get('png') and os.path.isfile(c['png']):
            os.makedirs(J(MAKER_DIR, 'Old'), exist_ok=True)       # the old file name goes with the old name
            shutil.move(c['png'], J(MAKER_DIR, 'Old', '%s-%s' % (time.strftime('%Y%m%d-%H%M%S'), os.path.basename(c['png'])))); c['png'] = ''
        v = int(c.get('art_version') or 1)
        art = J(CARDS_DIR, 'art_inbox', 'card_%s%s.png' % (cid, '_v%d' % v if v > 1 else ''))
        if row.get('art_file') == 'inbox' and not os.path.isfile(art): raise RuntimeError('This card\'s picture is missing from Cards\\art_inbox, so it cannot be rebuilt.')
        c.update(spec=spec, row=row, name=row['name'], notes=r['notes'], state='art_in', why='', how='edited', queued_at=time.time())
        if os.path.isfile(art): os.utime(art, None)               # a fresh time: the builder takes the picture again
        c.setdefault('edits', []).append(time.strftime('%Y-%m-%d %H:%M'))
        maker_save(d)
    plog('Cards: %s edited (stats/text), rebuilding with the same picture' % row['name'])
    return r
def maker_list():
    out = []; err = ''
    try: cards = maker_load()['cards']
    except MakerLoadError as e:
        f, d = _maker_best_backup(MAKER_FILE); cards = (d or {}).get('cards') or []
        err = ('made_cards.json can\'t be read, so nothing is being saved (%s). Showing %d cards from the backup %s - fix or restore '
               'the file in Cards\\pipeline.' % (e, len(cards), os.path.basename(f) if f else '(none found)'))
    for c in reversed(cards):
        out.append({k: c.get(k, '') for k in ('id', 'name', 'kind', 'type_label', 'state', 'why', 'made_at', 'how')})
        out[-1]['png'] = '/api/cards/png?id=%s&t=%s' % (c['id'], int(c.get('built_at') or 0)) if c.get('png') else ''
    return {'cards': out, 'error': err or MAKER.get('load_error') or MAKER['error']}
def maker_action(cid, action, note=''):
    with MAKER_LOCK:
        d = maker_load(); c = next((x for x in d['cards'] if x['id'] == cid), None)
        if not c: raise RuntimeError('No such card.')
        if action == 'keep':
            if not c.get('png') or not os.path.isfile(c['png']): raise RuntimeError('This card has no finished picture yet.')
            card_finalize(c['png'], c['kind']); c.update(state='kept', why='')
        elif action == 'redraw':
            if c['row'].get('art_file') != 'inbox': raise RuntimeError('This card has no picture to redraw.')
            c['art_version'] = int(c.get('art_version') or 1) + 1; maker_start_art(c)
        elif action == 'fix':                                  # v31b: change one thing in the current picture, keep the rest
            note = re.sub(r'[\r\n]+', ' ', str(note or '')).strip()[:300]
            if not note: raise RuntimeError('Say what to change in the picture.')
            if c['row'].get('art_file') != 'inbox': raise RuntimeError('This card has no picture to fix.')
            ref = maker_base_art(cid)
            if not ref: raise RuntimeError('This card has no picture yet.')
            if not edit_capable(): raise RuntimeError('No PC with the picture editor is online right now.')
            A = _kc(); c['art_version'] = v = int(c.get('art_version') or 1) + 1
            out = J(CARDS_DIR, 'art_inbox', 'card_%s_v%d.png' % (cid, v))
            c.update(state='art_queued', why='', queued_at=time.time(), how='fix', fix_note=note)
            threading.Thread(target=_maker_edit, args=(cid, A.fix_prompt(note), ref, out, 'card_%s_v%d' % (cid, v)),
                             kwargs={'strength': 1.0, 'fallback': False}, daemon=True).start()
        elif action == 'remove':
            if c.get('png') and os.path.isfile(c['png']):
                os.makedirs(J(MAKER_DIR, 'Old'), exist_ok=True)
                shutil.move(c['png'], J(MAKER_DIR, 'Old', '%s-%s' % (time.strftime('%Y%m%d-%H%M%S'), os.path.basename(c['png']))))
            d['cards'] = [x for x in d['cards'] if x['id'] != cid]
        else: raise RuntimeError('Unknown action.')
        maker_save(d, shrink_ok=1 if action == 'remove' else 0)
    return {'ok': True}
def _maker_art_in(c):
    """the picture for this card, if it has arrived since it was queued"""
    v = int(c.get('art_version') or 1)
    f = J(CARDS_DIR, 'art_inbox', 'card_%s%s.png' % (c['id'], '_v%d' % v if v > 1 else ''))
    return os.path.isfile(f) and os.path.getmtime(f) >= (c.get('queued_at') or 0) - 5
def maker_cut(cid):
    """v33c: the creature cut out of its card picture (BiRefNet in the Dell's ComfyUI, kept as see-through PNG) for the
    frame-breaking pop-out. The builder uses Cards\\pipeline\\cuts\\<id>.png when it is newer than the picture."""
    art = maker_base_art(cid)
    if not art: return False
    out = J(CARDS_DIR, 'pipeline', 'cuts', cid + '.png')
    if os.path.isfile(out) and os.path.getmtime(out) > os.path.getmtime(art): return True
    try:
        os.makedirs(J(COMFY_DIR, 'input'), exist_ok=True); os.makedirs(os.path.dirname(out), exist_ok=True)
        src = 'lb_cardcut_%s.png' % re.sub(r'[^\w-]', '_', cid)[-50:]
        shutil.copyfile(art, J(COMFY_DIR, 'input', src))
        wf = {"11": {"class_type": "LoadImage", "inputs": {"image": src}},
              "20": {"class_type": "LoadBackgroundRemovalModel", "inputs": {"bg_removal_name": "birefnet.safetensors"}},
              "21": {"class_type": "RemoveBackground", "inputs": {"bg_removal_model": ["20", 0], "image": ["11", 0]}},
              "25": {"class_type": "InvertMask", "inputs": {"mask": ["21", 0]}},
              "26": {"class_type": "JoinImageWithAlpha", "inputs": {"image": ["11", 0], "alpha": ["25", 0]}},
              "27": {"class_type": "SaveImage", "inputs": {"images": ["26", 0], "filename_prefix": "card_" + re.sub(r'[^\w-]', '_', cid) + "_cut"}}}
        pid = http_json(COMFY + '/prompt', {'prompt': comfy_fill(wf), 'client_id': CLIENT_ID, 'front': True}, timeout=30)['prompt_id']   # v33d: a few seconds of work, so it goes first
        shutil.copyfile(comfy_wait(pid, 20), out)
        return True
    except Exception as e:
        plog('Cards: no cut-out for %s (%s), built without the pop-out' % (cid, str(e)[:120])); return False
def maker_build(c):
    """build one made card into Cards\\TGC\\maker, then check it. Returns (state, why, png path)."""
    A = _kc()
    if os.path.isfile(J(MAKER_DIR, 'APPROVED.txt')): return 'failed', 'Cards\\TGC\\maker is marked approved; the maker will not write into it', ''
    if not os.path.isfile(CARDS_PY): return 'failed', 'the card builder\'s Python is missing (run Setup-Cards-Dell.bat)', ''
    d = maker_load(); cre = c['kind'] == 'creature'
    rows = [x['row'] for x in d['cards'] if (x['kind'] == 'creature') == cre]          # every made card of that family: numbers stay put
    if cre and (c['row'].get('overlap') or 'n') != 'n' and not maker_cut(c['id']):       # v33c: no cut-out -> no pop-out (never a failed card)
        rows = [dict(x, overlap='n') if x.get('id') == c['id'] else x for x in rows]
    recipe = 'made_creatures.csv' if cre else 'made_info.csv'
    A.to_csv(rows, A.CREATURE_COLS if cre else A.INFO_COLS, J(CARDS_DIR, 'pipeline', recipe))
    pipe = J(CARDS_DIR, 'pipeline')
    if cre: args = [CARDS_PY, J(pipe, 'make_cards_v19.py'), '--lang', 'en', '--recipe', recipe, '--out', J('..', 'TGC', 'maker'), c['id']]
    else: args = [CARDS_PY, J(pipe, 'cards_build.py'), '--batch', 'maker', '--recipe', recipe, '--only', c['id']]
    r = subprocess.run(args, cwd=pipe, capture_output=True, text=True, timeout=900, creationflags=0x08000000 if WIN else 0, encoding='utf-8', errors='replace')
    out = (r.stdout or '') + (r.stderr or '')
    if r.returncode != 0: return 'failed', 'the builder stopped: ' + out.strip()[-200:], ''
    review = load_json(J(MAKER_DIR, 'review.json'), {})
    e = next((x for x in review.get('cards', []) if x.get('id') == c['id']), None)
    if not e or not e.get('file'): return 'failed', 'not built: ' + '; '.join((e or {}).get('problems') or ['no picture']), ''
    src = J(MAKER_DIR, 'en', e['file']) if cre else J(MAKER_DIR, e['file'])
    tdir = J(MAKER_DIR, CARD_DIR_OF.get(c['kind'], 'Other cards')); os.makedirs(tdir, exist_ok=True)
    png = J(tdir, e['file'])                                                     # v30c: one folder per card type
    if os.path.isfile(src): shutil.move(src, png) if not cre else shutil.copyfile(src, png)
    if not os.path.isfile(png): return 'failed', 'the builder made no picture', ''
    flags = list(e.get('problems') or []) + list(e.get('flags') or [])
    if flags: return 'flagged', '; '.join(flags)[:200], png
    if c['kind'] in CARDS_CHECKED and CFG.get('card_checker', 'sonnet') == 'sonnet':
        try:
            got, why = sonnet_card_check(png, c['name'])
            bad = [k for k, v in got.items() if v == 'bad']
            if bad: return 'flagged', 'Sonnet: %s (%s)' % (', '.join(bad), why), png
        except Exception as ex: return 'ok', 'Sonnet check failed (%s); look at it yourself' % str(ex)[:80], png
    return 'ok', '', png
def maker_loop():
    """every 20 s: pictures that arrived get built and checked, one card at a time"""
    for _ in range(18):                    # v33c: give the Neurons time to check in, or every redraw falls back to the queue
        if edit_capable(): break
        time.sleep(10)
    try:
        threading.Thread(target=maker_selftest, daemon=True).start()
        plog('Cards: %d cards in made_cards.json at start' % len(maker_load()['cards']))
    except Exception as e: plog('Cards: at start: %s' % e)
    try:                                   # v33b: a panel restart ends the redraw threads; start those redraws again
        with MAKER_LOCK:
            d = maker_load(); again = []
            for c in d['cards']:
                if c.get('state') == 'art_queued' and c.get('how') == 'edit' and not _maker_art_in(c):
                    maker_start_art(c); again.append(c['id'])
            if again: maker_save(d); plog('Cards: started the cut-off redraws again: %s' % ', '.join(again))
    except Exception as e: plog('Cards: could not restart redraws %r' % e)
    while True:
        time.sleep(20)
        try: cards_push_approved()
        except Exception as e: plog('Cards: approved-batch copy failed %r' % e)
        try:
            with MAKER_LOCK:
                d = maker_load(); now = time.time(); todo = None; before = json.dumps(d, sort_keys=True)
                for c in d['cards']:
                    if c.get('state') == 'art_queued':
                        if _maker_art_in(c): c['state'] = 'art_in'
                        elif now - (c.get('queued_at') or now) > MAKER_WAIT_MIN * 60: c.update(state='failed', why='no picture after %d minutes' % MAKER_WAIT_MIN)
                    if c.get('state') == 'art_in' and todo is None: todo = c['id']
                if json.dumps(d, sort_keys=True) != before: maker_save(d)        # Nov 20: never a blind save every 20 s
            if not todo or CARDS['running']: continue
            CARDS['running'] = True
            try:
                c = next(x for x in maker_load()['cards'] if x['id'] == todo); ver = c.get('art_version')
                c['state'] = 'built'; st, why, png = maker_build(c)
            finally: CARDS['running'] = False
            with MAKER_LOCK:
                d = maker_load()
                for x in d['cards']:
                    if x['id'] == todo:
                        x.update(png=png, built_at=time.time())
                        if x.get('art_version') == ver and x.get('state') == 'art_in': x.update(state=st, why=why)   # v30f: a newer redraw wins
                maker_save(d)
            plog('Cards: %s -> %s %s' % (todo, st, why))
            MAKER['error'] = ''
        except Exception as e:
            MAKER['error'] = str(e)[:200]
            if not isinstance(e, MakerLoadError): plog('Cards: maker error %r' % e)


# ============================================================================= v31: push files to the Neurons (drag and drop)
# You drop files on a PC on the Neurons page. Local-Brain keeps each file in Transfers\out\<id>\, then sends that PC a
# SIGNED "get_file" command (name, size, SHA-256, where it may go, expiry). The PC (Neuron 2.0) checks the signature with
# Local-Brain's public key, fetches the file from the node door (/neuron/file/<id>, only for that PC's own address),
# checks the SHA-256 and saves it in its inbox folder (Downloads\From Local-Brain unless neuron.ini says inbox_dir).
# Nothing can be pushed to a PC without Local-Brain's key, and nothing can land outside that inbox.
XFER_DIR = J(ROOT, 'Transfers', 'out')
def _xfer_tidy_at_start():
    """audit A19: the transfer list lives in memory, so after a restart nobody tidies what was there (up to 8 GB a file on C:)"""
    try:
        for d in os.listdir(XFER_DIR):
            p = J(XFER_DIR, d)
            if os.path.isdir(p) and time.time() - os.path.getmtime(p) > 6 * 3600: shutil.rmtree(p, ignore_errors=True)
    except OSError: pass
_xfer_tidy_at_start()
XFER = {}                     # xid -> record
XFER_LOCK = threading.Lock()
XFER_MAX = 8 * 1024 ** 3      # 8 GB a file
def _xsafe_name(n):
    n = os.path.basename(str(n or '').replace('\\', '/'))
    n = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', '_', n).strip(' .')
    if not n or n.upper().split('.')[0] in ('CON', 'PRN', 'AUX', 'NUL', 'COM1', 'COM2', 'COM3', 'COM4', 'LPT1', 'LPT2'): raise RuntimeError('Bad file name.')
    return n[:150]
def _xsafe_folder(f):
    parts = [p for p in re.split(r'[\\/]+', str(f or '')) if p and p not in ('.', '..')]
    parts = [re.sub(r'[<>:"|?*\x00-\x1f]+', '_', p).strip(' .') for p in parts]
    return '/'.join(p for p in parts if p)[:120]
def xfer_upload(handler, q):
    """POST /api/files/upload?node=..&name=..&folder=.. with the file as the raw body (streamed to disk)"""
    nid, live = node_find(q.get('node', [''])[0])
    if not node_online(live): raise RuntimeError('%s is offline.' % node_label(nid))
    b = live['beat']
    if ver_tuple(b.get('neuron')) < (2, 0): raise RuntimeError('%s runs Neuron %s; receiving files needs 2.0 (it updates itself when idle).' % (node_label(nid), b.get('neuron')))
    with NODE_LOCK:
        if not nodes_saved().get(nid, {}).get('approved'): raise RuntimeError('%s is not accepted on the Neurons page.' % node_label(nid))
    name = _xsafe_name(q.get('name', [''])[0]); folder = _xsafe_folder(q.get('folder', [''])[0])
    try: n = int(handler.headers.get('Content-Length') or -1)
    except ValueError: n = -1
    if n < 0: raise RuntimeError('No file.')
    if n > XFER_MAX: raise RuntimeError('That file is over 8 GB.')
    xid = _cid('x'); d = J(XFER_DIR, xid); os.makedirs(d, exist_ok=True); path = J(d, name)
    rec = {'id': xid, 'node': nid, 'pc': node_label(nid), 'name': name, 'folder': folder, 'size': n, 'got': 0, 'state': 'uploading',
           'note': '', 'at': time.strftime('%H:%M:%S'), 't': time.time(), 'path': path, 'sha': '', 'cid': ''}
    with XFER_LOCK: XFER[xid] = rec
    h = hashlib.sha256(); left = n
    try:
        with open(path, 'wb') as f:
            while left > 0:
                chunk = handler.rfile.read(min(1048576, left))
                if not chunk: raise RuntimeError('The upload stopped half way.')
                f.write(chunk); h.update(chunk); left -= len(chunk); rec['got'] = n - left
    except Exception as e:
        rec.update(state='failed', note=str(e)[:200]); raise
    cid = _cid('f')
    cmd = signed({'k': 'file', 'cid': cid, 'node': str(b.get('id') or nid), 'exp': int(time.time()) + 3600, 'xid': xid,
                  'name': name, 'folder': folder, 'size': n, 'sha256': h.hexdigest()})
    rec.update(sha=h.hexdigest(), cid=cid, state='sent', note='waiting for %s to fetch it' % node_label(nid))
    with NODE_LOCK: NODE_CMDS.setdefault(nid, []).append({'cmd': cid, 'action': 'get_file', 'args': {'signed': cmd}})
    plog('Files: %s (%d KB) -> %s' % (name, n // 1024, node_label(nid)))
    return {'id': xid, 'name': name, 'size': n}
def xfer_serve(handler, xid):
    """node door GET /neuron/file/<id>: the file, only for the PC it was sent to, only while it is waiting"""
    with XFER_LOCK: rec = XFER.get(xid)
    if not rec or rec['state'] not in ('sent', 'fetching') or not os.path.isfile(rec['path']): return handler.send(404, {'error': 'no such file'})
    with NODE_LOCK: ip = (NODES.get(rec['node']) or {}).get('ip')
    if handler.client_address[0] != ip: plog('Files: %s asked for %s, which was sent to %s - refused' % (handler.client_address[0], rec['name'], ip)); return handler.send(403, {'error': 'not yours'})
    rec.update(state='fetching', note='%s is downloading it' % rec['pc'])
    handler.send_response(200); handler.send_header('Content-Type', 'application/octet-stream'); handler.send_header('Content-Length', str(rec['size']))
    handler.send_header('Cache-Control', 'no-store'); handler.end_headers()
    with open(rec['path'], 'rb') as f:
        while True:
            chunk = f.read(1048576)
            if not chunk: break
            handler.wfile.write(chunk)
def xfer_result(x):
    """a Neuron's answer to get_file (it comes back with the heartbeat)"""
    cid = str(x.get('cmd') or '')
    with XFER_LOCK: rec = next((r for r in XFER.values() if r['cid'] == cid), None)
    if not rec: return
    rec.update(state='done' if x.get('ok') else 'failed', note=_s(x.get('note'), 300), done_t=time.time())
    plog('Files: %s on %s: %s' % (rec['name'], rec['pc'], rec['note']))
def xfer_list():
    now_t = time.time(); out = []
    with XFER_LOCK:
        for xid, r in list(XFER.items()):
            if r['state'] in ('done', 'failed') and now_t - r.get('done_t', r['t']) > 3600:      # tidy up after an hour
                shutil.rmtree(os.path.dirname(r['path']), ignore_errors=True); XFER.pop(xid, None); continue
            if r['state'] in ('sent', 'fetching') and now_t - r['t'] > 3700:
                r.update(state='failed', note='the PC never fetched it (offline, or Neuron older than 2.0)', done_t=now_t)
            out.append({k: r[k] for k in ('id', 'pc', 'name', 'folder', 'size', 'got', 'state', 'note', 'at')})
    return {'transfers': out[::-1][:40]}

# ----------------------------------------------------------------------------- v38: the Chat tab in Neuron / Cortex windows
# A Neuron's window (this PC only) passes chat and workspace requests to the node door; only linked, accepted Neurons
# are answered, and each request names a workspace (and its PIN, if it has one).
def node_caller(ip, nid):
    nid = str(nid or '')
    live, rec = NODES.get(nid), nodes_saved().get(nid)
    if not (live and rec and rec.get('approved') and live.get('ip') == ip and time.time() - live.get('t', 0) < NODE_OFFLINE_S * 3):
        raise PermissionError('This PC is not a linked Neuron (it needs to be online and accepted on the Neurons page).')
    return nid
WS_KINDS = [('escalate', 'Local first (local, then free online)', 'everyday questions; climbs only when it has to'),
            ('llama', _sn('Minerva on ⟨THEHUB⟩'), 'private answers that never leave the house'),
            ('auto', 'Best free online model', 'quick answers from free online services (needs Free or Hybrid mode)')]
def ws_action(b, nid):
    a = str(b.get('action') or '')
    if a == 'users':
        return {'users': users_public(), 'kinds': [{'id': k, 'name': n, 'good': g} for k, n, g in WS_KINDS], 'hub': (socket.gethostname() or '').upper(),
                'mode': 'Hybrid' if hybrid() else 'Free' if CFG.get('online') else 'Offline', 'brain': BRAIN.get('remote') or ''}
    if a == 'create': return user_create(b.get('name'), b.get('pin'))
    if a == 'chats':
        rows = chats_list(); qy = ' '.join(str(b.get('q') or '').lower().split())
        if qy: rows = [c for c in rows if all(w in (c['title'] + ' ' + ' '.join(m.get('content', '') for m in load_json(chat_file(c['id']), {}).get('messages', []))).lower() for w in qy.split())]
        return {'chats': rows[:200], 'user': user_name()}
    if a == 'get':
        c = load_json(chat_file(b.get('id')), None)
        if not isinstance(c, dict): raise RuntimeError('No such chat.')
        return {'id': c.get('id'), 'title': c.get('title'), 'messages': c.get('messages', [])}
    if a == 'save': return chat_save({'id': b.get('id'), 'messages': b.get('messages'), 'model': b.get('kind', '')})
    if a == 'rename':
        c = load_json(chat_file(b.get('id')), None)
        if not isinstance(c, dict): raise RuntimeError('No such chat.')
        c['title'] = ' '.join(str(b.get('title') or '').split())[:70] or c['title']; save_json(chat_file(b.get('id')), c); return {'message': 'Renamed.'}
    if a == 'delete':
        f = chat_file(b.get('id'))
        if os.path.isfile(f): os.makedirs(J(chat_dir(), '_deleted'), exist_ok=True); shutil.move(f, J(chat_dir(), '_deleted', os.path.basename(f)))
        return {'message': 'Chat deleted.'}
    if a == 'memory': return {'facts': mem_facts() if cur_user() != GUEST_ID else [], 'user': user_name()}
    if a == 'forget':
        x = str(b.get('fact') or '').strip(); left = [f for f in mem_facts() if f != x]
        mem_write(MEM_HEAD + ''.join('- %s\n' % f for f in left)); return {'message': 'Forgotten.'}
    raise RuntimeError('Unknown action.')
def node_door_chat(door, b, nid):
    """streams one chat answer to a Neuron's Chat tab, through the same code as Local-Brain's own Chat page"""
    h = Handler.__new__(Handler)
    for k in ('wfile', 'rfile', 'headers', 'client_address', 'request_version', 'command', 'path', 'server', 'send_response', 'send_header', 'end_headers'):
        setattr(h, k, getattr(door, k))
    kind = b.get('kind') if b.get('kind') in ('escalate', 'llama', 'auto') else 'escalate'
    msgs = [{'role': m['role'], 'content': m['content'][:40000]} for m in (b.get('messages') or [])[-200:]
            if isinstance(m, dict) and m.get('role') in ('user', 'assistant') and isinstance(m.get('content'), str)]
    if not msgs or msgs[-1]['role'] != 'user': raise ValueError('no question')
    plog('workspace chat: %s from %s (%s)' % (user_name(), node_label(nid), kind))
    return h.chat({'status': True, 'kind': kind, 'preset': {'escalate': 'escalate', 'llama': 'local', 'auto': 'auto'}[kind], 'messages': msgs,
                   'chat_id': b.get('chat_id') or None, 'memory': b.get('memory', True) is not False, 'past': bool(b.get('past', True)),
                   'web': 'auto' if b.get('web') else 'off', 'effort': b.get('effort') if b.get('effort') in ('auto', 'light', 'medium', 'hard') else 'auto', 'library': ''})

class NodeDoor(BaseHTTPRequestHandler):
    """the node door: open to the home network, knows two paths and nothing else"""
    protocol_version = 'HTTP/1.0'
    def log_message(self, *a): pass
    def send(self, code, body):
        data = json.dumps(body).encode(); gz = False
        if len(data) > 1200 and 'gzip' in (self.headers.get('Accept-Encoding') or ''):     # v31d: fewer packets on slow / lossy links
            import gzip as _gz; data = _gz.compress(data, 6); gz = True
        self.send_response(code); self.send_header('Content-Type', 'application/json'); self.send_header('Content-Length', str(len(data)))
        if gz: self.send_header('Content-Encoding', 'gzip')
        self.send_header('Cache-Control', 'no-store'); self.end_headers(); self.wfile.write(data)
    def body_bytes(self, n):
        raw = self.rfile.read(n)
        if (self.headers.get('Content-Encoding') or '').lower() == 'gzip':
            import gzip as _gz; raw = _gz.decompress(raw)
            if len(raw) > 4 * 1048576: raise ValueError('too big')
        return raw
    def do_GET(self):
        path = self.path.split('?')[0]
        fn = EXT['door'].get(('GET', path))
        if fn and CFG.get('nodes_on'):
            try: return fn(self)
            except Exception as e: return self.send(400, {'error': str(e)[:200]})
        if path == '/neuron/ping' and CFG.get('nodes_on'): return self.send(200, {'hub': (socket.gethostname() or 'Local-Brain').upper(), 'v': 1})
        if path == '/neuron/admin' and CFG.get('nodes_on'):            # the admin helper asks for work (v29w)
            try: return self.send(200, admin_poll(self.client_address[0], urllib.parse.parse_qs(self.path.partition('?')[2]).get('node', [''])[0]))
            except PermissionError as e: return self.send(403, {'error': str(e)})
            except ValueError as e: return self.send(400, {'error': str(e)})
        if path == '/neuron/pubkey' and CFG.get('nodes_on'): return self.send(200, sign_pub())
        if path.startswith('/neuron/file/') and CFG.get('nodes_on'): return xfer_serve(self, path.rsplit('/', 1)[-1][:40])     # v31
        if path in ('/neuron/manifest', '/neuron/bundle') and CFG.get('nodes_on'):
            b = neuron_bundle()
            if not b['sha']: return self.send(503, {'error': 'no update package: ' + (b['error'] or 'not ready')})
            if path == '/neuron/manifest':
                if b.get('sig_for') != b['sha']:
                    b['sig'] = sign_bytes(json.dumps(b['manifest'], sort_keys=True, separators=(',', ':')).encode('utf-8')); b['sig_for'] = b['sha']
                    # audit A35: the version signed together with the files (Neuron 2.10.4 refuses a package without it)
                    b['vsig'] = sign_bytes(json.dumps({'files': b['manifest'], 'version': str(b['version'])}, sort_keys=True, separators=(',', ':')).encode('utf-8'))
                return self.send(200, {'version': b['version'], 'sha': b['sha'], 'files': b['manifest'], 'sig': b['sig'], 'vsig': b.get('vsig'), 'key': sign_pub()['id']})
            data = b['zip']
            self.send_response(200); self.send_header('Content-Type', 'application/zip'); self.send_header('Content-Length', str(len(data)))
            self.send_header('X-Neuron-Sha', b['sha']); self.send_header('Cache-Control', 'no-store'); self.end_headers(); self.wfile.write(data)
            plog('Neuron update package sent to %s (%d KB)' % (self.client_address[0], len(data) // 1024)); return
        self.send(404, {'error': 'not found'})
    def do_POST(self):
        path = self.path.split('?')[0]
        fn = EXT['door'].get(('POST', path))                            # E3: extension routes on the node door
        if fn and CFG.get('nodes_on'):
            try: return fn(self)
            except Exception as e: return self.send(400, {'error': str(e)[:200]})
        if path not in ('/neuron/beat', '/neuron/picture', '/neuron/admin_result', '/neuron/ws', '/neuron/chat') or not CFG.get('nodes_on'): return self.send(404, {'error': 'not found'})
        try: n = int(self.headers.get('Content-Length') or 0)
        except ValueError: n = -1
        if n <= 0 or n > (128 * 1048576 if path == '/neuron/picture' else 4 * 1048576 if path in ('/neuron/ws', '/neuron/chat') else 262144): return self.send(413, {'error': 'too big'})
        if path in ('/neuron/ws', '/neuron/chat'):                      # v38: workspaces and chat for the Chat tab in every Neuron / Cortex window
            USER_TL.id = OWNER_ID; USER_TL.caller = self.client_address[0]      # Dec 1: for the PIN lockout
            try:
                nid = node_caller(self.client_address[0], self.headers.get('X-Neuron-Id'))
                b = json.loads(self.body_bytes(n).decode('utf-8'))
                if not isinstance(b, dict): raise ValueError('not an object')
                if path == '/neuron/ws' and b.get('action') in ('users', 'create'): return self.send(200, ws_action(b, nid))
                user_bind(b.get('user'), b.get('pin'))
                if path == '/neuron/ws': return self.send(200, ws_action(b, nid))
                return node_door_chat(self, b, nid)
            except PermissionError as e: return self.send(403, {'error': str(e)})
            except (ValueError, RuntimeError) as e: return self.send(400, {'error': str(e)[:200]})
            except (BrokenPipeError, ConnectionError): return
            except Exception as e:
                plog('node door workspace error: %r' % e); return self.send(500, {'error': 'hub error'})
        if path == '/neuron/admin_result':
            try:
                b = json.loads(self.rfile.read(n).decode('utf-8-sig'))
                if not isinstance(b, dict): raise ValueError('not an object')
                return self.send(200, admin_report(self.client_address[0], b))
            except PermissionError as e: return self.send(403, {'error': str(e)})
            except ValueError as e: return self.send(400, {'error': str(e)[:120]})
            except Exception as e:
                plog('node door admin error: %r' % e); return self.send(500, {'error': 'hub error'})
        if path == '/neuron/picture':
            try:
                b = json.loads(self.rfile.read(n).decode('utf-8'))
                if not isinstance(b, dict): raise ValueError('not an object')
                return self.send(200, pic_receive(self.client_address[0], b))
            except ValueError as e: return self.send(400, {'error': str(e)[:120]})
            except Exception as e:
                plog('node door picture error: %r' % e); return self.send(500, {'error': 'hub error'})
        try:
            b = json.loads(self.body_bytes(n).decode('utf-8'))
            if not isinstance(b, dict): raise ValueError('not an object')
            return self.send(200, node_beat(self.client_address[0], b))
        except ValueError as e: return self.send(400, {'error': str(e)[:100]})
        except Exception as e:
            plog('node door error: %r' % e); return self.send(500, {'error': 'hub error'})
    def do_PUT(self): self.send(404, {'error': 'not found'})
    do_DELETE = do_PATCH = do_PUT

def node_udp_loop():
    """answers a node's network search ("NEURON?") with "LOCALBRAIN 8191" """
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind(('0.0.0.0', NODE_PORT)); NODE_DOOR['udp'] = True
    except OSError as e:
        NODE_DOOR['error'] = 'network search answer off: %s' % e; plog('node door: UDP %d not available (%s)' % (NODE_PORT, e)); return
    while True:
        try:
            data, addr = s.recvfrom(64)
            if data.strip() == b'NEURON?' and CFG.get('nodes_on'): s.sendto(b'LOCALBRAIN %d' % NODE_PORT + (b' PHONE %d' % PHONE_PORT if CFG.get('phone_on') else b''), addr)     # E: the phone app finds its door too
        except OSError: time.sleep(1)
NODE_PING = {}      # nid -> {'hist': [ms, ...] (None = no answer), 'closed': bool, 'at': 'HH:MM:SS'} - network latency, hub -> node
def node_ping_once(nid, ip, port):
    t = time.perf_counter(); closed = False
    try: socket.create_connection((ip, int(port)), 2).close(); ms = round((time.perf_counter() - t) * 1000, 1)
    except ConnectionRefusedError: ms = round((time.perf_counter() - t) * 1000, 1); closed = True      # PC answered, port shut
    except OSError: ms = None                                                                            # no answer in 2 s
    with NODE_LOCK:
        d = NODE_PING.setdefault(nid, {'hist': []}); d['hist'] = (d['hist'] + [ms])[-12:]; d['closed'] = closed; d['at'] = time.strftime('%H:%M:%S')
def node_ping_loop():
    """every 10 s: a TCP connect to each online Neuron's engine port, timed. Costs nothing on the node (no request is sent)."""
    while True:
        time.sleep(10)
        try:
            with NODE_LOCK:
                todo = []
                for nid, live in NODES.items():
                    if not node_online(live): continue
                    port = next((r['port'] for r in (live.get('beat') or {}).get('roles', []) if r.get('port')), 0)
                    if port and live.get('ip'): todo.append((nid, live['ip'], port))
            for nid, ip, port in todo: node_ping_once(nid, ip, port)
        except Exception as e: plog('node ping failed: %s' % e)
def node_ping_sum(nid):
    d = NODE_PING.get(nid) or {}; h = d.get('hist') or []
    ok = [x for x in h if x is not None]
    if not h: return None
    return {'ms': h[-1], 'avg': round(sum(ok) / len(ok), 1) if ok else None, 'max': max(ok) if ok else None,
            'lost': len(h) - len(ok), 'of': len(h), 'closed': bool(d.get('closed')), 'at': d.get('at', '')}

def node_flush_loop():
    while True:
        time.sleep(30)
        try: nodes_flush()
        except Exception as e: plog('nodes.json save failed: %s' % e)
def node_door_start():
    threading.Thread(target=sign_pub_publish, daemon=True).start()        # makes the key the first time (a few seconds)
    try:
        srv = ThreadingHTTPServer(('0.0.0.0', NODE_PORT), NodeDoor); srv.daemon_threads = True
        threading.Thread(target=srv.serve_forever, daemon=True).start(); NODE_DOOR['tcp'] = True
        plog('node door open on port %d (home network; Neurons only)' % NODE_PORT)
    except OSError as e:
        NODE_DOOR['error'] = 'port %d is in use: %s' % (NODE_PORT, e); plog('node door could not open: %s (the panel carries on without it)' % e)
    threading.Thread(target=node_udp_loop, daemon=True).start()
    threading.Thread(target=node_flush_loop, daemon=True).start()
    threading.Thread(target=node_ping_loop, daemon=True).start()

# v37 (Claude): a short "good at" line for every chat choice and model file (the owner asked for it on the Chat page)
GOOD_AT = [   # (lower-case piece of the model name, what it is good at); first match wins, so specific names come first
    ('qwen3-coder-next', _sn('big code jobs: whole files and refactors (slow, both cards)')),
    ('coder', 'writing and fixing code: C++, C#, Python, ESP32'),
    ('qwen3.6-27b', 'hard problems and careful step-by-step reasoning (slower)'),
    ('qwen3.8-27b', 'hard problems and careful step-by-step reasoning (slower)'),
    ('qwen3.6-35b', 'all-round answers with reasoning, quick for its size'),
    ('qwen3-30b-a3b', 'everyday chat and questions, fast'),
    ('gemma-4-31b', 'lore, stories and long writing'),
    ('gemma-4-12b', 'writing and lore, quick'),
    ('gemma-4-e4b', 'quick short answers'),
    ('qwen3-14b', 'all-rounder: questions and light code'),
    ('qwen3-8b', 'quick everyday questions'),
    ('embed', 'search only (not for chat)'),
    ('-vl', 'reading pictures'),
]
PRESET_GOOD = {
    'local': 'private chat that knows the cluster (free; depends on the model file loaded)',
    'auto': 'picking the best free service for each message',
    'escalate': 'cheap answers that climb to paid only when needed',
    'switchyard': 'testing NVIDIA\'s router',
    'gemini': 'long documents and very big context',
    'nvidia': 'strong free reasoning',
    'openrouter': 'trying many models with one key',
    'groq': 'very fast replies',
    'cerebras': 'very fast replies',
    'google': 'big documents and pictures, quick',
    'claude': 'the hardest code and writing (paid)',
    'deepseek': 'cheap, strong code and reasoning (paid)',
}
def good_at(name):
    n = str(name or '').lower().replace('_', '-')
    for k, v in GOOD_AT:
        if k in n: return v
    return ''
def presets_with_nodes():
    p = presets()
    p = dict(p, chat=list(p['chat']))
    for nid, name, role in chat_nodes_ready(True):
        p['chat'].append({'id': 'node:%s:auto' % nid, 'name': 'Neuron: %s (picks the model per request)' % name, 'where': 'offline', 'kind': 'node', 'node': nid,
                          'note': 'The %s node on your home network picks one of its models for each message: quick ones to its light model, code and hard ones to its strongest, pictures to the one that can see. Its scorecards break ties.' % name})
        for i, m in enumerate([x for x in role['models'] if 'embed' not in x.lower()][:4]):             # one choice per model the node offers (the engine swaps them in on demand)
            p['chat'].append({'id': 'node:%s:%d' % (nid, i), 'name': 'Neuron: %s (%s)' % (name, m.split('/')[-1]), 'where': 'offline', 'kind': 'node', 'node': nid, 'model': m,
                              'note': 'Answered by %s on the %s node on your home network (%s). Nothing leaves the house.%s' % (m, name, role.get('engine') or 'its engine',
                                      '' if i == 0 else ' The node may need a minute to swap this model in the first time.'), 'good': good_at(m)})
    for x in p['chat']:
        if not x.get('good'): x['good'] = 'picks its own model per message' if str(x.get('id', '')).endswith(':auto') else (PRESET_GOOD.get(x.get('id')) or good_at(x.get('name')))
    return p

