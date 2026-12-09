# ----------------------------------------------------------------------------- Nov 27: stop queue jobs (Cancel, Remove, Cancel all, Clear)
# The owner: "i need a clear queue button and a cancel queue button and one for each asset - I've got no way to stop it if I
# change my mind other than pause". Pause only stops NEW passes (Run-Queue checks Queue\PAUSED between passes, which can run
# for hours). Run-Queue (Tools\Run-Queue.ps1, not changed here) already skips a job whose fails.txt says 2 at every phase and
# in every wait loop, so a cancel:
#   1. writes fails.txt "2 cancelled" + cancelled.txt (when, why) + mv.fails 2 (no 6-view paint) in Queue\State\<name>\, and
#      deletes the offers nobody has taken yet (picjob.json, shapejob.json, buildjob.json) so no other PC picks it up;
#   2. stops what is running for it, on the Dell and on every online Neuron (one signed node_run each, in parallel):
#      Blender / Python processes whose command line names the asset, and ComfyUI jobs (waiting or running) that name it.
# Resume undoes 1 (the queue picks the job up on its next pass). Remove = cancel + its line in Jobs.txt is commented out
# ("# removed <date>: ..."), so it leaves the list but can be put back by hand. Clear = Remove for every unfinished job, plus
# job files still waiting in Queue\Inbox go to Inbox\cleared\. Finished assets are never touched.
# Name matching: a name only counts where no letter or digit touches it, and not where it is the start of a LONGER job name
# (prop_bush must not stop prop_bush_tall; Run-Queue's own files are <name>_rcut etc., which still match).
QC = {'busy': False, 'last': '', 'lines': [], 'at': 0}
QC_LOCK = threading.Lock()


def _qc_name(n):
    return re.sub(r'[^A-Za-z0-9_-]', '_', str(n or '').strip()).lower()          # same as queue_jobs(): strip first


def _qc_all_names():
    """every job name in Jobs.txt (comments too) and every State folder: used to keep a cancel off longer names"""
    s = set()
    try:
        with open(J(QUEUE, 'Jobs.txt'), encoding='utf-8-sig', errors='replace') as f:
            for raw in f.read().splitlines():
                line = raw.strip().lstrip('#').strip()
                if '|' in line: s.add(_qc_name(line.split('|')[0]))
    except OSError: pass
    try: s.update(n.lower() for n in os.listdir(J(QUEUE, 'State')))
    except OSError: pass
    return s


def qc_regex(names, known=None):
    """.NET / Python regex that finds these job names in a command line or a ComfyUI prompt"""
    known = _qc_all_names() if known is None else known
    alts = []
    for n in sorted(set(names)):
        longer = sorted({m[len(n) + 1:] for m in known if m.startswith(n + '_') and len(m) > len(n) + 1})
        guard = '(?!_(?:%s)(?![a-z0-9]))' % '|'.join(re.escape(x) for x in longer) if longer else ''
        alts.append(re.escape(n) + '(?![a-z0-9])' + guard)
    return '(?<![a-z0-9_])(?:' + '|'.join(alts) + ')'


def qc_stop_ps(rx):
    """PowerShell (normal user) that stops this PC's work matching rx; prints one line per thing stopped"""
    return r"""$rx = '%s'
$out = @()
Get-CimInstance Win32_Process | Where-Object { $_.Name -in @('blender.exe', 'python.exe', 'pythonw.exe') -and $_.CommandLine -and $_.CommandLine -match $rx -and $_.CommandLine -notmatch 'main\.py' } | ForEach-Object {
  try { Stop-Process -Id $_.ProcessId -Force -ErrorAction Stop; $out += "stopped $($_.Name) (pid $($_.ProcessId))" } catch { $out += "could not stop $($_.Name) (pid $($_.ProcessId)): $_" } }
$ports = @(8188)
Get-CimInstance Win32_Process | Where-Object { $_.Name -like 'python*' -and $_.CommandLine -match 'main\.py' } | ForEach-Object { if ($_.CommandLine -match '--port\s+(\d+)') { $ports += [int]$Matches[1] } }
foreach ($p in ($ports | Select-Object -Unique)) {
  try { $q = Invoke-RestMethod "http://127.0.0.1:$p/queue" -TimeoutSec 4 } catch { continue }
  foreach ($it in @($q.queue_pending)) { if ($it -and (($it | ConvertTo-Json -Depth 40 -Compress) -match $rx)) {
    try { Invoke-RestMethod "http://127.0.0.1:$p/queue" -Method Post -ContentType 'application/json' -Body (@{ delete = @($it[1]) } | ConvertTo-Json -Compress) -TimeoutSec 5 | Out-Null; $out += "took a waiting ComfyUI job off (port $p)" } catch { $out += "ComfyUI $p would not take a waiting job off: $_" } } }
  foreach ($it in @($q.queue_running)) { if ($it -and (($it | ConvertTo-Json -Depth 40 -Compress) -match $rx)) {
    try { Invoke-RestMethod "http://127.0.0.1:$p/interrupt" -Method Post -ContentType 'application/json' -Body '{}' -TimeoutSec 5 | Out-Null; $out += "stopped the running ComfyUI job (port $p)" } catch { $out += "ComfyUI $p would not stop: $_" } } }
}
if ($out.Count) { $out -join "`n" } else { 'nothing running for it here' }
""" % rx.replace("'", "''")


