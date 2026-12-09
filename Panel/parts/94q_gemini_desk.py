# 94q_gemini_desk.py - the Gemini tab (Dec 8 2026). One place to work with Gemini Web as an outside checker.
# Google does not let gemini.google.com be shown inside another page (it refuses to be framed), so the tab opens Gemini in
# its own Edge app window: no address bar, its own browser profile under <Root>\Gemini-Browser (sign in to Google there
# once), started on gemini.google.com. Nothing here types into or reads Gemini's page: you talk to Gemini yourself, and
# Gemini reaches Local-Brain only through the review bridge (Tools\gemini_bridge, its own process on 127.0.0.1:8197).
#
# The tab shows: bridge on/off (+ Turn on / Turn off, which run Tools\Gemini-Bridge.ps1), the Gemini address (copy button,
# this PC only), the Review Queue (waiting / answered / done) with Gemini's replies, "Send a staged folder for review",
# and "Show in folder" for clips Gemini needs uploaded.
#   GET  /api/x/gemini            state (no secret in it)
#   POST /api/x/gemini            {action: open | bridge_on | bridge_off | address | queue_staged | archive | reveal}
#   GET  /api/x/gemini/item?id=   one item + every reply
# Every POST is for this PC only (h.local_only()): it starts programs on the hub or hands out the secret address.
# Reads Keys\gemini-bridge.json only for the secret/port/host. Writes only Review-Queue\pending\ (queue_staged) and moves
# pending -> done (archive). Never Keys\, panel-config.json, remote.json, nodes.json.

GEM_URL = 'https://gemini.google.com/app'
GEM_ID_RE = re.compile(r'^[a-z0-9][a-z0-9._-]{5,80}$')


def gem_paths():
    q = os.environ.get('LB_REVIEW_QUEUE') or J(ROOT, 'Review-Queue')
    return {'queue': q, 'cfg': J(ROOT, 'Keys', 'gemini-bridge.json'), 'profile': J(ROOT, 'Gemini-Browser'),
            'ps1': J(TOOLS, 'Gemini-Bridge.ps1'), 'rq': J(TOOLS, 'review_queue.py'), 'staged': J(ROOT, 'Staged')}


def gem_cfg():
    c = load_json(gem_paths()['cfg'], None)
    return c if isinstance(c, dict) else {}


def gem_bridge_up(c=None):
    c = c if c is not None else gem_cfg()
    if not c.get('secret'): return False
    import urllib.request
    try:
        op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with op.open('http://127.0.0.1:%d/%s/health' % (int(c.get('port') or 8197), c['secret']), timeout=1.5) as r: return r.status == 200
    except Exception: return False


def gem_edge():
    for p in (os.path.expandvars(r'%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe'),
              os.path.expandvars(r'%ProgramFiles%\Microsoft\Edge\Application\msedge.exe'),
              os.path.expandvars(r'%LocalAppData%\Microsoft\Edge\Application\msedge.exe')):
        if os.path.isfile(p): return p
    return shutil.which('msedge') or ''


