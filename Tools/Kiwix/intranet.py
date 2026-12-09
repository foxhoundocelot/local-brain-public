# intranet.py - Local-Brain's intranet drop folder (Nov 30, local-web branch).
# The owner drops files into ONE folder on the cluster share (default <cluster share>\Intranet, i.e. N:\Intranet) and says so:
#   - double-click Add-To-Intranet.bat (or drag files onto it: they are copied into the folder first), or
#   - type "/added" (or "I added info to the cluster") in a Local-Brain chat, or
#   - nothing: the panel rescans every few minutes.
# A scan:
#   .zim files (Kiwix books, pictures included) in the drop folder and in the Reference folder -> library.xml for kiwix-serve.
#     kiwix-serve runs with --monitorLibrary, so new books are searchable without a restart. Books are served where they are.
#   documents (pdf, md, txt, docx, odt, html, csv, json) -> the "Intranet" library (Library\Intranet\library.json links the
#     folder), which the normal library search and the local web search read.
#   pictures (jpg, png, webp, gif) -> kept next to the documents; listed, not searched (yet).
# Says what is new since the last scan (state in <kiwix home>\intranet-state.json).
#
#   python intranet.py                 rescan, print what is new
#   python intranet.py --add F1 F2 ... copy files / folders into the drop folder, then rescan (what the .bat does)
#   python intranet.py --build         rebuild library.xml even if nothing changed (Kiwix-Server-Start does this)
#   python intranet.py --where         print the folders it uses
#   python intranet.py --drives        look through every Z440 drive on the intranet now (slow), then rescan
# Settings (all optional): environment INTRANET_DIR, KIWIX_HOME, KIWIX_ZIMS, LOCALAI_ROOT; Panel\site.json
# "storage": {"intranet": ["N:\\Intranet", ...]} (first one whose drive / share answers wins).
#
# Dec 1 (intranet-drives branch): whole Z440 drives on the intranet. The Cortex drive picker on the Z440
# (Neuron\Neuron\profiles\cortex-z440\intranet-drives.ps1) links each drive he ticks as <cluster share>\Drives\<L>-<name>
# (N:\Drives\O-Movies) and writes <cluster share>\Drives\drives.json. A scan then also:
#   - looks for .zim books anywhere on each drive (look_at_drives: at most once an hour per drive, in the panel's background
#     loop; a whole drive is slow to walk over the network, so scan() itself never walks a drive, it uses the last look)
#     -> the same library.xml for kiwix-serve
#   - links the drive's "search folders" (picked per drive in the picker) into its own library "Drive <L>", so no whole drive
#     becomes one giant library (5,000 files / 8 MB per file, held in memory). No search folders = .zim books only.
# Files on the drives are read and written through N:\Drives\... (read only where the picker says so).
# Settings: environment INTRANET_DRIVES (folder holding drives.json), site.json "storage": {"intranet_drives": [...]}.
import json, os, shutil, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get('LOCALAI_ROOT') or os.path.abspath(os.path.join(HERE, '..', '..'))
DOC_EXT = ('.pdf', '.md', '.txt', '.docx', '.odt', '.html', '.htm', '.csv', '.json', '.rst')
PIC_EXT = ('.jpg', '.jpeg', '.png', '.webp', '.gif', '.bmp', '.svg')
LIB_NAME = 'Intranet'
SKIP_DIRS = {'.git', '__pycache__', 'node_modules', '$recycle.bin', 'system volume information'}
DRIVE_EVERY = 3600          # seconds between whole-drive looks for .zim books (per drive)


def _site():
    try:
        with open(os.path.join(ROOT, 'Panel', 'site.json'), encoding='utf-8') as f: s = json.load(f)
        return s if isinstance(s, dict) else {}
    except Exception: return {}


def kiwix_home(): return os.environ.get('KIWIX_HOME') or r'D:\LocalAI-Data\kiwix'
def zim_dir(): return os.environ.get('KIWIX_ZIMS') or os.path.join(os.path.dirname(kiwix_home()), 'Reference')