def qc_stop_everywhere(names):
    """runs qc_stop_ps on the Dell and on every online Neuron at the same time; [(pc, text)]"""
    rx = qc_regex(names); ps = qc_stop_ps(rx); res = []

    def dell():
        try:
            p = subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-Command', ps], capture_output=True, text=True,
                               timeout=90, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            res.append(('Dell', (p.stdout or '').strip() or (p.stderr or '').strip()[:300] or 'no answer'))
        except Exception as e: res.append(('Dell', 'could not check: %s' % e))

    def node(nid):
        try:
            r = node_run(nid, ps, 60, 75)
            if not isinstance(r, dict): r = {'out': str(r)}
            res.append((node_label(nid), str(r.get('out') or '').strip() or r.get('note') or r.get('error') or ('done' if r.get('ok') else 'no answer')))
        except Exception as e: res.append((node_label(nid), 'skipped: %s' % e))

    th = [threading.Thread(target=dell, daemon=True)]
    for nid, live in list(NODES.items()):
        try:
            if node_online(live) and not node_is_phone(nid): th.append(threading.Thread(target=node, args=(nid,), daemon=True))
        except Exception: pass
    for t in th: t.start()
    for t in th: t.join(100)
    return res


def _qc_mark(name, why):
    d = J(QUEUE, 'State', name); os.makedirs(d, exist_ok=True)
    with open(J(d, 'fails.txt'), 'w', encoding='utf-8') as f: f.write('2 cancelled\n')
    with open(J(d, 'cancelled.txt'), 'w', encoding='utf-8') as f: f.write('%s %s\n' % (time.strftime('%Y-%m-%d %H:%M:%S'), why))
    with open(J(d, 'mv.fails'), 'w', encoding='utf-8') as f: f.write('2')
    for x in ('picjob.json', 'shapejob.json', 'buildjob.json'):
        try: os.remove(J(d, x))
        except OSError: pass


def _qc_unfinished():
    return [j['name'] for j in queue_jobs() if j.get('stage') != 'done']


def _qc_comment_out(names):
    """comments the Jobs.txt lines of these names out; returns how many"""
    p = J(QUEUE, 'Jobs.txt'); names = set(names); n = 0
    with open(p, encoding='utf-8-sig', errors='replace', newline='') as f: txt = f.read()
    nl = '\r\n' if '\r\n' in txt else '\n'; out = []
    for raw in txt.split(nl):
        s = raw.strip()
        if s and not s.startswith('#') and '|' in s and _qc_name(s.split('|')[0]) in names:
            out.append('# removed %s: %s' % (time.strftime('%Y-%m-%d %H:%M'), raw)); n += 1
        else: out.append(raw)
    tmp = p + '.qc.tmp'
    with open(tmp, 'w', encoding='utf-8', newline='') as f: f.write(nl.join(out))
    os.replace(tmp, p)
    return n


def _qc_background(names, label):
    def run():
        try:
            res = qc_stop_everywhere(names)
            lines = ['%s: %s' % (pc, t.replace('\n', '; ')) for pc, t in res]
            plog('queue cancel (%s): %s' % (label, ' | '.join(lines))[:1500])
            with QC_LOCK: QC.update(last=label, lines=lines, at=time.time())
        finally:
            with QC_LOCK: QC['busy'] = False
    with QC_LOCK:
        QC['busy'] = True
    threading.Thread(target=run, daemon=True).start()


