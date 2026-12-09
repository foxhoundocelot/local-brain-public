# ----------------------------------------------------------------------------- block E: Local-Brain for anyone
# The hub side of the portable install (design: Panel\BUILD-BRIEF-E.md): card roles (E2), the capability table, the first-run
# page, tips, the Features page, the Paid services tab, About / licence / donate, plugins, the storage location (Cortex inside
# Local-Brain), the reference packs, and the adaptive tab order. Its page side is Panel\ui\portable.js. Every route is under
# /api/e/ and goes through the extension points (05_ext.py), so the rest of the panel did not grow.
LB_VERSION = '50.0'                     # block E. Updates (E7) compare against this.
UI_DIR = J(HERE, 'ui')
CAPS_FILE, FEAT_FILE, TIPS_FILE, PACKS_FILE = J(HERE, 'capabilities.json'), J(HERE, 'features.json'), J(HERE, 'tips.json'), J(HERE, 'reference-packs.json')
NAVUSE_FILE = J(PANEL_DIR, 'nav-use.json')
PROJECT = {'name': 'Local-Brain', 'github': 'exampleuser', 'repo': 'Local-Brain', 'licence': 'PolyForm Noncommercial 1.0.0',
           'licence_url': 'https://polyformproject.org/licenses/noncommercial/1.0.0', 'contact': '', 'donate_url': ''}
# PLACEHOLDER (the owner, Nov 27): the new project-only e-mail goes in 'contact' above (and in Local-Brain-Setup\LICENSE.md,
# README.txt, setup\Install-Hub.ps1). Tools\Cut-Release.ps1 refuses to cut a release while it is empty.
def project(k): return site('project.' + k) or PROJECT.get(k, '')


def e_owner_only(h):
    """changes from this page only (the same rule as every other change: this PC, or a signed-in PC with LAN use on) -
    audit A20: it always said yes; now it asks the same front door every POST goes through (Handler.local_only)"""
    try: return bool(h.local_only())
    except Exception: return False


# ----- card roles (E2) and what this cluster can do -----
def caps_table(): return load_json(CAPS_FILE, {'tiers': [], 'jobs': {}})
def tier_for(vram_gb, arch='x64'):
    t = caps_table()
    for row in t.get('tiers', []):
        if row.get('arch') == 'arm64' and str(arch).lower() not in ('arm64', 'aarch64'): continue
        if row.get('arch') == 'x64' and str(arch).lower() in ('arm64', 'aarch64'): continue
        if row.get('vram_min', 0) <= (vram_gb or 0) <= row.get('vram_max', 999): return row
    return None
def roles_state():
    gs = HW.get('gpus') or []
    roles = {}
    for r in ('pictures', 'chat', 'small'):
        e = _role_entry(r); g = gpu_role(r)
        roles[r] = {'card': (e or {}).get('name') or '', 'label': role_label(r) if e else '', 'online': bool(g), 'mem_gb': role_mem_gb(r, 0) if e else 0}
    top = max([(g.get('mem_total') or 0) / 1024 for g in gs] + [0])
    note = '' if gs else 'No NVIDIA card was found on this PC: it coordinates. Local chat goes to the Neurons, then to the online services (in Online mode).'
    if gs and roles_shared(): note = 'One card does everything here: the chat AI and the pictures take turns on it.'
    return {'roles': roles, 'cards': [{'index': g.get('index'), 'name': g.get('name'), 'mem_gb': round((g.get('mem_total') or 0) / 1024, 1)} for g in gs],
            'scanned': site('gpu_roles.scanned') or '', 'tier': tier_for(top), 'note': note}
def roles_set(body):
    """The owner moves a role to another card from the Services page"""
    role = body.get('role')
    if role not in ('pictures', 'chat', 'small'): raise RuntimeError('Pick a role: pictures, chat or small.')
    idx = body.get('index')
    if idx in (None, '', 'none'):
        SITE.setdefault('gpu_roles', {})[role] = None
    else:
        g = next((g for g in HW.get('gpus') or [] if str(g.get('index')) == str(idx)), None)
        if not g: raise RuntimeError('No card with that number.')
        SITE.setdefault('gpu_roles', {})[role] = {'name': g['name'], 'index': g['index'], 'mem_gb': round((g.get('mem_total') or 0) / 1024, 1)}
    site_save()
    return {'message': 'Saved. Restart the chat AI and ComfyUI (Services page) for the change to take effect.', **roles_state()}
def cluster_can():
    """for the Features page: which job each PC can do, from the hub's cards, each Neuron's heartbeat and the Models inventory"""
    t = caps_table(); jobs = t.get('jobs', {}); out = {}
    hub = [g for g in HW.get('gpus') or []]
    hub_vram = max([(g.get('mem_total') or 0) / 1024 for g in hub] + [0])
    ram = (HW.get('ram_total') or 0)
    def fits(needs, vram, ram_gb, page_gb=None, have_engine=True):
        if needs.get('vram_gb') and vram + 0.05 < needs['vram_gb']: return False
        if needs.get('ram_gb') and ram_gb and ram_gb + 0.5 < needs['ram_gb']: return False
        if needs.get('pagefile_gb') and page_gb is not None and page_gb < needs['pagefile_gb']: return False
        return have_engine
    for jid, j in jobs.items():
        where = []
        n = j.get('needs') or {}
        if fits(n, hub_vram, ram, None, True) or jid in ('chat', 'storage', 'reference', 'bench') and jid != 'bench':
            where.append(hub_name())
        for nid, live in list(NODES.items()):
            b = live.get('beat') or {}; hw = b.get('hw') or {}
            vram = max([(g.get('mem_total') or 0) / 1024 for g in hw.get('gpus') or []] + [0])
            eng = not n.get('engine') or any(r.get('engine') == n['engine'] for r in b.get('roles') or [])
            if jid == 'bench' and 'bench' not in [t for t in ((site('pcs', {}) or {}).get(str(b.get('name', '')).upper(), {}) or {}).get('tags', [])] \
                    and b.get('profile') != 'bench': continue
            if fits(n, vram, hw.get('ram_total') and hw['ram_total'] / 1024, hw.get('pagefile_gb'), eng): where.append(node_label(nid) or b.get('name', nid))
        out[jid] = where
    return out


