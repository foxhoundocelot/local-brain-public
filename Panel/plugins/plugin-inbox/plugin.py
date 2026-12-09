# Plug-in inbox (Dec 8 2026): other chats (or you) drop one .md file per new tool into the Plugin-Inbox folder. Once a night
# Local-Brain reads the new files, merges the ones that describe the same tool, keeps one list (candidates.json), writes a
# plain note the library search can find (so "what plug-in ideas do we have?" gets an answer), and moves the files to done\.
# It only LISTS ideas. Nothing is ever installed or built by it.
import os, re, json, time, shutil, threading

FIELDS = {          # key -> the words a file may use for it (lower case, without punctuation)
    'name': ('name', 'tool', 'title'),
    'what': ('what it does', 'what', 'does', 'summary', 'description'),
    'games': ('games', 'game', 'project', 'projects', 'games public or personal', 'for'),
    'public': ('public or personal', 'public', 'personal', 'scope'),
    'paths': ('paths', 'path', 'files', 'where', 'location'),
    'run': ('run command', 'run', 'command', 'how to run'),
    'inputs': ('inputs', 'input', 'inputs outputs', 'inputsoutputs'),
    'outputs': ('outputs', 'output'),
    'needs': ('pc gpu needs', 'pcgpu needs', 'needs', 'pc', 'gpu', 'hardware'),
    'safety': ('safety notes', 'safety', 'warnings'),
    'test': ('test command', 'test', 'tests'),
    'made_by': ('made by chat', 'made by', 'made-by chat', 'by', 'chat', 'author'),
    'status': ('status',),
    'plugin': ('plugin', 'plug in'),                                    # the plug-in this became (a note written after it was built)
    'covers': ('covers', 'merges', 'replaces'),                         # other notes (file names) this one takes in: they get its status
}
STATUSES = ('new', 'merged', 'built', 'skipped')
SKIP_FILES = ('template.md', 'readme.md', 'morning.md')
LIST_KEYS = ('paths', 'covers')


def _key_of(word):
    w = re.sub(r'[^a-z ]', ' ', word.lower().replace('-', ' ').replace('/', ' '))
    w = re.sub(r'\s+', ' ', w).strip()
    for k, names in FIELDS.items():
        if w in names: return k
    return None


def parse_md(text):
    """fields from a loosely written file: 'Name: x', '- **Name**: x', '## Name' + lines. Missing fields are fine."""
    out, cur = {}, None
    for raw in str(text or '').splitlines():
        line = raw.strip()
        if not line: continue
        h = re.match(r'^#{1,6}\s+(.+?)\s*#*$', line)
        if h:
            k = _key_of(h.group(1))
            if k: cur = k; continue
            if 'name' not in out and line.startswith('# '): out['name'] = h.group(1).strip(); out['_head'] = True
            cur = None; continue
        m = re.match(r'^[-*>\s]*\**_*([A-Za-z][A-Za-z /\-]{0,40}?)_*\**\s*[:=]\s*\**\s*(.*)$', line)
        if m and _key_of(m.group(1)):
            cur = _key_of(m.group(1)); val = m.group(2).strip().strip('*').strip()
            if cur == 'name' and out.pop('_head', None): out.pop('name', None)      # a Name: line beats the file's title
            if val: out[cur] = (out[cur] + '\n' + val) if cur in out else val
            continue
        if cur:
            val = re.sub(r'^[-*]\s+', '', line)
            out[cur] = (out[cur] + '\n' + val) if out.get(cur) else val
    out.pop('_head', None)
    for k in LIST_KEYS:
        if k in out:
            items = []
            for x in re.split(r'[\n;]|,\s+(?=[A-Za-z]:\\|\\\\|[A-Za-z0-9_.-]+[\\/])', out[k]):
                x = x.strip().strip('`').strip()
                if x and x not in items: items.append(x)
            out[k] = items
    return out


def slug(name): return re.sub(r'-{2,}', '-', re.sub(r'[^a-z0-9]+', '-', str(name or '').lower())).strip('-')[:50]


def _words(name):
    stop = {'the', 'a', 'an', 'of', 'for', 'and', 'tool', 'test', 'check', 'plug', 'in', 'plugin'}
    return {w for w in re.findall(r'[a-z0-9]+', str(name or '').lower()) if w not in stop}


def _norm_path(p): return re.sub(r'[\\/]+', '/', str(p).strip('`" ').lower())


