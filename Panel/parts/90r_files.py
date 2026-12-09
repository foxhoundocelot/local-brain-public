# ----------------------------------------------------------------------------- Dec 1: the Files tab and "copy / move <file> to <PC>"
# The owner: "a helper that i can ask local brain move 'file x' to pc 0 and a file browser in local brain as a tab for the
# drives with drag and drop copying between systems". Phase 1 (Local-Brain only, no Neuron update):
# PLACES (fm_places):
#   share        the cluster share (N:\ on the Dell). Its Drives\ folder is hidden here: the drives have their own places,
#                so the read-only rules can not be gone around through the share.
#   drive:<L>    a Z440 drive on the intranet (N:\Drives\<L>-<name>, from N:\Drives\drives.json; mode rw / ro).
#   dell, ...    Dell folders: the Dell inbox (Downloads\From Local-Brain, rw), Assets and ComfyUI output (read only).
#                CFG files_places = [{id, name, path, mode}] replaces the list.
#   pc:<node>    a PC's Neuron inbox (Downloads\From Local-Brain, or neuron.ini inbox_dir): drop only. Files go there with
#                the signed get_file push (v31, 80_node_updates_power_cards.py): the PC checks the SHA-256 and can not save
#                anywhere else. Works for the AM5 too (it can't see the share; the file comes from the hub).
#   pcr:<node>   the folders the AI may read on that PC (Neurons page, Neuron 2.7 "files list"): browse, copy and move
#                files OFF that PC (phase 2, below: a signed script on the PC uploads them to the node door), never into it.
# JOBS: one at a time, in order (fm_worker). Copy = read + SHA-256, write <name>.lbpart, read the copy back and compare,
#   then rename to the real name. Move = the same, and only when every file checked out are the originals deleted; inside
#   one place a move is a plain rename (nothing is copied). A name that is already there gets " (2)". Read-only places are
#   never written to; a move out of one is refused (copy instead). Cancel stops at the next 1 MB; the half file is thrown
#   away and a move deletes nothing.
# DELETE (the tab only, after a confirm): moves into <place>\_Local-Brain-Trash\<date-time>\..., nothing is erased.
# CHAT: "copy pump-manual.pdf to the MSI", "move X to N:\Drives\L-Asset-Mirror\Manuals", "/copy X to L", "/files" (jobs).
#   It finds the file by name (a name catalog of the places, rebuilt every 6 h, plus the PCs' own catalogs), asks which
#   one when there are several and which PC when the name fits more than one ("MSI": GE76 or Thin; "PC 0"), says where it
#   will go and what a move does, and waits for yes. Owner only.
# Routes (owner only; front door = this PC or the owner PIN, so it works over Tailscale too; not from a Neuron window):
#   GET  /api/x/files/places | /api/x/files/list?place=&path= | /api/x/files/download?place=&path= | /api/x/files/jobs
#   POST /api/x/files/copy {op, items: [{place, path}], to: {place, path}} | /api/x/files/cancel {id}
#        /api/x/files/trash {place, paths, confirm: true} | /api/x/files/mkdir {place, path, name}
#        /api/x/files/upload?place=&path=&name=  (raw body, streamed)
FM_DROP = 'From Local-Brain'
FM_TRASH = '_Local-Brain-Trash'
FM_CHUNK = 1 << 20
FM_CAT_MAX = 250000                    # names kept per place in the catalog
FM_CAT_EVERY = 6 * 3600
FM = {'jobs': {}, 'order': [], 'lock': threading.Lock(), 'wake': threading.Event(), 'worker': None,
      'pending': {}, 'cat': {}, 'cat_at': 0.0, 'cat_busy': False, 'cat_note': 'not built yet'}
FM_SECRET = re.compile(r'(?i)(?:^|[\\/])(?:keys|\.ssh|\.git|panel-config\.json|remote\.json|nodes\.json|users\.json|hub_key[^\\/]*|'
                       r'[^\\/]*\.(?:pem|key|pfx|p12|kdbx)|id_(?:rsa|ed25519|ecdsa)[^\\/]*|\.env)(?:$|[\\/])')
FM_SKIP = {'$recycle.bin', 'system volume information', '$windows.~bt', '$windows.~ws', 'windowsapps', 'recovery'}
FM_HOSTS = None                        # tests: {HOST: [aliases]}; else site.json cluster.files_aliases (A94: no PC names in the code)
FM_DELL = None                         # tests: a list of Dell places


class FmCancel(Exception): pass


# ----------------------------------------------------------------------------- places
def fm_hosts():
    """{HOST: [aliases]} - the words that point at a PC in "copy it to the <word>" (site.json cluster.files_aliases)"""
    v = FM_HOSTS if FM_HOSTS is not None else site('cluster.files_aliases', {})
    out = {}
    for h, al in (v.items() if isinstance(v, dict) else []):
        al = [str(a).strip().lower() for a in (al if isinstance(al, list) else [al]) if str(a).strip()]
        if al: out[str(h).upper()] = al
    return out


def fm_hub():
    return (socket.gethostname() or 'HUB').upper()


def fm_dell_places():
    if FM_DELL is not None: return [dict(p) for p in FM_DELL]
    v = CFG.get('files_places')
    if isinstance(v, list) and v:
        return [{'id': re.sub(r'[^\w-]', '', str(p.get('id') or 'dell%d' % i))[:30] or 'dell%d' % i, 'name': str(p.get('name') or p.get('path'))[:80],
                 'path': str(p.get('path')), 'mode': 'rw' if p.get('mode') == 'rw' else 'ro'} for i, p in enumerate(v) if isinstance(p, dict) and p.get('path')]
    return [{'id': 'dell', 'name': 'Dell inbox (Downloads\\From Local-Brain)', 'path': J(os.path.expanduser('~'), 'Downloads', FM_DROP), 'mode': 'rw'},
            {'id': 'dell-assets', 'name': 'Dell assets', 'path': J(ROOT, 'Assets'), 'mode': 'ro'},
            {'id': 'dell-pictures', 'name': 'Dell pictures (ComfyUI output)', 'path': J(ROOT, 'ComfyUI', 'output'), 'mode': 'ro'}]


def fm_share_root(m=None):
    """the cluster share's root (N:\\): the parent of the Drives folder, else of the intranet drop folder"""
    m = m or intranet_mod()
    try:
        f = m.drives_file(SITE)
        if f: return os.path.dirname(os.path.dirname(f))
    except Exception: pass
    try:                                                       # the intranet drop folder, unless it is the local fallback
        d = m.drop_dir(SITE, make=False)                       # beside the Reference books (that is not the share)
        local = os.path.join(os.path.dirname(m.kiwix_home()), m.LIB_NAME)
        if d and os.path.normcase(os.path.normpath(d)) != os.path.normcase(os.path.normpath(local)): return os.path.dirname(d.rstrip('\\/'))
    except Exception: pass
    return ''


def fm_norm_path(p):
    """a path typed as N:\\... (the Dell's letter for the share) -> the same path under the share root the places use"""
    p = str(p or '').strip().strip('"\'')
    share = fm_share_root()
    m = re.match(r'^([A-Za-z]):[\\/]?(.*)$', p)
    if not share or not m or os.path.normcase(share).startswith(m.group(1).lower() + ':'): return p
    try: same = os.path.samefile(os.path.join(m.group(1) + ':\\', 'Drives', 'drives.json'), os.path.join(share, 'Drives', 'drives.json'))
    except OSError: same = False
    return os.path.join(share, m.group(2)) if same else p


def fm_node_places():
    out = []
    hub = fm_hub()
    with NODE_LOCK: items = list(NODES.items())
    try: saved = nodes_saved()
    except Exception: saved = {}
    for nid, live in items:
        try:
            if not node_online(live) or node_is_phone(nid) or not (saved.get(nid) or {}).get('approved'): continue
            b = live.get('beat') or {}
            host = str(b.get('name') or nid).upper()
            if host == hub: continue
            label = node_label(nid) or host
            if ver_tuple(b.get('neuron')) >= (2, 0):
                out.append({'id': 'pc:' + nid, 'group': 'PCs', 'name': '%s inbox' % label, 'pc': label, 'host': host, 'node': nid,
                            'kind': 'inbox', 'mode': 'drop', 'ok': True, 'path': 'Downloads\\' + FM_DROP})
            acc = b.get('access') or {}
            roots = [str(x) for x in (acc.get('read') or [])] + ([str(acc['work'])] if acc.get('work') else [])
            if roots and ver_tuple(b.get('neuron')) >= (2, 7):
                out.append({'id': 'pcr:' + nid, 'group': 'PCs', 'name': '%s (folders the AI may read)' % label, 'pc': label, 'host': host,
                            'node': nid, 'kind': 'remote', 'mode': 'pull', 'ok': True, 'roots': roots, 'path': ''})
        except Exception as e: plog('files: node %s skipped: %r' % (nid, e))
    return out


