# 89zzzzzza_activity.py - EVERYTHING THAT RUNS: the Status view also shows work Local-Brain did not hand out itself (Dec 8 2026,
# task-visibility chat). Loads right after the Status view (89zzzzzz_status.py) and wraps it.
#
# The owner: "the task viewer is missing things, I thought the cluster was idle and things like the vid checker were actually
# running. The status tiles need to show literally everything they are doing, on the Neuron page and the kiosk tiles."
# What no view showed: a script a Claude chat started from its shell (a video checker that spawns ffmpeg and the Gemini CLI
# every 45 s, a feed script, a script driving another PC), the asset queue's walls pass, scheduled tasks, runner lanes that
# are not a PC's own, and the panel's own background work (a backup, the night shift, a transcript).
#
# Three sources now, all drawn as ordinary jobs on the PC they run on (so the Status page, the NODES tiles, every Neuron's
# Cluster tab, the wall panel, the runner / MCP pc_status text all get them with no change on their side):
#   1. the ACTIVITY REGISTRY: <install>\Activity\*.json, one small file per job, written by whoever starts work
#      (Tools\activity.py for Python and the command line, Tools\Activity.ps1 for PowerShell). Parts of the panel register
#      in memory with act_running('what') / act_mem_start() / act_mem_end().
#   2. the PROCESS SCAN (Tools\activity.py scan / view): python, PowerShell, node, cmd, bash, ffmpeg, Blender, Unity, agy
#      processes with plain-words names, who started them (a Claude chat, a scheduled task, Local-Brain, you) and since when.
#      Read only. Every activity_scan_s seconds (15) Windows' own process list is read (no program started); a hidden
#      PowerShell reads command lines only when a new long-running process showed up. Always-on programs (the panel, MCP
#      servers, ComfyUI, model servers, the hardware logger, plus the patterns in the setting activity_ignore) are named on
#      the "always on" line and are never jobs. A chat's bare wait loop, an open editor and anything unregistered that has
#      run longer than activity_old_h hours (12) go on an "also running" line, so a PC is not "busy" for ever.
#   3. what the panel already knew but the Status view did not draw: busy_jobs() (backups, night shift, Studio jobs, agent
#      tasks ...) and runner lanes that are not a PC's own.
# Each Neuron (2.16.0+) does the same scan on its own PC and sends it in the heartbeat ('work', 'work_also', 'work_services');
# an older Neuron sends none of these and is drawn as before.
#
# The update gate (94z) asks act_gate_holds(): see the note there about what that wait is worth.
import importlib.util as _act_ilu

CFG.setdefault('activity_scan', True)
CFG.setdefault('activity_scan_s', 15)
CFG.setdefault('activity_ignore', [])            # more always-on programs: patterns (regex) on "exe name, exe path, script"
CFG.setdefault('activity_old_h', 12)
CFG.setdefault('update_wait_activity', True)
CFG.setdefault('update_wait_activity_max_h', 2)   # unregistered (scanned) work older than this never holds an update
ACT_DIR = os.environ.get('LB_ACTIVITY_DIR') or J(ROOT, 'Activity')
ACT_TEST = os.environ.get('LB_ACT_TEST') == '1'    # Tools\tests\activity: the scan reads <ROOT>\act-test-procs.json instead of the PC
ACT = {'lock': threading.Lock(), 'mod': None, 'tried': False, 'state': {}, 'procs': [], 'at': 0.0, 'err': '', 'mem': {}, 'seq': 0,
       'view': None, 'view_at': 0.0, 'said': {}}
ACT_SURVIVES = ('the asset queue', 'the Glia worker', 'the Blender worker')      # their work is claimed in files: a restart never loses it
ACT_GATE_SKIP = re.compile(r'(?i)\bmerge-|rollback-update|restart-')        # the update's own scripts: the gate must never wait for the thing that feeds it
ACT_SHOWN = ('runner ', 'a Neuron ', 'the P40 slot', 'Glia jobs', 'Blender script jobs', 'a Blender build being handed', 'an update (')


def act_say_once(key, msg):
    """a problem goes in the log when it starts and when it changes, not on every pass ('' = it is over)"""
    if ACT['said'].get(key) != msg:
        ACT['said'][key] = msg
        if msg: plog('activity: %s: %s' % (key, msg))


def _act_num(x):
    """a plain number or None (never NaN / Infinity: json.loads lets them in, and a status tile must not draw them)"""
    v = _num(x)
    return v if v is not None and v == v and abs(v) != float('inf') else None