def drop_candidates(site=None):
    """where the drop folder may be, best first: INTRANET_DIR, site.json storage.intranet, <cluster share>\\Intranet (the share
    is the parent of storage.brain_mirror), then a local folder beside the Reference books"""
    st = (site if site is not None else _site()).get('storage') or {}
    out = []
    if os.environ.get('INTRANET_DIR'): out.append(os.environ['INTRANET_DIR'])
    v = st.get('intranet')
    out += [v] if isinstance(v, str) else list(v or [])
    bm = st.get('brain_mirror')
    for p in ([bm] if isinstance(bm, str) else list(bm or [])):
        if p: out.append(os.path.join(os.path.dirname(str(p).rstrip('\\/')), LIB_NAME))
    out.append(os.path.join(os.path.dirname(kiwix_home()), LIB_NAME))
    seen, res = set(), []
    for p in out:
        k = os.path.normcase(os.path.normpath(p))
        if p and k not in seen: seen.add(k); res.append(os.path.normpath(p))
    return res


def drop_dir(site=None, make=True):
    """the first candidate that exists, else the first whose parent exists (created); '' when none can be reached"""
    c = drop_candidates(site)
    for p in c:
        if os.path.isdir(p): return p
    for p in c:
        par = os.path.dirname(p)
        if par and os.path.isdir(par):
            if make:
                try: os.makedirs(p, exist_ok=True); _readme(p); return p
                except OSError: continue
            return p
    return ''


def drives_file(site=None):
    """<cluster share>\\Drives\\drives.json written by the Cortex drive picker; '' when none can be reached (Z440 off)"""
    if os.environ.get('INTRANET_DRIVES'):
        f = os.path.join(os.environ['INTRANET_DRIVES'], 'drives.json')
        return f if os.path.isfile(f) else ''
    st = (site if site is not None else _site()).get('storage') or {}
    v = st.get('intranet_drives')
    cands = [v] if isinstance(v, str) else list(v or [])
    cands += [os.path.join(os.path.dirname(p.rstrip('\\/')), 'Drives') for p in drop_candidates(site)]
    for d in cands:
        f = os.path.join(d, 'drives.json')
        if d and os.path.isfile(f): return f
    return ''


def drive_list(site=None):
    """the drives the picker put on the intranet: [{letter, label, folder, path, mode, search: [full paths], lib}];
    None when drives.json can't be reached (so nothing gets unlinked while the Z440 is off), [] when it lists none"""
    f = drives_file(site)
    if not f: return None
    try:
        with open(f, encoding='utf-8-sig') as fh: j = json.load(fh)
    except Exception: return None
    base, out = os.path.dirname(f), []
    for d in (j.get('drives') or []) if isinstance(j, dict) else []:
        if not isinstance(d, dict): continue
        L, folder = str(d.get('letter') or '')[:1].upper(), str(d.get('folder') or '')
        if not L.isalpha() or not folder or folder in ('.', '..') or any(c in folder for c in '\\/:'): continue
        path = os.path.join(base, folder)
        search = d.get('search') or []
        sp = []
        for x in ([search] if isinstance(search, str) else search):
            x = str(x).strip().strip('\\/')
            if x and ':' not in x and '..' not in x.replace('/', '\\').split('\\'): sp.append(os.path.join(path, x))
        out.append({'letter': L, 'label': str(d.get('label') or ''), 'folder': folder, 'path': path,
                    'mode': 'ro' if d.get('mode') == 'ro' else 'rw', 'search': sp, 'lib': 'Drive ' + L})
    return out


def link_drive_libraries(drives):
    """Library\\Drive <L>\\library.json links that drive's search folders. Only the picker's own links ('managed') are changed:
    folders he links himself on the Library page stay. A drive taken off keeps its library, minus the picker's links."""
    libdir = os.path.join(ROOT, 'Library')
    want = {d['lib']: d for d in drives if d['search']}
    names = set(want)
    try: names |= {n for n in os.listdir(libdir) if len(n) == 7 and n.startswith('Drive ') and n[-1].isalpha()}
    except OSError: pass
    changed = []
    for n in sorted(names):
        p = os.path.join(libdir, n, 'library.json')
        try:
            with open(p, encoding='utf-8') as fh: conf = json.load(fh)
            if not isinstance(conf, dict): conf = {}
        except Exception: conf = {}
        if n not in want and not conf.get('managed'): continue
        old_m = [x for x in conf.get('managed') or [] if isinstance(x, str)]
        new_m = list(want[n]['search']) if n in want else []
        links = [x for x in conf.get('links') or [] if isinstance(x, str) and x not in old_m]
        links += [x for x in new_m if x not in links]
        new = dict(conf, links=links, managed=new_m, intranet_drive=n[-1])
        if new != conf:
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, 'w', encoding='utf-8', newline='\n') as fh: json.dump(new, fh, indent=1)
            changed.append(n)
    return changed


