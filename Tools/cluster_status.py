# cluster_status.py - ONE readout of everything going on in the cluster right now. Read-only: it never writes, starts,
# stops or restarts anything, and never prints keys, PINs or pairing codes.
#
#   python C:\LocalAI\Tools\cluster_status.py            (or double-click C:\LocalAI\Cluster-Status.bat)
#   python cluster_status.py --watch 30                   (refresh every 30 s, Ctrl+C to stop)
#   python cluster_status.py --json                       (machine-readable, for other chats)
#
# Sources: the Corpus Callosum board (Callosum\chats\*.json, Tools\callosum.py), Local-Brain's own API on this PC (PCs, cards, 3D engines, 6-view paint, Blender helpers, tag team), the task
# runner's folders and log, the asset queue's State claims, the notes-*.txt "NOW:" lines of every chat, and the Dell's
# own processes. Ends with a one-line verdict: IDLE, or BUSY with the reasons.
import glob, json, os, re, subprocess, sys, time, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try: import callosum
except Exception: callosum = None

ROOT = os.environ.get('LOCALAI_ROOT') or r'C:\LocalAI'      # LOCALAI_ROOT: a test copy
PORT = 8190
J = os.path.join
NOW = time.time()


def api(path, timeout=8):
    try:
        req = urllib.request.Request('http://127.0.0.1:%d%s' % (PORT, path), headers={'User-Agent': 'cluster_status'})
        with urllib.request.urlopen(req, timeout=timeout) as r: return json.loads(r.read().decode('utf-8', 'replace'))
    except Exception as e: return {'_error': str(e)[:120]}