# ----- features (decision 9) -----
def features_state():
    data = load_json(FEAT_FILE, {'features': []}); on = site('features', {}) or {}; can = cluster_can()
    rows = []
    for f in data.get('features', []):
        where = can.get(f.get('job'), []) if f.get('job') else []
        rows.append(dict(f, on=bool(on.get(f['id'], f['id'] == 'chat')), where=where, can=bool(where) or f['install'].get('kind') in ('refpacks', 'none'),
                         status=feature_check(f)))
    return {'features': rows, 'about': data.get('about', '')}
def feature_check(f):
    c = f.get('check')
    try:
        if c in ('llama', 'comfy', 'embed', 'reference'): return 'running' if svc_running(c) else 'installed' if SERVICES[c]['cmd']()[0] else 'not installed'
        if c == 'whisper': return 'installed' if whisper_exe() and ffmpeg_exe() else TRANS.get('install') or 'not installed'
        if c == 'ghidra': return 'installed' if ghidra_info() else 'not installed'
    except Exception as e: return 'not installed (%s)' % str(e)[:60]
    return ''
def feature_set(fid, on):
    data = load_json(FEAT_FILE, {'features': []})
    f = next((x for x in data.get('features', []) if x['id'] == fid), None)
    if not f: raise RuntimeError('No such feature.')
    SITE.setdefault('features', {})[fid] = bool(on); site_save()
    if not on:
        return {'message': '%s is off. Its files stay on disk; delete them from the Models page if you want the space back.' % f['title']}
    ins = f.get('install') or {}; k = ins.get('kind')
    if k == 'call' and ins.get('fn') in ('trans_install', 'vision_install'):
        r = globals()[ins['fn']](); return {'message': '%s is on. %s' % (f['title'], (r or {}).get('message', 'Installing in the background.'))}
    if k == 'script':
        p = J(TOOLS, ins['script'])
        if not os.path.isfile(p): return {'message': '%s is on. Its installer (%s) is not in Tools on this PC: run it from the Local-Brain setup folder.' % (f['title'], ins['script'])}
        if not WIN: return {'message': '%s is on (demo: the installer would run now).' % f['title']}
        cmd = ['cmd', '/c', 'start', '', p] if p.lower().endswith('.bat') else ['cmd', '/c', 'start', '', 'powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', p]
        subprocess.Popen(cmd, cwd=TOOLS)
        return {'message': '%s is on. Its installer opened in its own window: follow it there.' % f['title']}
    if k == 'node_models':
        return {'message': '%s is on. Needed on the PC that will make it: %s. %s' % (f['title'], ', '.join(x['file'] for x in ins.get('files', [])), ins.get('note') or 'Get them from the Models page on that PC\'s row.')}
    return {'message': '%s is on. %s' % (f['title'], ins.get('note') or '')}
def features_pages_hidden():
    """nav pages to hide because every feature that uses them is off (pages no feature lists always show)"""
    data = load_json(FEAT_FILE, {'features': []}); on = site('features', None)
    if on is None:
        if site('first_run_done'): return []    # an existing cluster that never used this page: show everything
        on = {}                                  # a new install: only what is turned on shows (local chat to start with)
    pages = {}
    for f in data.get('features', []):
        for p in f.get('pages', []): pages.setdefault(p, []).append(bool(on.get(f['id'], f['id'] == 'chat')))
    return sorted(p for p, v in pages.items() if not any(v))


# ----- paid services (decision 10): nothing paid runs without an entry here -----
UNLOCKS = {'claude': '/adviser, Claude reviews of assets and cards, the Coder agent, Hybrid mode answers',
           'gemini_api': "Gemini on your Pro plan's monthly API credits: Hybrid mode answers and Auto, stops at your monthly budget",
           'deepseek': 'a cheap paid model as the last step of Auto',
           'custom': 'an extra model in the chat list and in Hybrid mode'}
def _mask(k): return ('••••' + k[-4:]) if k and len(k) > 8 else ('set' if k else '')
def paid_state():
    rows = []
    for pr in presets()['chat']:
        if not pr.get('paid'): continue
        c = (CFG.get('providers') or {}).get(pr['id'], {})
        rows.append({'id': pr['id'], 'name': pr['name'], 'note': pr.get('note', ''), 'keys_page': pr.get('keys_page', ''), 'key': _mask(c.get('key', '')),
                     'model': c.get('model') or pr.get('default_model', ''), 'unlocks': UNLOCKS.get(pr['id'], UNLOCKS['custom']), 'custom': bool(pr.get('custom'))})
    logins = [{'id': 'claude_code', 'name': 'Claude Code (your Claude plan)', 'installed': bool(claude_code_exe()),
               'unlocks': 'the Coder agent: real code changes in your project folders', 'how': 'Install: irm https://claude.ai/install.ps1 | iex   then run "claude" once to log in.'},
              {'id': 'gemini_cli', 'name': 'Gemini (your Google account)', 'installed': bool(shutil.which('gemini') or shutil.which('antigravity')),
               'unlocks': 'Gemini pictures and chat through your own Google account', 'how': 'Install the Gemini command-line tool and log in once.'}]
    return {'services': rows, 'logins': logins, 'mode': CFG.get('mode', 'offline'),
            'note': 'Nothing paid is used unless it is added here and the mode is Hybrid. Keys stay in panel-config.json on this PC.'}