def act_mod():
    """Tools\\activity.py (the registry + the scan), loaded once; None when the file is not there (then nothing is added)"""
    if ACT['mod'] or ACT['tried']: return ACT['mod']
    ACT['tried'] = True
    for p in (J(TOOLS, 'activity.py'), J(os.path.dirname(HERE), 'Tools', 'activity.py')):
        if not os.path.isfile(p): continue
        try:
            spec = _act_ilu.spec_from_file_location('lb_activity', p); m = _act_ilu.module_from_spec(spec); spec.loader.exec_module(m)
            ACT['mod'] = m; return m
        except Exception as e: plog('activity: could not load %s: %r' % (p, e))
    plog('activity: Tools\\activity.py not found - the Status view shows only what Local-Brain handed out itself')
    return None


# ---------------------------------------------------------------- the panel's own background work, registered in memory
def act_mem_start(name, kind='', detail='', busy=True):
    """busy=False: shown on the Status view, but a restart does not wait for it (work that simply runs again afterwards)"""
    with ACT['lock']:
        ACT['seq'] += 1; aid = 'panel-%d' % ACT['seq']
        ACT['mem'][aid] = {'id': aid, 'name': str(name)[:80], 'kind': kind, 'pc': '', 'by': 'Local-Brain', 'detail': str(detail or '')[:120],
                           'started': time.time(), 'heartbeat': time.time(), 'pid': 0, 'progress': None, 'busy': bool(busy)}
    return aid


def act_mem_beat(aid, progress=None, detail=None):
    with ACT['lock']:
        e = ACT['mem'].get(aid)
        if e:
            if progress is not None: e['progress'] = progress
            if detail is not None: e['detail'] = str(detail)[:120]


def act_mem_end(aid):
    with ACT['lock']: ACT['mem'].pop(aid, None)


class act_running(object):
    """with act_running('rebuilding the search index'): ...   a panel thread says what it is doing; a restart waits for it"""
    def __init__(self, name, kind='', detail='', busy=True): self.a = (name, kind, detail, busy); self.id = None
    def __enter__(self): self.id = act_mem_start(*self.a); return self
    def progress(self, pct=None, detail=None): act_mem_beat(self.id, pct, detail)
    def __exit__(self, *x): act_mem_end(self.id); return False


def _act_mem_busy():
    with ACT['lock']: return ['Local-Brain: %s' % e['name'] for e in ACT['mem'].values() if e.get('busy', True)]


ext_busy_check(_act_mem_busy)                    # inside the panel: a restart would cut these off, so every restart waits


# the asset review by Claude ran inside the panel with nothing on any status view (busy_jobs() has the backups, the night shift,
# Studio, agents, transcripts and the runner already; those are drawn by act_panel_jobs below). Shown only: a review that a
# restart cuts off is simply done again on the next pass, so restarts do not wait for it.
try:
    _claude_review_one_before_activity = claude_review_one
    def claude_review_one(job):
        with act_running('reviewing an asset with Claude', 'review', str((job or {}).get('name') or ''), busy=False): return _claude_review_one_before_activity(job)
except NameError: pass


# ---------------------------------------------------------------- the scan loop
def act_scan_once():
    m = act_mod()
    if not m: return
    if ACT_TEST:
        ACT.update(procs=load_json(J(ROOT, 'act-test-procs.json'), []) or [], at=time.time()); return
    if DEMO or not CFG.get('activity_scan', True):
        ACT.update(procs=[], at=time.time()); return
    reg = [e.get('pid') for e in m.entries(ACT_DIR, clean=False)]
    ACT.update(procs=m.scan(ACT['state'], registered=reg), at=time.time())
    act_say_once('reading command lines', (ACT['state'] or {}).get('err') or '')       # a failed query is retried with a growing pause


def act_loop():
    said = ''
    while True:
        try: act_scan_once(); ACT['err'] = ''
        except Exception as e:
            ACT['err'] = str(e)[:200]
            if ACT['err'] != said: said = ACT['err']; plog('activity scan: %s' % said)
        time.sleep(1.0 if ACT_TEST else max(5.0, float(CFG.get('activity_scan_s') or 15)))


ext_background(act_loop)
if DEMO and ACT_TEST: threading.Thread(target=act_loop, daemon=True).start()       # --demo starts no background loops of its own


def act_view():
    """{'jobs', 'also', 'services'} for this PC: the registry (files + memory) merged with the last scan; built at most every 2 s"""
    m = act_mod()
    if not m: return {'jobs': [], 'also': [], 'services': []}
    with ACT['lock']:
        if ACT['view'] is not None and time.time() - ACT['view_at'] < 2: return ACT['view']
        mem = [dict(e) for e in ACT['mem'].values()]
    try: ents = m.entries(ACT_DIR); act_say_once('the Activity folder', '')
    except Exception as e: ents = []; act_say_once('the Activity folder', repr(e)[:200])
    procs = ACT['procs'] if time.time() - ACT['at'] < 120 else []        # a scan that stopped answering is not shown as if it were now
    v = m.view(procs, ents + mem, own_pids=[os.getpid()], own_name='Local-Brain', services=[str(x) for x in (CFG.get('activity_ignore') or []) if x],
               old_h=float(CFG.get('activity_old_h') or 0), pc=(socket.gethostname() or 'HUB').upper())
    with ACT['lock']: ACT.update(view=v, view_at=time.time())
    return v


