# 94wd_backupverify.py - BACKUP CHECKER (Dec 8, backup-verify branch). A backup nobody ever opens is a hope, not a backup.
# Once a night this part picks a few files at random from the nightly backups (45_night_backups_review.py, backup section:
# <backup location>\daily\LocalAI-<date>_<time>.zip and the plain copies in <backup location>\mirror\<set>\), restores each one
# into a temp folder on this PC (deleted afterwards), and checks it:
#   - the file on this PC is still the same as when it was backed up (same size and date): the restored copy must be the very
#     same bytes (SHA-256). Different bytes = FAILED.
#   - the file on this PC changed since, or is gone: a zip copy must open with its stored checksum (CRC-32) right, a mirror copy
#     must read to the end. Then it says "source changed, archive readable".
#   - a zip that does not open, a damaged entry or an unreadable copy = FAILED.
# Where the backups live comes from the Backups card (backup_target()); nothing about this install is written here.
# Never opened: any backup set or file whose name says keys / secret (the encrypted Keys backups live elsewhere anyway), *.lbkey
# and friends, and the panel's private settings files. They are listed as skipped, by name only.
# Never written: the backup and the files on this PC are only read; restored copies go to a fresh temp folder that is removed.
# When: inside the night window (Jobs page settings, default 1:00-6:00), once per night, only while the cluster is idle (no
# backup running, no runner task, no Glia part, nothing holding a part of the hub on the Callosum board). While it runs it holds
# <hub>:cpu on the board (file lb-backupcheck, through cb_panel_holds like the panel's other jobs).
# A failure: a panel log line + a service alert (heartbeat list), red on the hub's status tile and on the wall board's Backups tile.
# Shown: Jobs page under CLUSTER (ui\x_backup-verify.js): last result, history, "Check N files now", settings.
# Runner {"tool":"backupverify","action":"state|run|history"}; workloads entry 'backup-verify'; history in Logs\backup-verify.json.
import tempfile
BV_FILE = J(LOGS, 'backup-verify.json')
BV_KEEP_RUNS = 60                   # runs kept in the history
BV_KEEP_ITEMS = 10                  # the newest runs keep their file-by-file list
BV_FILES_DEF, BV_FILES_MAX = 10, 200
BV_FROM_DEF, BV_TO_DEF = 1, 6       # night window (hours, this PC's clock)
BV_FILE_MAX = 300 * 2**20           # a file bigger than this is not picked (keeps a check light)
BV_LIST_MAX = 20000                 # files looked at per mirror set (folders visited in random order)
BV_OLD_ZIPS = 2                     # older zips picked at random besides the newest one
BV_CHAT = 'lb-backupcheck'          # its Callosum board file
BV_RETRY_S = 1800                   # a night whose check could not run (location asleep) tries again after this
BV_SECRET = re.compile(r'(^|[\\/_.\- ])(keys?|secrets?)([\\/_.\- ]|$)', re.I)
BV_SECRET_EXT = ('.lbkey', '.pem', '.pfx', '.p12', '.key', '.kdbx')
BV_NEVER = ('panel-config.json', 'remote.json', 'nodes.json')
BV = {'running': False, 'step': '', 'done': 0, 'total': 0, 'job': '', 'start': 0.0, 'waiting': '', 'lock': threading.Lock(),
      'save': threading.RLock(), 'seq': 0, 'tried': {}}


def bv_secret(path):
    """True for anything that must never be opened: keys / secrets by name, key files, the panel's private settings"""
    p = str(path or '').replace('\\', '/')
    base = p.rsplit('/', 1)[-1].lower()
    return bool(BV_SECRET.search(p)) or base in BV_NEVER or base.endswith(BV_SECRET_EXT)


def bv_cfg():
    def num(k, d, lo, hi):
        try: return max(lo, min(hi, int(CFG.get(k, d))))
        except (TypeError, ValueError): return d
    return {'on': bool(CFG.get('bv_on', True)), 'files': num('bv_files', BV_FILES_DEF, 1, BV_FILES_MAX),
            'from': num('bv_from', BV_FROM_DEF, 0, 23), 'to': num('bv_to', BV_TO_DEF, 0, 23)}


