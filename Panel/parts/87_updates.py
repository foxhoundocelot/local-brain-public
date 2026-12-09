# ----------------------------------------------------------------------------- E7: updates from GitHub
# The hub asks GitHub for the latest release of the PUBLIC release repo (UPDATE_REPO) once a day, only in Online mode, only when
# site.json says updates.source = "github" (the maker's own cluster stays on "local": it updates from his working copy).
# Setting updates.mode: auto (default) / ask / off. Installing: download to Updates\<version>\, check the manifest's
# signature (Panel\release_pub.json) and every file's SHA-256, run Tools\smoke.py on the new files, zip the current version
# into Old\, swap the files, restart through the safe restart. Tools\Rollback-Update.ps1 watches for 2 minutes and puts the
# old version back if the new one does not come up healthy. Never overwritten: site.json, panel-config.json, nodes.json,
# third-party plugins (Plugins\), Brain\, Assets\, models. Neurons keep updating from the hub, as before.
UPD_DIR = J(ROOT, 'Updates')
UPDATE = {'checking': False, 'busy': '', 'latest': None, 'checked': '', 'error': '', 'log': []}
UPDATE_KEEP = {'site.json', 'panel-config.json', 'nodes.json', 'presets.json', 'release_pub.json'}
# Repo split (audit A94, Nov 27): releases come ONLY from the public release repo. The maker's private backup repo
# (exampleuser/local-brain-backup) is never asked: project.github / project.repo (About page, setup walk) no longer steer
# updates; site.json updates.repo can (another public fork), but never to a repo named in updates.never or one whose name
# says backup / private. The request carries no token, so a private repo answers 404 anyway.
UPDATE_REPO = 'exampleuser/Local-Brain'
if site('updates.source') == 'local' and site('cluster') is None:          # the maker's hub, before its values moved to site.json
    plog('repo split: site.json has no "cluster" block yet (paint / TripoSG / Trellis PCs, Callosum names), so those use empty '
         'defaults: run  python Tools\\repo_split_site.py  and restart')


def upd_say(m):
    UPDATE['log'] = (UPDATE['log'] + ['%s  %s' % (time.strftime('%H:%M:%S'), m)])[-60:]; plog('updates: ' + m)
def upd_settings():
    try: repo, err = update_repo(), ''
    except RuntimeError as e: repo, err = '', str(e)
    return {'source': site('updates.source', 'github'), 'mode': site('updates.mode', 'auto'), 'repo': repo, 'repo_error': err}
def update_repo():
    """owner/name of the public release repo; refuses the private backup"""
    r = str(site('updates.repo') or UPDATE_REPO).strip().strip('/')
    r = re.sub(r'^https?://github\.com/', '', r, flags=re.I).strip('/')
    never = site('updates.never') or []
    never = [never] if isinstance(never, str) else list(never)
    if not re.match(r'^[\w.-]+/[\w.-]+$', r): raise RuntimeError('updates.repo in site.json is not owner/name: %s' % r[:80])
    if r.lower() in {str(x).strip('/').lower() for x in never} or re.search(r'(?i)backup|private', r.split('/')[1]):
        raise RuntimeError('%s is a private / backup repo: updates come only from the public release repo (%s).' % (r, UPDATE_REPO))
    return r
def _vt(v):
    try: return tuple(int(x) for x in re.findall(r'\d+', str(v))[:4])
    except ValueError: return (0,)
def release_pub():
    j = load_json(J(HERE, 'release_pub.json'), None)
    if not isinstance(j, dict) or not j.get('n'): return None
    return int.from_bytes(base64.b64decode(j['n']), 'big'), int(j.get('e') or 65537)
def release_sig_ok(data, sig):
    k = release_pub()
    if not k or not sig: return False
    n, e = k; kl = (n.bit_length() + 7) // 8
    try: s = int.from_bytes(base64.b64decode(sig), 'big')
    except Exception: return False
    if s >= n: return False
    t = _DIGEST_SHA256 + hashlib.sha256(data).digest()
    return hmac.compare_digest(pow(s, e, n).to_bytes(kl, 'big'), b'\x00\x01' + b'\xff' * (kl - len(t) - 3) + b'\x00' + t)