def _readme(d):
    p = os.path.join(d, 'README.txt')
    if os.path.exists(p): return
    with open(p, 'w', encoding='utf-8', newline='\r\n') as f:
        f.write('Intranet drop folder for Local-Brain.\n\n'
                'Put files here, then tell Local-Brain: double-click Add-To-Intranet.bat, or type /added in a Local-Brain chat.\n'
                '(It also looks here by itself every few minutes.)\n\n'
                '- .zim files (Kiwix books, pictures included): searchable in the local web within a minute.\n'
                '- PDF, Word (.docx), .md, .txt, .html, .csv: go into the "Intranet" library and the local web search.\n'
                '- Pictures (.jpg, .png...): kept with the documents they belong to.\n'
                'Subfolders are fine.\n')


def _walk(d, exts):
    out = {}
    if not d or not os.path.isdir(d): return out
    for base, dirs, files in os.walk(d):
        dirs[:] = [x for x in dirs if x.lower() not in SKIP_DIRS and not x.startswith('.')]
        for fn in files:
            if fn.lower().endswith(exts) and not fn.startswith('~$'):
                fp = os.path.join(base, fn)
                try: s = os.stat(fp); out[fp] = [s.st_size, int(s.st_mtime)]
                except OSError: pass
    return out


def _state_path(): return os.path.join(kiwix_home(), 'intranet-state.json')
def load_state():
    try:
        with open(_state_path(), encoding='utf-8') as f: s = json.load(f)
        return s if isinstance(s, dict) else {}
    except Exception: return {}
def save_state(s):
    os.makedirs(kiwix_home(), exist_ok=True)
    tmp = _state_path() + '.tmp'
    with open(tmp, 'w', encoding='utf-8', newline='\n') as f: json.dump(s, f, indent=1)
    os.replace(tmp, _state_path())


def build_library(zims, lib=None):
    """kiwix-manage every .zim into a new library.xml; returns (added paths, skipped paths). The file is replaced in one go,
    so kiwix-serve --monitorLibrary reloads it cleanly."""
    lib = lib or os.path.join(kiwix_home(), 'library.xml')
    km = os.path.join(kiwix_home(), 'bin', 'kiwix-manage.exe')
    if not os.path.exists(km): raise RuntimeError('kiwix-manage.exe not found in %s' % os.path.dirname(km))
    tmp = lib + '.new'
    if os.path.exists(tmp): os.remove(tmp)
    ok, bad = [], []
    for z in sorted(zims):
        r = subprocess.run([km, tmp, 'add', z], capture_output=True, timeout=600, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        (ok if r.returncode == 0 and os.path.exists(tmp) else bad).append(z)
    if ok: os.replace(tmp, lib)
    elif os.path.exists(tmp): os.remove(tmp)
    return ok, bad


def link_library(drop):
    """Library\\Intranet\\library.json links the drop folder (kept when it is there already)"""
    d = os.path.join(ROOT, 'Library', LIB_NAME)
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, 'library.json')
    try:
        with open(p, encoding='utf-8') as f: conf = json.load(f)
        if not isinstance(conf, dict): conf = {}
    except Exception: conf = {}
    links = [x for x in conf.get('links') or [] if isinstance(x, str)]
    if not any(os.path.normcase(os.path.normpath(x)) == os.path.normcase(os.path.normpath(drop)) for x in links):
        links.append(drop); conf['links'] = links
        with open(p, 'w', encoding='utf-8', newline='\n') as f: json.dump(conf, f, indent=1)
        return True
    return False


LOOKING = {}               # drive path -> time a look started (shown as "being looked at now")


def _drive_state_path(): return os.path.join(kiwix_home(), 'intranet-drives-state.json')
def load_drive_state():
    try:
        with open(_drive_state_path(), encoding='utf-8') as f: s = json.load(f)
        return s if isinstance(s, dict) else {}
    except Exception: return {}