def paid_post(b):
    a = b.get('action')
    if a == 'key':
        pr, c = provider(b.get('id'))
        if not pr.get('paid'): raise RuntimeError('That is not a paid service.')
        c['key'] = str(b.get('key') or '').strip()
        if b.get('model'): c['model'] = str(b['model'])[:120]
        save_json(CFG_FILE, CFG); return {'message': 'Saved.' if c['key'] else 'Key removed.'}
    if a == 'add':
        name = ' '.join(str(b.get('name') or '').split())[:60]; base = str(b.get('base') or '').strip().rstrip('/')
        if len(name) < 2 or not re.match(r'^https://[\w.-]+(:\d+)?(/[\w./-]*)?$', base): raise RuntimeError('Give a name and the https address of an OpenAI-style API (ending in /v1).')
        pid = 'custom-' + re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')[:30]
        p = load_json(PRESET_FILE, DEFAULT_PRESETS)
        p['chat'] = [x for x in p.get('chat', []) if x.get('id') != pid] + [{'id': pid, 'name': name, 'where': 'online', 'kind': 'openai', 'base': base, 'paid': True, 'custom': True,
                                                                           'note': 'Your own OpenAI-style service. Paid: used only in Hybrid mode or when you pick it.'}]
        save_json(PRESET_FILE, p)
        c = CFG.setdefault('providers', {}).setdefault(pid, {}); c['key'] = str(b.get('key') or '').strip()
        if b.get('model'): c['model'] = str(b['model'])[:120]
        save_json(CFG_FILE, CFG); return {'message': '%s added.' % name}
    if a == 'remove':
        pid = str(b.get('id') or '')
        if not pid.startswith('custom-'): raise RuntimeError('Only services you added yourself can be removed; clear the key for the others.')
        p = load_json(PRESET_FILE, DEFAULT_PRESETS); p['chat'] = [x for x in p.get('chat', []) if x.get('id') != pid]; save_json(PRESET_FILE, p)
        (CFG.get('providers') or {}).pop(pid, None); save_json(CFG_FILE, CFG); return {'message': 'Removed.'}
    raise RuntimeError('Unknown action.')


# ----- first run (decision 1, 5, 6) -----
def firstrun_state():
    u = users_load().get(OWNER_ID, {})
    st = storage_state()
    return {'done': bool(site('first_run_done')), 'owner': {'account': u.get('name', ''), 'name': site('owner.name', ''), 'pin': bool(u.get('pin')), 'skills': site('owner.skills', '')},
            'mode': CFG.get('mode', 'offline'), 'storage': st, 'packs': refpacks_state(), 'roles': roles_state(), 'hub': hub_name(),
            'tips': load_json(TIPS_FILE, {}).get('first', [])}
def firstrun_post(b):
    a = b.get('action')
    if a == 'owner':
        acct = ' '.join(str(b.get('account') or '').split())[:30]; name = ' '.join(str(b.get('name') or '').split())[:40] or acct
        pin = str(b.get('pin') or '').strip()
        if len(acct) < 2: raise RuntimeError('Name your account (2 to 30 letters).')
        if not re.match(r'^\d{4,12}$', pin): raise RuntimeError('Pick a PIN of 4 to 12 digits. It keeps other people in the house out of your account.')
        with USERS_LOCK:
            u = load_json(USERS_FILE, {}) or {}; u.setdefault(OWNER_ID, {'owner': True, 'created': time.strftime('%Y-%m-%d %H:%M')})['name'] = acct; save_json(USERS_FILE, u)
        user_set(OWNER_ID, pin=pin)
        SITE.setdefault('owner', {}).update(account=acct, name=name)
        if b.get('skills') is not None: SITE['owner']['skills'] = str(b.get('skills'))[:3000]
        if b.get('hub'): SITE.setdefault('hub', {})['name'] = ' '.join(str(b['hub']).split())[:30]
        SITE.setdefault('hub', {}).setdefault('host', (socket.gethostname() or '').upper())
        site_save(); return {'message': 'Saved. You are %s.' % acct}
    if a == 'mode':
        m = b.get('mode') if b.get('mode') in ('offline', 'free', 'hybrid') else 'offline'
        CFG['mode'] = m; CFG['online'] = m != 'offline'; save_json(CFG_FILE, CFG); return {'message': 'Mode: %s.' % m}
    if a == 'done':
        SITE['first_run_done'] = True; site_save(); return {'message': 'All set.'}
    raise RuntimeError('Unknown step.')