def act_st_job(j):
    """an activity job as a Status job: the label is the kind, the detail the name, and "started by ..." is the step, so
    every view that draws jobs (old Neurons and the wall panel too) shows who started it without being changed"""
    step = ' · '.join(x for x in ('started by %s' % j['by'] if j.get('by') else '', '%d helper process%s' % (j['n'], '' if j['n'] == 1 else 'es') if j.get('n') else '') if x)
    pct = j.get('progress')
    try: pct = max(0, min(100, int(float(pct)))) if pct is not None else None
    except (TypeError, ValueError): pct = None
    start = float(j.get('started') or 0) or None
    d = st_job(j.get('label') or 'running', j.get('detail') or '', '', None, step, start, pct, False, st_eta(pct, time.time() - start) if pct is not None and start else None, None, 'activity')
    d.update(by=str(j.get('by') or '')[:40], reg=j.get('source') == 'registry')
    return d


def act_runner_lanes():
    """runner lanes that are not a PC's own lane (those show on their PC): the free lane, the hub's GPU lanes ..."""
    out = []
    try:
        with RUNNER_LOCK: lanes = [(k, dict(v)) for k, v in RUNNER_LANES.items() if v.get('busy') and not str(k).startswith('pc:')]
    except NameError: return out
    for k, v in lanes:
        out.append(st_job('runner task', v['busy'], '', None, 'lane %s, sent through Claude-Tasks' % k, v.get('since') or None, None, False, None, None, 'runner'))
    return out


def act_panel_jobs(have):
    """work inside the panel that the Status view did not draw (busy_jobs(): a backup, the night shift, Studio jobs ...)"""
    out = []
    try: mine = set(_act_mem_busy()); busy = [b for b in busy_jobs() if b not in mine]
    except Exception: return out
    chat = any(j.get('source') == 'chat' for j in have)
    for b in busy:
        if b.startswith(ACT_SHOWN) or (chat and 'chat answer' in b): continue
        d = st_job('Local-Brain', b, '', None, 'inside the panel', None, None, False, None, None, 'panel'); d['by'] = 'Local-Brain'
        out.append(d)
    return out


_st_hub_before_activity = st_hub
def st_hub():
    d = _st_hub_before_activity()
    try:
        have = d.get('jobs') or []
        have = have + [j for j in act_runner_lanes() if not any(x.get('source') == 'runner' and x.get('name') == j['name'] for x in have)]
        have = have + act_panel_jobs(have)
        v = act_view()
        queue_shown = any(j.get('source') == 'queue' for j in have)      # the queue's step row already says what its helpers do
        have = have + [act_st_job(j) for j in v['jobs'] if not (queue_shown and j['source'] == 'scan' and j.get('by') == 'the asset queue')]
        d.update(jobs=have, also=[str(x)[:140] for x in v['also'][:10]], services=[str(x)[:60] for x in v['services'][:24]])
    except Exception as e: plog('activity for the Status view: %r' % e)
    return d


_st_node_before_activity = st_node
def st_node(nid, live):
    d = _st_node_before_activity(nid, live)
    try:
        b = live.get('beat') or {}
        if d.get('online') and b.get('work') is not None:              # Neuron 2.16.0+; older ones send no 'work'
            # how long, by the Neuron's own count ('secs', taken when the heartbeat left): its clock may be minutes off the
            # hub's. An older 2.16 heartbeat has only 'since': then a start "in the future" counts as now.
            got = float(live.get('t') or 0) or time.time()
            d['jobs'] = (d.get('jobs') or []) + [act_st_job(dict(w, started=(got - w['secs']) if w.get('secs') is not None else min(float(w.get('since') or got), time.time())))
                                                 for w in b.get('work') or []]
            d.update(also=list(b.get('work_also') or []), services=list(b.get('work_services') or []))
    except Exception as e: plog('activity for the Status view (%s): %r' % (nid, e))
    return d