def _gh(url, raw=False, timeout=60):
    req = urllib.request.Request(url, headers={'User-Agent': 'Local-Brain/' + LB_VERSION, 'Accept': 'application/octet-stream' if raw else 'application/vnd.github+json'})
    with urllib.request.urlopen(req, timeout=timeout) as r: return r.read()


def update_check():
    """-> the latest release if it is newer than this one, with its checked manifest"""
    st = upd_settings()
    if st['source'] != 'github': raise RuntimeError('This hub updates from its owner\'s working copy (updates.source = local in site.json).')
    if not CFG.get('online'): raise RuntimeError('Online mode is off: updates are checked only when online.')
    if not release_pub(): raise RuntimeError('No release key in this copy (Panel\\release_pub.json), so no update could be checked.')
    if not st['repo']: raise RuntimeError(st['repo_error'])
    UPDATE['checking'] = True
    try:
        try: rel = json.loads(_gh('https://api.github.com/repos/%s/releases/latest' % st['repo'], timeout=20))
        except urllib.error.HTTPError as e:
            if e.code == 404: raise RuntimeError('%s: no release found (the repo has no release yet, or it is not public).' % st['repo'])
            raise
        assets = {a['name']: a['browser_download_url'] for a in rel.get('assets', [])}
        if 'manifest.json' not in assets or 'manifest.sig' not in assets: raise RuntimeError('the latest release has no manifest')
        body = _gh(assets['manifest.json'], raw=True); sig = _gh(assets['manifest.sig'], raw=True).decode().strip()
        if not release_sig_ok(body, sig): raise RuntimeError('the release is NOT signed with Local-Brain\'s release key: refused')
        man = json.loads(body)
        if man.get('zip') not in assets: raise RuntimeError('the release zip is missing')
        man['zip_url'] = assets[man['zip']]
        UPDATE.update(latest=man if _vt(man.get('version')) > _vt(LB_VERSION) else None, checked=time.strftime('%Y-%m-%d %H:%M'), error='')
        return UPDATE['latest']
    except Exception as e:
        UPDATE['error'] = str(e)[:300]; raise
    finally: UPDATE['checking'] = False