def look_at_drives(site=None, force=False):
    """the slow part, kept out of scan(): walks each Z440 drive that is due (DRIVE_EVERY, or its search folders changed, or
    force) for .zim books and its search folders for documents, one drive at a time, and saves after each drive in
    intranet-drives-state.json. scan() only reads that file, so /drives, /added and the start-up never wait for a walk.
    -> [drive paths looked at]"""
    drives = drive_list(site)
    if not drives: return []
    done = []
    for d in drives:
        look = load_drive_state()
        old = look.get(d['path']) or {}
        due = force or time.time() - float(old.get('at') or 0) >= DRIVE_EVERY or old.get('search') != d['search']
        if not due or not os.path.isdir(d['path']): continue
        LOOKING[d['path']] = time.time()
        try:
            dd = {}
            for x in d['search']: dd.update(_walk(x, DOC_EXT))
            zz = _walk(d['path'], ('.zim',))
        finally: LOOKING.pop(d['path'], None)
        look = load_drive_state()                                      # fresh copy: save only this drive's part
        look[d['path']] = {'at': time.time(), 'zims': zz, 'docs': dd, 'search': d['search'],
                           'new_docs': [x for x in dd if (old.get('docs') or {}).get(x) != dd[x]]}
        os.makedirs(kiwix_home(), exist_ok=True)
        tmp = _drive_state_path() + '.tmp'
        with open(tmp, 'w', encoding='utf-8', newline='\n') as f: json.dump(look, f, indent=1)
        os.replace(tmp, _drive_state_path())
        done.append(d['path'])
    return done


def scan(force=False, site=None):
    """-> {drop, zims_new, zims_gone, zims_bad, zims_total, docs_new, docs_total, pics_new, pics_total, library_rebuilt, when}"""
    drop = drop_dir(site)
    st = load_state()
    zims = _walk(zim_dir(), ('.zim',))
    if drop: zims.update(_walk(drop, ('.zim',)))
    docs, pics = _walk(drop, DOC_EXT), _walk(drop, PIC_EXT)
    docs.pop(os.path.join(drop, 'README.txt'), None)                  # our own how-to, not his info
    old_z, old_d, old_p = st.get('zims') or {}, st.get('docs') or {}, st.get('pics') or {}
    r = {'drop': drop, 'zims_new': [], 'zims_gone': [], 'zims_bad': [], 'library_rebuilt': False, 'when': time.strftime('%Y-%m-%d %H:%M:%S')}
    drives = drive_list(site)
    r['drives'], r['drive_docs_new'], r['drives_file'] = [], [], drives_file(site) if drives is not None else ''
    look, seen = load_drive_state(), dict(st.get('drive_seen') or {})
    for d in drives or []:
        c = look.get(d['path']) or {}                                 # what the last drive look found (never walked here)
        online = os.path.isdir(d['path'])
        new_docs = []
        if c.get('at') and seen.get(d['path']) != c['at']:            # a look this scan has not reported yet
            new_docs = list(c.get('new_docs') or []); seen[d['path']] = c['at']
        if online: zims.update(c.get('zims') or {})
        r['drive_docs_new'] += new_docs
        r['drives'].append({'letter': d['letter'], 'label': d['label'], 'path': d['path'], 'mode': d['mode'], 'online': online,
                            'zims': len(c.get('zims') or {}), 'docs': len(c.get('docs') or {}), 'docs_new': len(new_docs),
                            'lib': d['lib'] if d['search'] else '', 'search': d['search'], 'looked': c.get('at'),
                            'looking': bool(LOOKING.get(d['path']))})
    lib = os.path.join(kiwix_home(), 'library.xml')
    if force or zims != old_z or not os.path.exists(lib):
        if zims:
            ok, bad = build_library(list(zims))
            r['library_rebuilt'] = bool(ok)
            r['zims_bad'] = bad
            zims = {k: v for k, v in zims.items() if k in ok}            # a book still being copied is tried again next time
        r['zims_new'] = [z for z in zims if old_z.get(z) != zims[z]]
        r['zims_gone'] = [z for z in old_z if z not in zims and z not in r['zims_bad']]
    else: zims = old_z
    r['docs_new'] = [d for d in docs if old_d.get(d) != docs[d]]
    r['pics_new'] = [p for p in pics if old_p.get(p) != pics[p]]
    r['zims_total'], r['docs_total'], r['pics_total'] = len(zims), len(docs), len(pics)
    if drop: r['library_linked'] = link_library(drop)
    r['drive_libs_changed'] = link_drive_libraries(drives) if drives is not None else []
    save_state({'zims': zims, 'docs': docs, 'pics': pics, 'when': r['when'], 'drop': drop, 'drive_seen': seen})
    return r