_node_clean_before_activity = node_clean
def node_clean(b):
    d = _node_clean_before_activity(b)
    try:
        if isinstance(d, dict) and isinstance(b, dict) and isinstance(b.get('work'), list):
            d['work'] = [{'label': _s(w.get('label'), 60), 'detail': _s(w.get('detail'), 90), 'by': _s(w.get('by'), 40), 'since': _act_num(w.get('since')),
                          'secs': (lambda v: max(0.0, v) if v is not None else None)(_act_num(w.get('secs'))),
                          'n': max(0, min(999, int(_act_num(w.get('n')) or 0))), 'source': 'registry' if w.get('source') == 'registry' else 'scan', 'progress': _act_num(w.get('progress'))}
                         for w in b['work'][:20] if isinstance(w, dict)]
            d['work_also'] = [_s(x, 140) for x in (b.get('work_also') or [])[:10]] if isinstance(b.get('work_also'), list) else []
            d['work_services'] = [_s(x, 60) for x in (b.get('work_services') or [])[:24]] if isinstance(b.get('work_services'), list) else []
    except Exception as e: plog('activity: heartbeat work: %s' % e)
    return d


# ---------------------------------------------------------------- the update gate
def act_gate_holds():
    """hub work the update gate waits for (94z ug_blockers adds these to the HOLDS, the kind of wait that never drains).

    The trade-off. A restart of the panel does not kill these: they are separate programs. So strictly an update could go in
    under them. But "nothing shows, so the hub is idle" is exactly how the owner got caught, and a good part of this work
    talks to the panel while it runs (a chat's script sending tasks through the runner, a checker asking the chat AI, a merge
    .bat): a restart in the middle fails their next call. Against that stands the owner's other goal: updates go in with no
    interruption, without him clearing the way. So the rule (review, Dec 8) is narrow. An update waits for:
      - REGISTERED work (activity.py / Activity.ps1 in Tools, or act_running inside the panel): somebody said "this is a job", and the entry
        ends by itself when its process does, so this wait always ends;
      - unregistered work the scan found that started less than update_wait_activity_max_h hours ago (2): fresh work,
        most likely a script somebody is watching right now.
    Never a reason to wait:
      - always-on programs, bare shell wait loops and open editors (they are not jobs);
      - watchers and monitors: popup_spy.py, anything named *watch* / *monitor* / *spy* / wait / sleep / poll. They run for
        hours and lose nothing in a restart; they are named on the "also" line (activity.py WATCHERS);
      - work started by the asset queue or the Glia / Blender workers never counts (claimed in files, it carries over);
      - the update's own scripts never count (Merge-*.bat, Merge-When-Idle, Rollback-Update, Restart-*): Merge-When-Idle.bat
        stays open at "press any key" after it queued its merge, and the gate must not wait for the thing that feeds it
        (a .bat window with nothing running under it is not a job at all: it is on the "also" line);
      - unregistered work older than update_wait_activity_max_h hours (2): a server or a long run a chat left behind.
        Long work that must not be disturbed registers itself (then it holds however old it is);
      - the owner can press "Don't wait for hub work" on the update strip for the update that is waiting, or switch the
        setting off (update gate, action set, update_wait_activity false).
    They are holds, not own jobs: the gate does not drain for them (no pause of new pictures for a wait that could be hours)."""
    if not CFG.get('update_wait_activity', True) or (DEMO and not ACT_TEST): return []
    out, nowt = [], time.time()
    max_s = float(CFG.get('update_wait_activity_max_h') or 2) * 3600
    for j in act_view()['jobs']:
        if str(j.get('id') or '').startswith('panel-'): continue        # in memory: already in busy_jobs()
        if j.get('source') == 'scan' and nowt - float(j.get('started') or nowt) > max_s: continue
        if j.get('source') == 'scan' and j.get('by') in ACT_SURVIVES: continue
        if j.get('source') == 'scan' and ACT_GATE_SKIP.search('%s %s' % (j.get('label'), j.get('detail'))): continue
        out.append('hub work: %s%s (%ssince %s)' % (j['label'], ': ' + j['detail'] if j.get('detail') else '', 'started by %s, ' % j['by'] if j.get('by') else '',
                                                    time.strftime('%H:%M', time.localtime(float(j.get('started') or nowt)))))
    return out


def act_state():
    v = act_view()
    return {'dir': ACT_DIR, 'scan': bool(CFG.get('activity_scan', True)), 'scan_at': time.strftime('%H:%M:%S', time.localtime(ACT['at'])) if ACT['at'] else '',
            'error': ACT['err'], 'scan_error': (ACT['state'] or {}).get('err') or '',
            'scan_retry_in_s': max(0, int((ACT['state'] or {}).get('retry_at', 0) - time.time())), 'powershell_runs': (ACT['state'] or {}).get('cim_n', 0), 'jobs': [dict(j, pids=None) for j in v['jobs']], 'also': v['also'],
            'services': v['services'], 'gate_waits_for': act_gate_holds(),
            'settings': {k: CFG.get(k) for k in ('activity_scan', 'activity_scan_s', 'activity_ignore', 'activity_old_h', 'update_wait_activity', 'update_wait_activity_max_h')}}


ext_route('GET', '/api/x/activity', lambda h, q: act_state())