def same_tool(a, b):
    """True when two candidates describe one tool: same name, a shared path, or names that share most of their words"""
    if slug(a.get('name')) and slug(a.get('name')) == slug(b.get('name')): return True
    pa = {_norm_path(x) for x in a.get('paths') or [] if len(str(x)) > 6}
    pb = {_norm_path(x) for x in b.get('paths') or [] if len(str(x)) > 6}
    if pa & pb: return True
    wa, wb = _words(a.get('name')), _words(b.get('name'))
    if wa and wb and len(wa & wb) / float(len(wa | wb)) >= 0.6: return True
    return False


def merge(into, new, src):
    """the best of both: a longer text wins, paths add up, every source is kept"""
    for k in FIELDS:
        if k == 'status': continue
        v = new.get(k)
        if not v: continue
        if k in LIST_KEYS:
            have = into.setdefault(k, [])
            for x in v:
                if _norm_path(x) not in {_norm_path(y) for y in have}: have.append(x)
        elif len(str(v)) > len(str(into.get(k) or '')): into[k] = v
    if src not in into.setdefault('sources', []): into['sources'].append(src)
    st = _status_of(new.get('status'))
    if st in ('built', 'skipped'): into['status'] = st
    elif into.get('status') == 'new': into['status'] = 'merged'
    into['updated'] = time.strftime('%Y-%m-%d %H:%M')
    return into


def apply_covers(cands):
    """a note that says 'Covers: <other note files>' (one plug-in made of several tools): those ideas take its status and plug-in
    name. Runs after every read, so the order the files came in does not matter. Returns how many ideas it changed."""
    n = 0
    for c in cands:
        st = c.get('status')
        if not c.get('covers') or st == 'new': continue
        for x in c['covers']:
            k = re.sub(r'\.md$', '', str(x).strip().strip('`').lower())
            if not k: continue
            for t in cands:
                if t is c or t.get('status') == 'skipped': continue
                if any(re.sub(r'\.md$', '', s.lower()) == k for s in t.get('sources') or []) or slug(t.get('name')) == slug(k):
                    want = (st if st in ('built', 'skipped') else 'merged', c.get('plugin') or c['id'], 'part of %s' % (c.get('name') or c['id']))
                    if (t.get('status'), t.get('plugin'), t.get('note')) != want:
                        t['status'], t['plugin'], t['note'] = want; n += 1
    return n


def _status_of(v):
    v = str(v or '').lower()
    for s in STATUSES:
        if v.startswith(s): return s
    return ''