def fm_places(nodes=True):
    out = []
    m = intranet_mod()
    try: ds = m.drive_list(SITE)
    except Exception: ds = None
    share = fm_share_root(m)
    if share:
        out.append({'id': 'share', 'group': 'Cluster share', 'name': 'Cluster share (N:)', 'path': share, 'mode': 'rw', 'kind': 'local',
                    'ok': os.path.isdir(share), 'hide': ['drives']})
    for d in ds or []:
        out.append({'id': 'drive:' + d['letter'], 'group': 'Z440 drives', 'name': '%s: %s' % (d['letter'], d.get('label') or d['folder']),
                    'path': d['path'], 'mode': d['mode'], 'kind': 'local', 'ok': os.path.isdir(d['path']), 'letter': d['letter'], 'folder': d['folder']})
    for p in fm_dell_places():
        out.append(dict(p, group='Dell (hub)', kind='local', ok=os.path.isdir(p['path']) or p['mode'] == 'rw'))
    if nodes: out += fm_node_places()
    return out


def fm_place(pid, places=None):
    for p in places if places is not None else fm_places(nodes=str(pid).startswith(('pc:', 'pcr:'))):
        if p['id'] == pid: return p
    raise RuntimeError('No place "%s" (the Z440 or that PC may be off).' % pid)


def fm_parts(rel):
    parts = [x for x in re.split(r'[\\/]+', str(rel or '')) if x and x != '.']
    for x in parts:
        if x == '..' or ':' in x or re.search(r'[\x00-\x1f<>"|?*]', x): raise RuntimeError('Bad path: %s' % rel)
    return parts


def fm_path(place, rel, quiet=False):
    """full path of rel (a / or \\ separated path) inside a local place; raises when it would leave it or hits a secret"""
    if place.get('kind') != 'local': raise RuntimeError('%s is not a folder Local-Brain can open.' % place['name'])
    parts = fm_parts(rel)
    if parts and parts[0].lower() in (place.get('hide') or []):
        raise RuntimeError('The Z440 drives have their own places in the list (so read-only drives stay read-only): use those.')
    full = J(place['path'], *parts) if parts else place['path']
    if FM_SECRET.search('\\'.join(parts)) or FM_SECRET.search(full): raise RuntimeError('That looks like a secrets file or folder: refused.')
    return full


def fm_rel_of(place, full):
    """rel ('a/b') of a full path inside a local place, or None"""
    root = os.path.normcase(os.path.normpath(place['path'])); f = os.path.normcase(os.path.normpath(full))
    if f == root: return ''
    if not f.startswith(root.rstrip('\\/') + os.sep): return None
    rel = os.path.normpath(full)[len(os.path.normpath(place['path']).rstrip('\\/')) + 1:]
    return rel.replace('\\', '/')


def fm_writable(place):
    return place.get('kind') == 'inbox' or (place.get('kind') == 'local' and place.get('mode') == 'rw')


# ----------------------------------------------------------------------------- listing
def fm_list(pid, rel=''):
    place = fm_place(pid)
    base = {'place': pid, 'name': place['name'], 'mode': place['mode'], 'kind': place['kind'], 'writable': fm_writable(place)}
    if place['kind'] == 'inbox':
        return dict(base, path='', entries=[], note='Drop files here: they land in %s\'s Downloads\\%s (the only folder Local-Brain may put '
                                                     'files in on a PC). Local-Brain can not look inside it.' % (place['pc'], FM_DROP))
    if place['kind'] == 'remote':
        path = str(rel or '')
        if not path:
            return dict(base, path='', entries=[{'name': r, 'dir': True, 'size': None, 'mtime': None} for r in place['roots']],
                        note=FM_PULL_NOTE % place['pc'])
        r = node_files(place['node'], 'list', {'path': path}, wait=40)
        if r.get('error'): raise RuntimeError('%s: %s' % (place['pc'], r['error']))
        ents = [{'name': e.get('name'), 'dir': bool(e.get('dir')), 'size': None if e.get('kb') is None else int(e['kb']) * 1024, 'mtime': None}
                for e in r.get('entries') or []]
        return dict(base, path=path, entries=ents, note=FM_PULL_NOTE % place['pc'])
    full = fm_path(place, rel)
    if not os.path.isdir(full): raise RuntimeError('Not a folder (or the Z440 is off): %s' % full)
    ents = []
    try: it = sorted(os.scandir(full), key=lambda e: e.name.lower())
    except OSError as e: raise RuntimeError('Can not open %s: %s' % (full, e.strerror or e))
    top = not fm_parts(rel)
    for e in it:
        low = e.name.lower()
        if low in FM_SKIP or low.endswith('.lbpart') or (top and low in (place.get('hide') or [])) or FM_SECRET.search('\\' + e.name): continue
        try:
            d = e.is_dir()
            st = e.stat()
            ents.append({'name': e.name, 'dir': d, 'size': None if d else st.st_size, 'mtime': int(st.st_mtime)})
        except OSError: continue
        if len(ents) >= 3000: break
    ents.sort(key=lambda x: (not x['dir'], x['name'].lower()))
    return dict(base, path='/'.join(fm_parts(rel)), full=full, entries=ents,
                note='' if place['mode'] == 'rw' else 'Read only: you can copy from here, not into it.')


# ----------------------------------------------------------------------------- jobs
def fm_unique(folder, name):
    stem, ext = os.path.splitext(name)
    dest, k = J(folder, name), 2
    while os.path.exists(dest) or os.path.exists(dest + '.lbpart'):
        dest = J(folder, '%s (%d)%s' % (stem, k, ext)); k += 1
    return dest


def fm_label(place, rel):
    if place['kind'] == 'inbox': return '%s\'s inbox (Downloads\\%s)' % (place['pc'], FM_DROP)
    if place['kind'] == 'remote': return '%s: %s' % (place['pc'], rel)
    return fm_path(place, rel)


def fm_job_new(op, items, to, who='tab'):
    """checks everything first (raises in plain words), then queues the job; -> the job (public part)"""
    op = 'move' if op == 'move' else 'copy'
    places = fm_places()
    dst = fm_place(str((to or {}).get('place') or ''), places)
    if not fm_writable(dst): raise RuntimeError('%s is read only: nothing can be put there.' % dst['name'])
    drel = '/'.join(fm_parts((to or {}).get('path')))
    if dst['kind'] == 'local':
        dfull = fm_path(dst, drel)
        if not os.path.isdir(dfull):
            if os.path.basename(dfull) == FM_DROP or dst['id'] == 'dell': os.makedirs(dfull, exist_ok=True)
            else: raise RuntimeError('The target folder is not there: %s' % dfull)
    else: dfull = ''
    srcs = []
    for it in items or []:
        sp = fm_place(str(it.get('place') or ''), places)
        if sp['kind'] == 'remote':
            spath = fm_remote_path(sp, it.get('path'))
            if dst['kind'] == 'inbox' and dst['node'] == sp['node']: raise RuntimeError('That file is already on %s.' % sp['pc'])
            srcs.append({'place': sp['id'], 'pname': sp['pc'], 'rel': spath, 'full': spath, 'same': False, 'remote': True, 'node': sp['node'], 'pc': sp['pc']})
            continue
        if sp['kind'] != 'local': raise RuntimeError('%s is a drop folder: nothing can be taken out of it.' % sp['name'])
        srel = '/'.join(fm_parts(it.get('path')))
        if not srel: raise RuntimeError('Pick files or folders, not the whole of %s.' % sp['name'])
        sfull = fm_path(sp, srel)
        if not os.path.exists(sfull): raise RuntimeError('Not there any more: %s' % sfull)
        if op == 'move' and sp['mode'] != 'rw':
            raise RuntimeError('%s is read only, so nothing can be moved out of it (that would delete the original). Copy it instead.' % sp['name'])
        if dfull and (os.path.normcase(dfull) + os.sep).startswith(os.path.normcase(sfull) + os.sep):
            raise RuntimeError('A folder can not go inside itself.')
        if dfull and os.path.normcase(os.path.dirname(sfull)) == os.path.normcase(dfull):
            raise RuntimeError('%s is already in that folder.' % os.path.basename(sfull))
        srcs.append({'place': sp['id'], 'pname': sp['name'], 'rel': srel, 'full': sfull, 'same': sp['id'] == dst['id']})
    if not srcs: raise RuntimeError('Nothing picked.')
    jid = _cid('j')
    names = [fm_base(s['full']) for s in srcs]
    job = {'id': jid, 'op': op, 'who': who, 'what': names[0] + (' and %d more' % (len(names) - 1) if len(names) > 1 else ''),
           'from': srcs[0]['pname'], 'to': fm_label(dst, drel), 'state': 'waiting', 'phase': '', 'total': 0, 'done': 0, 'files': 0,
           'note': '', 'at': time.strftime('%H:%M:%S'), 't': time.time(), 'end_t': 0.0, 'results': [],
           '_src': srcs, '_dst': dst, '_dfull': dfull, '_drel': drel, '_cancel': False}
    with FM['lock']:
        FM['jobs'][jid] = job; FM['order'].append(jid)
        if not (FM['worker'] and FM['worker'].is_alive()):
            FM['worker'] = threading.Thread(target=fm_worker, daemon=True); FM['worker'].start()
    FM['wake'].set()
    plog('files: %s %s -> %s (%s)' % (op, job['what'], job['to'], who))
    return fm_pub(job)