# ----- storage: Cortex inside Local-Brain (decision 4) -----
STORE_JOB = {'running': False, 'done': 0, 'total': 0, 'note': '', 'error': ''}
def _drive(p): return (os.path.splitdrive(os.path.abspath(p))[0] or '/').upper()
def storage_state():
    root = site('storage.root') or ''
    where = site('storage.where') or ('pcs' if site_pcs('storage') else 'this')
    same = bool(root) and _drive(root) == _drive(ROOT)
    return {'where': where, 'root': root, 'storage_pc': storage_name() if site_pcs('storage') else '',
            'folders': {k: site('storage.' + k) for k in ('brain_mirror', 'asset_sync', 'reference_dir', 'backups')},
            'same_drive': same, 'warn': ('This folder is on the same drive as Local-Brain (%s). A backup there does not survive that drive dying: pick another drive if you have one.' % _drive(ROOT)) if same else '',
            'drives': drives_free(), 'job': dict(STORE_JOB)}
def drives_free():
    out = []
    if WIN:
        for L in 'CDEFGHIJKLMNOPQRSTUVWXYZ':
            d = L + ':\\'
            if os.path.exists(d):
                try: u = shutil.disk_usage(d); out.append({'drive': d, 'free_gb': round(u.free / 2**30), 'total_gb': round(u.total / 2**30)})
                except OSError: pass
    else:
        u = shutil.disk_usage('/'); out.append({'drive': '/', 'free_gb': round(u.free / 2**30), 'total_gb': round(u.total / 2**30)})
    return out
def storage_set_local(path):
    """'On this PC': the hub keeps the storage role. Makes Backups, Generated, Brain-Mirror and Reference in the chosen folder."""
    path = os.path.abspath(str(path or '').strip().strip('"'))
    if len(path) < 3: raise RuntimeError('Pick a folder.')
    for sub in ('Backups', 'Generated', 'Brain-Mirror', J('Reference', 'Archives')): os.makedirs(J(path, sub), exist_ok=True)
    st = SITE.setdefault('storage', {})
    st.update(where='this', root=path, brain_mirror=[J(path, 'Brain-Mirror')], asset_sync=[J(path, 'Generated')], reference_dir=J(path, 'Reference'), backups=J(path, 'Backups'))
    if not CFG.get('backup_target'): CFG['backup_target'] = J(path, 'Backups'); save_json(CFG_FILE, CFG)
    site_save()
    return dict(storage_state(), message='Storage is on this PC in %s.%s' % (path, (' ' + storage_state()['warn']) if storage_state()['warn'] else ''))
def storage_move(dest):
    """'Move storage to <PC>': copies the storage folders to a Cortex share, checks every file, then switches site.json over"""
    src = site('storage.root')
    if not src or not os.path.isdir(src): raise RuntimeError('Storage is not on this PC, so there is nothing to move.')
    dest = str(dest or '').strip().strip('"')
    if not dest.startswith('\\\\') and not re.match(r'^[A-Za-z]:\\', dest): raise RuntimeError('Give the storage PC\'s shared folder, like \\\\STORAGE-PC\\Cluster.')
    if STORE_JOB['running']: raise RuntimeError('A move is already running.')
    def go():
        STORE_JOB.update(running=True, done=0, total=0, note='counting files', error='')
        try:
            files = [J(r, f) for r, _, fs in os.walk(src) for f in fs]
            STORE_JOB['total'] = len(files)
            for f in files:
                rel = os.path.relpath(f, src); t = J(dest, rel)
                os.makedirs(os.path.dirname(t), exist_ok=True)
                if not (os.path.isfile(t) and os.path.getsize(t) == os.path.getsize(f)):
                    shutil.copy2(f, t + '.part'); os.replace(t + '.part', t)
                if os.path.getsize(t) != os.path.getsize(f): raise RuntimeError('copy of %s does not match' % rel)
                STORE_JOB['done'] += 1; STORE_JOB['note'] = rel[-80:]
            st = SITE.setdefault('storage', {})
            st.update(where='pcs', root=dest, brain_mirror=[J(dest, 'Brain-Mirror')], asset_sync=[J(dest, 'Generated')], reference_dir=J(dest, 'Reference'), backups=J(dest, 'Backups'), moved_from=src)
            if CFG.get('backup_target') == J(src, 'Backups'): CFG['backup_target'] = J(dest, 'Backups'); save_json(CFG_FILE, CFG)
            site_save(); STORE_JOB['note'] = 'moved and checked: %d files. The old copy in %s is kept until you delete it.' % (len(files), src)
            plog('storage moved to %s (%d files)' % (dest, len(files)))
        except Exception as e: STORE_JOB['error'] = str(e)[:300]; plog('storage move failed: %r' % e)
        finally: STORE_JOB['running'] = False
    threading.Thread(target=go, daemon=True).start()
    return {'message': 'Copying to %s. Nothing changes over until every file is checked.' % dest}


# ----- reference packs (decision 5): a checklist, nothing ticked by default -----
PACK_JOB = {'running': False, 'pack': '', 'file': '', 'done_mb': 0, 'total_mb': 0, 'log': [], 'stop': False}
def refpacks_state():
    d = load_json(PACKS_FILE, {'packs': []}); arch = J(REF_DIR, 'Archives'); have = set()
    if os.path.isdir(arch):
        for r, _, fs in os.walk(arch): have |= {f for f in fs if f.endswith('.zim')}
    free = None
    try: os.makedirs(arch, exist_ok=True); free = round(shutil.disk_usage(arch).free / 2**30)
    except OSError: pass
    packs = [{'id': p['id'], 'title': p['title'], 'what': p['what'], 'gb': round(p['mb'] / 1024, 1), 'files': len(p['files']),
              'have': sum(1 for f in p['files'] if f['file'] in have)} for p in d.get('packs', [])]
    return {'packs': packs, 'folder': arch, 'free_gb': free, 'about': d.get('about', ''), 'job': {k: v for k, v in PACK_JOB.items() if k != 'stop'},
            'server': os.path.isfile(J(REF_DIR, 'kiwix-tools', 'kiwix-serve.exe'))}