def _gem_detached(args):
    """a program that keeps running after a panel restart (the update gate restarts the panel): own process group, out of
    the panel's job, no window"""
    if not WIN: return subprocess.Popen(args, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    flags = 0x00000008 | 0x00000200 | NOWIN          # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW
    try: return subprocess.Popen(args, creationflags=flags | 0x01000000, close_fds=True)     # + CREATE_BREAKAWAY_FROM_JOB
    except OSError: return subprocess.Popen(args, creationflags=flags, close_fds=True)       # the job does not allow breakaway


def _gem_read(path):
    try:
        with open(path, encoding='utf-8') as f: v = json.load(f)
        return v if isinstance(v, dict) else None
    except (OSError, ValueError): return None


def gem_replies(iid):
    d = J(gem_paths()['queue'], 'replies', iid); out = []
    if os.path.isdir(d):
        for n in os.listdir(d):
            m = re.match(r'^r(\d+)\.json$', n)
            r = _gem_read(J(d, n)) if m else None
            if r is not None: r['_rev'] = int(m.group(1)); out.append(r)
    return sorted(out, key=lambda r: r['_rev'])


def gem_items():
    q = gem_paths()['queue']; rows = []
    for bucket in ('pending', 'done'):
        d = J(q, bucket)
        for n in os.listdir(d) if os.path.isdir(d) else []:
            if not n.endswith('.json') or not GEM_ID_RE.match(n[:-5]): continue
            e = _gem_read(J(d, n))
            if not e: continue
            rs = gem_replies(n[:-5])
            last = rs[-1] if rs else {}
            rows.append({'id': n[:-5], 'kind': str(e.get('kind') or ''), 'title': str(e.get('title') or n[:-5])[:200],
                         'from': str(e.get('from') or ''), 'created': str(e.get('created') or ''),
                         'state': 'done' if bucket == 'done' else ('answered' if rs else 'waiting'),
                         'replies': len(rs), 'verdict': str(last.get('verdict') or ''), 'summary': str(last.get('summary') or '')[:300],
                         'clips': [str(a.get('name') or '') for a in e.get('attachments') or [] if isinstance(a, dict)]})
    return sorted(rows, key=lambda r: r['created'], reverse=True)[:200]


def gem_staged_folders():
    d = gem_paths()['staged']; out = []
    for n in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        p = J(d, n)
        if os.path.isdir(p): out.append({'name': n, 'when': time.strftime('%Y-%m-%d %H:%M', time.localtime(os.path.getmtime(p)))})
    return sorted(out, key=lambda x: x['when'], reverse=True)[:60]


def gem_state():
    p = gem_paths(); c = gem_cfg(); up = gem_bridge_up(c)
    items = gem_items()
    return {'bridge': {'installed': os.path.isfile(J(TOOLS, 'gemini_bridge', 'bridge.py')), 'set_up': bool(c.get('secret')), 'on': up,
                       'host': str(c.get('public_host') or ''), 'idle_off_minutes': c.get('idle_off_minutes'),
                       'switched_off': os.path.exists(J(p['queue'], 'BRIDGE-OFF'))},
            'edge': bool(gem_edge()), 'items': items,
            'counts': {k: sum(1 for i in items if i['state'] == k) for k in ('waiting', 'answered', 'done')},
            'staged': gem_staged_folders(), 'url': GEM_URL}


def gem_item(iid):
    if not GEM_ID_RE.match(iid or ''): raise ValueError('bad id')
    q = gem_paths()['queue']
    for bucket in ('pending', 'done'):
        e = _gem_read(J(q, bucket, iid + '.json'))
        if e:
            rs = gem_replies(iid)
            for r in rs:
                pf = r.get('patch_file')
                if pf and re.match(r'^r\d+\.patch$', str(pf)):
                    try:
                        with open(J(q, 'replies', iid, pf), encoding='utf-8', errors='replace') as f: r['_patch'] = f.read(40000)
                    except OSError: pass
            return {'item': e, 'replies': rs, 'bucket': bucket}
    raise ValueError('No such item.')


def _gem_get(h, q): return gem_state()
def _gem_item_get(h, q):
    iid = (q.get('id') or [''])[0]
    if not iid: return {'item': None, 'replies': [], 'message': 'no id'}      # the smoke test calls every route bare
    return gem_item(iid)


def _gem_post(h, b):
    if not h.local_only(): raise PermissionError('The Gemini tab works from this PC only (it starts programs here).')
    b = b or {}; a = b.get('action'); p = gem_paths()
    if a == 'open':
        edge = gem_edge()
        if not edge: raise RuntimeError('Microsoft Edge was not found on this PC.')
        os.makedirs(p['profile'], exist_ok=True)
        _gem_detached([edge, '--app=' + GEM_URL, '--user-data-dir=' + p['profile'], '--no-first-run', '--no-default-browser-check',
                       '--window-size=1100,1000'])
        return {'message': 'Gemini is opening in its own window. The first time, sign in to Google there.'}
    if a in ('bridge_on', 'bridge_off'):
        if not os.path.isfile(p['ps1']): raise RuntimeError('The bridge is not installed (Tools\\Gemini-Bridge.ps1 is missing).')
        if a == 'bridge_on' and not gem_cfg().get('secret'): raise RuntimeError('Run Tools\\Gemini-Bridge-Setup.bat once first.')
        _gem_detached(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-WindowStyle', 'Hidden', '-File', p['ps1'],
                       '-Action', 'On' if a == 'bridge_on' else 'Off', '-Root', ROOT])
        return {'message': 'Turning the bridge on (about 10 seconds).' if a == 'bridge_on' else 'Turning the bridge off.'}
    if a == 'address':
        c = gem_cfg()
        if not c.get('secret') or not c.get('public_host'): raise RuntimeError('Turn the bridge on first.')
        return {'address': 'https://%s/%s/mcp' % (c['public_host'], c['secret']),
                'message': 'Copied. Treat it like a password: anyone with it can read the review queue.'}
    if a == 'queue_staged':
        n = str(b.get('folder') or '')
        if not re.match(r'^[A-Za-z0-9._ -]{1,80}$', n) or n in ('.', '..'): raise ValueError('Pick a folder from the list.')
        src = J(p['staged'], n)
        if not os.path.isdir(src): raise ValueError('That folder is gone.')
        r = subprocess.run([sys.executable, p['rq'], 'add-staged', src], capture_output=True, text=True, errors='replace', timeout=60, creationflags=NOWIN)
        out = (r.stdout or r.stderr or '').strip()
        if r.returncode != 0: raise RuntimeError(out or 'Could not queue it.')
        return {'message': out}
    if a == 'archive':
        iid = str(b.get('id') or '')
        if not GEM_ID_RE.match(iid): raise ValueError('bad id')
        src = J(p['queue'], 'pending', iid + '.json')
        if not os.path.isfile(src): raise ValueError('Only waiting or answered items can be moved to done.')
        os.makedirs(J(p['queue'], 'done'), exist_ok=True)
        os.replace(src, J(p['queue'], 'done', iid + '.json'))
        if os.path.isdir(J(p['queue'], 'pending', iid)): shutil.move(J(p['queue'], 'pending', iid), J(p['queue'], 'done', iid))
        return {'message': 'Moved to done.'}
    if a == 'reveal':
        it = gem_item(str(b.get('id') or ''))['item']
        name = str(b.get('name') or '')
        for att in it.get('attachments') or []:
            if isinstance(att, dict) and att.get('name') == name and os.path.isfile(str(att.get('local_path') or '')):
                if WIN: subprocess.Popen(['explorer', '/select,', os.path.normpath(att['local_path'])])
                return {'message': 'Opened the folder. Drag the file into the Gemini window.', 'path': att['local_path']}
        raise ValueError('That file is not on this PC any more.')
    raise ValueError('Unknown action.')


ext_route('GET', '/api/x/gemini', _gem_get)
ext_route('GET', '/api/x/gemini/item', _gem_item_get)
ext_route('POST', '/api/x/gemini', _gem_post)
ext_route('GET', '/x/gemini.js', lambda h, q: ('FILE', J(HERE, 'ui', 'x_gemini.js')))
ext_page_script('/x/gemini.js')