def fm_pub(job):
    d = {k: v for k, v in job.items() if not k.startswith('_')}
    d['pct'] = round(100.0 * job['done'] / job['total'], 1) if job['total'] else (100.0 if job['state'] == 'done' else 0.0)
    return d


def fm_jobs():
    now = time.time()
    with FM['lock']:
        for jid in list(FM['order']):
            j = FM['jobs'][jid]
            if j['end_t'] and now - j['end_t'] > 6 * 3600: FM['order'].remove(jid); FM['jobs'].pop(jid, None)
        return {'jobs': [fm_pub(FM['jobs'][j]) for j in FM['order'][::-1][:30]]}


def fm_cancel(jid):
    with FM['lock']: j = FM['jobs'].get(str(jid))
    if not j: raise RuntimeError('No such job.')
    if j['state'] in ('done', 'failed', 'cancelled'): return {'message': 'That job has already finished.'}
    j['_cancel'] = True
    if j['state'] == 'waiting': j.update(state='cancelled', note='cancelled before it started', end_t=time.time())
    return {'message': 'Stopping (at the next 1 MB). A move deletes nothing that was not fully copied and checked.'}


def fm_busy():
    with FM['lock']: js = [j for j in FM['jobs'].values() if j['state'] in ('waiting', 'running')]
    return ['file %s: %s (%s)' % (j['op'], j['what'], j['phase'] or j['state']) for j in js]


def fm_worker():
    while True:
        FM['wake'].wait(30); FM['wake'].clear()
        while True:
            with FM['lock']: j = next((FM['jobs'][x] for x in FM['order'] if FM['jobs'][x]['state'] == 'waiting'), None)
            if not j: break
            fm_run(j)


def fm_cancelled(job):
    if job['_cancel']: raise FmCancel()


def fm_hash_into(src, dest, job, h):
    """copies src to dest while hashing; progress into job"""
    with open(src, 'rb') as f, open(dest, 'wb') as o:
        while True:
            fm_cancelled(job)
            b = f.read(FM_CHUNK)
            if not b: break
            o.write(b); h.update(b); job['done'] += len(b)


def fm_hash_file(path, job):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        while True:
            fm_cancelled(job)
            b = f.read(FM_CHUNK)
            if not b: break
            h.update(b); job['done'] += len(b)
    return h.hexdigest()


def fm_copy_file(src, dest, job):
    """copy -> read the copy back -> compare SHA-256 -> rename into place; the half / bad copy is always thrown away"""
    part = dest + '.lbpart'
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    try:
        h = hashlib.sha256()
        job['phase'] = 'copying %s' % os.path.basename(src)
        fm_hash_into(src, part, job, h)
        try: shutil.copystat(src, part)
        except OSError: pass
        job['phase'] = 'checking %s' % os.path.basename(src)
        if fm_hash_file(part, job) != h.hexdigest(): raise RuntimeError('the copy of %s does not match the original (SHA-256): thrown away' % os.path.basename(src))
        if os.path.exists(dest): raise RuntimeError('%s appeared while copying: left alone' % dest)
        os.replace(part, dest); part = None
        return h.hexdigest()
    finally:
        if part and os.path.exists(part):
            try: os.remove(part)
            except OSError: pass


def fm_plan(src):
    """[(full file, rel path under the source's own name)] for a file or a folder (skipping secrets and system folders)"""
    full = src['full']
    if os.path.isfile(full): return [(full, os.path.basename(full))]
    out = []
    for d, dirs, files in os.walk(full):
        dirs[:] = [x for x in dirs if x.lower() not in FM_SKIP and not FM_SECRET.search('\\' + x)]
        for f in files:
            if FM_SECRET.search('\\' + f) or f.lower().endswith('.lbpart'): continue
            p = J(d, f); out.append((p, os.path.relpath(p, os.path.dirname(full))))
    return out


def fm_remove_source(src, done_files):
    """after every file was checked: delete those originals, then the folders left empty; -> what was left behind"""
    left = []
    for p in done_files:
        try: os.remove(p)
        except OSError as e: left.append('%s (%s)' % (p, e.strerror or e))
    if os.path.isdir(src['full']):
        for d, dirs, files in os.walk(src['full'], topdown=False):
            try: os.rmdir(d)
            except OSError: pass
        if os.path.exists(src['full']): left.append('%s (other files are still in it)' % src['full'])
    return left


def fm_run(job):
    job.update(state='running', t=time.time())
    dst = job['_dst']; moved_note = []
    try:
        plans = []
        for s in job['_src']:
            fm_cancelled(job)
            if s.get('remote'): plans.append((s, 'remote')); continue
            if job['op'] == 'move' and s['same'] and dst['kind'] == 'local': plans.append((s, None)); continue
            p = fm_plan(s); plans.append((s, p))
            job['files'] += len(p)
            job['total'] += sum(os.path.getsize(f) for f, _ in p) * (2 if dst['kind'] == 'local' else 1)
        for s, p in plans:
            fm_cancelled(job)
            name = fm_base(s['full'])
            if p == 'remote':                               # off a PC (phase 2)
                where, left = fm_pull(s, dst, job)
                job['results'].append(('moved %s on %s -> %s (checked; the original is in %s\'s Recycle Bin)' % (s['full'], s['pc'], where, s['pc']))
                                      if job['op'] == 'move' else ('copied %s on %s -> %s (checked)' % (s['full'], s['pc'], where)))
                if left: moved_note.append('left behind: ' + '; '.join(left[:5]))
                continue
            if p is None:                                  # a move inside one place: a rename, nothing is copied
                dest = fm_unique(job['_dfull'], name)
                os.rename(s['full'], dest); job['files'] += 1
                job['results'].append('moved %s -> %s' % (s['full'], dest)); continue
            if dst['kind'] == 'local':
                top = os.path.basename(fm_unique(job['_dfull'], name))
                done = []
                for f, rel in p:
                    parts = rel.split(os.sep); parts[0] = top
                    fm_copy_file(f, J(job['_dfull'], *parts), job); done.append(f)
                where = J(job['_dfull'], top)
            else:
                done, where = [], '%s\'s inbox' % dst['pc']
                for f, rel in p:
                    note = fm_push(dst['node'], f, os.path.dirname(rel), job); done.append(f)
                    if len(p) == 1: where = note
            if job['op'] == 'move':
                job['phase'] = 'deleting the originals of %s' % name
                left = fm_remove_source(s, done)
                job['results'].append('moved %s -> %s (checked, original deleted)' % (s['full'], where))
                if left: moved_note.append('could not delete: ' + '; '.join(left[:5]))
            else: job['results'].append('copied %s -> %s (checked)' % (s['full'], where))
        job.update(state='done', phase='', note=' '.join(moved_note) or ('%d file(s), checked' % job['files']))
        fm_cat_add(dst, job)
    except FmCancel:
        job.update(state='cancelled', phase='', note='cancelled: %d file(s) were finished before that%s' % (
            len(job['results']), '; no original was deleted' if job['op'] == 'move' else ''))
    except Exception as e:
        job.update(state='failed', phase='', note=str(e)[:300] + ('; no original of an unfinished item was deleted' if job['op'] == 'move' else ''))
    job['end_t'] = time.time()
    plog('files: %s %s: %s - %s' % (job['op'], job['what'], job['state'], job['note']))