def update_install(man=None, why='you pressed Install'):
    """download, check, smoke-test, back up, swap, safe restart - with the watchdog ready to roll back"""
    if UPDATE['busy']: raise RuntimeError('An update is already being installed (%s).' % UPDATE['busy'])
    man = man or UPDATE.get('latest')
    if not man: raise RuntimeError('No newer version to install.')
    if _vt(LB_VERSION) < _vt(man.get('min_from') or '0'): raise RuntimeError('Version %s can only be installed from %s or newer.' % (man['version'], man['min_from']))
    def go():
        v = man['version']; d = J(UPD_DIR, v); UPDATE['busy'] = 'downloading %s' % v
        try:
            os.makedirs(d, exist_ok=True); z = J(d, man['zip'])
            data = _gh(man['zip_url'], raw=True, timeout=900)
            if hashlib.sha256(data).hexdigest() != man['zip_sha256']: raise RuntimeError('the download does not match its fingerprint: refused')
            with open(z, 'wb') as f: f.write(data)
            UPDATE['busy'] = 'checking every file'; new = J(d, 'files')
            if os.path.isdir(new): shutil.rmtree(new)
            with zipfile.ZipFile(z) as zf:
                for n in zf.namelist():
                    if n.startswith('/') or '..' in n.replace('\\', '/').split('/') or ':' in n: raise RuntimeError('unsafe file name in the release: %s' % n)
                zf.extractall(new)
            for rel, sha in man['files'].items():
                p = J(new, *rel.split('/'))
                if not os.path.isfile(p) or hashlib.sha256(open(p, 'rb').read()).hexdigest() != sha: raise RuntimeError('%s does not match the manifest: refused' % rel)
            pay = J(new, 'payload')
            UPDATE['busy'] = 'testing the new version (smoke test)'
            exe = sys.executable.replace('pythonw.exe', 'python.exe')
            r = subprocess.run([exe, J(pay, 'Tools', 'smoke.py'), J(pay, 'Panel'), '--quick', '--port', str(PORT + 300)], capture_output=True, text=True, timeout=600, creationflags=NOWIN)
            if r.returncode != 0: raise RuntimeError('the new version failed its smoke test, nothing was changed:\n' + (r.stdout or '')[-1200:])
            # Dec 7 (update gate, 94z): every check above is done; the files are swapped only when nothing is running on the
            # hub or held on the Callosum board, so an update never lands under a running job or someone's test
            if 'update_gate_wait' in globals(): update_gate_wait('Local-Brain %s' % v)
            UPDATE['busy'] = 'backing up %s' % LB_VERSION
            os.makedirs(J(ROOT, 'Old'), exist_ok=True); bak = J(ROOT, 'Old', 'Local-Brain-%s-before-%s.zip' % (LB_VERSION, v))
            with zipfile.ZipFile(bak, 'w', zipfile.ZIP_DEFLATED) as zb:
                for top in ('Panel', 'Tools', J('Neuron', 'Neuron')):
                    for rr, dirs, fs in os.walk(J(ROOT, top)):
                        dirs[:] = [x for x in dirs if x not in ('__pycache__', 'Old', 'output', 'Manual', 'logs', 'python', '_prev', '_update')]
                        for f in fs: zb.write(J(rr, f), os.path.relpath(J(rr, f), ROOT))
            UPDATE['busy'] = 'installing %s' % v
            # audit A96 (Nov 26): pending.json is written BEFORE the first file is replaced (state swapping), so a crash mid-swap
            # is found by Start-Panel (Update-Guard.ps1), which puts the backup back; "swapped" once every file is in.
            pend = {'from': LB_VERSION, 'to': v, 'backup': bak, 'at': time.strftime('%Y-%m-%d %H:%M:%S'), 'port': PORT}
            save_json(J(UPD_DIR, 'pending.json'), dict(pend, state='swapping'))
            for top in ('Panel', 'Tools', J('Neuron', 'Neuron')):
                src = J(pay, top)
                for rr, _, fs in os.walk(src):
                    for f in fs:
                        if f in UPDATE_KEEP and top == 'Panel': continue
                        t = J(ROOT, top, os.path.relpath(J(rr, f), src)); os.makedirs(os.path.dirname(t), exist_ok=True)
                        shutil.copy2(J(rr, f), t + '.new'); os.replace(t + '.new', t)
            newparts = {f for f in os.listdir(J(pay, 'Panel', 'parts')) if f.endswith('.py')}
            for f in os.listdir(J(HERE, 'parts')):                  # a part the new version no longer has must not be loaded
                if f.endswith('.py') and f not in newparts: os.replace(J(HERE, 'parts', f), J(ROOT, 'Old', '%s.removed-by-%s' % (f, v)))
            save_json(J(UPD_DIR, 'pending.json'), dict(pend, state='swapped'))
            wd = J(TOOLS, 'Rollback-Update.ps1')
            if WIN and os.path.isfile(wd):
                subprocess.Popen(['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-WindowStyle', 'Hidden', '-File', wd, '-Root', ROOT, '-Port', str(PORT),
                                  '-Want', v, '-Backup', bak, '-WaitS', '120'], creationflags=NOWIN | 0x00000008)        # DETACHED: it outlives this panel
            upd_say('%s installed (%s); restarting when nothing is running' % (v, why))
            UPDATE['busy'] = 'restarting'
            restart_when_idle(1800)
        except Exception as e:
            upd_say('update to %s stopped: %s' % (v, str(e)[:400])); UPDATE['error'] = str(e)[:400]; UPDATE['busy'] = ''
    threading.Thread(target=go, daemon=True).start()
    return {'message': 'Installing %s in the background. Nothing changes unless every check passes; if it does not start properly, the old version comes back by itself.' % man['version']}