def age(t):
    s = max(0, NOW - t)
    return '%ds' % s if s < 90 else '%dm' % (s // 60) if s < 5400 else '%.1fh' % (s / 3600)


def tail(path, n=200):
    try:
        with open(path, 'rb') as f:
            f.seek(0, 2); f.seek(max(0, f.tell() - 60000))
            return f.read().decode('utf-8', 'replace').splitlines()[-n:]
    except OSError: return []


def notes_now():
    out = []
    for f in sorted(glob.glob(J(ROOT, 'Handoff', 'Notes', 'notes-*.txt')) + glob.glob(J(ROOT, 'notes-*.txt'))):      # Nov 25: notes moved to Handoff/Notes
        try:
            with open(f, encoding='utf-8', errors='replace') as fh: first = fh.readline().strip()
        except OSError: continue
        if first.upper().startswith('NOW'):
            out.append({'chat': os.path.basename(f)[6:-4], 'line': first[:240], 'written': age(os.path.getmtime(f)) + ' ago'})
    return out


def board():
    """the Callosum board: every chat / Local-Brain job file, live first"""
    if not callosum: return {'error': 'Tools/callosum.py did not load', 'rows': []}
    root = J(ROOT, 'Callosum')
    if not os.path.isdir(J(root, 'chats')): return {'rows': [], 'missing': True}
    rows = callosum.board(root)
    return {'rows': [{k: e.get(k) for k in ('chat', 'pc', 'doing', 'holds', 'done_by', 'status', 'why', 'mins_left', 'panel_job')} for e in rows]}


def runner():
    tin, tout = J(ROOT, 'Claude-Tasks', 'in'), J(ROOT, 'Claude-Tasks', 'out')
    queued = []
    for f in sorted(glob.glob(J(tin, '*.json')), key=os.path.getmtime):
        tool = '?'
        try:
            with open(f, encoding='utf-8-sig') as fh: tool = (json.load(fh) or {}).get('tool', '?')
        except Exception: tool = '(still arriving)'
        queued.append({'task': os.path.basename(f)[:-5], 'tool': tool, 'waiting': age(os.path.getmtime(f))})
    running, last = None, []
    started = {}
    for line in tail(J(ROOT, 'Logs', 'panel', 'runner.log')):
        # Nov 23: lanes write "start <task> [<lane>]: ..." and "done [<lane>] <task>: ..."; older lines have no [lane]
        m = re.match(r'(\d\d-\d\d \d\d:\d\d:\d\d)\s+(start|done)\s+(?:\[[^\]]*\]\s+)?([^:\s\[]+)(?:\s+\[[^\]]*\])?:\s*(.*)', line)
        if not m: continue
        t, kind, task, rest = m.groups()
        if kind == 'start': started[task] = (t, rest)
        else:
            started.pop(task, None); last.append('%s %s: %s' % (t[6:], task, rest[:90]))
    if started:
        task, (t, rest) = list(started.items())[-1]
        tool = re.search(r'"tool":\s*"([^"]+)"', rest)
        running = {'task': task, 'tool': tool.group(1) if tool else '?', 'since': t[6:]}
    # the queued files include the one running (it leaves in\ only when done); since Nov 23 a running request sits in in\running\
    for f in glob.glob(J(tin, 'running', '*.json')):
        n = os.path.basename(f)[:-5]
        if n not in started: started[n] = (time.strftime('%m-%d %H:%M:%S', time.localtime(os.path.getmtime(f))), '')
    if started and not running:
        task, (t, rest) = list(started.items())[-1]
        running = {'task': task, 'tool': '?', 'since': t[6:]}
    queued = [q for q in queued if not running or q['task'] != running['task']]
    return {'running': running, 'queued': queued, 'recent': last[-3:]}


def asset_queue():
    st = J(ROOT, 'Queue', 'State')
    active, stale = [], 0
    for d in glob.glob(J(st, '*')):
        for claim, what in (('picture.claim', 'picture'), ('shape.claim', '3D shape'), ('build.claim', 'build'), ('mv.claim', '6-view paint')):
            f = J(d, claim)
            if not os.path.isfile(f): continue
            t = os.path.getmtime(f); who = ''
            try:
                raw = open(f, encoding='utf-8', errors='replace').read().strip()
                c = json.loads(raw) if raw.startswith('{') else {'node': raw}
                who = c.get('node') or c.get('by') or ''
                t = float(c.get('t') or t)
            except Exception: pass
            if NOW - t > 3 * 3600: stale += 1; continue          # left over from an older run (the audit found 33 from Nov 14)
            active.append({'asset': os.path.basename(d), 'step': what, 'on': who or '?', 'for': age(t)})
    inbox = len(glob.glob(J(ROOT, 'Queue', 'Inbox', '*.txt')))
    log = [l for l in tail(J(ROOT, 'Queue', 'Queue-Log.txt'), 40) if re.match(r'\d\d-\d\d \d\d:\d\d', l)]
    return {'active': active, 'stale_claims_ignored': stale, 'inbox_files': inbox, 'paused': os.path.exists(J(ROOT, 'Queue', 'PAUSED')),
            'last_log': log[-1][:160] if log else ''}


def dell_processes():
    ps = ("Get-CimInstance Win32_Process | Where-Object { $_.Name -match '^(blender|Unity|llama-server|ffmpeg)\\.exe$' -or "
          "($_.Name -match '^python' -and $_.CommandLine -match 'ComfyUI|mvpaint|h3d_') -or ($_.Name -match '^powershell' -and $_.CommandLine -match 'Run-Queue|Build-Chain|Blend-Worker') } | "
          "ForEach-Object { '{0}|{1}|{2}' -f $_.Name, $_.CreationDate.ToString('HH:mm'), ($_.CommandLine -replace '\\s+', ' ') }")       # full line: it is classified below, then shortened
    try:
        out = subprocess.run(['powershell', '-NoProfile', '-Command', ps], capture_output=True, text=True, timeout=30, creationflags=0x08000000).stdout
    except Exception as e: return [{'error': str(e)[:100]}]
    rows = []
    for l in out.splitlines():
        p = l.split('|', 2)
        if len(p) != 3 or 'Get-CimInstance Win32_Process' in p[2]: continue        # this readout's own query
        c = p[2]
        if 'Run-Queue' in c: what, svc = 'asset queue watcher', True
        elif 'panel.py' in c: what, svc = 'Local-Brain panel', True
        elif 'lb_fs_mcp' in c: what, svc = 'file MCP for chats', True
        elif re.search(r'main\.py.*--port', c): what, svc = 'ComfyUI (Dell)', True
        elif p[0].startswith('llama-server'):
            what, svc = ('llama: embeddings' if 'mbed' in c else 'llama: chat AI'), True
        elif 'Build-Chain' in c or 'Blend-Worker' in c: what, svc = 'asset build', False
        elif 'mvpaint' in c or 'h3d_' in c: what, svc = 'pipeline script', False
        else: what, svc = p[0].replace('.exe', ''), False                       # blender / Unity / ffmpeg = real work
        rows.append({'what': what, 'service': svc, 'since': p[1], 'cmd': c[:110]})
    return rows


def gpu_line(g):
    try: return '%s %d%% load, %.1f/%.1f GB, %d C' % (g.get('name', '?').replace('GeForce ', '').replace('NVIDIA ', ''), g.get('util') or 0,
                                                      (g.get('mem') or 0) / 1024, (g.get('mem_total') or 0) / 1024, g.get('temp') or 0)
    except Exception: return str(g)[:80]


def pcs():
    n = api('/api/nodes'); s3 = api('/api/x/shape3d'); bh = api('/api/g/blendhelp'); tt = api('/api/g/tagteam'); st = api('/api/state')
    pich = {x.get('name'): x for x in ((st.get('pichelp') or {}).get('nodes') or [])}
    gs = api('/api/g/gpuslots')          # Nov 24: per-card holds (card 1 = the 2060 on AM5-PC)
    s3pc = {x.get('pc'): x for x in (s3.get('pcs') or [])}
    bhpc = {x.get('name'): x for x in (bh.get('pcs') or [])}
    ttpc = {x.get('pc'): x for x in (tt.get('tagteam') or [])}
    rows = []
    for x in n.get('nodes') or []:
        nm = x.get('name'); hw = x.get('hw') or {}
        doing = []
        info = []
        for r in x.get('roles') or []:
            if r.get('busy'): doing.append('%s role is busy (%s)' % (r.get('role'), r.get('state')))
            elif r.get('state') not in ('ready', 'standby', None): info.append('%s role %s' % (r.get('role'), r.get('state')))
        p = pich.get(nm) or {}
        if p.get('job'): doing.append('drawing %s (%s, %ss)' % (p.get('job'), p.get('step'), p.get('secs')))
        if (x.get('access') or {}).get('busy'): doing.append('PC help is using it')
        for c in gs.get('cards') or []:
            if str(c.get('card') or '').upper().startswith(str(nm).upper() + ' CARD ') and not str(c.get('card')).upper().startswith(str(nm).upper() + ' CARD 0') and c.get('doing'):
                doing.append('%s: %s' % (c['card'][len(nm) + 1:], c['doing']))
        b = bhpc.get(nm) or {}
        if b.get('state') not in (None, 'ready', 'idle', 'off'): doing.append('Blender helper: %s %s' % (b.get('state'), b.get('note') or ''))
        t = ttpc.get(nm)
        if t: info.append('chat model parked on its cards: %s (%s)' % (t.get('model'), t.get('note') or t.get('mode')))
        s = s3pc.get(nm)
        if s and not s.get('free') and s.get('why_not'): info.append('3D engine not available: %s' % s.get('why_not'))
        upd = x.get('upd') or {}
        rows.append({'pc': nm, 'online': bool(x.get('online')), 'neuron': x.get('neuron') or '-',
                     'update': upd.get('state') or '', 'busy_jobs': x.get('busy') or 0,
                     'gpus': [gpu_line(g) for g in (hw.get('gpus') or [])], 'cpu': hw.get('cpu'), 'doing': doing, 'info': info})
    return rows, n.get('settings') or {}, (n.get('package') or {}).get('version'), st


def collect():
    rows, settings, pkg, st = pcs()
    mv = api('/api/x/mvpaint'); bh = api('/api/g/blendhelp')
    comfy = ((st.get('comfy') or {}).get('queue')) or {}
    dell_gpus = [gpu_line(g) for g in ((st.get('hw') or {}).get('gpus') or [])]
    return {'at': time.strftime('%Y-%m-%d %H:%M:%S'), 'panel': 'up' if '_error' not in st else 'NOT ANSWERING (%s)' % st.get('_error'),
            'board': board(), 'notes_now': notes_now(), 'runner': runner(), 'queue': asset_queue(),
            'dell': {'comfyui_running': comfy.get('running', 0), 'comfyui_pending': comfy.get('pending', 0), 'gpus': dell_gpus,
                     'processes': dell_processes(), 'night_busy': st.get('night_busy'),
                     'chat_tps_now': (st.get('live') or {}).get('tps_now') or 0},
            'paint': {'auto': mv.get('auto'), 'jobs': mv.get('jobs') or [], 'backfill_left': len(mv.get('backfill') or [])},
            'blender_helpers': {'open': bh.get('open', 0), 'jobs': bh.get('jobs') or []},
            'pcs': rows, 'neuron_auto_update': settings.get('neuron_auto_update'), 'neuron_package': pkg}


def verdict(r):
    why = []
    if r['panel'] != 'up': why.append('Local-Brain panel not answering')
    for e in (r.get('board') or {}).get('rows') or []:
        if e['status'] == 'live' and not e.get('panel_job'): why.append('board: %s holds %s (%s)' % (e['chat'], ', '.join(e['holds']), e.get('doing') or ''))
    if r['runner']['running']: why.append('runner: %s (%s)' % (r['runner']['running']['task'], r['runner']['running']['tool']))
    if r['runner']['queued']: why.append('%d runner task(s) waiting' % len(r['runner']['queued']))
    if r['queue']['active']: why.append('%d asset step(s) in progress' % len(r['queue']['active']))
    if r['dell']['comfyui_running'] or r['dell']['comfyui_pending']: why.append('Dell ComfyUI has jobs')
    busy_procs = [p['what'] for p in r['dell']['processes'] if not p.get('service')]
    if busy_procs: why.append('Dell running: %s' % ', '.join(sorted(set(busy_procs))))
    if r['dell']['chat_tps_now']: why.append('Dell chat AI is answering someone right now')
    if r['dell'].get('night_busy'): why.append('night shift: %s' % str(r['dell']['night_busy'])[:80])
    live_paint = [j for j in r['paint']['jobs'] if not (isinstance(j, dict) and j.get('state') in ('done', 'failed'))]
    if live_paint: why.append('6-view paint running')   # Nov 23: finished jobs stay in the list - they are not work
    if r['blender_helpers']['open']: why.append('Blender helper builds open')
    for p in r['pcs']:
        if p['online'] and (p['doing'] or p['busy_jobs']): why.append('%s: %s' % (p['pc'], '; '.join(p['doing']) or '%d job(s)' % p['busy_jobs']))
    return why


def show(r):
    W = print
    W('CLUSTER READOUT  %s   (read-only)' % r['at']); W('=' * 78)
    why = verdict(r)
    W('VERDICT: %s' % ('IDLE - nothing is running' if not why else 'BUSY'))
    for w in why: W('  - ' + w)
    W('')
    b = r.get('board') or {}
    W('CALLOSUM BOARD (who holds which PC / card, until when; Tools/callosum.py)')
    if b.get('error'): W('  ' + b['error'])
    elif b.get('missing'): W('  no board yet (%s does not exist): nobody has claimed anything' % J(ROOT, 'Callosum', 'chats'))
    else:
        busy = [e for e in b['rows'] if e['status'] != 'idle']
        for e in busy: W(callosum.line(e))
        if not busy: W('  nobody holds anything right now')
        idle = [e['chat'] for e in b['rows'] if e['status'] == 'idle']
        if idle: W('  idle: %s' % ', '.join(idle))
        if any(e['status'] == 'stale' for e in b['rows']): W('  stale = left behind (done_by + 15 min passed): treat as free')
    W('')
    W('WHO SAYS THEY ARE USING WHAT (notes-*.txt NOW lines)')
    for x in r['notes_now'] or [{'chat': '-', 'line': 'no chat has a NOW line', 'written': ''}]:
        W('  [%s, %s] %s' % (x['chat'], x['written'], x['line'][4:].strip() if x['line'].upper().startswith('NOW') else x['line']))
    W('  (a NOW line is a claim, not proof - compare with what is really running below)')
    W('')
    rn = r['runner']
    W('TASK RUNNER (Claude-Tasks, one task at a time)')
    W('  running: %s' % ('%s - %s since %s' % (rn['running']['task'], rn['running']['tool'], rn['running']['since']) if rn['running'] else 'nothing'))
    for q in rn['queued']: W('  waiting: %s - %s (%s)' % (q['task'], q['tool'], q['waiting']))
    for l in rn['recent']: W('  done:    %s' % l)
    W('')
    q = r['queue']
    W('ASSET QUEUE%s' % ('  ** PAUSED **' if q['paused'] else ''))
    for a in q['active']: W('  %-28s %-12s on %-16s for %s' % (a['asset'], a['step'], a['on'], a['for']))
    if not q['active']: W('  no picture / shape / build / paint step in progress')
    W('  inbox files: %d   old claims ignored: %d   last: %s' % (q['inbox_files'], q['stale_claims_ignored'], q['last_log']))
    W('')
    d = r['dell']
    W('DELL (this PC, the hub)')
    W('  ComfyUI: %d running, %d waiting    chat AI: %s' % (d['comfyui_running'], d['comfyui_pending'], ('answering, %s tokens/s' % d['chat_tps_now']) if d['chat_tps_now'] else 'quiet'))
    for g in d['gpus']: W('  card: ' + g)
    work = [p for p in d['processes'] if not p.get('service')]
    for p in work: W('  WORKING  %-18s since %s  %s' % (p.get('what'), p.get('since'), p.get('cmd', p.get('error', ''))[:80]))
    if not work: W('  no Blender / Unity / build / pipeline script running')
    W('  always-on services: %s' % (', '.join('%s (since %s)' % (p['what'], p['since']) for p in d['processes'] if p.get('service')) or 'none found'))
    W('')
    W('6-VIEW PAINT: auto %s, %d job(s), %d in backfill   BLENDER HELPERS: %d open' % (
        'ON' if r['paint']['auto'] else 'off', len(r['paint']['jobs']), r['paint']['backfill_left'], r['blender_helpers']['open']))
    for j in r['paint']['jobs']: W('  paint: %s' % json.dumps(j)[:120])
    W('')
    W('PCs (Neurons)   package %s, auto-update %s' % (r['neuron_package'], 'ON' if r['neuron_auto_update'] else 'off'))
    for p in r['pcs']:
        W('  %-18s %-8s Neuron %-7s %s%s' % (p['pc'], 'online' if p['online'] else 'OFFLINE', p['neuron'],
                                            ('update: %s  ' % p['update']) if p['update'] and p['update'] != 'up to date' else '',
                                            ('jobs: %d' % p['busy_jobs']) if p['busy_jobs'] else ''))
        for g in p['gpus']: W('      card: ' + g)
        for x in p['doing']: W('      WORKING: ' + x)
        for x in p.get('info') or []: W('      note: ' + x)


if __name__ == '__main__':
    a = sys.argv[1:]
    if '--port' in a: PORT = int(a[a.index('--port') + 1])
    if '--json' in a:
        r = collect(); r['verdict'] = verdict(r) or ['idle']; print(json.dumps(r, indent=1)); sys.exit(0)
    every = int(a[a.index('--watch') + 1]) if '--watch' in a else 0
    while True:
        NOW = time.time()
        if every: os.system('cls')
        show(collect())
        if not every: break
        time.sleep(every)