def bv_in_window(h, a, b):
    """hour h inside a..b (b not included); a window may cross midnight (22-5); a == b means all day"""
    if a == b: return True
    return a <= h < b if a < b else (h >= a or h < b)


def bv_night_key(tm=None, a=None):
    """the date the current night window started: after midnight in a 22-5 window it is still yesterday's night"""
    tm = time.localtime() if tm is None else tm
    a = bv_cfg()['from'] if a is None else a
    t = time.mktime(tm)
    if tm.tm_hour < a: t -= 86400
    return time.strftime('%Y-%m-%d', time.localtime(t))


def bv_data():
    d = load_json(BV_FILE, {})
    if not isinstance(d, dict): d = {}
    if not isinstance(d.get('runs'), list): d['runs'] = []
    return d


def bv_save(d):
    with BV['save']:
        os.makedirs(os.path.dirname(BV_FILE), exist_ok=True); save_json(BV_FILE, d)


def bv_update(fn):
    """read, change (fn(d)) and save the history file under one lock, so two writers never lose each other's change"""
    with BV['save']:
        d = bv_data(); fn(d); bv_save(d)
        return d


def bv_last():
    r = bv_data()['runs']
    return r[-1] if r else None


def bv_hub():
    try: return re.sub(r'[^a-z0-9]', '', str(cb_pc(socket.gethostname())).lower()) or 'hub'
    except NameError: return re.sub(r'[^a-z0-9]', '', socket.gethostname().lower()) or 'hub'


# ---------------------------------------------------------------- what to check
def bv_sets(t):
    """(sets, skipped): the backup sets under the backup location t. A set: {'kind': 'zip'|'mirror', 'name', 'path', 'src'}.
    skipped: names of sets / folders never opened (keys / secrets)."""
    sets, skipped = [], []
    daily = J(t, 'daily')
    for z in _backup_zips(daily):
        if bv_secret(z): skipped.append('daily/' + z); continue
        sets.append({'kind': 'zip', 'name': 'daily/' + z, 'path': J(daily, z), 'src': ROOT})
    for src_rel, dst_rel, only in BACKUP_MIRROR:
        nm = 'mirror/' + dst_rel.replace('\\', '/')
        if bv_secret(src_rel) or bv_secret(dst_rel): skipped.append(nm); continue
        p = J(t, 'mirror', dst_rel)
        if os.path.isdir(p): sets.append({'kind': 'mirror', 'name': nm, 'path': p, 'src': J(ROOT, src_rel)})
    for base, pre in ((t, ''), (J(t, 'mirror'), 'mirror/')):     # say which key folders sit next to the backups (names only)
        try: names = sorted(os.listdir(base))
        except OSError: names = []
        for n in names:
            if bv_secret(n) and pre + n not in skipped: skipped.append(pre + n)
    return sets, skipped


def bv_zip_entries(zset):
    """(entries, error): the files of one zip that may be checked, or the reason it does not open"""
    try:
        with zipfile.ZipFile(zset['path']) as z:
            out = []
            for i in z.infolist():
                n = i.filename; u = n.replace('\\', '/')
                if u.endswith('/') or i.file_size > BV_FILE_MAX or bv_secret(n): continue
                if u.startswith('/') or '..' in u.split('/') or ':' in n or '\\' in n: continue
                out.append(n)
            return out, ''
    except Exception as e: return [], str(e)[:200] or e.__class__.__name__


def bv_mirror_files(mset, rnd, limit=BV_LIST_MAX):
    """up to limit files of a mirror set (rel paths), folders visited in random order so every night sees other corners.
    One directory listing per folder (sizes come with the listing on Windows); deep paths get the long-path prefix."""
    out = []; todo = ['']
    while todo:
        rel = todo.pop(); dirs = []
        try:
            with os.scandir(_backup_long(J(mset['path'], rel) if rel else mset['path'])) as it: ents = list(it)
        except OSError: continue
        for e in ents:
            if bv_secret(e.name): continue
            r = J(rel, e.name) if rel else e.name
            try:
                if e.is_dir(follow_symlinks=False):
                    if e.name.lower() not in BACKUP_SKIP_ANY: dirs.append(r)
                elif e.is_file(follow_symlinks=False) and e.stat().st_size <= BV_FILE_MAX:
                    out.append(r)
                    if len(out) >= limit: return out
            except OSError: continue
        rnd.shuffle(dirs); todo.extend(dirs)
    return out


