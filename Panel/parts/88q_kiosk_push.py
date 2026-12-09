# 88q_kiosk_push.py - Dec 8 2026: silent status-panel (kiosk) updates over network ADB, from the hub.
# Owner's call (Dec 8): "Dell only, keep on, build updates". The wall board (A133 kiosk) has network ADB on port 5555, firewalled
# on the board so only the hub's network card gets in (Staged\kiosk-adb\CHANGES.md). When the panel's "update" command is sent
# to a status panel and the setting kiosk_adb is on, the hub installs its own kiosk APK on the board itself: no Install tap.
#   1. adb connect <the board's last address>:5555 (taken from the board's own last visit, never typed in; home LAN only)
#   2. adb install -r Android\Local-Brain-lite.apk  - the hub's own published kiosk build and nothing else. -r keeps the app's
#      data (pairing); Android refuses it when the signing key differs (INSTALL_FAILED_UPDATE_INCOMPATIBLE), no downgrade flag.
#   3. am start the app again, then checks: the installed versionCode is the hub's, and the board reports the new version on its
#      own 15 s poll within 3 minutes.
#   Any step failing -> the old way: the "update" command is queued and the board shows its Install button. The result is in the
#   Remote log and in GET /api/x/kiosk-push.
# Private: off unless kiosk_adb is on (nothing turns it on in the public build); adb is not shipped, it is looked for in
# D:\Tools\platform-tools and on the PATH. No other app, no settings, no free shell commands.
import ipaddress as _kp_ip, shutil as _kp_sh, subprocess as _kp_sp, threading as _kp_th
CFG.setdefault('kiosk_adb', False)
KP_PKG = 'com.exampleuser.localbrain'
KP_ACT = KP_PKG + '/.MainActivity'
KP = {'jobs': {}, 'lock': _kp_th.Lock()}          # did -> {state, step, log, t, name, via}

def kp_adb():
    for p in (CFG.get('kiosk_adb_path') or '', r'D:\Tools\platform-tools\adb.exe', _kp_sh.which('adb') or ''):
        if p and os.path.isfile(p): return p
    return ''
def kp_addr(did):
    """the board's own last address on the home LAN (private IPv4 only: never Tailscale / away)"""
    r = phone_data()['devices'].get(did) or {}
    ip = str(r.get('last_ip') or '').strip()
    try: a = _kp_ip.ip_address(ip)
    except ValueError: return ''
    if (a.version != 4 or not a.is_private or a in _kp_ip.ip_network('100.64.0.0/10') or a.is_loopback or a.is_link_local
            or a.is_unspecified): return ''      # (agy review: link-local / 0.0.0.0 out too)
    return '%s:5555' % ip
def kp_run(args, timeout=60):
    p = _kp_sp.run([kp_adb()] + args, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=timeout, creationflags=NOWIN, stdin=_kp_sp.DEVNULL)
    return p.returncode, ((p.stdout or '') + (p.stderr or '')).strip()
def kp_ready(did):
    """'' when a silent push can be tried for this device, else why not"""
    r = phone_data()['devices'].get(did)
    if not r or r.get('revoked') or not r.get('view_only'): return 'not a status panel'
    if not CFG.get('kiosk_adb'): return 'kiosk_adb is off'
    if not kp_adb(): return 'adb not found'
    if not kp_addr(did): return 'no home address for the board yet'
    if not phone_app_info(lite=True): return 'no kiosk APK on the hub'
    return ''
def kp_job(did):
    name = (phone_data()['devices'].get(did) or {}).get('name') or did
    return {'state': 'running', 'step': 'connect', 'log': [], 't': time.time(), 'name': '', 'board': name, 'via': 'adb', 'error': ''}