def _fetch(url, dest, on_bytes=None):
    """download with resume (.part) - only from download.kiwix.org"""
    if urllib.parse.urlparse(url).hostname != 'download.kiwix.org': raise RuntimeError('not a Kiwix address')
    part = dest + '.part'; have = os.path.getsize(part) if os.path.isfile(part) else 0
    req = urllib.request.Request(url, headers={'User-Agent': 'Local-Brain', **({'Range': 'bytes=%d-' % have} if have else {})})
    with urllib.request.urlopen(req, timeout=60) as r, open(part, 'ab' if have and r.status == 206 else 'wb') as f:
        while True:
            if PACK_JOB['stop']: raise RuntimeError('stopped')
            b = r.read(1 << 20)
            if not b: break
            f.write(b)
            if on_bytes: on_bytes(len(b))
    os.replace(part, dest)
def refpacks_get(ids):
    if not CFG.get('online'): raise RuntimeError('Online mode is off: the packs download from download.kiwix.org.')
    if PACK_JOB['running']: raise RuntimeError('Already downloading %s.' % PACK_JOB['pack'])
    d = load_json(PACKS_FILE, {'packs': []}); packs = [p for p in d.get('packs', []) if p['id'] in (ids or [])]
    if not packs: return {'message': 'Nothing ticked: no reference packs. You can add them later on the Library page.'}
    arch = J(REF_DIR, 'Archives'); os.makedirs(arch, exist_ok=True)
    need = sum(p['mb'] for p in packs) / 1024; free = shutil.disk_usage(arch).free / 2**30
    if need + 20 > free: raise RuntimeError('Those packs need about %.0f GB and %s has %.0f GB free (20 GB is kept spare). Untick some, or move the storage to a bigger drive.' % (need, arch, free))
    def go():
        PACK_JOB.update(running=True, stop=False, done_mb=0, total_mb=sum(p['mb'] for p in packs), log=[])
        say = lambda m: (PACK_JOB['log'].append('%s  %s' % (time.strftime('%H:%M:%S'), m)), plog('reference packs: ' + m))
        try:
            kd = J(REF_DIR, 'kiwix-tools')
            if not os.path.isfile(J(kd, 'kiwix-serve.exe')) and WIN:
                z = J(REF_DIR, 'kiwix-tools.zip'); say('the Kiwix server'); _fetch(d['server'], z)
                with zipfile.ZipFile(z) as zf: zf.extractall(kd)
                for r, _, fs in os.walk(kd):
                    for f in fs:
                        if f.lower().endswith(('.exe', '.dll')) and r != kd: shutil.copy2(J(r, f), J(kd, f))
                os.remove(z)
            for p in packs:
                PACK_JOB['pack'] = p['title']
                for f in p['files']:
                    dest = J(arch, f['file'])
                    if os.path.isfile(dest): PACK_JOB['done_mb'] += f['mb']; continue
                    if shutil.disk_usage(arch).free / 2**30 < f['mb'] / 1024 + 20: say('skipped %s: the drive would have under 20 GB left' % f['file']); continue
                    PACK_JOB['file'] = f['file']; url = '%s/%s/%s' % (d['base'], f['folder'], f['file'])
                    try:
                        want = urllib.request.urlopen(urllib.request.Request(url + '.sha256', headers={'User-Agent': 'Local-Brain'}), timeout=30).read().decode().split()[0].lower()
                    except Exception: want = ''
                    _fetch(url, dest, lambda n: PACK_JOB.update(done_mb=PACK_JOB['done_mb'] + n / 2**20))
                    if want:
                        h = hashlib.sha256()
                        with open(dest, 'rb') as fh:
                            for blk in iter(lambda: fh.read(1 << 22), b''): h.update(blk)
                        if h.hexdigest() != want: os.remove(dest); say('%s failed its checksum and was deleted' % f['file']); continue
                    say('%s ready' % f['file'])
            say('done. The reference library service picks the new books up when it restarts (Services page).')
        except Exception as e: say('stopped: %s' % str(e)[:200])
        finally: PACK_JOB.update(running=False, pack='', file='')
    threading.Thread(target=go, daemon=True).start()
    return {'message': 'Downloading %d pack%s (about %.0f GB) to %s.' % (len(packs), '' if len(packs) == 1 else 's', need, arch)}


# ----- tabs: tips, hints and the adaptive order -----
NAV_PINNED = ['make', 'queue']          # The owner: Make first, Asset queue second, always
def navuse_state():
    d = load_json(NAVUSE_FILE, {'counts': {}})
    return {'counts': d.get('counts', {}), 'pinned': NAV_PINNED, 'adaptive': CFG.get('nav_adaptive', True), 'hidden': sorted(set(features_pages_hidden()) | set(style_pages_hidden())),
            'hints': load_json(TIPS_FILE, {}).get('pages', {}), 'seen': site('hints_seen', []) or []}