def fm_push(nid, src, folder, job):
    """a file into a PC's inbox: staged in Transfers\\out (hashed on the way), then the signed get_file (the PC checks the SHA-256)"""
    with NODE_LOCK: live = NODES.get(nid)
    if not node_online(live): raise RuntimeError('%s went offline.' % node_label(nid))
    b = live['beat']
    if ver_tuple(b.get('neuron')) < (2, 0): raise RuntimeError('%s runs Neuron %s; receiving files needs 2.0.' % (node_label(nid), b.get('neuron')))
    name = _xsafe_name(os.path.basename(src)); size = os.path.getsize(src)
    if size > XFER_MAX: raise RuntimeError('%s is over 8 GB, too big to send to a PC in one go.' % name)
    os.makedirs(XFER_DIR, exist_ok=True)
    if shutil.disk_usage(XFER_DIR).free < size + 2 * 2**30: raise RuntimeError('Not enough room on the Dell to pass %s through.' % name)
    xid = _cid('x'); d = J(XFER_DIR, xid); os.makedirs(d, exist_ok=True); path = J(d, name)
    rec = {'id': xid, 'node': nid, 'pc': node_label(nid), 'name': name, 'folder': _xsafe_folder(folder), 'size': size, 'got': 0, 'state': 'uploading',
           'note': 'Files tab', 'at': time.strftime('%H:%M:%S'), 't': time.time(), 'path': path, 'sha': '', 'cid': ''}
    with XFER_LOCK: XFER[xid] = rec
    try:
        job['phase'] = 'reading %s' % name
        h = hashlib.sha256(); fm_hash_into(src, path, job, h)
        cid = _cid('f')
        cmd = signed({'k': 'file', 'cid': cid, 'node': str(b.get('id') or nid), 'exp': int(time.time()) + 3600, 'xid': xid,
                      'name': name, 'folder': rec['folder'], 'size': size, 'sha256': h.hexdigest()})
        rec.update(sha=h.hexdigest(), cid=cid, state='sent', note='waiting for %s to fetch it' % node_label(nid))
        with NODE_LOCK: NODE_CMDS.setdefault(nid, []).append({'cmd': cid, 'action': 'get_file', 'args': {'signed': cmd}})
        job['phase'] = 'waiting for %s to fetch %s' % (node_label(nid), name)
        t0 = time.time()
        while rec['state'] in ('sent', 'fetching'):
            if job['_cancel']:
                rec.update(state='failed', note='cancelled', done_t=time.time()); raise FmCancel()
            if time.time() - t0 > 3700: rec.update(state='failed', note='never fetched', done_t=time.time()); break
            time.sleep(0.5)
        if rec['state'] != 'done': raise RuntimeError('%s did not save %s: %s' % (node_label(nid), name, rec.get('note') or '?'))
        return '%s: %s' % (node_label(nid), rec.get('note') or 'saved')
    finally:
        if rec['state'] in ('done', 'failed', 'uploading'): shutil.rmtree(d, ignore_errors=True)
        if rec['state'] == 'uploading': rec.update(state='failed', note='stopped', done_t=time.time())


# ----------------------------------------------------------------------------- phase 2: files OFF a PC
# Only from the folders the AI may read on that PC (Neurons page), never a whole drive. Three signed PowerShell scripts
# (node_run, as that PC's normal user; Neuron refuses them when it runs as admin):
#   survey   how many files / bytes (so the target can be checked for room and progress shown)
#   send     per file: SHA-256 on the PC, then a streamed POST to the node door /neuron/x/files/put?t=<token>&rel=&size=&sha=
#            &mt=. The token is random, for this one job, only from that PC's address, and dies with the job. The hub hashes
#            what arrives; it keeps the file (as .lbpart, renamed when all is in) only when both hashes match.
#   recycle  (a move only, after every file checked out) fetches the list the hub kept (/neuron/x/files/sent?t=) and sends
#            exactly those files to that PC's Recycle Bin, skipping any that changed since (size or time), then removes the
#            folders left empty. Nothing is ever deleted on a PC without a checked copy on the other side.
FM_PULL_NOTE = ('Drag files to the other side to copy them off %s (hold Shift to move: the originals then go to its Recycle Bin, '
                'after the check). Nothing can be put here.')
FM['pulls'] = {}
FM_RECYCLE = True                       # tests: False = the recycle script deletes for good (no test files in the Recycle Bin)


def fm_base(p): return os.path.basename(str(p or '').rstrip('\\/'))


def fm_psq(s): return "'" + str(s).replace("'", "''") + "'"


def fm_remote_path(place, path):
    """a full path on that PC inside one of its AI-readable folders (raises otherwise)"""
    p = str(path or '').strip().strip('"')
    if not (re.match(r'^[A-Za-z]:\\', p) or p.startswith('\\\\')) or '..' in re.split(r'[\\/]+', p) or re.search(r'[\x00-\x1f<>"|?*]', p[2:]):
        raise RuntimeError('Bad path on %s: %s' % (place['pc'], p))
    if re.match(r'^[A-Za-z]:\\?$', p): raise RuntimeError('Not a whole drive: pick folders or files.')
    if FM_SECRET.search(p): raise RuntimeError('That looks like a secrets file or folder: refused.')
    n = os.path.normcase(p.rstrip('\\'))
    for r in place.get('roots') or []:
        rr = os.path.normcase(str(r).rstrip('\\'))
        if n == rr or n.startswith(rr + '\\'): return p.rstrip('\\')
    raise RuntimeError('%s is not inside a folder the AI may read on %s (Neurons page).' % (p, place['pc']))


def fm_hub_addr(ip):
    """this hub's address as that PC sees it (the local address of the route to it: LAN or Tailscale)"""
    if not ip: raise RuntimeError('The PC\'s address is not known yet.')
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try: s.connect((ip, NODE_PORT)); return s.getsockname()[0]
    finally: s.close()


def fm_survey_ps(src):
    return r"""$ErrorActionPreference = 'Stop'
$src = %s
if (-not (Test-Path -LiteralPath $src)) { throw "not there any more: $src" }
$it = Get-Item -LiteralPath $src -Force
if ($it.PSIsContainer) { $f = @(Get-ChildItem -LiteralPath $src -Recurse -File -Force -ErrorAction SilentlyContinue | Where-Object { -not ($_.Attributes -band [IO.FileAttributes]::ReparsePoint) }) } else { $f = @($it) }
$sum = ($f | Measure-Object -Property Length -Sum).Sum; if (-not $sum) { $sum = 0 }
Write-Output ('LBSURVEY ' + (ConvertTo-Json -Compress -InputObject ([ordered]@{ files = $f.Count; bytes = [int64]$sum; dir = [bool]$it.PSIsContainer })))
""" % fm_psq(src)


def fm_send_ps(src, url):
    return r"""$ErrorActionPreference = 'Stop'
$src = %s; $url = %s
$it = Get-Item -LiteralPath $src -Force
$base = Split-Path -Path $it.FullName -Parent
if ($it.PSIsContainer) { $f = @(Get-ChildItem -LiteralPath $src -Recurse -File -Force -ErrorAction SilentlyContinue | Where-Object { -not ($_.Attributes -band [IO.FileAttributes]::ReparsePoint) }) } else { $f = @($it) }
$n = 0; [int64]$bytes = 0; $buf = New-Object byte[] 1048576
foreach ($x in $f) {
  $rel = $x.FullName.Substring($base.Length).TrimStart('\')
  $sha = (Get-FileHash -LiteralPath $x.FullName -Algorithm SHA256).Hash.ToLower()
  $u = $url + '&rel=' + [Uri]::EscapeDataString($rel) + '&size=' + $x.Length + '&sha=' + $sha + '&mt=' + $x.LastWriteTimeUtc.Ticks
  $req = [Net.HttpWebRequest]::Create($u); $req.Method = 'POST'; $req.Proxy = $null; $req.AllowWriteStreamBuffering = $false
  $req.ContentLength = $x.Length; $req.ContentType = 'application/octet-stream'; $req.Timeout = 600000; $req.ReadWriteTimeout = 600000; $req.KeepAlive = $false
  $in = [IO.File]::Open($x.FullName, 'Open', 'Read', 'ReadWrite')
  try { $out = $req.GetRequestStream(); try { while (($k = $in.Read($buf, 0, $buf.Length)) -gt 0) { $out.Write($buf, 0, $k) } } finally { $out.Close() } } finally { $in.Close() }
  try { $resp = $req.GetResponse(); $resp.Close() }
  catch [Net.WebException] { $m = ''; if ($_.Exception.Response) { $m = (New-Object IO.StreamReader($_.Exception.Response.GetResponseStream())).ReadToEnd() }; throw "Local-Brain refused $rel : $m" }
  $n++; $bytes += $x.Length }
Write-Output ('LBPULL ' + (ConvertTo-Json -Compress -InputObject ([ordered]@{ files = $n; bytes = $bytes })))
""" % (fm_psq(src), fm_psq(url))


def fm_recycle_ps(src, url, recycle=True):
    return r"""$ErrorActionPreference = 'Stop'
$src = %s; $url = %s; $recycle = $%s
$base = Split-Path -Path $src -Parent
$wc = New-Object Net.WebClient; $wc.Proxy = $null
$j = $wc.DownloadString($url) | ConvertFrom-Json
Add-Type -AssemblyName Microsoft.VisualBasic
$ok = 0; $bad = @()
foreach ($x in @($j.files)) {
  $p = Join-Path $base $x.rel
  try {
    $fi = Get-Item -LiteralPath $p -Force
    if ($fi.Length -ne [int64]$x.size -or $fi.LastWriteTimeUtc.Ticks -ne [int64]$x.mt) { $bad += "$p (changed since it was sent: left alone)"; continue }
    if ($recycle) { [Microsoft.VisualBasic.FileIO.FileSystem]::DeleteFile($p, 'OnlyErrorDialogs', 'SendToRecycleBin') } else { Remove-Item -LiteralPath $p -Force }
    $ok++ } catch { $bad += "$p ($($_.Exception.Message))" } }
if (Test-Path -LiteralPath $src -PathType Container) {
  Get-ChildItem -LiteralPath $src -Recurse -Directory -Force | Sort-Object { $_.FullName.Length } -Descending | ForEach-Object { if (-not (Get-ChildItem -LiteralPath $_.FullName -Force)) { Remove-Item -LiteralPath $_.FullName -Force } }
  if (-not (Get-ChildItem -LiteralPath $src -Force)) { Remove-Item -LiteralPath $src -Force } else { $bad += "$src (other files are still in it)" } }
Write-Output ('LBRECYCLE ' + (ConvertTo-Json -Compress -InputObject ([ordered]@{ ok = $ok; bad = @($bad) })))
""" % (fm_psq(src), fm_psq(url), 'true' if recycle else 'false')