def queue_cancel_action(b):
    a = str(b.get('action') or ''); name = _qc_name(b.get('name'))
    if DEMO: return {'message': 'Demo: nothing to stop.'}
    known = {j['name']: j for j in queue_jobs()}
    if a in ('cancel', 'remove', 'resume'):
        j = known.get(name)
        if not name or not j: raise RuntimeError('No unfinished job called %s.' % (name or '(none)'))
        if j.get('stage') == 'done': raise RuntimeError('%s is already finished; use Redo on it instead.' % name)
        if a == 'resume':
            d = J(QUEUE, 'State', name)
            if not os.path.isfile(J(d, 'cancelled.txt')): raise RuntimeError('%s was not cancelled.' % name)
            for x in ('cancelled.txt', 'fails.txt', 'mv.fails'):
                try: os.remove(J(d, x))
                except OSError: pass
            plog('queue: %s resumed (%s)' % (name, owner_name()))
            return {'message': '%s goes back in the queue (from its next pass; it keeps what it already made).' % name}
        _qc_mark(name, ('cancelled by %s' if a == 'cancel' else 'removed by %s') % owner_name())
        n = _qc_comment_out([name]) if a == 'remove' else 0
        _qc_background([name], name)
        plog('queue: %s %s (%s)' % (name, 'cancelled' if a == 'cancel' else 'removed from Jobs.txt', owner_name()))
        if a == 'cancel': return {'message': '%s is cancelled: stopping its running work on the Dell and the helper PCs now. Resume brings it back.' % name}
        return {'message': '%s is removed from the queue (%s) and its running work is being stopped.'
                           % (name, 'its line in Jobs.txt is commented out' if n else 'it had no line left')}
    if a in ('cancel_all', 'clear'):
        names = [n for n in _qc_unfinished() if a == 'clear' or not os.path.isfile(J(QUEUE, 'State', n, 'cancelled.txt'))]
        moved = 0
        if a == 'clear':
            ib = J(QUEUE, 'Inbox'); os.makedirs(J(ib, 'cleared'), exist_ok=True)
            for f in os.listdir(ib):
                if f.lower().endswith('.txt') and os.path.isfile(J(ib, f)):
                    try: os.replace(J(ib, f), J(ib, 'cleared', f)); moved += 1
                    except OSError: pass
        if not names and not moved: return {'message': 'Nothing to stop: every job in the queue is finished%s.' % ('' if a == 'clear' else ' or already cancelled')}
        for n in names: _qc_mark(n, ('cancelled by %s (Cancel all)' if a == 'cancel_all' else 'removed by %s (Clear queue)') % owner_name())
        k = _qc_comment_out(names) if a == 'clear' else 0
        if names: _qc_background(names, 'all %d' % len(names))
        plog('queue: %s - %d jobs%s (%s)' % (a, len(names), ', %d Inbox files to Inbox\\cleared' % moved if moved else '', owner_name()))
        if a == 'cancel_all':
            return {'message': '%d jobs cancelled; their running work is being stopped. Each one has a Resume button.' % len(names)}
        return {'message': 'Queue cleared: %d unfinished jobs taken out (%d lines commented out in Jobs.txt)%s; running work is being stopped. Finished assets are untouched.'
                % (len(names), k, ', %d waiting job files moved to Queue\\Inbox\\cleared' % moved if moved else '')}
    raise RuntimeError('Unknown action.')


_queue_jobs_before_qc = queue_jobs
def queue_jobs():
    jobs = _queue_jobs_before_qc()
    for j in jobs:
        if j.get('stage') != 'done' and os.path.isfile(J(QUEUE, 'State', j['name'], 'cancelled.txt')):
            j['cancelled'] = True; j['failed'] = True; j['where'] = ''; j['pct'] = None
    return jobs


def _qc_get(h, q):
    with QC_LOCK: return dict(QC)


def _qc_post(h, b):
    return dict(queue_cancel_action(b), ok=True)          # a RuntimeError becomes a 400 with its message (05_ext)


ext_route('GET', '/api/x/queuecancel', _qc_get)
ext_route('POST', '/api/x/queuecancel', _qc_post)