def navuse_post(b):
    a = b.get('action')
    if a == 'open':
        p = re.sub(r'[^a-z_]', '', str(b.get('page') or ''))[:20]
        if not p: return {}
        with LOCK:
            d = load_json(NAVUSE_FILE, {'counts': {}}); c = d.setdefault('counts', {})
            day = time.strftime('%Y-%m-%d')
            if d.get('day') != day:                     # yesterday's use counts a little less each day, so the order follows what you do now
                for k in c: c[k] = round(c[k] * 0.97, 2)
                d['day'] = day
            c[p] = round(c.get(p, 0) + 1, 2); save_json(NAVUSE_FILE, d)
        return {}
    if a == 'reset': save_json(NAVUSE_FILE, {'counts': {}}); return {'message': 'Tab order reset.'}
    if a == 'adaptive': CFG['nav_adaptive'] = bool(b.get('on')); save_json(CFG_FILE, CFG); return {'message': 'Saved.'}
    if a == 'hint_seen':
        p = re.sub(r'[^a-z_]', '', str(b.get('page') or ''))[:20]
        s = set(site('hints_seen', []) or []); s.add(p); SITE['hints_seen'] = sorted(s); site_save(); return {}
    raise RuntimeError('Unknown action.')


# ----- about: licence, donations, "using this at work?" (decisions 11, 12) -----
def about_state():
    return {'name': project('name'), 'version': LB_VERSION, 'licence': project('licence'), 'licence_url': project('licence_url'),
            'github': 'https://github.com/%s/%s' % (project('github'), project('repo')), 'contact': project('contact'), 'donate_url': project('donate_url'),
            'work': 'Using Local-Brain at work or in a business needs permission: email %s. During the early period that permission is free.' % project('contact'),
            'others': 'Local-Brain does not include anyone else\'s software or models. Each one (LM Studio, ComfyUI, ffmpeg, Kiwix, every model) is downloaded '
                      'from its own source when you turn it on, under its own licence. Some models are themselves for non-commercial use only: check before using them for work.',
            'credits': load_json(J(HERE, 'credits.json'), {}), 'updates': updates_brief() if 'updates_brief' in globals() else {}}


# ----- plugins (decision 8) -----
PLUGINS = {}                        # id -> {'meta', 'dir', 'builtin', 'on', 'loaded', 'error', 'pages': [...]}
PLUGIN_DIRS = [(J(HERE, 'plugins'), True), (J(ROOT, 'Plugins'), False)]
class PluginAPI:
    """what a plugin may use: these extension points and nothing else (api version 1)"""
    version = EXT_API
    def __init__(self, pid, d): self.id, self.dir = pid, d
    def _p(self, path):
        if not (path.startswith('/api/p/%s/' % self.id) or path.startswith('/p/%s/' % self.id) or path in ('/api/p/' + self.id, '/p/' + self.id)):
            raise ValueError('plugin routes must start with /api/p/%s/ or /p/%s/' % (self.id, self.id))
        return path
    def route(self, method, path, fn, prefix=False): ext_route(method, self._p(path), fn, prefix)
    def runner_tool(self, name, fn): ext_runner_tool('p_%s_%s' % (self.id, name), fn)
    def chat_tool(self, name, spec): CHAT_TOOLS['p_%s_%s' % (self.id, name)] = spec
    def agent_tool(self, name, spec): AGENT_TOOLS['p_%s_%s' % (self.id, name)] = spec
    def capability(self, kind, entry):
        if kind in CAPS and not CAPS[kind].get('plugin'): raise ValueError('%s is a built-in capability' % kind)
        CAPS[kind] = dict(entry, plugin=self.id, pcs=entry.get('pcs', []))
    def busy_check(self, fn): ext_busy_check(fn)
    def background(self, fn): ext_background(fn)
    def page_script(self, url): ext_page_script(self._p(url))
    def nav_page(self, page_id, title): PLUGINS[self.id].setdefault('pages', []).append({'id': re.sub(r'[^a-z0-9_]', '', page_id.lower())[:20], 'title': title[:30]})
    # api 2 (Dec 4, modular-core). Plugins load in 94_addons.py, after the Board Room parts, so these exist by then.
    def mcp_tool(self, name, spec): ext_mcp_tool(name, spec, by=self.id)
    def room_command(self, verb, fn, help='', parse=None): room_command_add(verb, fn, help=help, parse=parse, by=self.id)
    def room_preset(self, pid, spec): return room_preset_add(pid, spec, by=self.id)
    def pipeline_step(self, kind, fn, spec=None): ext_pipeline_step(kind, fn, spec, by=self.id)
    def site(self, path, default=None): return site(path, default)
    def cfg(self):
        return CFG.setdefault('plugin_cfg', {}).setdefault(self.id, {})
    def save_cfg(self): save_json(CFG_FILE, CFG)
    def log(self, msg): plog('plugin %s: %s' % (self.id, msg))
    def file(self, name):
        p = os.path.realpath(J(self.dir, name))
        if not inside(p, self.dir): raise ValueError('outside the plugin folder')
        return p
def _plugin_default_on(builtin, meta):
    """a plugin nobody switched yet: third-party ones are off; built-in ones follow plugin.json default_on (true by default).
    Dec 4 (modular-core): default_on "legacy" = on only for an install with no style saved (a hub from before the styles), so the
    owner's own add-ons stay on there and a new install starts with them off (the Plugins page or Setup turns them on)."""
    if not builtin: return False
    d = meta.get('default_on', True)
    if d == 'legacy': return site('install.profile') not in ('solo', 'home', 'studio')
    return bool(d)