def setup(api):
    ST = {'running': False, 'last': ''}
    lock = threading.Lock()
    dlock = threading.Lock()                     # held from reading candidates.json to saving it (a read and a status click never cross)

    def root():
        c = api.cfg()
        if c.get('root'): return c['root']
        d = os.path.dirname(os.path.abspath(api.file('plugin.json')))
        for _ in range(4):                       # Panel\plugins\<id> or Plugins\<id>: walk up to the folder that holds Panel
            d = os.path.dirname(d)
            if os.path.isdir(os.path.join(d, 'Panel')): return d
        return os.environ.get('LOCALAI_ROOT') or os.path.dirname(os.path.dirname(os.path.dirname(api.file('plugin.json'))))

    def inbox(): return api.cfg().get('folder') or os.path.join(root(), 'Plugin-Inbox')
    def cand_file(): return os.path.join(inbox(), 'candidates.json')
    def memory_file(): return api.cfg().get('memory_file') or os.path.join(root(), 'Handoff', 'PLUGIN-CANDIDATES.md')

    def ensure():
        d = inbox(); os.makedirs(os.path.join(d, 'done'), exist_ok=True)
        t = os.path.join(d, 'TEMPLATE.md')
        if not os.path.isfile(t):
            try: shutil.copy2(api.file('TEMPLATE.md'), t)
            except OSError: pass
        return d

    def load():
        try:
            with open(cand_file(), encoding='utf-8') as f: d = json.load(f)
            if isinstance(d, dict) and isinstance(d.get('candidates'), list): return d
        except (OSError, ValueError): pass
        return {'candidates': [], 'last_scan': '', 'last_night': ''}

    def save(d):
        tmp = cand_file() + '.tmp'
        with open(tmp, 'w', encoding='utf-8', newline='') as f: json.dump(d, f, indent=1, ensure_ascii=False)
        os.replace(tmp, cand_file())

    def write_memory(d):
        """one plain note the library search reads (Project-Notes links the Handoff folder)"""
        lines = ['# Plug-in candidates (Local-Brain plug-in inbox)', '',
                 'Written by the plug-in inbox on %s. Ideas for Local-Brain plug-ins that other chats reported. Status: new = not looked at, '
                 'merged = two or more reports of one tool, built = made into a plug-in (may still wait for a merge), skipped = not wanted.' % time.strftime('%Y-%m-%d %H:%M'), '']
        for c in sorted(d['candidates'], key=lambda c: (STATUSES.index(c.get('status', 'new')) if c.get('status') in STATUSES else 0, c.get('name', ''))):
            lines.append('## %s (%s)' % (c.get('name') or c['id'], c.get('status', 'new')))
            for k, lbl in (('what', 'What it does'), ('games', 'For'), ('public', 'Public or personal'), ('run', 'Run'), ('needs', 'Needs'),
                           ('test', 'Test'), ('safety', 'Safety'), ('made_by', 'Made by'), ('plugin', 'Plug-in')):
                if c.get(k): lines.append('- %s: %s' % (lbl, str(c[k]).replace('\n', ' / ')))
            if c.get('paths'): lines.append('- Paths: %s' % '; '.join(c['paths']))
            lines.append('- Reported in: %s' % ', '.join(c.get('sources') or []))
            lines.append('')
        p = memory_file(); os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'w', encoding='utf-8', newline='') as f: f.write('\n'.join(lines))
        return p

    def scan(by='night'):
        """read every new .md in the inbox, merge, save, then move the files to done\\. Returns what changed.
        A note changed in the last few minutes (cfg settle, default 300 s) is left for the next read: a chat may still be writing it.
        The list is saved BEFORE any note moves, so a note that cannot move (open in another program) is never lost."""
        with lock:
            if ST['running']: return {'message': 'Already reading the inbox.', 'added': [], 'merged': []}
            ST['running'] = True
        try:
            settle = float(api.cfg().get('settle', 300))
            with dlock:
                d = ensure(); data = load(); cands = data['candidates']; added, merged, bad, young, read = [], [], [], [], []
                for fn in sorted(os.listdir(d)):
                    p = os.path.join(d, fn)
                    if not fn.lower().endswith('.md') or fn.lower() in SKIP_FILES or not os.path.isfile(p): continue
                    try:
                        if time.time() - os.path.getmtime(p) < settle: young.append(fn); continue
                        with open(p, encoding='utf-8-sig', errors='replace') as f: rec = parse_md(f.read())
                    except OSError as e: bad.append('%s (%s)' % (fn, e)); continue
                    if not rec.get('name'): rec['name'] = re.sub(r'^\d{4}-\d{2}-\d{2}-', '', fn[:-3]).replace('-', ' ')
                    hit = next((c for c in cands if same_tool(c, rec)), None)
                    if hit: merge(hit, rec, fn); merged.append(hit.get('name') or hit['id'])
                    else:
                        c = {k: v for k, v in rec.items() if k in FIELDS}
                        base = slug(c['name']) or 'idea'; cid, n = base, 2
                        while any(x['id'] == cid for x in cands): cid = '%s-%d' % (base, n); n += 1
                        c.update(id=cid, status=_status_of(rec.get('status')) or 'new', sources=[fn], added=time.strftime('%Y-%m-%d %H:%M'))
                        cands.append(c); added.append(c['name'])
                    read.append(fn)
                covered = apply_covers(cands)
                data['last_scan'] = time.strftime('%Y-%m-%d %H:%M')
                if by == 'night': data['last_night'] = time.strftime('%Y-%m-%d')
                save(data)
                mem = write_memory(data)
            stuck = []
            for fn in read:                                   # only now: the list already holds what they said
                dst = os.path.join(d, 'done', fn)
                if os.path.exists(dst): dst = os.path.join(d, 'done', '%s-%s' % (time.strftime('%H%M%S'), fn))
                try: shutil.move(os.path.join(d, fn), dst)
                except OSError as e: stuck.append(fn); api.log('could not move %s to done: %r' % (fn, e))
            msg = 'Plug-in inbox: %d new idea%s, %d merged into ones we had%s.' % (len(added), '' if len(added) == 1 else 's', len(merged),
                                                                                  (', %d unreadable' % len(bad)) if bad else '')
            if covered: msg = msg[:-1] + ', %d marked as part of a plug-in.' % covered
            if young: msg = msg[:-1] + ', %d still being written (next read).' % len(young)
            if stuck: msg = msg[:-1] + ', %d could not be moved to done (read again next time, nothing lost).' % len(stuck)
            morning = [msg] + ['  new: %s' % x for x in added] + ['  merged: %s' % x for x in merged]
            with open(os.path.join(d, 'MORNING.md'), 'w', encoding='utf-8', newline='') as f:
                f.write('# Plug-in inbox, %s\n\n%s\n' % (data['last_scan'], '\n'.join(morning)))
            api.log(msg)
            ST['last'] = msg
            return {'message': msg, 'added': added, 'merged': merged, 'unreadable': bad, 'memory': mem, 'young': young, 'stuck': stuck}
        finally: ST['running'] = False

    def state():
        data = load()
        cs = sorted(data['candidates'], key=lambda c: (STATUSES.index(c.get('status', 'new')) if c.get('status') in STATUSES else 0, c.get('name', '')))
        waiting = len([f for f in (os.listdir(inbox()) if os.path.isdir(inbox()) else []) if f.lower().endswith('.md') and f.lower() not in SKIP_FILES])
        return {'folder': inbox(), 'memory': memory_file(), 'hour': int(api.cfg().get('hour', 3)), 'last_scan': data.get('last_scan', ''),
                'waiting': waiting, 'running': ST['running'], 'candidates': cs, 'counts': {s: len([c for c in cs if c.get('status') == s]) for s in STATUSES}}

    def set_status(b):
        cid, st = str(b.get('id') or ''), str(b.get('status') or '')
        if st not in STATUSES: raise ValueError('status is one of: %s' % ', '.join(STATUSES))
        with dlock:
            data = load(); c = next((x for x in data['candidates'] if x['id'] == cid), None)
            if not c: raise ValueError('no such idea')
            c['status'] = st
            if b.get('plugin'): c['plugin'] = re.sub(r'[^a-z0-9_-]', '', str(b['plugin']).lower())[:30]
            if b.get('note'): c['note'] = str(b['note'])[:300]
            save(data); write_memory(data)
        return {'message': '%s is now "%s".' % (c.get('name') or cid, st)}

    def night_loop():
        """once a night at the set hour (default 3 AM): read the inbox. Light work (text files), so it does not need an idle cluster."""
        while True:
            try:
                h = int(api.cfg().get('hour', 3)); now = time.localtime()
                if now.tm_hour == h and load().get('last_night') != time.strftime('%Y-%m-%d') and not api.cfg().get('paused'):
                    scan('night')
            except Exception as e: api.log('night read failed: %r' % e)
            time.sleep(300)

    def r_state(h, q): return state()
    def r_post(h, b):
        a = str((b or {}).get('action') or '')
        if a == 'scan': return scan('button')
        if a == 'status': return set_status(b)
        if a == 'hour':
            v = int(b.get('hour', 3))
            if not 0 <= v <= 23: raise ValueError('pick an hour from 0 to 23')
            api.cfg()['hour'] = v; api.save_cfg(); return {'message': 'The inbox is read every night at %d:00.' % v}
        raise ValueError('unknown action')

    def tool(req):
        a = str((req or {}).get('action') or 'list')
        if a == 'list': return state()
        if a == 'scan': return scan('runner')
        if a == 'status': return set_status(req)
        return {'error': 'action is list, scan or status'}

    api.route('GET', '/api/p/plugin-inbox/state', r_state)
    api.route('POST', '/api/p/plugin-inbox/do', r_post)
    api.runner_tool('scout', tool)
    api.agent_tool('ideas', {'fn': lambda a, t: state(), 'desc': 'The plug-in ideas other chats reported (name, what it does, status).', 'args': {}})
    api.busy_check(lambda: ['reading the plug-in inbox'] if ST['running'] else [])
    api.background(night_loop)
    api.page_script('/p/plugin-inbox/page.js')
    api.nav_page('ideas', 'Plug-in ideas')
    try: ensure()
    except OSError as e: api.log('could not make the inbox folder: %r' % e)
    # test hooks (used only by Tools\tests\plugins)
    api._inbox = {'scan': scan, 'state': state, 'set_status': set_status, 'parse': parse_md, 'same': same_tool}