def fm_ps_json(r, tag, pc):
    """the JSON after `tag` in a node_run answer; raises with the PC's own words when the script failed"""
    out = str(r.get('out') or '')
    for line in out.splitlines():
        if line.startswith(tag + ' '):
            try: return json.loads(line[len(tag) + 1:])
            except ValueError: break
    if r.get('pending'): raise RuntimeError('%s did not answer in time (%s)' % (pc, r.get('note') or ''))
    why = [l for l in out.splitlines() if l.strip() and not l.startswith('[stderr]')]
    raise RuntimeError('%s: %s' % (pc, (why[-1] if why else r.get('note') or 'the script failed')[:300]))


def fm_door_pull(h):
    q = urllib.parse.parse_qs(h.path.partition('?')[2]); g = lambda k: (q.get(k) or [''])[0]
    pull = FM['pulls'].get(g('t'))
    if not pull or time.time() > pull['exp']: return h.send(403, {'error': 'no such transfer (finished or cancelled)'}), None
    if h.client_address[0] != pull['ip']:
        plog('files: %s tried a transfer meant for %s - refused' % (h.client_address[0], pull['ip'])); return h.send(403, {'error': 'not yours'}), None
    return None, pull


def fm_door_put(h):
    """node door POST /neuron/x/files/put: one file from a PC (streamed; kept only when its SHA-256 matches the PC's)"""
    _, pull = fm_door_pull(h)
    if not pull: return
    q = urllib.parse.parse_qs(h.path.partition('?')[2]); g = lambda k: (q.get(k) or [''])[0]
    job = pull['job']
    if pull['state'] != 'receiving' or job['_cancel']: return h.send(409, {'error': 'cancelled'})
    try: n = int(h.headers.get('Content-Length') or -1); size = int(g('size')); mt = int(g('mt') or 0)
    except ValueError: return h.send(400, {'error': 'bad numbers'})
    rel = g('rel'); want = g('sha').lower()
    try: parts = fm_parts(rel)
    except RuntimeError as e: return h.send(400, {'error': str(e)})
    if not parts or n != size or n < 0 or not re.fullmatch(r'[0-9a-f]{64}', want) or rel in pull['files']: return h.send(400, {'error': 'bad file announcement'})
    if FM_SECRET.search('\\'.join(parts)):                                  # never taken: read and thrown away
        left = n
        while left > 0:
            b = h.rfile.read(min(FM_CHUNK, left))
            if not b: break
            left -= len(b)
        pull['skipped'].append(rel); return h.send(200, {'ok': True, 'skipped': True})
    final = J(pull['dest'], pull['top'], *parts[1:]) if len(parts) > 1 else J(pull['dest'], pull['top'])
    part = final + '.lbpart'
    os.makedirs(os.path.dirname(part), exist_ok=True)
    sha, left = hashlib.sha256(), n
    try:
        with open(part, 'wb') as f:
            while left > 0:
                if job['_cancel']: raise RuntimeError('cancelled')
                b = h.rfile.read(min(FM_CHUNK, left))
                if not b: raise RuntimeError('the file stopped half way')
                f.write(b); sha.update(b); left -= len(b); job['done'] += len(b)
        if sha.hexdigest() != want: raise RuntimeError('%s arrived different from the original (SHA-256): thrown away' % rel)
    except Exception as e:
        try: os.remove(part)
        except OSError: pass
        pull['error'] = pull.get('error') or str(e)
        return h.send(409, {'error': str(e)[:200]})
    pull['files'][rel] = {'size': n, 'mt': mt, 'sha': want, 'part': part, 'final': final}
    return h.send(200, {'ok': True})


def fm_door_sent(h):
    """node door GET /neuron/x/files/sent: the files the hub kept (checked) for a move's recycle step"""
    _, pull = fm_door_pull(h)
    if not pull: return
    if pull['state'] != 'kept': return h.send(409, {'error': 'not checked yet'})
    return h.send(200, {'files': [{'rel': r, 'size': x['size'], 'mt': x['mt']} for r, x in pull['files'].items()]})


def fm_pull(s, dst, job):
    """copies (or moves) a file / folder off a PC into a local place or another PC's inbox; -> (where, things left behind)"""
    nid, pc = s['node'], s['pc']
    with NODE_LOCK: live = NODES.get(nid)
    if not node_online(live): raise RuntimeError('%s went offline.' % pc)
    name = fm_base(s['full'])
    job['phase'] = 'asking %s about %s' % (pc, name)
    sv = fm_ps_json(node_run(nid, fm_survey_ps(s['full']), timeout=300, wait=330), 'LBSURVEY', pc)
    nfiles, nbytes = int(sv.get('files') or 0), int(sv.get('bytes') or 0)
    local = dst['kind'] == 'local'
    job['files'] += nfiles; job['total'] += nbytes * (1 if local else 2)
    if local: dest, top = job['_dfull'], fm_base(fm_unique(job['_dfull'], name))
    else: dest, top = J(XFER_DIR, 'pull-' + _cid('p')), name
    os.makedirs(dest, exist_ok=True)
    if shutil.disk_usage(dest).free < nbytes + 512 * 2**20: raise RuntimeError('Not enough room for %s (%s).' % (name, fm_size(nbytes)))
    tok = base64.urlsafe_b64encode(os.urandom(24)).decode().rstrip('=')
    pull = {'job': job, 'ip': live.get('ip') or '', 'state': 'receiving', 'files': {}, 'skipped': [], 'exp': time.time() + 4000, 'dest': dest, 'top': top}
    door = 'http://%s:%d/neuron/x/files/' % (fm_hub_addr(pull['ip']), NODE_PORT)
    FM['pulls'][tok] = pull
    left, where = [], ''
    try:
        job['phase'] = '%s is sending %s' % (pc, name)
        r = node_run(nid, fm_send_ps(s['full'], door + 'put?t=' + tok), timeout=3600, wait=3700)
        fm_cancelled(job)
        try: res = fm_ps_json(r, 'LBPULL', pc)
        except RuntimeError as e: raise RuntimeError(pull.get('error') or str(e))
        if int(res.get('files') or 0) != len(pull['files']) + len(pull['skipped']) or pull.get('error'):
            raise RuntimeError(pull.get('error') or '%s sent %s file(s) but %d arrived whole: nothing kept' % (pc, res.get('files'), len(pull['files'])))
        pull['state'] = 'checked'
        for rel, x in pull['files'].items():                                # every file checked: now they get their real names
            os.replace(x['part'], x['final'])
        if local: where = J(dest, top)
        else:
            for rel, x in pull['files'].items():
                fm_push(dst['node'], x['final'], os.path.dirname(rel.replace('\\', '/')), job)
            where = '%s\'s inbox' % dst['pc']
        pull['state'] = 'kept'
        if pull['skipped']: left.append('not taken (look like secrets): ' + ', '.join(pull['skipped'][:5]))
        if job['op'] == 'move':
            job['phase'] = 'sending the originals on %s to its Recycle Bin' % pc
            rr = fm_ps_json(node_run(nid, fm_recycle_ps(s['full'], door + 'sent?t=' + tok, FM_RECYCLE), timeout=600, wait=630), 'LBRECYCLE', pc)
            left += list(rr.get('bad') or [])
        return where, left
    finally:
        FM['pulls'].pop(tok, None)
        if pull['state'] in ('receiving', 'checked'):                       # failed / cancelled: nothing half-done is kept
            for x in pull['files'].values():
                for p in (x['part'],) + ((x['final'],) if pull['state'] == 'checked' else ()):
                    try: os.remove(p)
                    except OSError: pass
            if local:
                try: shutil.rmtree(J(dest, top)) if os.path.isdir(J(dest, top)) and not any(f for _, _, f in os.walk(J(dest, top))) else None
                except OSError: pass
        if not local: shutil.rmtree(dest, ignore_errors=True)


# ----------------------------------------------------------------------------- trash, new folder, upload, download
def fm_trash(pid, paths):
    place = fm_place(pid)
    if place.get('kind') != 'local' or place.get('mode') != 'rw': raise RuntimeError('%s is read only: nothing can be deleted there.' % place['name'])
    stamp = time.strftime('%Y%m%d-%H%M%S'); out = []
    for rel in paths or []:
        parts = fm_parts(rel)
        if not parts: raise RuntimeError('Not the whole place.')
        if parts[0] == FM_TRASH: raise RuntimeError('That is already in the trash. To erase it for good, empty %s yourself in Explorer.' % FM_TRASH)
        full = fm_path(place, rel)
        if not os.path.exists(full): raise RuntimeError('Not there any more: %s' % full)
        dest = J(place['path'], FM_TRASH, stamp, *parts)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        os.rename(full, dest); out.append(dest)
        plog('files: %s -> trash %s' % (full, dest))
    return {'message': 'Moved %d item(s) to %s (nothing erased; move them back to undo).' % (len(out), J(place['path'], FM_TRASH, stamp)), 'trash': out}