def plugins_scan():
    on = site('plugins', {}) or {}
    for base, builtin in PLUGIN_DIRS:
        if not os.path.isdir(base): continue
        for pid in sorted(os.listdir(base)):
            d = J(base, pid); meta = load_json(J(d, 'plugin.json'), None)
            if not isinstance(meta, dict) or pid.startswith(('_', '.')) or not re.match(r'^[a-z0-9_-]{2,30}$', pid): continue
            if pid in PLUGINS:                     # already known: keep its loaded state, only refresh the on/off switch
                if PLUGINS[pid]['dir'] == d: PLUGINS[pid]['on'] = bool(on.get(pid, _plugin_default_on(builtin, meta))); PLUGINS[pid]['meta'] = meta
                continue
            PLUGINS[pid] = {'meta': meta, 'dir': d, 'builtin': builtin, 'on': bool(on.get(pid, _plugin_default_on(builtin, meta))),
                            'loaded': False, 'error': '', 'pages': []}
def plugins_load():
    plugins_scan()
    for pid, p in PLUGINS.items():
        if not p['on'] or p['loaded']: continue
        m = p['meta']
        if int(m.get('api', 1)) > EXT_API: p['error'] = 'needs a newer Local-Brain (plugin api %s, this one has %s)' % (m.get('api'), EXT_API); continue
        if m.get('app', 'hub') not in ('hub', 'any'): continue
        f = J(p['dir'], 'plugin.py')
        try:
            # Dec 4 (modular-core): a built-in add-on (Panel\plugins) may bring whole panel parts ("parts": [...] in plugin.json,
            # files in its parts\ folder). They run in the panel's own namespace, in the order given, like Panel\parts\*.py.
            for part in m.get('parts') or []:
                if not p['builtin']: raise PermissionError('only add-ons that come with Local-Brain may bring panel parts')
                pf = os.path.realpath(J(p['dir'], 'parts', str(part)))
                if not inside(pf, p['dir']) or not pf.endswith('.py'): raise ValueError('bad part name %r' % part)
                with open(pf, encoding='utf-8') as fh: exec(compile(fh.read(), pf, 'exec'), globals())
        except Exception as e:
            p['error'] = repr(e)[:300]; plog('add-on %s: a part failed: %r' % (pid, e)); continue
        if not os.path.isfile(f): p['loaded'] = True; plog('add-on %s %s loaded (parts)' % (pid, m.get('version', ''))); continue
        try:
            ns = {'__name__': 'plugin_' + pid, '__file__': f}
            with open(f, encoding='utf-8') as fh: exec(compile(fh.read(), f, 'exec'), ns)
            if 'setup' in ns: ns['setup'](PluginAPI(pid, p['dir']))
            p['loaded'] = True; plog('plugin %s %s loaded%s' % (pid, m.get('version', ''), ' (from Local-Brain)' if p['builtin'] else ''))
        except Exception as e:
            p['error'] = repr(e)[:300]; plog('plugin %s failed: %r' % (pid, e))
def plugins_state():
    plugins_scan()
    return {'api': EXT_API, 'plugins': [{'id': k, 'name': v['meta'].get('name', k), 'version': v['meta'].get('version', ''), 'author': v['meta'].get('author', ''),
                                         'what': v['meta'].get('what', ''), 'needs': v['meta'].get('needs', {}), 'permissions': v['meta'].get('permissions', []),
                                         'app': v['meta'].get('app', 'hub'), 'builtin': v['builtin'], 'on': v['on'], 'loaded': v['loaded'], 'error': v['error'],
                                         'pages': v.get('pages', []), 'repo': v['meta'].get('repo', '')} for k, v in sorted(PLUGINS.items())],
            'folder': J(ROOT, 'Plugins'),
            'warning': 'A plugin is a program with the same rights as Local-Brain: it can read and change your files. Install only plugins you trust. '
                       'Nothing is ever installed by itself: only you can add one, from a folder or a GitHub address you type.'}
def plugin_install(src):
    """from a folder on this PC, or a GitHub address (owner/repo): copied to Plugins\\<id>, OFF until the owner turns it on"""
    src = str(src or '').strip().strip('"')
    tmp = None
    try:
        m = re.match(r'^(?:https://github\.com/)?([\w.-]+)/([\w.-]+?)(?:\.git)?/?$', src)
        if m and not os.path.isdir(src):
            if not CFG.get('online'): raise RuntimeError('Online mode is off: a GitHub plugin downloads from github.com.')
            tmp = J(ROOT, 'Updates', 'plugin-%d' % int(time.time())); os.makedirs(tmp, exist_ok=True)
            z = J(tmp, 'p.zip')
            req = urllib.request.Request('https://codeload.github.com/%s/%s/zip/HEAD' % (m.group(1), m.group(2)), headers={'User-Agent': 'Local-Brain'})
            with urllib.request.urlopen(req, timeout=60) as r, open(z, 'wb') as f: shutil.copyfileobj(r, f)
            with zipfile.ZipFile(z) as zf:
                for n in zf.namelist():
                    if n.startswith('/') or '..' in n.replace('\\', '/').split('/'): raise RuntimeError('the download has unsafe file names')
                zf.extractall(tmp)
            found = [r for r, _, fs in os.walk(tmp) if 'plugin.json' in fs]
            if not found: raise RuntimeError('That repository has no plugin.json.')
            src = found[0]; repo = '%s/%s' % (m.group(1), m.group(2))
        else: repo = ''
        meta = load_json(J(src, 'plugin.json'), None)
        if not isinstance(meta, dict): raise RuntimeError('No plugin.json in %s.' % src)
        pid = re.sub(r'[^a-z0-9_-]', '', str(meta.get('id') or os.path.basename(src)).lower())[:30]
        if len(pid) < 2: raise RuntimeError('plugin.json needs an "id".')
        if any(J(b, pid) == src for b, _ in PLUGIN_DIRS): raise RuntimeError('That plugin is already installed.')
        if pid in PLUGINS and PLUGINS[pid]['builtin']: raise RuntimeError('%s is a built-in plugin name.' % pid)
        dest = J(ROOT, 'Plugins', pid)
        if os.path.isdir(dest): shutil.move(dest, J(ROOT, 'Old', 'plugins', '%s-%s' % (pid, time.strftime('%Y%m%d-%H%M%S'))))
        shutil.copytree(src, dest)
        if repo:
            meta['repo'] = meta.get('repo') or repo; save_json(J(dest, 'plugin.json'), meta)
        SITE.setdefault('plugins', {})[pid] = False; site_save(); PLUGINS.pop(pid, None); plugins_scan()
        return {'message': '%s installed, and OFF. Check who made it and what it asks for, then turn it on.' % meta.get('name', pid), 'id': pid}
    finally:
        if tmp: shutil.rmtree(tmp, ignore_errors=True)