def bv_pick(sets, n, rnd):
    """(picks, broken): n random files over the newest zip, a few older zips and the mirror sets. A pick: (set, name).
    broken: [(set, why)] for zips that do not open at all."""
    zips = [s for s in sets if s['kind'] == 'zip']; mirrors = [s for s in sets if s['kind'] == 'mirror']
    chosen = zips[-1:] + rnd.sample(zips[:-1], min(BV_OLD_ZIPS, max(0, len(zips) - 1)))
    zpool, broken = [], []
    for s in chosen:
        ents, err = bv_zip_entries(s)
        if err: broken.append((s, err)); continue
        zpool += [(s, e) for e in ents]
    mpool = []
    for s in mirrors: mpool += [(s, f) for f in bv_mirror_files(s, rnd)]
    nz = min(len(zpool), (n + 1) // 2 if mpool else n)
    nm = min(len(mpool), n - nz)
    nz = min(len(zpool), n - nm)
    return rnd.sample(zpool, nz) + rnd.sample(mpool, nm), broken


# ---------------------------------------------------------------- checking one file
def bv_sha(path):
    h = hashlib.sha256()
    with open(_backup_long(path), 'rb') as f:
        for c in iter(lambda: f.read(1 << 20), b''): h.update(c)
    return h.hexdigest()


def bv_restore(reader, out):
    """stream reader into the temp file out; returns its SHA-256 read back from the temp file (the restore really landed)"""
    with open(out, 'wb') as dst:
        for c in iter(lambda: reader.read(1 << 20), b''): dst.write(c)
    return bv_sha(out)


def bv_check(s, name, tmp, k):
    """check one picked file; returns {'set', 'name', 'result': match|readable|FAILED, 'why', 'mb'}"""
    it = {'set': s['name'], 'name': name.replace('\\', '/'), 'result': 'FAILED', 'why': '', 'mb': 0}
    out = J(tmp, 'f%04d' % k)
    if s['kind'] == 'zip':
        src = J(s['src'], *name.split('/'))
        try:
            with zipfile.ZipFile(s['path']) as z:
                info = z.getinfo(name); it['mb'] = round(info.file_size / 2**20, 3)
                with z.open(info) as r: got = bv_restore(r, out)       # zipfile checks the stored CRC-32 at the end
            when = time.mktime(tuple(info.date_time) + (0, 0, -1)); size = info.file_size
        except Exception as e:
            it['why'] = 'the copy in the backup is damaged: %s' % (str(e)[:160] or e.__class__.__name__); return it
        changed_why = 'source changed, archive readable (the file here changed or is gone since the backup; the zip copy opened and its stored checksum is right)'
    else:
        src = J(s['src'], name); mp = J(s['path'], name)
        try:
            st = os.stat(_backup_long(mp)); it['mb'] = round(st.st_size / 2**20, 3)
            with open(_backup_long(mp), 'rb') as r: got = bv_restore(r, out)
            when = st.st_mtime; size = st.st_size
        except Exception as e:
            it['why'] = 'the copy in the backup cannot be read: %s' % (str(e)[:160] or e.__class__.__name__); return it
        changed_why = 'source changed, backup copy readable (the file here changed or is gone since it was copied; the copy reads to the end)'
    try: ss = os.stat(_backup_long(src))
    except OSError: ss = None
    if ss is None or ss.st_size != size or ss.st_mtime > when + 2 or (s['kind'] == 'zip' and abs(ss.st_mtime - when) > 2):
        it['result'] = 'readable'; it['why'] = changed_why; return it
    try: mine = bv_sha(src)
    except OSError as e:
        it['result'] = 'readable'; it['why'] = changed_why + ' (the file here could not be read: %s)' % (e.strerror or e); return it
    if mine == got: it['result'] = 'match'; it['why'] = 'restored copy is the same as the file here (SHA-256)'
    else: it['why'] = 'restored copy is DIFFERENT from the file here, which has not changed since the backup'
    return it


# ---------------------------------------------------------------- one check run
def bv_job_id():
    BV['seq'] += 1
    return 'bv-%s-%d' % (time.strftime('%Y%m%d-%H%M%S'), BV['seq'])


def bv_backup_busy():
    try: return bool(BK.get('running'))
    except NameError: return False


def bv_files_n(v):
    """files to check: 1..BV_FILES_MAX, the setting when v is empty or not a number"""
    try: return max(1, min(BV_FILES_MAX, int(v)))
    except (TypeError, ValueError): return bv_cfg()['files']


def bv_run(n=None, why='by hand', job='', held=False):
    """check n random backup files now (blocking). Returns the run record (also saved in the history).
    held: the caller (bv_start) already took BV['lock'] and set running."""
    if not held:
        if not BV['lock'].acquire(False): raise RuntimeError('A backup check is already running.')
        if bv_backup_busy():
            BV['lock'].release(); raise RuntimeError('The nightly backup is running right now; check again when it is done.')
    t0 = time.time(); job = job or bv_job_id()
    BV.update(running=True, step='finding the backups', done=0, total=0, job=job, start=t0)
    _bv_board()
    rec = {'id': job, 'at': time.strftime('%Y-%m-%d %H:%M'), 'why': why, 'outcome': 'error', 'checked': 0, 'match': 0, 'readable': 0,
           'failed': 0, 'skipped_sets': [], 'items': [], 'text': '', 'secs': 0, 'target': ''}
    try:
        n = bv_files_n(n)
        t = backup_target(); rec['target'] = t
        if not t: rec['text'] = 'No backup location yet: set one on the Backups card (or run Connect-Backup-Drive.bat). Nothing was checked.'
        elif not os.path.isdir(t): rec['text'] = 'Cannot reach the backup location %s (off, asleep or unplugged?). Nothing was checked.' % t
        else:
            sets, rec['skipped_sets'] = bv_sets(t)
            rnd = random.Random()
            BV['step'] = 'picking %d files' % n
            picks, broken = bv_pick(sets, n, rnd)
            items = [{'set': s['name'], 'name': '(the whole zip)', 'result': 'FAILED', 'why': 'the zip does not open: %s' % e, 'mb': 0} for s, e in broken]
            BV['total'] = len(picks)
            tmp = tempfile.mkdtemp(prefix='lb-backupcheck-')
            try:
                for k, (s, name) in enumerate(picks):
                    BV['step'] = 'checking %s' % name.replace('\\', '/')[-80:]
                    items.append(bv_check(s, name, tmp, k)); BV['done'] = k + 1
                    try: os.remove(J(tmp, 'f%04d' % k))         # one restored file at a time on disk
                    except OSError: pass
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
            rec['items'] = items; rec['temp_removed'] = not os.path.exists(tmp)
            rec['checked'] = len(items)
            for x in items: rec[{'match': 'match', 'readable': 'readable'}.get(x['result'], 'failed')] += 1
            nsets = len({x['set'] for x in items})
            if not items:
                rec['text'] = 'No backup files found under %s yet (no zips in daily, no mirror folders). Nothing was checked.' % t
            else:
                rec['outcome'] = 'fail' if rec['failed'] else 'pass'
                rec['text'] = 'Checked %d file%s from %d backup set%s: %d same as the file here, %d changed since (backup copy opens fine), %d FAILED.' % (
                    rec['checked'], '' if rec['checked'] == 1 else 's', nsets, '' if nsets == 1 else 's', rec['match'], rec['readable'], rec['failed'])
                if rec['failed']:
                    bad = [x for x in items if x['result'] == 'FAILED']
                    rec['text'] += ' First: %s in %s (%s).' % (bad[0]['name'], bad[0]['set'], bad[0]['why'])
            if rec['skipped_sets']: rec['text'] += ' Never opened (keys / secrets): %s.' % ', '.join(rec['skipped_sets'][:5])
    except Exception as e:
        rec['outcome'] = 'error'; rec['text'] = 'The check stopped: %s' % str(e)[:300]
    finally:
        rec['secs'] = int(time.time() - t0)
        try: bv_record(rec)
        finally:
            BV.update(running=False, step='', job=''); BV['lock'].release(); _bv_board()
    return rec


def bv_record(rec):
    def add(d):
        d['runs'] = (d['runs'] + [rec])[-BV_KEEP_RUNS:]
        for r in d['runs'][:-BV_KEEP_ITEMS]: r.pop('items', None)
    bv_update(add)
    if rec['outcome'] == 'fail':
        msg = 'Backup check FAILED: %d of %d files. %s' % (rec['failed'], rec['checked'], rec['text'])
        try: hb_alert(msg)                                   # the service alert list (94j); it writes the panel log line too
        except NameError: plog(msg)
    else: plog('backup check: %s' % rec['text'])


def bv_start(n=None, why='by hand'):
    """start a check in its own thread; returns the job id. The lock is taken HERE, before the thread, so a second click
    is refused at once instead of starting a thread that fails later."""
    if not BV['lock'].acquire(False): raise RuntimeError('A backup check is already running (%s).' % (BV['step'] or 'starting'))
    if bv_backup_busy():
        BV['lock'].release(); raise RuntimeError('The nightly backup is running right now; check again when it is done.')
    job = bv_job_id()
    BV.update(running=True, step='starting', done=0, total=0, job=job, start=time.time())

    def go():
        try: bv_run(n, why, job, held=True)
        except Exception as e: plog('backup check: %s' % e)
    try: threading.Thread(target=go, daemon=True, name='backup-check').start()
    except Exception:
        BV.update(running=False, step='', job=''); BV['lock'].release(); raise
    return job


# ---------------------------------------------------------------- the night: once per window, only when the cluster is idle
def bv_idle_why():
    """'' when the cluster is idle enough for a check, else what it waits for (plain words)"""
    try:
        if BK.get('running'): return 'the nightly backup is running'
    except NameError: pass
    try:
        rs = runner_state()
        if rs.get('busy') or any(l.get('busy') for l in rs.get('lanes') or []): return 'the runner has tasks'
    except NameError: pass
    try:
        with GL['lock']: n = sum(1 for p in GL['parts'].values() if p['state'] in ('sending', 'running'))
        if n: return '%d Glia part%s running' % (n, '' if n == 1 else 's')
    except NameError: pass
    try:
        hub = bv_hub()
        for e in cb_board(fresh=True):
            if e.get('status') != 'live' or e.get('chat') == BV_CHAT: continue
            mine = [h for h in e.get('holds') or [] if h == 'panel-restart' or str(h).split(':')[0] == hub]
            if mine: return '%s holds %s on the board' % (e.get('chat'), ', '.join(mine[:3]))
    except NameError: pass
    return ''


def bv_tick(tm=None):
    """one look at the clock: run tonight's check when it is due. Returns what it did (for the page and the tests)."""
    c = bv_cfg(); tm = time.localtime() if tm is None else tm
    if not c['on']: BV['waiting'] = 'nightly check is off'; return 'off'
    if not bv_in_window(tm.tm_hour, c['from'], c['to']): BV['waiting'] = ''; return 'outside window'
    key = bv_night_key(tm, c['from']); d = bv_data()
    if d.get('last_night') == key: BV['waiting'] = ''; return 'done tonight'
    if not backup_target(): BV['waiting'] = 'waiting: no backup location yet'; return 'no target'
    if BV['running']: return 'running'
    now_t = time.mktime(tm)
    if now_t - BV['tried'].get(key, -1e12) < BV_RETRY_S: return 'retry later'
    why = bv_idle_why()
    if why: BV['waiting'] = 'waiting: %s' % why; return 'busy'
    BV['waiting'] = ''
    try: rec = bv_run(None, 'nightly')
    except RuntimeError as e:                              # a check by hand took the lock a moment ago: try on the next look
        BV['waiting'] = 'waiting: %s' % e; return 'busy'
    if rec.get('outcome') in ('pass', 'fail'):
        bv_update(lambda d: d.__setitem__('last_night', key)); BV['tried'].pop(key, None); return 'ran'
    BV['tried'][key] = now_t                               # location asleep / nothing to check: again in BV_RETRY_S
    BV['waiting'] = 'could not check (%s); trying again in %d min' % (rec.get('text', '')[:120], BV_RETRY_S // 60)
    return 'error'


def bv_loop():
    time.sleep(180)
    while True:
        try: bv_tick()
        except Exception as e: plog('backup check loop: %s' % e)
        time.sleep(300)


ext_background(bv_loop)


def _bv_busy(): return ['backup check (%d of %d files)' % (BV['done'], BV['total'])] if BV['running'] else []


ext_busy_check(_bv_busy)

# the Callosum board: lb-backupcheck holds <hub>:cpu while a check runs (written by the panel's own 30 s tick, heartbeat included)
_bv_cb_holds_before = cb_panel_holds


def cb_panel_holds():
    out = _bv_cb_holds_before()
    out[BV_CHAT] = (['%s:cpu' % bv_hub()], 'backup check: %d of %d files' % (BV['done'], BV['total'])) if BV['running'] else ([], '')
    return out


def _bv_board():
    """post the hold (or its release) right away instead of waiting for the next 30 s tick (the tick is off in --demo)"""
    if DEMO and not CFG.get('bv_board_in_demo'): return
    try: cb_post_tick()
    except Exception as e: plog('backup check: board: %s' % e)


# ---------------------------------------------------------------- alerts: the hub's status tile and the wall board's Backups tile
_bv_st_hub_before = st_hub


def st_hub():
    d = _bv_st_hub_before()
    try:
        if BV['running']:
            d.setdefault('jobs', []).append(st_job('checking backups', '%d files' % BV['total'], '', None, BV['step'], BV['start'],
                                                   int(100 * BV['done'] / BV['total']) if BV['total'] else None, False, None, None, 'backupcheck'))
        r = bv_last()
        if r and r.get('outcome') == 'fail':
            d['error'] = ((d.get('error') + ' ') if d.get('error') else '') + 'Backup check FAILED %s: %d of %d files (Jobs page).' % (r['at'], r['failed'], r['checked'])
    except Exception: pass
    return d


_bv_extras_before = phone_extras


def phone_extras():
    o = _bv_extras_before()
    try:
        r = bv_last()
        if r:
            o['backup_check'] = {k: r.get(k) for k in ('at', 'outcome', 'checked', 'match', 'readable', 'failed')}
            o['backup_check']['text'] = str(r.get('text') or '')[:160]
            if r.get('outcome') == 'fail':                    # the wall board's Backups tile goes red with this line
                b = dict(o.get('backup') or {}); b['ok'] = False
                b['error'] = ('Backup check failed %s: %d of %d files did not restore right.' % (r['at'], r['failed'], r['checked']))[:160]
                o['backup'] = b
    except Exception: pass
    return o


# ---------------------------------------------------------------- state, actions, routes
def bv_window_text(c=None):
    c = c or bv_cfg()
    return 'at any hour (once)' if c['from'] == c['to'] else 'between %d:00 and %d:00' % (c['from'], c['to'])


def bv_run_detail(rid):
    """one run of the history with its file list (read only; the page asks it with GET)"""
    for r in reversed(bv_data()['runs']):
        if r.get('id') == rid: return {'ok': True, 'run': r}
    return {'ok': False, 'error': 'no such run (only the newest runs keep their file list)'}


def bv_state(history=30):
    c = bv_cfg(); d = bv_data(); runs = d['runs']
    t = backup_target()
    return {'ok': True, 'cfg': c, 'target': t, 'running': BV['running'], 'step': BV['step'], 'done': BV['done'], 'total': BV['total'],
            'job': BV['job'], 'waiting': BV['waiting'], 'last': runs[-1] if runs else None, 'last_night': d.get('last_night', ''),
            'history': [{k: v for k, v in r.items() if k != 'items'} for r in reversed(runs[-history:])],
            'idle_why': bv_idle_why() if not BV['running'] else '',
            'plan': ('Every night %s, when the cluster is idle: %d random files from the zips in %s and the copies in %s '
                     'are restored to a temp folder on this PC, compared with the files here, and the temp folder is deleted. The backup '
                     'and your files are only read.' % (bv_window_text(c), c['files'], J(t, 'daily') if t else '(no backup location yet)',
                                                       J(t, 'mirror') if t else '-')),
            'never': 'Never opened: keys / secrets backups and the panel\'s private settings files.'}


def bv_settings(b):
    for k, lo, hi in (('files', 1, BV_FILES_MAX), ('from', 0, 23), ('to', 0, 23)):
        if k in b:
            try: CFG['bv_' + k] = max(lo, min(hi, int(b[k])))
            except (TypeError, ValueError): raise ValueError('%s must be a number' % k)
    if 'on' in b: CFG['bv_on'] = bool(b['on'])
    save_json(CFG_FILE, CFG)
    return {'cfg': bv_cfg()}


def bv_action(b, by='page'):
    a = str(b.get('action') or 'state')
    if a == 'state': return bv_state()
    if a == 'history':
        runs = bv_data()['runs']
        return {'ok': True, 'runs': list(reversed(runs)),
                'text': '\n'.join('%s %s: %s' % (r.get('at'), str(r.get('outcome')).upper(), r.get('text')) for r in reversed(runs[-20:])) or 'No checks yet.'}
    if a == 'run':
        n = bv_files_n(b.get('files') or b.get('n'))
        job = bv_start(n, 'by %s' % by)
        return {'ok': True, 'job': job, 'text': 'Backup check started (%d files). Ask {"action":"state"} for progress.' % n}
    if a == 'settings': return dict(bv_settings(b), ok=True, text='Saved: checks %s, %d files.' % (bv_window_text(), bv_cfg()['files']))
    raise RuntimeError('unknown backupverify action: %s (state, run, history)' % a)


def _bv_post(h, b):
    if str(b.get('action') or 'state') in ('state', 'history'):          # reads: no workspace / PIN, like the GET
        try: return bv_action(b, 'page')
        except Exception as e: return {'ok': False, 'error': str(e)[:300]}
    _f_bind(h, b, True)
    if not is_owner(): return {'_status': 403, 'error': 'only the owner can start backup checks or change their settings'}
    try: return bv_action(b, 'page')
    except Exception as e: return {'ok': False, 'error': str(e)[:300]}


def _bv_runner(req):
    try:
        if str(req.get('action') or 'state') == 'settings': raise RuntimeError('settings are changed on the Jobs page')
        return bv_action(req, str(req.get('by') or 'runner')[:20])
    except Exception as e: return {'ok': False, 'error': str(e)[:300]}


ext_route('GET', '/api/x/backupverify', lambda h, q: bv_run_detail((q.get('run') or [''])[0]) if (q.get('run') or [''])[0] else bv_state())
ext_route('POST', '/api/x/backupverify', _bv_post)
ext_route('GET', '/x/backup-verify.js', lambda h, q: ('FILE', J(HERE, 'ui', 'x_backup-verify.js')))
ext_page_script('/x/backup-verify.js')
ext_runner_tool('backupverify', _bv_runner)
RUNNER_READ_ONLY['backupverify'] = lambda r: str(r.get('action') or 'state') in ('state', 'history')


# ---------------------------------------------------------------- the workloads list
def bv_ok():
    t = backup_target()
    if not t: return False, 'No backup location yet: set one on the Backups card first.'
    if not os.path.isdir(t): return False, 'Cannot reach the backup location %s right now.' % t
    return True, ''


def bv_wl_start(goal, by):
    m = re.search(r'(?<![\d-])(\d{1,3})\s*(?:random\s+)?(?:backup\s+)?files?\b', str(goal or ''), re.I) or re.fullmatch(r'\s*(\d{1,3})\s*', str(goal or ''))
    n = bv_files_n(m.group(1) if m else None)
    job = bv_start(n, 'by %s' % by)
    return {'id': job, 'text': 'Checking %d random backup files (restore to a temp folder, compare, delete).' % n}


def bv_wl_status(job):
    if BV['running'] and BV['job'] == job:
        return {'state': 'running', 'text': '%d of %d files: %s' % (BV['done'], BV['total'], BV['step']), 'files': []}
    for r in reversed(bv_data()['runs']):
        if r.get('id') == job:
            return {'state': 'done' if r.get('outcome') == 'pass' else 'failed', 'text': r.get('text') or '', 'files': [BV_FILE]}
    if job and job == BV['job']: return {'state': 'queued', 'text': 'starting', 'files': []}
    return {'state': 'failed', 'text': 'no backup check with id %s (the history keeps the last %d)' % (job, BV_KEEP_RUNS), 'files': []}


workload_add({'id': 'backup-verify', 'name': 'Backup Checker', 'kind': 'backup',
              'what': 'Each night restores a few random files from the backups to a temp folder and checks them against the originals.',
              'ok': bv_ok, 'start': bv_wl_start, 'status': bv_wl_status})