def fm_mkdir(pid, rel, name):
    place = fm_place(pid)
    if place.get('kind') != 'local' or place.get('mode') != 'rw': raise RuntimeError('%s is read only.' % place['name'])
    n = _xsafe_name(name)
    full = J(fm_path(place, rel), n)
    if os.path.exists(full): raise RuntimeError('%s is already there.' % n)
    os.makedirs(full); return {'message': 'Made %s' % full}


def fm_upload(h, method, u):
    """raw POST /api/x/files/upload?place=&path=&name=: the file streamed into a read/write folder (as .lbpart, then renamed)"""
    if u.path != '/api/x/files/upload': return False
    if method != 'POST': h.send(405, {'error': 'POST only'}); return True
    if getattr(h, '_nui', None): h.send(403, {'error': 'Not from a Neuron window.'}); return True
    q = urllib.parse.parse_qs(u.query); g = lambda k: (q.get(k) or [''])[0]
    part = None
    try:
        place = fm_place(g('place'))
        if place.get('kind') != 'local' or place.get('mode') != 'rw': raise RuntimeError('%s is read only: nothing can be put there.' % place['name'])
        folder = fm_path(place, g('path'))
        if not os.path.isdir(folder): raise RuntimeError('No such folder: %s' % folder)
        name = _xsafe_name(g('name'))
        n = int(h.headers.get('Content-Length') or -1)
        if n < 0: raise RuntimeError('No file.')
        if shutil.disk_usage(folder).free < n + 256 * 2**20: raise RuntimeError('Not enough room there for %s.' % name)
        dest = fm_unique(folder, name); part = dest + '.lbpart'; left = n
        with open(part, 'wb') as f:
            while left > 0:
                b = h.rfile.read(min(FM_CHUNK, left))
                if not b: raise RuntimeError('The upload stopped half way.')
                f.write(b); left -= len(b)
        os.replace(part, dest); part = None
        plog('files: upload %s (%d KB)' % (dest, n // 1024))
        h.send(200, {'saved': dest, 'name': os.path.basename(dest), 'size': n})
    except Exception as e:
        try: h.send(400, {'error': str(e)[:300]})
        except OSError: pass
    finally:
        if part and os.path.exists(part):
            try: os.remove(part)
            except OSError: pass
    return True


def fm_download(h, q):
    g = lambda k: (q.get(k) or [''])[0]
    place = fm_place(g('place'))
    full = fm_path(place, g('path'))
    if not os.path.isfile(full): raise RuntimeError('Only files can be downloaded (one at a time).')
    size = os.path.getsize(full); name = os.path.basename(full)
    h.send_response(200); h.send_header('Content-Type', 'application/octet-stream'); h.send_header('Content-Length', str(size))
    h.send_header('Content-Disposition', "attachment; filename=\"%s\"; filename*=UTF-8''%s" % (re.sub(r'[^\x20-\x7e]|"', '_', name), urllib.parse.quote(name)))
    h.send_header('Cache-Control', 'no-store'); h.end_headers()
    with open(full, 'rb') as f:
        while True:
            b = f.read(FM_CHUNK)
            if not b: break
            h.wfile.write(b)
    return ('DONE',)


# ----------------------------------------------------------------------------- the name catalog (for the chat helper)
def fm_walk(place, limit=FM_CAT_MAX, until=None):
    rows, stack, n = [], [''], 0
    while stack and len(rows) < limit:
        rel = stack.pop()
        if until and time.time() > until: break
        try: it = list(os.scandir(J(place['path'], *rel.split('/')) if rel else place['path']))
        except OSError: continue
        for e in it:
            low = e.name.lower()
            if low in FM_SKIP or low == FM_TRASH.lower() or low.startswith('.git') or FM_SECRET.search('\\' + e.name): continue
            if not rel and low in (place.get('hide') or []): continue
            r = rel + '/' + e.name if rel else e.name
            try:
                if e.is_dir(): stack.append(r)
                else: st = e.stat(); rows.append((r, st.st_size, int(st.st_mtime)))
            except OSError: continue
        n += 1
        if n % 300 == 0: time.sleep(0.01)
    return rows


def fm_cat_build():
    if FM['cat_busy']: return
    FM['cat_busy'] = True; t0 = time.time()
    try:
        for p in fm_places(nodes=False):
            if p['kind'] == 'local' and p['ok']:
                FM['cat'][p['id']] = fm_walk(p)
        FM['cat_at'] = time.time()
        FM['cat_note'] = '%d names in %d places (%.0f s)' % (sum(len(v) for v in FM['cat'].values()), len(FM['cat']), time.time() - t0)
        plog('files: name catalog ' + FM['cat_note'])
    except Exception as e: FM['cat_note'] = 'catalog failed: %r' % e; plog('files: ' + FM['cat_note'])
    finally: FM['cat_busy'] = False


def fm_cat_add(dst, job):
    """what a job just put in a local place goes into the catalog at once"""
    if dst.get('kind') != 'local' or dst['id'] not in FM['cat']: return
    try:
        for line in job['results']:
            m = re.search(r'-> (.+?)(?: \(|$)', line)
            if not m: continue
            p = m.group(1)
            if os.path.isfile(p):
                rel = fm_rel_of(dst, p)
                if rel: FM['cat'][dst['id']].append((rel, os.path.getsize(p), int(os.path.getmtime(p))))
    except Exception: pass


def fm_cat_loop():
    time.sleep(300)
    while True:
        try:
            if time.time() - FM['cat_at'] > FM_CAT_EVERY: fm_cat_build()
        except Exception as e: plog('files catalog loop: %r' % e)
        time.sleep(600)


def fm_find(name, pcs=True):
    """hits for a file name: [{place, pname, rel, size, mtime, remote, pc}] best first (exact name, then all words, newest)"""
    q = fm_norm_path(str(name or '').strip().strip('"\''))
    places = fm_places(nodes=pcs)
    hits = []
    if re.match(r'^(?:[A-Za-z]:[\\/]|\\\\)', q):                 # a full path
        for p in places:
            if p['kind'] != 'local': continue
            rel = fm_rel_of(p, q)
            if rel and os.path.exists(q) and not (p.get('hide') and rel.split('/')[0].lower() in p['hide']):
                st = os.stat(q)
                return [{'place': p['id'], 'pname': p['name'], 'rel': rel, 'size': None if os.path.isdir(q) else st.st_size, 'mtime': int(st.st_mtime), 'remote': False}]
        return []
    ql = q.lower().replace('\\', '/')
    words = [w for w in re.split(r'[\s_\-./]+', ql) if w]
    if not words: return []
    def score(rel):
        base = rel.rsplit('/', 1)[-1].lower()
        if base == ql.rsplit('/', 1)[-1]: return 3
        if all(w in base for w in words): return 2
        if all(w in rel.lower() for w in words): return 1
        return 0
    for p in places:
        if p['kind'] != 'local' or not p['ok']: continue
        rows = FM['cat'].get(p['id'])
        if rows is None: rows = fm_walk(p, limit=60000, until=time.time() + 12)
        for rel, size, mt in rows:
            s = score(rel)
            if s >= 2: hits.append((s, mt, {'place': p['id'], 'pname': p['name'], 'rel': rel, 'size': size, 'mtime': mt, 'remote': False}))
    if pcs and 'files_search_all' in globals() and any(p['kind'] == 'remote' for p in places):
        box = {}
        def look():
            try: box['r'] = files_search_all(q, limit=5)
            except Exception as e: box['r'] = {'error': str(e)}
        t = threading.Thread(target=look, daemon=True); t.start(); t.join(25)
        rplace = {p['pc']: p['id'] for p in places if p['kind'] == 'remote'}
        for pc, r in ((box.get('r') or {}).get('by_pc') or {}).items():
            for x in (r or {}).get('results') or []:
                if pc not in rplace: continue
                path = str(x.get('path') or ''); s = score(path.replace('\\', '/'))
                if s >= 2:
                    try: mt = int(time.mktime(time.strptime(str(x.get('modified')), '%Y-%m-%d')))
                    except (ValueError, OverflowError): mt = 0
                    hits.append((s, mt, {'place': rplace[pc], 'pname': pc, 'rel': path, 'size': int(x.get('kb') or 0) * 1024, 'mtime': mt, 'remote': True, 'pc': pc}))
    hits.sort(key=lambda x: (-x[0], -x[1]))
    return [h for _, _, h in hits[:8]]


# ----------------------------------------------------------------------------- where "to the MSI" points
def fm_pc_aliases():
    """[(place or None, label, host, [aliases], online)] for the Dell and every PC Local-Brain knows"""
    hosts = fm_hosts()
    out = [('dell', 'Dell (hub)', fm_hub(), hosts.get(fm_hub(), []) + ['dell', 'hub', fm_hub().lower()], True)]
    seen = {fm_hub()}
    nplaces = {p['host']: p for p in fm_node_places() if p['kind'] == 'inbox'}
    with NODE_LOCK: items = list(NODES.items())
    for nid, live in items:
        try:
            if node_is_phone(nid): continue
            b = live.get('beat') or {}; host = str(b.get('name') or nid).upper()
            if host in seen: continue
            seen.add(host)
            label = node_label(nid) or host
            al = set(hosts.get(host, [])) | {label.lower(), host.lower(), nid.lower()}
            al |= {w for w in re.split(r'[\s()_-]+', label.lower()) if len(w) > 2}
            pl = nplaces.get(host)
            out.append((pl['id'] if pl else None, label, host, sorted(al), bool(pl)))
        except Exception: continue
    for host, al in hosts.items():
        if host not in seen: out.append((None, al[0].upper() if len(al[0]) < 6 else al[0].title(), host, al, False))
    return out


def fm_target(text):
    """-> {'place', 'rel', 'label', 'why'} | {'ask': [(place, label)], 'why'} | {'error'} | None (not a place: not ours)"""
    t = fm_norm_path(str(text or '').strip().strip('"\'').rstrip('.!? '))
    places = fm_places()
    if re.match(r'^(?:[A-Za-z]:[\\/]|\\\\)', t):                    # a full path
        for p in places:
            if p['kind'] != 'local': continue
            rel = fm_rel_of(p, t)
            if rel is None: continue
            parts = fm_parts(rel)
            if p.get('hide') and parts and parts[0].lower() in p['hide']:
                dl = [d for d in places if d['id'].startswith('drive:') and len(parts) > 1 and d.get('folder', '').lower() == parts[1].lower()]
                if not dl: return {'error': 'There is no Z440 drive called %s on the intranet.' % (parts[1] if len(parts) > 1 else '?')}
                p, rel = dl[0], '/'.join(parts[2:])
            return fm_target_place(p, rel, explicit=True)
        return {'error': 'I can only put files on the Z440 drives (N:\\Drives\\...), the share (N:\\), the Dell inbox or a PC\'s inbox.'}
    low = re.sub(r'\s+', ' ', t.lower())
    low = re.sub(r"^(?:the|my|our)\s+", '', low)
    low = re.sub(r"(?:'s)?\s+(?:inbox|pc|computer|laptop|machine|folder)$", '', low).strip()
    low = re.sub(r"'s$", '', low)
    if low in ('share', 'cluster share', 'cluster', 'n:', 'n', 'n drive', 'intranet share', 'network share'):
        p = next((x for x in places if x['id'] == 'share'), None)
        return fm_target_place(p, FM_DROP) if p else {'error': 'The cluster share can not be reached (the Z440 is off?).'}
    m = re.match(r'^(?:drive\s+([a-z])|([a-z]):|([a-z])\s+drive|([a-z]))$', low)
    drives = [x for x in places if x['id'].startswith('drive:')]
    letter = next((g for g in m.groups() if g), '') if m else ''
    if letter and not (m.group(4) and letter in 'ai'):          # a bare "a" / "i" is a word, not a drive
        d = next((x for x in drives if x['letter'].lower() == letter), None)
        if d: return fm_target_place(d, FM_DROP)
        return {'error': 'There is no Z440 drive %s: on the intranet. Type /drives to see them.' % letter.upper()}
    for d in drives:
        names = {d['folder'].lower(), d['name'].lower(), d['name'].split(': ', 1)[-1].lower(), d['folder'].split('-', 1)[-1].replace('-', ' ').lower()}
        if low in names: return fm_target_place(d, FM_DROP)
    if re.match(r'^(?:pc|computer|node)\s*#?\s*\d+$', low):
        opts = [(pl, lab) for pl, lab, host, al, on in fm_pc_aliases() if pl]
        return {'ask': opts, 'why': '"%s" is not a name I know for any PC.' % t}
    hits = [(pl, lab, host, on) for pl, lab, host, al, on in fm_pc_aliases() if low in al or low == lab.lower()]
    if not hits: return None
    note = ''
    if len({h[2] for h in hits}) > 1:
        opts = [(pl, lab) for pl, lab, host, on in hits if pl]
        if len(opts) != 1:
            return {'ask': opts, 'why': '"%s" fits more than one PC.' % t} if opts else {'error': 'None of the PCs called "%s" is on right now.' % t}
        note = '"%s" also fits %s, which is off, so I picked %s. ' % (t, ', '.join(lab for pl, lab, host, on in hits if not pl), opts[0][1])
        hits = [h for h in hits if h[0] == opts[0][0]]
    pl, lab, host, on = hits[0]
    if not pl: return {'error': '%s is not linked right now (off, or its Neuron is not running), so nothing can be sent to it.' % lab}
    r = fm_target_place(fm_place(pl, places), '')
    if note and not r.get('error'): r['why'] = note + r['why']
    return r


def fm_target_place(p, rel, explicit=False):
    if not fm_writable(p):
        return {'error': '%s is read only: nothing can be put there. Read/write drives: %s.' % (p['name'], ', '.join(
            x['name'] for x in fm_places(nodes=False) if x['id'].startswith('drive:') and x['mode'] == 'rw') or 'none')}
    if p['kind'] == 'inbox':
        why = 'On a PC, Local-Brain can only put files in its inbox (Downloads\\%s): the PC checks the file\'s fingerprint and saves nothing anywhere else.' % FM_DROP
    elif p['id'] == 'dell': why = 'On the Dell, files go to its inbox (Downloads\\%s).' % FM_DROP
    elif explicit: why = ''
    else: why = 'Into a "%s" folder, so nothing lands loose in the root of %s.' % (FM_DROP, p['name'])
    return {'place': p['id'], 'rel': rel, 'label': fm_label(p, rel), 'why': why}


# ----------------------------------------------------------------------------- the chat helper
FM_CHAT_RE = re.compile(r'(?is)^\s*(?:/(copy|move)\s+|(?:(?:please|pls|can\s+you|could\s+you|would\s+you|local[- ]?brain,?|hey\s+local[- ]?brain,?)\s+)*'
                        r'(copy|move|send|put|transfer)\s+)(.+?)\s+(?:over\s+)?(?:to|into|onto)\s+(.+?)\s*(?:,?\s*please)?[.!?]*\s*$')
FM_JOBS_RE = re.compile(r'(?is)^\s*/files\b')
FM_YES = re.compile(r'(?is)^\s*(?:y|yes|yep|yeah|ok|okay|go|go ahead|do it|sure|confirm)\b[\s.!]*$')
FM_NO = re.compile(r'(?is)^\s*(?:n|no|nope|cancel|stop|don\'?t|never ?mind)\b[\s.!]*$')


def fm_size(n):
    if n is None: return ''
    for u in ('bytes', 'KB', 'MB', 'GB', 'TB'):
        if n < 1024 or u == 'TB': return ('%d %s' % (n, u)) if u == 'bytes' else ('%.1f %s' % (n, u))
        n /= 1024.0


def fm_hit_text(i, h):
    when = time.strftime('%Y-%m-%d', time.localtime(h['mtime'])) if h.get('mtime') else ''
    where = ('%s: %s' % (h['pc'], h['rel'])) if h['remote'] else ('%s: %s' % (h['pname'], h['rel'].replace('/', '\\')))
    return '%d. **%s** (%s) - %s' % (i, os.path.basename(h['rel'].replace('\\', '/')), ', '.join(x for x in (fm_size(h.get('size')), when) if x), where)


def fm_chat_plan(op, what, tgt):
    """-> (reply text, pending or None)"""
    hits = fm_find(what)
    if not hits:
        return ('I could not find a file called "%s" on the Z440 drives, the share, the Dell folders or the PCs\' readable folders. '
                'Check the name, or give the full path (N:\\Drives\\...).%s' % (what, '' if FM['cat_at'] else
                ' (The name catalog is still being built; only quick looks were made.)'), None)
    pend = {'op': op, 'what': what, 'hits': hits, 'tgt': tgt, 'exp': time.time() + 600}
    if len(hits) > 1:
        exact = [h for h in hits if os.path.basename(h['rel'].replace('\\', '/')).lower() == what.strip('"\'').lower()]
        if len(exact) != 1:
            pend['step'] = 'file'
            return ('More than one file fits "%s". Which one? Answer with its number (or no).\n\n%s' % (what, '\n'.join(fm_hit_text(i + 1, h) for i, h in enumerate(hits))), pend)
        pend['hits'] = exact
    return fm_chat_next(pend)


def fm_chat_next(pend):
    h = pend['hits'][0]; tgt = pend['tgt']
    if tgt.get('ask') is not None:
        pend['step'] = 'pc'
        if not tgt['ask']: return (tgt['why'] + ' No PC is linked right now.', None)
        return ('%s Which one? Answer with its number (or no).\n\n%s' % (tgt['why'], '\n'.join('%d. %s' % (i + 1, lab) for i, (pl, lab) in enumerate(tgt['ask']))), pend)
    pend['step'] = 'confirm'
    src = fm_place(h['place'])
    op = pend['op']
    lines = [fm_hit_text(1, h)[3:], '']
    if h['remote'] and tgt.get('place') == 'pc:' + src['node']:
        return ('That file is already on %s.' % h['pc'], None)
    if op == 'move' and src['mode'] not in ('rw', 'pull'):
        op = pend['op'] = 'copy'
        lines.append('%s is read only, so I can not move it (that would delete the original). I can **copy** it instead.' % src['name'])
    if h['remote'] and op == 'move':
        lines.append('I will **move** it from **%s** to **%s**: %s sends it, both ends check it matches (SHA-256), and only then the original '
                     'goes to %s\'s Recycle Bin.' % (h['pc'], tgt['label'], h['pc'], h['pc']))
    elif h['remote']:
        lines.append('I will **copy** it from **%s** to **%s**: %s sends it and both ends check it matches (SHA-256). The original stays on %s.'
                     % (h['pc'], tgt['label'], h['pc'], h['pc']))
    elif op == 'move':
        lines.append('I will **move** it to **%s**: copy it, check the copy matches (SHA-256), and only then delete the original.' % tgt['label'])
    else:
        lines.append('I will **copy** it to **%s** and check the copy matches (SHA-256). The original stays where it is.' % tgt['label'])
    if tgt.get('why'): lines.append(tgt['why'])
    lines.append('\nSay **yes** to go, or **no**.')
    return ('\n'.join(lines), pend)


def fm_chat_go(pend):
    h = pend['hits'][0]; tgt = pend['tgt']
    try: job = fm_job_new(pend['op'], [{'place': h['place'], 'path': h['rel']}], {'place': tgt['place'], 'path': tgt['rel']}, who='chat')
    except Exception as e: return 'Not done: %s' % e
    t0 = time.time()
    while time.time() - t0 < 50:
        with FM['lock']: j = FM['jobs'].get(job['id'])
        if j['state'] in ('done', 'failed', 'cancelled'): break
        time.sleep(0.5)
    j = fm_pub(j)
    if j['state'] == 'done': return 'Done. ' + '; '.join(j['results']) + ('\n\n' + j['note'] if ('could not' in j['note'] or 'left behind' in j['note']) else '')
    if j['state'] in ('failed', 'cancelled'): return 'Not done (%s): %s' % (j['state'], j['note'])
    return ('Still going (%s%%, %s). Watch it on the **Files** tab (you can cancel it there), or type /files.' % (j['pct'], j['phase'] or j['state']))


def fm_jobs_text():
    js = fm_jobs()['jobs'][:8]
    if not js: return 'No file jobs since the last restart. The Files tab copies and moves between the Z440 drives, the share, the Dell and the PCs.'
    return 'File jobs (newest first):\n\n' + '\n'.join('- %s **%s** %s -> %s: %s%s' % (
        j['at'], j['op'], j['what'], j['to'], j['state'], (' %s%%' % j['pct']) if j['state'] == 'running' else (' - ' + j['note'] if j['note'] else '')) for j in js)


def fm_chat_reply(last):
    """the answer for an owner's chat message, or None when it is not for the file mover"""
    uid = cur_user()
    pend = FM['pending'].get(uid)
    if pend and pend['exp'] > time.time():
        s = last.strip()
        if FM_NO.match(s): FM['pending'].pop(uid, None); return 'OK, nothing done.'
        if pend['step'] == 'confirm' and FM_YES.match(s):
            FM['pending'].pop(uid, None); return fm_chat_go(pend)
        mnum = re.match(r'^\s*#?(\d{1,2})\s*[.!]?\s*$', s)
        if pend['step'] in ('file', 'pc') and mnum:
            i = int(mnum.group(1)) - 1
            if pend['step'] == 'file':
                if not 0 <= i < len(pend['hits']): return 'Pick a number from 1 to %d (or no).' % len(pend['hits'])
                pend['hits'] = [pend['hits'][i]]
            else:
                opts = pend['tgt']['ask']
                if not 0 <= i < len(opts): return 'Pick a number from 1 to %d (or no).' % len(opts)
                pend['tgt'] = fm_target_place(fm_place(opts[i][0]), '')
            text, np = fm_chat_next(pend)
            if np: FM['pending'][uid] = np
            else: FM['pending'].pop(uid, None)
            return text
    FM['pending'].pop(uid, None)
    if FM_JOBS_RE.match(last): return fm_jobs_text()
    m = FM_CHAT_RE.match(last[:400])
    if not m or '\n' in last.strip(): return None
    explicit = bool(m.group(1))
    raw = m.group(3).strip()
    if not explicit and not (raw[:1] in '"\'' or re.search(r'\.[A-Za-z0-9]{1,6}$', raw) or re.match(r'^(?:[A-Za-z]:[\\/]|\\\\)', raw)):
        return None                       # "send this to the AM5": not a file name; /copy or quotes make it one
    op = 'move' if (m.group(1) or m.group(2)).lower() == 'move' else 'copy'
    what = re.sub(r'(?i)^(?:the\s+)?(?:file|folder)\s+(?:called\s+|named\s+)?', '', m.group(3).strip()).strip().strip('"\'')
    tgt = fm_target(m.group(4))
    if tgt is None:
        if not explicit: return None
        return 'I do not know a place called "%s". Places: a PC (Dell, Z440, AM5, MSI Thin, ...), a Z440 drive (L, H, ...), the share, or a path like N:\\Drives\\L-Asset-Mirror\\Manuals.' % m.group(4)
    if tgt.get('error'): return tgt['error']
    text, np = fm_chat_plan(op, what, tgt)
    if np: FM['pending'][uid] = np
    return text


_chat_before_filestab = Handler.chat
def files_chat(self, b):
    msgs = b.get('messages') or []
    last = next((m.get('content', '') for m in reversed(msgs) if m.get('role') == 'user'), '') or ''
    if isinstance(last, str) and last.strip() and is_owner() and not DEMO:
        try: r = fm_chat_reply(last)
        except Exception as e:
            plog('files chat failed: %r' % e); r = 'The file mover hit a problem: %s' % e
        if r is not None: return self.archive_reply(r)
    return _chat_before_filestab(self, b)


# ----------------------------------------------------------------------------- routes
def _fm_owner(h):
    if getattr(h, '_nui', None) or not is_owner(): raise PermissionError('Only the owner can use the Files tab (on the Dell, or signed in with the owner PIN).')


def fm_api_places(h, q):
    _fm_owner(h)
    ps = fm_places()
    return {'places': [{k: v for k, v in p.items() if k != 'roots'} for p in ps], 'catalog': FM['cat_note']}


def fm_api_list(h, q):
    _fm_owner(h); g = lambda k: (q.get(k) or [''])[0]
    return fm_list(g('place'), g('path'))


def fm_api_download(h, q):
    _fm_owner(h); return fm_download(h, q)


def fm_api_jobs(h, q):
    _fm_owner(h); return fm_jobs()


def fm_api_copy(h, b):
    _fm_owner(h)
    return {'job': fm_job_new(b.get('op'), b.get('items') or [], b.get('to') or {}, who='tab')}


def fm_api_cancel(h, b):
    _fm_owner(h); return fm_cancel(b.get('id'))


def fm_api_trash(h, b):
    _fm_owner(h)
    if b.get('confirm') is not True: raise RuntimeError('Deleting needs a confirm.')
    return fm_trash(b.get('place'), b.get('paths') or [])


def fm_api_mkdir(h, b):
    _fm_owner(h); return fm_mkdir(b.get('place'), b.get('path'), b.get('name'))


Handler.chat = files_chat
ext_route('GET', '/api/x/files/places', fm_api_places)
ext_route('GET', '/api/x/files/list', fm_api_list)
ext_route('GET', '/api/x/files/download', fm_api_download)
ext_route('GET', '/api/x/files/jobs', fm_api_jobs)
ext_route('POST', '/api/x/files/copy', fm_api_copy)
ext_route('POST', '/api/x/files/cancel', fm_api_cancel)
ext_route('POST', '/api/x/files/trash', fm_api_trash)
ext_route('POST', '/api/x/files/mkdir', fm_api_mkdir)
ext_raw_route('/api/x/files/upload', fm_upload)
ext_route('GET', '/x/files.js', lambda h, q: ('FILE', J(HERE, 'ui', 'x_files.js')))
ext_page_script('/x/files.js')
ext_door_route('POST', '/neuron/x/files/put', fm_door_put)
ext_door_route('GET', '/neuron/x/files/sent', fm_door_sent)
ext_busy_check(fm_busy)
ext_background(fm_cat_loop)