def kp_push(did, fallback, job=None):
    addr = kp_addr(did); name = (phone_data()['devices'].get(did) or {}).get('name') or did
    if job is None:
        job = kp_job(did)
        with KP['lock']: KP['jobs'][did] = job
    def say(m): job['log'].append(time.strftime('%H:%M:%S ') + m); plog('kiosk push %s: %s' % (name, m))
    try:
        info = phone_app_info(lite=True)                                  # inside the try: no APK (mid-rebuild) still falls back (agy review)
        if not info or not addr: raise RuntimeError('no kiosk APK on the hub' if not info else 'no home address for the board')
        job['name'] = info['name']
        kp_run(['disconnect', addr], 10)                                  # a stale "offline" TCP session sticks until dropped (agy review)
        c, out = kp_run(['connect', addr], 20)
        if 'connected to' not in out: raise RuntimeError('adb connect: %s' % out[:200])
        c, out = kp_run(['-s', addr, 'shell', 'dumpsys package %s | grep -m1 versionCode' % KP_PKG], 30)
        m = re.search(r'versionCode=(\d+)', out); before = int(m.group(1)) if m else 0
        if not before: raise RuntimeError('the kiosk app is not on that board (%s)' % out[:120])
        if before > info['code']: raise RuntimeError('the board has a newer build (%d) than the hub (%d)' % (before, info['code']))
        say('board has code %d, installing %s (code %d) from the hub' % (before, info['name'], info['code']))
        job['step'] = 'install'
        c, out = kp_run(['-s', addr, 'install', '-r', info['path']], 300)
        if c != 0 or 'Success' not in out: raise RuntimeError('install: %s' % out[-300:])
        job['step'] = 'start'
        c, out = kp_run(['-s', addr, 'shell', 'am start -n %s' % KP_ACT], 30)
        if c != 0 or 'Error' in out: raise RuntimeError('installed, but the app did not start: %s' % out[-200:])     # agy review: fail fast
        c, out = kp_run(['-s', addr, 'shell', 'dumpsys package %s | grep -m1 versionCode' % KP_PKG], 30)
        m = re.search(r'versionCode=(\d+)', out)
        if not m or int(m.group(1)) != info['code']: raise RuntimeError('installed, but the board says code %s' % (m.group(1) if m else '?'))
        job['step'] = 'verify'; say('installed (code %d), waiting for the board to report %s' % (info['code'], info['name']))
        t0 = time.time()
        while time.time() - t0 < 180:
            seen = PANEL['seen'].get(did) or {}
            if seen.get('t', 0) > t0 and str(seen.get('app') or '') == info['name']:
                job.update(state='done', step=''); say('done: the board reports %s' % info['name'])
                rlog_remote('status panel %s: updated to %s silently over ADB' % (name, info['name'])); return job
            time.sleep(3)
        raise RuntimeError('installed, but the board did not report %s within 3 minutes' % info['name'])
    except Exception as e:
        job.update(state='fallback', error=str(e)[:300], via='install button'); say('silent update failed (%s); sent the normal update (Install button)' % str(e)[:200])
        if job['step'] in ('install', 'start', 'verify'):            # agy review: install -r stops the app; make sure it runs again to take the fallback
            try: kp_run(['-s', addr, 'shell', 'am start -n %s' % KP_ACT], 30)
            except Exception as e3: say('could not start the app again: %r' % e3)
        rlog_remote('status panel %s: ADB update failed, sent the Install button instead: %s' % (name, str(e)[:160]))
        try: fallback()
        except Exception as e2: say('fallback failed too: %r' % e2)
    return job

_KP_PREV_PANEL_CMD = panel_cmd
def panel_cmd(did, cmd, args):
    if cmd == 'update' and not kp_ready(did):
        with KP['lock']:                                                # agy review: claim the board under the lock (two quick clicks = one push)
            j = KP['jobs'].get(did)
            if j and j['state'] == 'running': return {'message': 'A silent update to that board is already running (%s).' % j['step']}
            job = KP['jobs'][did] = kp_job(did)
        _kp_th.Thread(target=kp_push, args=(did, lambda: _KP_PREV_PANEL_CMD(did, cmd, args), job), daemon=True, name='kiosk-push').start()
        return {'message': 'Installing silently over ADB (about a minute); the board restarts its app by itself.'}
    return _KP_PREV_PANEL_CMD(did, cmd, args)

def kp_state():
    devs = [(k, v) for k, v in phone_data()['devices'].items() if v.get('view_only') and not v.get('revoked')]
    return {'on': bool(CFG.get('kiosk_adb')), 'adb': kp_adb(), 'hub_app': (phone_app_info(lite=True) or {}).get('name', ''),
            'boards': [{'id': k, 'name': v.get('name'), 'addr': kp_addr(k), 'ready': kp_ready(k) or 'ready',
                        'app': (PANEL['seen'].get(k) or {}).get('app'), 'last': kp_copy(k)} for k, v in devs]}
def kp_copy(did):
    with KP['lock']:
        j = KP['jobs'].get(did)
        return dict(j, log=list(j['log'])) if j else None
def kp_api(h, b):
    a = str(b.get('action') or '')
    if a == 'set':
        CFG['kiosk_adb'] = bool(b.get('on')); save_json(CFG_FILE, CFG)
        plog('kiosk push: silent ADB updates %s' % ('on' if CFG['kiosk_adb'] else 'off'))
        return dict(kp_state(), message='Silent kiosk updates %s.' % ('on' if CFG['kiosk_adb'] else 'off'))
    if a == 'push':
        res = panel_cmd(str(b.get('id') or ''), 'update', {}); return dict(kp_state(), **res)      # agy review: state after the push is registered
    return kp_state()
ext_route('GET', '/api/x/kiosk-push', lambda h, q: kp_state())
ext_route('POST', '/api/x/kiosk-push', kp_api)