def update_rollback():
    """'Go back to <previous version>': the newest backup in Old\\"""
    baks = sorted(glob.glob(J(ROOT, 'Old', 'Local-Brain-*-before-*.zip')), key=os.path.getmtime)
    if not baks: raise RuntimeError('No earlier version is kept in Old\\.')
    wd = J(TOOLS, 'Rollback-Update.ps1')
    if not (WIN and os.path.isfile(wd)): raise RuntimeError('The rollback helper (Tools\\Rollback-Update.ps1) is missing.')
    subprocess.Popen(['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-WindowStyle', 'Hidden', '-File', wd, '-Root', ROOT, '-Port', str(PORT),
                      '-Backup', baks[-1], '-Now'], creationflags=NOWIN | 0x00000008)
    return {'message': 'Going back to %s: Local-Brain closes and opens again in about a minute.' % re.sub(r'^Local-Brain-|-before-.*$', '', os.path.basename(baks[-1]))}


def updates_brief():
    st = upd_settings(); p = load_json(J(UPD_DIR, 'pending.json'), {}); rb = load_json(J(UPD_DIR, 'rolled-back.json'), {})
    baks = sorted(glob.glob(J(ROOT, 'Old', 'Local-Brain-*-before-*.zip')), key=os.path.getmtime)
    if st['source'] != 'github': note = 'This hub updates from its owner\'s working copy, not from GitHub (updates.source = local).'
    elif st['mode'] == 'off': note = 'Updates are off.'
    elif not CFG.get('online'): note = 'Updates are checked once a day in Online mode.'
    else: note = 'Updates are checked once a day; %s.' % ('installed by themselves when nothing is running' if st['mode'] == 'auto' else 'you are asked first')
    if st['source'] == 'github' and st['repo_error']: note = st['repo_error']
    return {'version': LB_VERSION, 'source': st['source'], 'mode': st['mode'], 'repo': st['repo'], 'latest': {k: (UPDATE['latest'] or {}).get(k) for k in ('version', 'notes', 'made')} if UPDATE['latest'] else None,
            'checked': UPDATE['checked'], 'error': UPDATE['error'], 'busy': UPDATE['busy'], 'log': UPDATE['log'][-6:], 'note': note,
            'rolled_back': rb if rb.get('at') else None, 'previous': re.sub(r'^Local-Brain-|-before-.*$', '', os.path.basename(baks[-1])) if baks else ''}


def update_loop():
    time.sleep(900)
    while True:
        try:
            st = upd_settings()
            if st['source'] == 'github' and st['mode'] != 'off' and CFG.get('online') and UPDATE['checked'][:10] != time.strftime('%Y-%m-%d'):
                man = update_check()
                if man and st['mode'] == 'auto' and not busy_jobs(): update_install(man, 'automatic, nothing was running')
                elif man: upd_say('%s is available (Ask me first): see About' % man['version'])
        except Exception as e: plog('update check: %s' % str(e)[:200])
        time.sleep(3600)


def _upd_post(h, b):
    a = b.get('action')
    if a == 'check': man = update_check(); return dict(updates_brief(), message=('%s is available.' % man['version']) if man else 'Up to date (%s).' % LB_VERSION)
    if a == 'install': return update_install()
    if a == 'rollback': return update_rollback()
    if a == 'mode':
        m = b.get('mode') if b.get('mode') in ('auto', 'ask', 'off') else 'auto'
        SITE.setdefault('updates', {})['mode'] = m; site_save(); return dict(updates_brief(), message='Saved.')
    raise RuntimeError('Unknown action.')
ext_route('GET', '/api/e/updates', lambda h, q: updates_brief())
ext_route('POST', '/api/e/updates', _upd_post)
ext_background(update_loop)
# the update that just started: tell the watchdog it is healthy by finishing pending.json
try:
    _p = load_json(J(UPD_DIR, 'pending.json'), {})
    if _p.get('state') == 'swapping':       # audit A96: the swap never finished - never report this mix as healthy
        plog('updates: WARNING the update to %s was cut off while swapping files; Start-Panel puts the backup back on the next start' % _p.get('to'))
    elif _p.get('to') == LB_VERSION:
        os.replace(J(UPD_DIR, 'pending.json'), J(UPD_DIR, 'installed-%s.json' % LB_VERSION)); plog('updates: now running %s (from %s)' % (LB_VERSION, _p.get('from')))
except OSError: pass