def plugin_set(pid, on):
    plugins_scan()
    if pid not in PLUGINS: raise RuntimeError('No such plugin.')
    SITE.setdefault('plugins', {})[pid] = bool(on); site_save(); PLUGINS[pid]['on'] = bool(on)
    if on and not PLUGINS[pid]['loaded']: plugins_load()
    return {'message': '%s is %s.%s' % (PLUGINS[pid]['meta'].get('name', pid), 'on' if on else 'off', '' if on else ' It stops completely at the next restart of Local-Brain.')}


# ----- routes -----
def _e_get(h, q):
    p = h.path.split('?')[0]
    if p == '/api/e/roles': return roles_state()
    if p == '/api/e/capabilities': return dict(caps_table(), can=cluster_can())
    if p == '/api/e/features': return features_state()
    if p == '/api/e/paid': return paid_state()
    if p == '/api/e/firstrun': return firstrun_state()
    if p == '/api/e/storage': return storage_state()
    if p == '/api/e/refpacks': return refpacks_state()
    if p == '/api/e/nav': return navuse_state()
    if p == '/api/e/about': return about_state()
    if p == '/api/e/plugins': return plugins_state()
    if p == '/api/e/site':
        return {'hub': hub_name(), 'owner': owner_name(), 'account': owner_account(), 'first_run_done': bool(site('first_run_done')), 'version': LB_VERSION,
                'pcs': {k: {'nick': v.get('nick', ''), 'tags': v.get('tags', [])} for k, v in (site('pcs', {}) or {}).items() if isinstance(v, dict)}}
    return None
def _e_post(h, b):
    p = h.path.split('?')[0]
    if p == '/api/e/roles':
        if b.get('action') == 'scan': return dict(roles_state() if gpu_roles_scan() is not None else {}, message='Cards scanned again.')
        return roles_set(b)
    if p == '/api/e/features': return feature_set(str(b.get('id') or ''), b.get('on'))
    if p == '/api/e/paid': return paid_post(b)
    if p == '/api/e/firstrun': return firstrun_post(b)
    if p == '/api/e/storage':
        if b.get('action') == 'local': return storage_set_local(b.get('path'))
        if b.get('action') == 'move': return storage_move(b.get('dest'))
        raise RuntimeError('Unknown action.')
    if p == '/api/e/refpacks':
        if b.get('action') == 'stop': PACK_JOB['stop'] = True; return {'message': 'Stopping after the current block.'}
        return refpacks_get(b.get('ids') or [])
    if p == '/api/e/nav': return navuse_post(b)
    if p == '/api/e/plugins':
        if b.get('action') == 'install': return plugin_install(b.get('src'))
        return plugin_set(str(b.get('id') or ''), b.get('on'))
    if p == '/api/e/site':
        nick = b.get('pc'); tags = b.get('tags')
        if nick and isinstance(tags, list):
            host = str(nick).upper()[:40]; pcs = SITE.setdefault('pcs', {})
            pcs.setdefault(host, {})['tags'] = [re.sub(r'[^a-z_]', '', str(t))[:20] for t in tags][:12]
            if b.get('nick'): pcs[host]['nick'] = ' '.join(str(b['nick']).split())[:30]
            site_save(); return {'message': 'Saved.'}
        raise RuntimeError('Nothing to change.')
    return None
def _ui(h, q):
    name = h.path.split('?')[0].rsplit('/', 1)[-1]
    if not re.match(r'^[\w.-]+\.(js|css|svg|png)$', name): return None
    f = J(UI_DIR, name)
    return ('FILE', f) if os.path.isfile(f) else None
def _plugin_static(h, q):
    m = re.match(r'^/p/([a-z0-9_-]+)/([\w./-]+)$', h.path.split('?')[0])
    if not m or m.group(1) not in PLUGINS or not PLUGINS[m.group(1)]['loaded']: return None
    f = os.path.realpath(J(PLUGINS[m.group(1)]['dir'], m.group(2)))
    if not inside(f, PLUGINS[m.group(1)]['dir']) or not os.path.isfile(f) or not f.endswith(('.js', '.css', '.png', '.svg', '.html', '.json')): return None
    return ('FILE', f)
ext_route('GET', '/api/e/', _e_get, prefix=True)
ext_route('POST', '/api/e/', _e_post, prefix=True)
ext_route('GET', '/ui/', _ui, prefix=True)
ext_route('GET', '/p/', _plugin_static, prefix=True)
ext_page_script('/ui/portable.js?v=' + LB_VERSION)
# Dec 4 (modular-core): plugins_load() runs in 94_addons.py, after the Board Room parts (api 2 room commands and presets).