def add_files(paths, site=None):
    """copy files / folders into the drop folder (kept when the same name and size are there already) -> copied names"""
    drop = drop_dir(site)
    if not drop: raise RuntimeError('The intranet folder cannot be reached (is the cluster share up?): ' + ', '.join(drop_candidates(site)))
    done = []
    for p in paths:
        p = os.path.abspath(p.strip('"'))
        if os.path.normcase(p).startswith(os.path.normcase(drop) + os.sep): continue          # already inside
        dst = os.path.join(drop, os.path.basename(p.rstrip('\\/')))
        if os.path.isdir(p):
            shutil.copytree(p, dst, dirs_exist_ok=True); done.append(os.path.basename(dst) + '\\')
        elif os.path.isfile(p):
            if os.path.exists(dst) and os.path.getsize(dst) == os.path.getsize(p): continue
            shutil.copy2(p, dst); done.append(os.path.basename(dst))
    return done


def summary(r, names=12):
    """plain-words report of a scan"""
    def nm(lst):
        b = [os.path.basename(x) for x in lst]
        return ', '.join(b[:names]) + (' and %d more' % (len(b) - names) if len(b) > names else '')
    lines = []
    if not r.get('drop'): lines.append('The intranet folder cannot be reached (is the cluster share up?). Only the Reference books were checked.')
    if r['zims_new']: lines.append('New books in the local web (%d): %s' % (len(r['zims_new']), nm(r['zims_new'])))
    if r['docs_new']: lines.append('New documents in the Intranet library (%d): %s' % (len(r['docs_new']), nm(r['docs_new'])))
    if r['pics_new']: lines.append('New pictures kept (%d): %s' % (len(r['pics_new']), nm(r['pics_new'])))
    if r.get('drive_docs_new'): lines.append('New documents in the drive libraries (%d): %s' % (len(r['drive_docs_new']), nm(r['drive_docs_new'])))
    if r['zims_bad']: lines.append('Could not read yet (still copying, or not a Kiwix book) (%d): %s' % (len(r['zims_bad']), nm(r['zims_bad'])))
    if r['zims_gone']: lines.append('Books no longer there (%d): %s' % (len(r['zims_gone']), nm(r['zims_gone'])))
    if not (r['zims_new'] or r['docs_new'] or r['pics_new'] or r['zims_bad'] or r['zims_gone'] or r.get('drive_docs_new')):
        lines.append('Nothing new since the last look.')
    if r.get('drives'): lines.append(drives_text(r['drives']))
    lines.append('In total: %d book(s), %d document(s), %d picture(s).%s' % (r['zims_total'], r['docs_total'], r['pics_total'],
                 (' Drop folder: ' + r['drop']) if r.get('drop') else ''))
    return '\n'.join(lines)


def drives_text(drives):
    """one line per Z440 drive on the intranet"""
    out = ['Z440 drives on the intranet (%d):' % len(drives)]
    for d in drives:
        bits = ['read only' if d['mode'] == 'ro' else 'read/write', '%d book(s)' % d['zims']]
        if d['lib']: bits.append('%d document(s) in library "%s"' % (d['docs'], d['lib']))
        else: bits.append('no search folders')
        if not d['online']: bits.append('NOT REACHABLE')
        elif d.get('looking'): bits.append('being looked through now')
        elif not d.get('looked'): bits.append('not looked through yet')
        out.append('- %s: %s at %s (%s)' % (d['letter'], d['label'] or 'drive', d['path'], ', '.join(bits)))
    return '\n'.join(out)


def main(argv):
    if '--where' in argv:
        print('drop folder :', drop_dir(make=False) or '(none reachable)')
        print('candidates  :', ' | '.join(drop_candidates()))
        print('kiwix home  :', kiwix_home()); print('reference   :', zim_dir())
        print('drives list :', drives_file() or '(none reachable: run the drive picker on the Z440)'); return 0
    if '--add' in argv:
        files = [a for a in argv[argv.index('--add') + 1:] if not a.startswith('--')]
        if files:
            got = add_files(files)
            print('Copied into %s: %s' % (drop_dir(), ', '.join(got) if got else 'nothing new (already there)'))
    if '--drives' in argv:
        print('Looking through the Z440 drives (can take minutes) ...'); look_at_drives(force=True)
    r = scan(force='--build' in argv)
    print(summary(r))
    if '--json' in argv: print(json.dumps(r))
    return 0


if __name__ == '__main__':
    try: sys.exit(main(sys.argv[1:]))
    except Exception as e:
        print('Intranet scan failed: %s' % e); sys.exit(1)
