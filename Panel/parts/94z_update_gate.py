# 94z_update_gate.py - UPDATE GATE: updates go in without cutting off work on the cluster (Dec 7 2026, "update hub without
# disrupting cluster work" thread). Loads after every other part and before 95 (main), so it can also tell a restarted copy
# that every part loaded.
#
# The owner: "can we make it so we can push updates it wont effect testing". Before this, a merge needed a hand restart when the
# Callosum board looked idle, and "Restart Local-Brain" gave up waiting after 30 minutes and restarted anyway.
#
# What a restart of the panel cuts off (and what it does not):
#   - NOT cut off: the asset queue (Run-Queue.ps1), ComfyUI, the chat AI and the Neurons themselves are their own programs.
#     Pictures / shapes handed to Neurons are claimed in files (picture.claim), so a result that comes back after a restart
#     is still taken in.
#   - cut off: anything the panel runs inside itself (busy_jobs(): Studio, agents, night shift, runner lanes, AI Room, Glia
#     dispatch, Blender builds, chat answers ...), plus a few cluster jobs busy_jobs() did not list (added below: Neuron
#     pictures / shapes / 6-view paint the hub is waiting on, the P40 slot, a Neuron's model scoring, the power sweep, card
#     builds, file pushes to a PC, model downloads, concept / view / character / Unity jobs, the self-test).
#   - and every phone, kiosk, Brainstem and Neuron loses the hub for a few seconds (they reconnect by themselves).
#
# So an update now waits at a GATE until:
#   1. nothing inside the panel is mid-job (busy_jobs(), which now also counts the cluster jobs above),
#   2. no Claude chat or person holds anything live on the Callosum board (update_wait_board, default on): a hold means
#      someone is testing; Local-Brain's own lb-* posts are not holds of that kind (lb-queue keeps running across a restart),
#   3. the owner has not pressed "Hold updates" ("I'm testing", 1-12 h; update_hold_until).
#   4. (Dec 8) no hub work that nobody handed out is running: a chat's script, a scheduled task, a registered job
#      (update_wait_activity, default on; 89zzzzzza_activity.py act_gate_holds() says what counts and why).
# It never restarts "anyway" after a time limit (update_force_after_min, default 0 = never). "Restart now" is still there.
#
# While it waits only for Local-Brain's own jobs, it DRAINS (update_drain, default on): no NEW picture / shape / paint is handed
# to a Neuron card and the P40 slot takes nothing new, so the wait is as long as the jobs already running. Nothing fails, the
# jobs just start after the restart. A chat's hold or the owner's hold never drains (that wait could be hours).
#
# Then it restarts by HANDOFF: the new copy is started while this one keeps serving, loads every part, and says so
# (Logs\panel\handoff-<token>.ready, written at the end of this part); only then does this copy quit. If the new copy fails to
# load (an exception in any part, a missing name), this copy simply keeps running the old version and the page says why.
#
# Where updates come from (both installs, the owner's live copy and the public .exe release):
#   - files changed on disk (a git merge, a copied part): seen within ~45 s once the files stop changing and no git merge is
#     half done; applied at the gate when update_auto_apply is on (default), else shown as "update ready" with an Apply button;
#   - a queued git merge (Tools\Merge-When-Idle.bat <branch>, after its own smoke test): the merge itself runs AT the gate, so
#     the page, the ui\ scripts and the code all change together, then the handoff;
#   - the GitHub release updater (87_updates.py): it now downloads + checks + smoke-tests at once, but swaps the files only at the
#     gate (update_gate_wait), then restarts at once;
#   - the "Restart Local-Brain" button and the runner's restart: the same gate.
# Shown: a strip on the panel page (ui\x_update_gate.js), GET /api/x/update-gate, phone op 'ugate' (read only), the runner tool
# {"tool": "update_gate"} for Claude chats.
#
# Update gate 2 (Dec 7 2026, the owner: "yeah i want updates with no interuption to workflow"): the game chats hold PCs on the
# Callosum board and send builds / tests through the runner all day, so the gate above almost never opened. Now:
#   - only HUB work blocks an update: a chat's hold on another PC (am5:unity, msi:5060 ...) does not, because a hub restart
#     never touches work running on that PC. A hold on the hub's own parts (<hub>:*, <hub>:p40, <hub>:runner ...), a whole-
#     cluster hold (*, all, cluster:*) or panel-restart still waits (update_wait_board: 'hub' default, 'all' = old rule, 'off').
#   - runner jobs that only WAIT for a Neuron (node_run on another PC; not node_admin) carry over the handoff instead of blocking:
#     the old copy writes them, their unfetched signed commands and any results that came in to Logs\panel\handoff-carry.json
#     as it leaves; the new copy takes them back, keeps waiting for the result and writes the same answer to Claude-Tasks\out
#     (with "carried_over": true), never "cut off". Section 9 below.
#   - queue pictures / 3D shapes on Neurons, Blender builds and Glia parts that are already running on another PC survive too
#     (their claims and state are in files, the workers re-send results); only the hand-out moments still block.
import uuid as _ug_uuid, collections as _ug_col

CFG.setdefault('update_auto_apply', True)
CFG.setdefault('update_wait_board', 'hub')       # 'hub' (default; the old True), 'all' (every chat hold, the old rule), 'off'
CFG.setdefault('update_drain', True)
CFG.setdefault('update_force_after_min', 0)
CFG.setdefault('handoff_wait_s', 180)
UG_TEST = os.environ.get('LB_UG_TEST') == '1'      # Tools\tests\update_gate: runs the gate in --demo, fast, with a fake job file

UG = {'lock': threading.RLock(), 'pending': None, 'waiting_for': [], 'drain': False, 'state': 'idle', 'error': '', 'last': '',
      'log': _ug_col.deque(maxlen=40), 'seen_sig': None, 'seen_at': 0.0, 'base_sig': None, 'release_waiters': 0, 'busy_acting': False,
      'leaving': False}
UG_DONE_WORDS = ('done', 'ok', 'failed', 'error', 'lost', 'stopped', 'cancelled', 'canceled', 'kept', 'finished', 'skipped')


def ug_say(msg):
    UG['last'] = msg; UG['log'].append('%s  %s' % (time.strftime('%m-%d %H:%M:%S'), msg)); plog('update gate: %s' % msg)


# ---------------------------------------------------------------- 1. cluster jobs busy_jobs() did not list
def _ug_running(d):
    out = []
    for k, j in list((d or {}).items()):
        st = str((j or {}).get('status') or (j or {}).get('state') or '').lower()
        if st and not any(w in st for w in UG_DONE_WORDS): out.append(str(k))
    return out


def ug_cluster_busy():
    b = []
    g = globals()
    try:
        with PIC_LOCK:
            held = list(PIC_NODE.items()) + [(k[0], h) for k, h in PIC_CARD.items()]
        for nid, h in held:
            h = h or {}
            if h.get('tt'): continue                          # a chat model parked on a card (tag team) is not a job
            if ug_pic_survives(nid, h): continue              # gate 2: a queue picture / shape claimed in a file carries over
            kind = 'paint' if h.get('mv') else 'shape' if h.get('shape') else 'picture'
            b.append('a Neuron %s (%s on %s)' % (kind, h.get('name') or '?', h.get('node') or str(nid)[:8]))
    except NameError: pass
    try:
        for pc, t in list(TT['pcs'].items()):
            if str((t or {}).get('mode') or '') == 'switching': b.append('tag team switching %s' % pc)
    except NameError: pass
    try:
        with P40SLOT['lock']: j = P40SLOT.get('job')
        if j: b.append('the P40 slot drawing %s' % j.get('name'))
    except NameError: pass
    for name, label in (('NODE_SCORE', 'scoring models on %s'), ):
        for k, v in list((g.get(name) or {}).items()):
            if (v or {}).get('running'): b.append(label % ((v or {}).get('name') or k))
    for name, label in (('SWEEP', 'the power sweep'), ('CARDS', 'a card build'), ('SCORE', 'model scoring'), ('ST', 'the self-test')):
        if (g.get(name) or {}).get('running'): b.append(label)
    try:
        with XFER_LOCK: xs = [x for x in XFER.values() if str(x.get('state') or '') in ('uploading', 'sending', 'waiting', 'fetching')]
        for x in xs: b.append('a file push to %s (%s)' % (x.get('pc') or '?', x.get('name') or '?'))
    except NameError: pass
    try:
        with BH['lock']: bj = [j for j in BH['jobs'].values() if j.get('state') != 'building']      # gate 2: 'building' is in jobs.json
        for j in bj: b.append('a Blender build being handed to %s (%s)' % (j.get('pc') or '?', j.get('name') or '?'))
    except (NameError, KeyError): pass
    for name, label in (('DOWNLOADS', 'downloading %s'), ('CONCEPT_JOBS', 'concept art for %s'), ('VIEW_JOBS', 'views for %s'),
                        ('CHAR_JOBS', 'the character %s'), ('UNITY_JOBS', 'the Unity check of %s')):
        for k in _ug_running(g.get(name)): b.append(label % k)
    if UG_TEST and os.path.isfile(J(ROOT, 'ug-test-busy.txt')): b.append('a test job')
    return b


ext_busy_check(ug_cluster_busy)          # the old "Restart Local-Brain" button waits for these too now


UG_PLAIN_PIC_KEYS = {'job', 'name', 'node', 'at', 'shape', 'card'}


def ug_pic_plain(h):
    """a queue picture / 3D shape hold (70_nodes hand-out), not a paint, edit, Studio, power test or chat-model hold"""
    h = h or {}
    return bool(h.get('job')) and set(h) <= UG_PLAIN_PIC_KEYS and not str(h.get('job')).startswith('make-')


def ug_pic_survives(nid, h):
    """gate 2: a queue picture / shape on a Neuron survives a handoff: its claim is a file (Queue\\State\\<name>\\picture.claim
    or shape.claim, checked by pic_receive / shape_receive), the hold and an unfetched draw command go over in the carry file,
    and the Neuron retries its upload (4 tries, ~50 s). Only once the claim names this job (it does right after the hand-out)."""
    if not ug_pic_plain(h): return False
    try: c = (shape_claim_read if h.get('shape') else pic_claim_read)(J(QUEUE, 'State', str(h.get('name') or '')))
    except Exception: return False
    return isinstance(c, dict) and c.get('by') == 'node' and c.get('nid') == nid and c.get('job') == h.get('job')


try:                                     # gate 2: Glia parts RUNNING on other PCs are in glia-state.json and the worker re-sends
    def _ug_glia_busy():                 # its result (10 tries): only a part being handed out (a node_run in flight) blocks
        with GL['lock']: r = sum(1 for p in GL['parts'].values() if p.get('state') == 'sending')
        return ['Glia handing %d part%s to other PCs' % (r, '' if r == 1 else 's')] if r else []
    EXT['busy'][:] = [_ug_glia_busy if getattr(f, '__name__', '') == '_glia_busy' else f for f in EXT['busy']]
except NameError: pass


# ---------------------------------------------------------------- 2. holds: the Callosum board and the owner's own
def ug_board_mode():
    """update_wait_board: 'hub' (default, and the old True), 'all' (the gate-1 rule: every chat hold), 'off'"""
    v = CFG.get('update_wait_board', 'hub')
    if v is True: return 'hub'
    if v is False or v is None: return 'off'
    v = str(v).strip().lower()
    return v if v in ('hub', 'all', 'off') else 'hub'


UG_WHOLE_CLUSTER = ('*', 'all', 'all:*', 'cluster', 'cluster:*', 'panel-restart')
# the board names of the hub (Fable S2): this PC's own name (cb_pc), 'hub', and the name Local-Brain's own posts use for the
# hub's parts (89zzzz_callosum: dell:p40, dell:runner ...; the convention in the cluster-check skill). Bare hub part names
# (p40, comfyui, queue, runner, llama, panel) count as the hub too.
UG_HUB_ALIASES = ('hub', 'dell', 'local-brain')
UG_HUB_PARTS = ('p40', 'comfyui', 'queue', 'runner', 'llama', 'panel')


def ug_hub_board_name():
    """this PC's name on the board (site.json cluster.callosum_names, else the PC name without desktop-)"""
    try: return str(cb_pc(socket.gethostname() or '')).lower()
    except NameError: return 'hub'


def ug_hold_on_hub(h, hub=None):
    h = str(h or '').strip().lower()
    if h in UG_WHOLE_CLUSTER or h in UG_HUB_PARTS: return True
    return h.split(':')[0] in ((hub or ug_hub_board_name(),) + UG_HUB_ALIASES)


def ug_board_holds():
    """live holds on the board by a chat or a person (not Local-Brain's own lb-* posts). Gate 2: in mode 'hub' only holds on
    the hub's own parts (or the whole cluster) count; work held on another PC keeps running through a hub restart."""
    mode = ug_board_mode()
    if mode == 'off': return []
    try:
        if not CBM: return []
        rows = cb_board(fresh=True)
    except NameError: return []
    hub, out = ug_hub_board_name(), []
    for e in rows:
        if e.get('status') == 'live' and not e.get('panel_job') and e.get('holds'):
            hs = [str(h) for h in e['holds'] if mode == 'all' or ug_hold_on_hub(h, hub)]
            if hs: out.append('%s holds %s on the board%s' % (e.get('chat') or '?', ', '.join(hs[:3]),
                                                               ' (%s)' % str(e.get('doing'))[:60] if e.get('doing') else ''))
    return out


def ug_hold_left():
    try: until = float(CFG.get('update_hold_until') or 0)
    except (TypeError, ValueError): until = 0
    return until if until > time.time() else 0


def ug_blockers():
    """(own_jobs, holds): what an update waits for now. holds = chats' board holds + the owner's hold (never drained)"""
    holds = []
    h = ug_hold_left()
    if h: holds.append('you are testing (updates held until %s)' % time.strftime('%H:%M', time.localtime(h)))
    holds += ug_board_holds()
    try:                                                   # Dec 8 (89zzzzzza_activity.py): hub work nobody handed out - a chat's script, a
        p = UG.get('pending')                              # scheduled task, a registered job. Holds, so the gate never drains for them.
        if not (p and UG.get('skip_work') == p.get('since')): holds += act_gate_holds()
        UG['act_err'] = ''
    except NameError: pass
    except Exception as e:                                 # this runs every 5 s: a fault in the activity view must not stop the gate
        if UG.get('act_err') != repr(e)[:200]: UG['act_err'] = repr(e)[:200]; plog('update gate: hub work could not be listed (not waiting for it): %s' % UG['act_err'])
    try: own = ug_gate_busy()
    except Exception as e: own = ['(busy check failed: %s)' % str(e)[:80]]
    return own, holds


# ---------------------------------------------------------------- 3. drain: no new Neuron / P40 hand-outs while an update waits
def ug_draining():
    return bool(UG['drain'])


_ug_pic_hold_before = pic_hold
def pic_hold(nid, rec):
    if ug_draining() and not ug_pic_plain(rec): return False         # gate 2: queue pictures / shapes carry over, they go on
    return _ug_pic_hold_before(nid, rec)


try:
    _ug_card_hold_before = card_hold
    def card_hold(nid, n, rec):
        if ug_draining() and not ug_pic_plain(rec): return False
        return _ug_card_hold_before(nid, n, rec)
except NameError: pass


try:
    _ug_p40_slot_why_before = p40_slot_why
    def p40_slot_why():
        if ug_draining(): return 'an update is waiting to go in (no new picture until it has)'
        return _ug_p40_slot_why_before()
except NameError: pass


# ---------------------------------------------------------------- 4. what is on disk vs what this copy loaded
def ug_code_files():
    fs = [J(HERE, 'panel.py'), J(HERE, 'lb_extras.py')]
    pd = J(HERE, 'parts')
    fs += [J(pd, f) for f in (os.listdir(pd) if os.path.isdir(pd) else []) if f.endswith('.py')]
    pl = J(HERE, 'plugins')
    for pid in (os.listdir(pl) if os.path.isdir(pl) else []):
        fs.append(J(pl, pid, 'plugin.json'))
        d = J(pl, pid, 'parts')
        fs += [J(d, f) for f in (os.listdir(d) if os.path.isdir(d) else []) if f.endswith('.py')]
    return fs


def ug_sig():
    out = []
    for p in ug_code_files():
        try: s = os.stat(p); out.append((os.path.relpath(p, HERE), s.st_mtime_ns, s.st_size))
        except OSError: pass
    return tuple(sorted(out))


def ug_git_busy():
    """a git merge / rebase / checkout half done in the install folder: wait until it is finished"""
    g = J(ROOT, '.git')
    if not os.path.isdir(g): return ''
    for f, what in (('MERGE_HEAD', 'a git merge'), ('rebase-merge', 'a git rebase'), ('rebase-apply', 'a git rebase'), ('index.lock', 'git'),
                    ('CHERRY_PICK_HEAD', 'a git cherry-pick')):
        if os.path.exists(J(g, f)): return what
    return ''


def ug_changed_files():
    if UG['base_sig'] is None: return []
    a, b = dict((x[0], x[1:]) for x in UG['base_sig']), dict((x[0], x[1:]) for x in ug_sig())
    return sorted(k for k in set(a) | set(b) if a.get(k) != b.get(k))


UG['base_sig'] = ug_sig()               # what this copy is about to run (taken as it loads)


# ---------------------------------------------------------------- 5. the handoff restart
def ug_compile_errors():
    bad = []
    for p in ug_code_files():
        if not p.endswith('.py') or not os.path.isfile(p): continue
        try:
            with open(p, encoding='utf-8') as fh: compile(fh.read(), p, 'exec')
        except (SyntaxError, ValueError, UnicodeDecodeError, OSError) as e: bad.append('%s (%s)' % (os.path.relpath(p, HERE), str(e)[:120]))
    return bad


def _ug_strip_args(argv):
    out, skip = [], False
    for a in argv:
        if skip: skip = False; continue
        if a in ('--handoff', '--old-pid'): skip = True; continue
        if a == '--restarted': continue
        out.append(a)
    return out


def ug_acting_enter():
    """gate 2 (Antigravity blocker): one handoff / merge at a time. Two at once (a double click on Restart now, Restart now as the
    gate opens, a runner restart during an update) started two new copies: the second found no carry file and cut the carried
    jobs off. Returns 'own' (this thread holds it now), 'nested' (it already did) or None (another thread is busy)."""
    me = threading.get_ident()
    with UG['lock']:
        cur = UG['busy_acting']
        if cur and cur != me: return None
        if cur == me: return 'nested'
        UG['busy_acting'] = me
        return 'own'


def ug_acting_exit(how):
    if how == 'own':
        with UG['lock']: UG['busy_acting'] = False


def ug_handoff(why='an update'):
    """start the new copy, wait until it has loaded every part, then quit. Returns only if the new copy failed (old one stays)."""
    if DEMO and not UG_TEST: return 'Demo: would restart.'
    how = ug_acting_enter()
    if how is None:
        ug_say('%s: a restart is already going in; not started twice' % why)
        return 'A restart is already going in.'
    try: return _ug_handoff_run(why)
    finally: ug_acting_exit(how)           # a handoff that worked never gets here (os._exit)


def _ug_handoff_run(why):
    bad = ug_compile_errors()
    if bad:
        UG['error'] = 'Not restarted: %s does not compile. Local-Brain keeps running as it is.' % bad[0]
        UG['base_sig'] = ug_sig()       # not again until the files change again
        UG['state'] = 'idle'            # gate 2 (Fable B1): never left in 'merging', which pauses the runner
        ug_say('RESTART REFUSED, these do not compile: %s' % '; '.join(bad)); return UG['error']
    tok = _ug_uuid.uuid4().hex[:12]
    os.makedirs(PLOGS, exist_ok=True)
    ready, lg = J(PLOGS, 'handoff-%s.ready' % tok), J(PLOGS, 'handoff-%s.log' % tok)
    exe = sys.executable
    if exe.lower().endswith('python.exe') and os.path.isfile(exe[:-10] + 'pythonw.exe'): exe = exe[:-10] + 'pythonw.exe'
    args = [exe, J(HERE, 'panel.py'), '--restarted', '--handoff', tok, '--old-pid', str(os.getpid())] + _ug_strip_args(sys.argv[1:])
    out = open(lg, 'w', encoding='utf-8')
    kw = dict(cwd=HERE, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, close_fds=True)
    UG['state'] = 'handing over'; ug_say('handing over to a fresh copy (%s)' % why)
    try:
        if WIN:
            try: proc = subprocess.Popen(args, creationflags=0x00000008 | 0x00000200 | 0x01000000, **kw)   # detached, own group, out of any job
            except OSError: proc = subprocess.Popen(args, creationflags=0x00000008 | 0x00000200, **kw)
        else: proc = subprocess.Popen(args, start_new_session=True, **kw)
    except OSError as e:
        out.close(); UG['state'] = 'idle'; UG['error'] = 'Could not start the new copy: %s. Local-Brain keeps running as it is.' % e
        ug_say(UG['error']); return UG['error']
    t0, limit = time.time(), max(30, int(CFG.get('handoff_wait_s') or 180))
    while time.time() - t0 < limit:
        if os.path.isfile(ready):
            ug_say('the new copy loaded every part in %.1f s; this copy quits now' % (time.time() - t0))
            try: ug_carry_leave(tok)                  # gate 2: runner jobs waiting on Neurons go over to the new copy
            except Exception as e:
                try: plog('handoff: the carry file could not be written (%r); carried jobs will show as cut off' % e)
                except Exception: pass
            try: plog('restarting the panel (handoff %s)' % tok)
            except Exception: pass
            os._exit(0)
        if proc.poll() is not None: break
        time.sleep(0.25)
    else:
        try: proc.kill()
        except OSError: pass
    out.close()
    try:
        with open(lg, encoding='utf-8', errors='replace') as f: tail = f.read()[-1500:]
    except OSError: tail = ''
    UG['state'] = 'idle'
    UG['error'] = ('The new version did not load%s, so Local-Brain kept running the version it had. Its last lines:\n%s' %
                   ('' if proc.returncode is not None else ' within %d s' % limit, tail.strip() or '(nothing; see Logs\\panel\\panel.log)'))
    UG['base_sig'] = ug_sig()           # do not try the same broken files again; the next change on disk is a new update
    ug_say('HANDOFF FAILED, still on the running version (see %s)' % lg)
    return UG['error']


def restart_self(delay=1.0):
    """every restart goes through the handoff now (60_swaps_runner_plans.restart_self quit first and hoped the new copy came up)"""
    if UG['busy_acting']: return 'A restart is already going in. The window reconnects by itself.'
    threading.Thread(target=ug_handoff, args=('a restart',), daemon=True).start()
    return 'Restarting Local-Brain. The window reconnects by itself in about 10 seconds.'


# ---------------------------------------------------------------- 6. the gate
def ug_request(kind, what, branch=''):
    with UG['lock']:
        p = UG['pending']
        if p and p['kind'] in ('merge', 'release') and kind != p['kind']:
            return '%s is already waiting and restarts Local-Brain too.' % p['what']
        if p and kind == 'merge' and p['kind'] == 'merge' and p['branch'] != branch:
            raise RuntimeError('A merge of %s is already waiting. Cancel it first.' % p['branch'])
        UG['pending'] = {'kind': kind, 'what': what, 'branch': branch, 'since': time.time(), 'at': time.strftime('%H:%M')}
        UG['error'] = ''
    ug_pending_save()
    own, holds = ug_blockers()
    if not own and not holds: return '%s: going in now.' % what
    return '%s: waits for %s.' % (what, ', '.join((holds + own)[:4]))


def restart_when_idle(max_wait=None):
    """the old button and the runner's restart: through the gate (never "anyway" after 30 min, unless update_force_after_min).
    Gate 2 (Fable re-check R1): the release updater (87_updates) calls this right after it swapped the files. The gate was
    already open before the swap and the runner is paused while it swaps, so this restart waits for nothing but the hub's own
    jobs (no board hold, no owner hold): a long wait here would let Rollback-Update.ps1 kill the panel at 45 min and put the
    old files back."""
    if UG['state'] == 'release swapping':
        with UG['lock']:
            UG['pending'] = {'kind': 'release-restart', 'what': 'Restart after the release update', 'branch': '', 'since': time.time(),
                             'at': time.strftime('%H:%M')}
            UG['error'] = ''
        ug_say('the release files are in; restarting as soon as no hub job runs (holds are not waited for again)')
        return 'Restart after the release update: going in as soon as no hub job runs.'
    return ug_request('restart', 'Restart Local-Brain')


def ug_git(*a, timeout=120):
    return subprocess.run(['git', '-C', ROOT] + list(a), capture_output=True, text=True, timeout=timeout, creationflags=NOWIN)


def ug_merge(branch):
    """run the queued merge (we are at the gate: nothing is running). True when the files changed and a restart is wanted."""
    if ug_git_busy(): raise RuntimeError('%s is already half done in %s; finish or abort it first' % (ug_git_busy(), ROOT))
    st = ug_git('status', '--porcelain', '--untracked-files=no')
    if st.returncode != 0: raise RuntimeError('git status failed: %s' % (st.stderr or st.stdout)[-300:])
    before = ug_git('rev-parse', 'HEAD').stdout.strip()
    r = ug_git('merge', '--no-edit', branch, timeout=300)
    if r.returncode != 0:
        ug_git('merge', '--abort')
        raise RuntimeError('git merge %s stopped (nothing changed): %s' % (branch, (r.stdout + r.stderr)[-400:]))
    after = ug_git('rev-parse', 'HEAD').stdout.strip()
    ug_say('merged %s (%s -> %s)' % (branch, before[:8], after[:8]))
    return before != after


def ug_act(p):
    """the gate is open: do what was waiting"""
    kind = p['kind']
    if kind != 'merge': ug_pending_save(None)            # round 1: it goes in now, so it is no longer waiting (a merge writes its own mark)
    if kind == 'release':
        UG['state'] = 'release swapping'; return          # the release updater's own thread carries on (update_gate_wait returns)
    how = ug_acting_enter()
    if how is None:                                       # another handoff is going in: this one waits its turn
        with UG['lock']:
            if not UG['pending']: UG['pending'] = p
        ug_say('%s: another restart is going in first' % p['what']); return
    try: _ug_act_run(p, kind)
    finally: ug_acting_exit(how)


def _ug_act_run(p, kind):
    if kind == 'merge':
        UG['state'] = 'merging'
        ug_pending_save(dict(p, phase='merging'))          # k8s round 1: a crash in the next seconds is shown as "cut off", never guessed at
        try:
            if not ug_merge(p['branch']):
                ug_pending_save(None); ug_say('%s had nothing new; no restart needed' % p['branch']); UG['state'] = 'idle'; return
        except Exception as e:
            ug_pending_save(None); UG['error'] = str(e)[:600]; ug_say('merge refused: %s' % UG['error']); UG['state'] = 'idle'; return
        ug_pending_save(None)                               # merged: what is left is the handoff, and a crash there just runs the new code
    try: ug_handoff(p['what'])          # returns only when it did NOT hand over (a handoff that worked exits this process)
    finally:
        if UG['state'] in ('merging', 'handing over'): UG['state'] = 'idle'


def ug_tick():
    if UG['state'] == 'release swapping' and not (globals().get('UPDATE') or {}).get('busy'):
        UG['state'] = 'idle'; ug_say('the release update stopped before it swapped; back to idle (see Updates on the About page)')
    # files changed on disk -> an update (once they have been still for one pass and no git operation is half done)
    sig = ug_sig()
    if sig != UG['base_sig']:
        if sig != UG['seen_sig']: UG['seen_sig'], UG['seen_at'] = sig, time.time()
        elif time.time() - UG['seen_at'] >= (2 if UG_TEST else 30) and not ug_git_busy():
            with UG['lock']:
                if not UG['pending'] and UG['state'] == 'idle':
                    ch = ug_changed_files()
                    UG['pending'] = {'kind': 'disk', 'what': 'New code on disk (%d file%s: %s)' % (len(ch), '' if len(ch) == 1 else 's', ', '.join(ch[:4])),
                                     'branch': '', 'since': time.time(), 'at': time.strftime('%H:%M'), 'auto': bool(CFG.get('update_auto_apply', True))}
                    ug_say(UG['pending']['what'] + ('; goes in when nothing is running' if UG['pending']['auto'] else '; waiting for Apply'))
    with UG['lock']: p = UG['pending']
    if not p:
        UG['drain'] = False; UG['waiting_for'] = []
        if UG['state'] == 'waiting': UG['state'] = 'idle'
        return
    if p['kind'] == 'disk' and not p.get('auto'):
        UG['drain'] = False; UG['waiting_for'] = []; UG['state'] = 'ready'; return
    own, holds = ug_blockers()
    if p['kind'] == 'release-restart': holds = []          # R1: the holds were waited for before the swap
    force_min = float(CFG.get('update_force_after_min') or 0)
    if (own or holds) and force_min > 0 and time.time() - p['since'] >= force_min * 60 and not ug_hold_left():
        ug_say('waited %d min, going in anyway (update_force_after_min): %s' % (force_min, ', '.join((holds + own)[:4])))
        own, holds = [], []
    if own or holds:
        UG['waiting_for'] = holds + own
        UG['drain'] = bool(CFG.get('update_drain', True)) and not holds
        UG['state'] = 'waiting'
        try: RESTART_WAIT.update(since=p['since'], **{'for': ', '.join(UG['waiting_for'])})     # the old status line still reads this
        except NameError: pass
        return
    with UG['lock']:
        if UG['pending'] is not p: return
        UG['pending'] = None
    UG['waiting_for'] = []
    try: RESTART_WAIT.update(since=0, **{'for': ''})
    except NameError: pass
    ug_say('nothing running: %s goes in' % p['what'])
    if p['kind'] == 'release': UG['release_go'] = p['since']      # keeps drain on until the updater has swapped and restarted
    else: UG['drain'] = False
    ug_act(p)


def ug_loop():
    time.sleep(1 if UG_TEST else 20)
    while True:
        try: ug_tick()
        except Exception as e: UG['error'] = 'gate: %s' % str(e)[:300]; plog('update gate tick: %r' % e)
        try: ug_pending_save()
        except Exception as e: plog('update gate: the to-do file could not be saved: %r' % e)
        time.sleep(0.5 if UG_TEST else 5)


ext_background(ug_loop)
if DEMO and UG_TEST: threading.Thread(target=ug_loop, daemon=True).start()     # --demo starts no background loops of its own


def update_gate_wait(what, poll=5):
    """called by the release updater (87_updates.py) BEFORE it swaps any file: blocks until the gate is open.
    Raises RuntimeError when the owner cancels it at the gate (nothing has been changed then)."""
    if DEMO and not UG_TEST: return
    while True:                                   # a queued merge goes first (it restarts Local-Brain; the updater tries again next day)
        with UG['lock']:
            p = UG['pending']
            if not p or p['kind'] in ('disk', 'restart'):
                t = time.time()
                UG['pending'] = {'kind': 'release', 'what': what, 'branch': '', 'since': t, 'at': time.strftime('%H:%M')}
                break
        time.sleep(poll)
    while UG.get('release_go') != t:
        with UG['lock']:
            p = UG['pending']
            if (not p or p.get('since') != t) and UG.get('release_go') != t: raise RuntimeError('the update was cancelled at the gate')
        try: UPDATE['busy'] = 'waiting to install: %s' % (', '.join(UG['waiting_for'][:3]) or 'checking')
        except NameError: pass
        time.sleep(poll)


# ---------------------------------------------------------------- 6b. crash-proof to-do list (k8s ideas round 1, Dec 8 2026)
# The Dell bluescreened on Dec 8 and the merge that was queued at the gate was simply gone: UG['pending'] lived in memory only.
# Now the gate's waiting item is also in Logs\panel\gate-pending.json (temp file + rename, refreshed every ~60 s while it waits
# so the file says when Local-Brain was last alive) and the file goes when nothing waits. As this part loads:
#   - a queued merge is queued again: "Merge X (picked up again after a crash at 14:02)";
#   - a merge that was MID-WAY (the 'merging' mark, written just before git merge runs) is NOT guessed at: a red line "the merge
#     of X was cut off, press Check". Check looks at git: still half done = says so; else says whether X is in or not;
#   - a waiting restart / disk update / release restart: the restart since has done it (one log line); a waiting release update:
#     it was cut off before it changed a file and the updater tries again on its next check.
UG_PENDING_FILE = J(PLOGS, 'gate-pending.json')
UG_PENDING_KEYS = ('kind', 'what', 'branch', 'since', 'at', 'auto', 'picked_up', 'phase')
_UG_SAVED = {'text': None, 'at': 0.0, 'lock': threading.RLock(), 'merging': False}


def _ug_write_atomic(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = '%s.%d-%d.tmp' % (path, os.getpid(), threading.get_ident())
    with open(tmp, 'w', encoding='utf-8') as f:
        f.write(json.dumps(data, indent=1)); f.flush()
        try: os.fsync(f.fileno())
        except OSError: pass
    os.replace(tmp, path)


def ug_pending_save(rec=Ellipsis):
    """rec: Ellipsis = what UG['pending'] is now (skipped while a merge runs: its 'merging' mark stays); None = nothing waits;
    a dict = exactly that (the 'merging' mark). A cut-off merge waiting for Check is always kept in the file."""
    with _UG_SAVED['lock']:                                # review: the state check and the read under the same lock as the write
        if rec is Ellipsis:
            if UG['state'] == 'merging' or _UG_SAVED.get('merging'): return
            with UG['lock']: rec = UG['pending']
        elif isinstance(rec, dict) and rec.get('phase') == 'merging': _UG_SAVED['merging'] = True
        else: _UG_SAVED['merging'] = False
        rec = {k: rec.get(k) for k in UG_PENDING_KEYS if k in rec} if isinstance(rec, dict) else None
        cut = UG.get('cutoff') if isinstance(UG.get('cutoff'), dict) else None
        if not rec and not cut:
            if _UG_SAVED['text'] != '' or os.path.exists(UG_PENDING_FILE):
                try: os.remove(UG_PENDING_FILE)
                except FileNotFoundError: pass
                _UG_SAVED.update(text='', at=time.time())
            return
        text = json.dumps({'pending': rec, 'cutoff': cut}, sort_keys=True)
        if text == _UG_SAVED['text'] and time.time() - _UG_SAVED['at'] < 60: return
        _ug_write_atomic(UG_PENDING_FILE, {'pending': rec, 'cutoff': cut, 'alive': time.time(), 'pid': os.getpid(),
                                           'alive_at': time.strftime('%Y-%m-%d %H:%M:%S')})
        _UG_SAVED.update(text=text, at=time.time())


def ug_pending_restore():
    """as this part loads: take back what the copy before this one left waiting (see the note above)"""
    d = load_json(UG_PENDING_FILE, None)
    if not isinstance(d, dict) or d.get('pid') == os.getpid(): return
    how = 'a restart' if re.match(r'^[0-9a-f]{12}$', _ug_argv('--handoff') or '') else 'a crash'
    try: t = time.strftime('%H:%M', time.localtime(float(d.get('alive') or 0) or os.path.getmtime(UG_PENDING_FILE)))
    except (TypeError, ValueError, OSError): t = '?'
    p = d.get('pending') if isinstance(d.get('pending'), dict) else None
    cut = d.get('cutoff') if isinstance(d.get('cutoff'), dict) else None
    if p and p.get('phase') == 'merging':
        cut, p = dict(p, stopped=t, how=how), None
    if cut:
        UG['cutoff'] = cut
        UG['error'] = ('The merge of %s was cut off: Local-Brain stopped at %s while it ran (%s). Nothing was guessed or tried again. '
                       'Press Check: it looks at git and says what to do.' % (cut.get('branch') or '?', cut.get('stopped') or t, cut.get('how') or how))
        ug_say('MERGE CUT OFF: %s (stopped at %s)' % (cut.get('branch') or '?', cut.get('stopped') or t))
    if p:
        k, br = p.get('kind'), str(p.get('branch') or '')
        if k == 'merge' and re.match(r'^[A-Za-z0-9][A-Za-z0-9._/\-]{0,100}$', br) and '..' not in br:
            note = 'picked up again after %s at %s' % (how, t)
            with UG['lock']:
                if not UG['pending']:
                    UG['pending'] = {'kind': 'merge', 'what': 'Merge %s (%s)' % (br, note), 'branch': br, 'since': time.time(),
                                     'at': time.strftime('%H:%M'), 'picked_up': note}
            ug_say('Merge %s: %s' % (br, note))
        elif k == 'release':
            ug_say('%s was cut off at %s before it changed any file; the updater tries again on its next check' % (p.get('what') or 'the release update', t))
        else:
            ug_say('%s was waiting when Local-Brain stopped at %s; the restart since has done it' % (p.get('what') or 'an update', t))
    try: ug_pending_save()
    except Exception as e: plog('update gate: the to-do file could not be rewritten: %r' % e)


def ug_check_cutoff():
    """the Check button on a cut-off merge"""
    cut = UG.get('cutoff') or {}
    gb = ug_git_busy()
    if gb: return '%s is still half done in %s. Finish it, or run "git merge --abort" there, then press Check again.' % (gb.capitalize(), ROOT)
    msg = 'Git has no half-done merge.'
    br = str(cut.get('branch') or '')
    if br and os.path.isdir(J(ROOT, '.git')):
        if ug_git('rev-parse', '--verify', '--quiet', br + '^{commit}').returncode != 0: msg += ' There is no branch called %s any more.' % br
        elif ug_git('merge-base', '--is-ancestor', br, 'HEAD').returncode == 0: msg += ' %s is in: nothing more to do.' % br
        else: msg += ' %s is NOT in: queue it again (Merge-When-Idle.bat %s).' % (br, br)
    UG['cutoff'] = None; UG['error'] = ''
    ug_say('cut-off merge checked: %s' % msg)
    ug_pending_save()
    return msg


# ---------------------------------------------------------------- 7. page, phone, runner
def ug_state():
    own, holds = (UG['waiting_for'], []) if UG['pending'] else ([], [])
    p = UG['pending']
    hl = ug_hold_left()
    return {'pid': os.getpid(), 'version': globals().get('LB_VERSION', ''), 'state': UG['state'] if p or UG['state'] in ('handing over', 'merging', 'release swapping') else 'idle',
            'pending': {k: p.get(k) for k in ('kind', 'what', 'branch', 'at', 'auto')} if p else None,
            'waiting_for': list(UG['waiting_for']), 'drain': bool(UG['drain']),
            'mins': round((time.time() - p['since']) / 60, 1) if p else 0,
            'hold_until': time.strftime('%H:%M', time.localtime(hl)) if hl else '',
            'changed': ug_changed_files()[:20], 'git_busy': ug_git_busy(), 'error': UG['error'], 'last': UG['last'], 'log': list(UG['log'])[-12:],
            'settings': dict({k: CFG.get(k) for k in ('update_auto_apply', 'update_drain', 'update_force_after_min', 'update_wait_activity', 'update_wait_activity_max_h')},
                             update_wait_board=ug_board_mode()),
            'hub': ug_hub_board_name(), 'carried': ug_carry_list(), 'cutoff': bool(UG.get('cutoff')),
            'picked_up': (p or {}).get('picked_up') or ''}


def ug_api(h, b):
    r = _ug_api(h, b)
    try: ug_pending_save()                            # round 1: the file follows every button at once (not only the 5 s loop)
    except Exception as e: plog('update gate: the to-do file could not be saved: %r' % e)
    return r


def _ug_api(h, b):
    a = str((b or {}).get('action') or '')
    if a == 'check':
        msg = ug_check_cutoff(); return dict(ug_state(), message=msg)
    if a == 'apply':          # "Apply" on a disk update that waits for the owner, or "update now when idle"
        with UG['lock']:
            if UG['pending'] and UG['pending']['kind'] == 'disk': UG['pending']['auto'] = True; msg = 'Goes in when nothing is running.'
            else: msg = ug_request('restart', 'Restart (apply)')
        return dict(ug_state(), message=msg)
    if a == 'merge':
        br = str(b.get('branch') or '').strip()
        if not re.match(r'^[A-Za-z0-9][A-Za-z0-9._/\-]{0,100}$', br) or '..' in br: raise RuntimeError('That is not a branch name.')
        if not os.path.isdir(J(ROOT, '.git')): raise RuntimeError('This install is not a git copy; use Updates on the About page instead.')
        if ug_git('rev-parse', '--verify', '--quiet', br + '^{commit}').returncode != 0: raise RuntimeError('No branch called %s.' % br)
        return dict(ug_state(), message=ug_request('merge', 'Merge %s' % br, br))
    if a == 'now':            # "Restart now": skip the wait (still a handoff, so a broken update leaves the old copy running)
        with UG['lock']:
            if UG['busy_acting'] or UG['state'] in ('handing over', 'merging'):
                return dict(ug_state(), message='A restart is already going in.')
            p, UG['pending'] = UG['pending'], None
        UG['drain'] = False
        if p and p['kind'] == 'release':
            UG['release_go'] = p['since']; return dict(ug_state(), message='Installing now.')
        if p: ug_say('%s: going in now (asked)' % p['what']); threading.Thread(target=ug_act, args=(p,), daemon=True).start()
        else: threading.Thread(target=ug_handoff, args=('Restart now',), daemon=True).start()
        return dict(ug_state(), message='Going in now.')
    if a == 'cancel':
        with UG['lock']: p, UG['pending'] = UG['pending'], None
        UG['drain'] = False; UG['waiting_for'] = []
        try: RESTART_WAIT.update(since=0, **{'for': ''})
        except NameError: pass
        if p and p['kind'] == 'disk': UG['base_sig'] = ug_sig()      # not again until the files change again
        if p: ug_say('%s: cancelled' % p['what'])
        return dict(ug_state(), message='Cancelled.' if p else 'Nothing was waiting.')
    if a == 'hold':
        hrs = max(0.25, min(12.0, float(b.get('hours') or 2)))
        CFG['update_hold_until'] = time.time() + hrs * 3600; save_json(CFG_FILE, CFG)
        ug_say('updates held for %g h (owner testing)' % hrs)
        return dict(ug_state(), message='Updates held until %s.' % time.strftime('%H:%M', time.localtime(CFG['update_hold_until'])))
    if a == 'skipwork':                               # Dec 8: "Don't wait for hub work" - for the update that is waiting now only
        with UG['lock']: p = UG['pending']
        if not p: return dict(ug_state(), message='Nothing is waiting.')
        UG['skip_work'] = p.get('since'); ug_say('%s: not waiting for hub work (owner)' % p['what'])
        return dict(ug_state(), message='This update no longer waits for hub work.')
    if a == 'unhold':
        CFG['update_hold_until'] = 0; save_json(CFG_FILE, CFG); ug_say('hold lifted')
        return dict(ug_state(), message='Hold lifted.')
    if a == 'set':
        for k in ('update_auto_apply', 'update_drain', 'update_wait_activity'):
            if k in b: CFG[k] = bool(b[k])
        if 'update_wait_activity_max_h' in b: CFG['update_wait_activity_max_h'] = max(0.25, min(168.0, float(b['update_wait_activity_max_h'] or 2)))
        if 'update_wait_board' in b:                  # gate 2: 'hub' / 'all' / 'off' (true = 'hub', false = 'off')
            v = b['update_wait_board']
            v = 'hub' if v is True else 'off' if v is False else str(v or '').strip().lower()
            if v not in ('hub', 'all', 'off'): raise RuntimeError('update_wait_board is hub, all or off.')
            CFG['update_wait_board'] = v
        if 'update_force_after_min' in b: CFG['update_force_after_min'] = max(0, int(b['update_force_after_min'] or 0))
        save_json(CFG_FILE, CFG); return dict(ug_state(), message='Saved.')
    raise RuntimeError('Unknown action.')


ext_route('GET', '/api/x/update-gate', lambda h, q: ug_state())
ext_route('POST', '/api/x/update-gate', ug_api)
ext_page_script('/ui/x_update_gate.js')
ext_runner_tool('update_gate', lambda r: ug_api(None, r) if r.get('action') else ug_state())

try:
    PANEL_OPS = tuple(PANEL_OPS) + ('ugate',)
    _ug_phone_op_before = phone_op
    def phone_op(did, op, a):
        if op == 'ugate':
            s = ug_state(); return {k: s[k] for k in ('state', 'pending', 'waiting_for', 'hold_until', 'error', 'last')}
        return _ug_phone_op_before(did, op, a)
except NameError: pass


# ---------------------------------------------------------------- 9. runner jobs that carry over a handoff (update gate 2)
# A runner request {"tool": "node_run"} for a PC other than the hub spends its whole time WAITING: the script runs on the
# Neuron, the panel only hands over a signed command and waits for the result. So it no longer blocks the gate. While it
# waits, UG_CARRY[tag] says what it is (lane, request file, cid, deadline). node_admin is NOT carried (Fable review S1: the
# admin helper drops a result it could not report, so a power-limit answer could be lost; its waits are short) and nothing
# is carried in the single-runner mode (runner_lanes off: a carried job would run next to the next one for that PC).
# When the old copy leaves (ug_carry_leave, after the new copy's ready mark; at most UG_LEAVE_BUDGET_S in all):
#   1. UG['leaving']: the node door turns away heartbeats (a Neuron keeps its results and re-sends them on its next beat, which
#      reaches the new copy) and the Glia / Blender result uploads (their workers try again); a carried task's result is no
#      longer taken from NODE_RUN_RESULTS (UGFrozen) and no request is started;
#   2. it waits (within the budget) until no task is between "result in" and "answer written";
#   3. saves the Glia and Blender build lists and writes Logs\panel\handoff-carry.json (atomic): the carried tasks (with a
#      result if one came in), their commands not yet fetched by a Neuron (signed with an expiry; a Neuron drops a cid it has
#      run), the draw commands of carried picture / shape holds, results not yet taken, the picture / shape holds.
# The new copy (ug_carry_arrive, before 95 starts runner_loop and the node door) reads and deletes it, puts it back, keeps
# runner_recover off those request files, marks their lanes busy and finishes each one as run_task would:
# Claude-Tasks\out\<tag>.json with the same fields + "carried_over": true, the request to in\done, the lane freed. No result by
# the deadline = the same "pending" answer node_run gives. Hub scripts (node "hub"/"dell", hub_run) still block: they run inside
# this process (pipes, P40 hold).
UG_CARRY = {}
UG_CARRY_LOCK = threading.RLock()
UG_CARRY_FILE = J(PLOGS, 'handoff-carry.json')
UG_CARRIED_PATHS = set()
UG_LEAVE_BUDGET_S = 10.0             # the old copy's last seconds, all in (the new copy waits up to UG_ARRIVE_WAIT_S for it)
UG_ARRIVE_WAIT_S = 90
_UG_TL = threading.local()


def _ug_norm(p): return os.path.normcase(os.path.abspath(str(p or '')))


def _ug_hang():
    """a task thread in the leaving copy: its job is in the carry file now; the process is about to exit"""
    while True: time.sleep(3600)


def ug_handing_over():
    """True from the gate opening until this copy exits (and while a release swaps files): start nothing new that would be cut off"""
    return bool(UG['leaving']) or UG['state'] in ('handing over', 'merging', 'release swapping')


class UGFrozen(dict):
    """NODE_RUN_RESULTS: while this copy leaves, pop(cid, default) of a carried task's cid leaves the result where it is (it goes
    into the carry file). pop(key) without a default (the size trim) is never held back.
    node_run's first pop(cid, None) comes right after its signed command went into NODE_CMDS: that is when a carry entry goes
    from 'queuing' to 'waiting' (Antigravity: carried before the command was queued, it waited for a command nobody had)."""
    def pop(self, key, *default):
        if default and UG_CARRY:
            with UG_CARRY_LOCK:
                for e in UG_CARRY.values():
                    if e.get('cid') != key: continue
                    if e.get('phase') == 'queuing': e['phase'] = 'waiting'
                    if UG['leaving']: return default[0]
                    break
        return dict.pop(self, key, *default)


try: NODE_RUN_RESULTS = UGFrozen(NODE_RUN_RESULTS)
except NameError: pass


def ug_carry_list():
    with UG_CARRY_LOCK:
        return [{k: e.get(k) for k in ('tag', 'tool', 'cid', 'who', 'lane', 'phase', 'carried')} for e in UG_CARRY.values()]


_ug_run_task_before = run_task
def run_task(path, lane=None):
    """gate 2: notes which request this thread runs, so node_run below can say it may carry over"""
    tag = os.path.splitext(os.path.basename(path))[0]
    req = load_json(path, None)
    ok = isinstance(req, dict) and req.get('tool') == 'node_run' and not node_is_hub(req.get('node')) and CFG.get('runner_lanes', True)
    _UG_TL.ctx = {'tag': tag, 'lane': lane or runner_hub_lane(), 'path': path, 't0': time.time(), 'tool': 'node_run'} if ok else None
    try: return _ug_run_task_before(path, lane)
    finally:
        _UG_TL.ctx = None
        with UG_CARRY_LOCK:
            e = UG_CARRY.get(tag)
            if e and e.get('path') == path: UG_CARRY.pop(tag, None)


def ug_carry_record(ctx):
    """called the moment node_run makes its cid. 'queuing' until the command is in NODE_CMDS (UGFrozen.pop): not carryable yet"""
    e = {'tag': ctx['tag'], 'lane': ctx['lane'], 'path': ctx['path'], 'tool': 'node_run', 'kind': 'run', 'cid': ctx['cid'], 'who': ctx['who'],
         'started': ctx['t0'], 'deadline': time.time() + ctx['wait'], 'wait': ctx['wait'], 'phase': 'queuing', 'result': None, 'carried': False}
    try: nid = node_find(ctx['who'])[0]; e.update(nid=nid, label=node_label(nid))
    except Exception: pass
    try:
        with open(ctx['path'], 'rb') as fh: e['request_sha1'] = hashlib.sha1(fh.read()).hexdigest()[:12]
    except OSError: pass
    with UG_CARRY_LOCK: UG_CARRY[e['tag']] = e


_ug_cid_before = _cid
def _cid(p):
    c = _ug_cid_before(p)
    ctx = getattr(_UG_TL, 'ctx', None)
    if ctx and ctx.get('wait') and not ctx.get('cid') and p == 'r':
        ctx['cid'] = c; ug_carry_record(ctx)
    return c


_ug_node_run_before = node_run
def node_run(who, script, timeout=120, wait=150):
    ctx = getattr(_UG_TL, 'ctx', None)
    if not ctx or ctx.get('wait'): return _ug_node_run_before(who, script, timeout, wait)
    try: t = max(5, min(3600, int(timeout or 120))); w = max(5, min(3700, int(wait or t + 30)))       # node_run's own numbers
    except (TypeError, ValueError): return _ug_node_run_before(who, script, timeout, wait)
    ctx.update(who=str(who or ''), wait=w)
    try: r, err = _ug_node_run_before(who, script, timeout, wait), None
    except Exception as ex: r, err = None, ex
    leaving = False
    with UG_CARRY_LOCK:
        e = UG_CARRY.get(ctx['tag'])
        if e is not None and ctx.get('cid') and e.get('cid') == ctx['cid']:
            e['result'] = r if err is None else {'ok': False, 'error': str(err)}
            if UG['leaving']: leaving = True                   # the answer goes in the carry file; the new copy writes it
            else: e['phase'] = 'finishing'
    if leaving: _ug_hang()
    if err is not None: raise err
    return r


def ug_carry_lines():
    """the runner_busy_list() lines of lanes whose ONLY work is a carryable wait (they do not hold the gate)"""
    with UG_CARRY_LOCK: es = [(e['lane'], e['tag'], e['tool']) for e in UG_CARRY.values() if e.get('phase') == 'waiting' and e.get('cid')]
    out = []
    with RUNNER_LOCK:
        for lane in set(x[0] for x in es):
            st = RUNNER_LANES.get(lane) or {}
            if not st.get('busy'): continue
            mine = {(t, tool) for l, t, tool in es if l == lane}
            if lane == 'free': ok = all(any(t == tag for t, _ in mine) for tag in (st.get('jobs') or {}))
            else: ok = any(st['busy'] == '%s (%s)' % (t, tool) for t, tool in mine)
            if ok: out.append('runner %s: %s' % (lane[3:] if lane.startswith('pc:') else lane, st['busy']))
    return out


def ug_gate_busy():
    """busy_jobs() without the runner lanes that only wait on a Neuron (they carry over), and without the release updater's
    own "waiting to install" / "restarting" (it waits FOR the gate; counting it kept the gate shut for good). Its backup and
    file swap still count. The Restart button's own wait and the runner's restart_panel answer still use busy_jobs()."""
    own = busy_jobs()
    skip = set(ug_carry_lines())
    return [b for b in own if b not in skip and not b.startswith('an update (waiting to install') and b != 'an update (restarting)']


_ug_runner_take_before = runner_take
def runner_take(f):
    """no request starts while the gate hands over or a release swaps files (it would be cut off, or carried half made): it
    waits in in\\ for the new copy"""
    if ug_handing_over(): return None
    return _ug_runner_take_before(f)


def runner_rerun_cut_off(f):
    """k8s round 1 (safe-to-rerun flag): a request cut off by a restart or crash that said "rerun_ok": true (a Unity build, a
    render chunk, a test run: safe to run twice) goes back to in\\ with its old file time (so it keeps its place in the line),
    once: the count is kept in the request ("_reruns"). True = put back; False = fail it as before."""
    req = load_json(f, None)
    if not isinstance(req, dict) or req.get('rerun_ok') is not True: return False
    prep = globals().get('k8_rerun_prepare')                 # round 2: an any-PC job goes back as "any"
    if prep: req = prep(req)
    try: n = int(req.get('_reruns') or 0)
    except (TypeError, ValueError): n = 1
    if n >= 1: return False
    tag = os.path.splitext(os.path.basename(f))[0]
    try: t0 = os.path.getmtime(f)
    except OSError: t0 = time.time()
    dst = J(TASK_IN, os.path.basename(f))
    if os.path.exists(dst): return False                   # a new request with the same name is waiting: never overwrite it
    try:
        with open(f, 'rb') as fh: sha = hashlib.sha1(fh.read()).hexdigest()[:12]
    except OSError: sha = ''
    # review: the first try may still be running (a Neuron keeps running a script when the hub dies), so a rerun waits until
    # it has surely ended: a node_run for another PC its own timeout + 1 min (the Neuron stops it then); anything else
    # "rerun_wait_s" (default 0: hub tools die with the panel, except a Blender / Unity child it started)
    wait = 0
    try:
        if req.get('tool') == 'node_run' and not node_is_hub(req.get('node')): wait = max(5, min(3600, int(req.get('timeout') or 120))) + 60
        else: wait = max(0, min(86400, int(req.get('rerun_wait_s') or 0)))
    except (TypeError, ValueError): wait = 180
    note = 'cut off by a Local-Brain restart or crash at %s, picked up again (rerun_ok)%s' % (
        time.strftime('%H:%M'), '; starts at %s, once the first try has surely ended' % time.strftime('%H:%M', time.localtime(time.time() + wait)) if wait else '')
    req.update(_reruns=n + 1, _rerun_note=note, _orig_sha1=req.get('_orig_sha1') or sha)
    if wait: req['_rerun_after'] = time.time() + wait
    _ug_write_atomic(f, req)                               # rewritten where it is, then ONE rename into in\ (a crash leaves one copy)
    os.replace(f, dst)
    try: os.utime(dst, (t0, t0))
    except OSError: pass
    rlog('%s: %s' % (tag, note))
    return True


def runner_recover():
    """60's runner_recover, but requests carried over a handoff are not "cut off": their threads finish them"""
    for f in glob.glob(J(RUNNER_DIR_RUN, '*.json')):
        if _ug_norm(f) in UG_CARRIED_PATHS: continue
        tag = os.path.splitext(os.path.basename(f))[0]
        try:                                       # k8s round 1: a request that said "rerun_ok": true goes back in the queue, once
            if runner_rerun_cut_off(f): continue
        except Exception as e: rlog('could not put %s back in the queue: %r (it fails as before)' % (tag, e))
        try:
            save_json(J(TASK_OUT, tag + '.json'), {'request': tag, 'ok': False, 'cut_off': True,
                      'error': 'Cut off by a Local-Brain restart (or crash) while it ran. Not run again on purpose: check its PC, then send it again if needed.'})
            os.makedirs(J(TASK_IN, 'failed'), exist_ok=True); os.replace(f, J(TASK_IN, 'failed', os.path.basename(f)))
            rlog('%s was cut off by a restart: moved to in\\failed\\ (not run again)' % tag)
        except Exception as e: rlog('could not tidy %s: %r' % (tag, e))


# Glia / Blender hand-outs wait while the gate hands over (Fable S7): one started in the last seconds would die with this copy
try:
    _ug_glia_dispatch_before = glia_dispatch
    def glia_dispatch():
        if ug_handing_over(): return 0
        return _ug_glia_dispatch_before()
except NameError: pass
try:
    _ug_bh_handout_one_before = bh_handout_one
    def bh_handout_one(job, nid, name):
        if ug_handing_over(): return False
        return _ug_bh_handout_one_before(job, nid, name)
except NameError: pass


# the node door while this copy leaves: Neurons re-send results, workers re-send uploads
_ug_node_beat_before = node_beat
def node_beat(ip, b):
    if UG['leaving']: raise RuntimeError('Local-Brain is handing over to its new copy; send again in a moment')
    return _ug_node_beat_before(ip, b)


def _ug_door_hold(fn):
    def w(h):
        if UG['leaving']: return h.send(503, {'error': 'Local-Brain is handing over to its new copy; send again in a moment'})
        return fn(h)
    return w


for _k in (('POST', '/neuron/g/glres'), ('POST', '/neuron/g/bres')):
    if _k in EXT['door']: EXT['door'][_k] = _ug_door_hold(EXT['door'][_k])


# the node door in a restarted copy (Fable B2): 8191 is bound once in 80_node_updates; after a handoff the old copy may still
# hold it for a moment, so wait for it (a plain probe socket: the server's own SO_REUSEADDR would share the port on Windows)
def _ug_port_free(port, kind=socket.SOCK_STREAM):
    s = socket.socket(socket.AF_INET, kind)
    if not WIN: s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)      # Linux: ignore TIME_WAIT, still refuses a listener
    try: s.bind(('0.0.0.0', port)); return True
    except OSError: return False
    finally: s.close()


try:
    _ug_node_door_start_before = node_door_start
    def node_door_start():
        if '--restarted' in sys.argv:
            t0 = time.time()
            while not _ug_port_free(NODE_PORT) and time.time() - t0 < 60: time.sleep(0.5)
            if time.time() - t0 > 1: plog('node door: port %d was free after %.1f s' % (NODE_PORT, time.time() - t0))
        return _ug_node_door_start_before()
    _ug_node_udp_loop_before = node_udp_loop
    def node_udp_loop():
        for i in range(120 if '--restarted' in sys.argv else 1):      # it returns only when it could not bind
            _ug_node_udp_loop_before()
            if NODE_DOOR.get('udp'): return
            time.sleep(0.5)
except NameError: pass


def _ug_jsonable(x, what=''):
    try: return json.loads(json.dumps(x))
    except (TypeError, ValueError):
        if what: plog('handoff: %s could not be written to the carry file; it is dropped' % what)
        return None


def ug_pic_holds_out(timeout=5.0):
    out = []
    try:
        if not PIC_LOCK.acquire(timeout=max(0.05, timeout)):
            plog('handoff: the picture holds stayed locked; they are not carried'); return out
        try:
            for nid, h in PIC_NODE.items():
                if ug_pic_plain(h): out.append({'nid': nid, 'card': 0, 'h': dict(h)})
            for (nid, n), h in PIC_CARD.items():
                if ug_pic_plain(h): out.append({'nid': nid, 'card': n, 'h': dict(h)})
        finally: PIC_LOCK.release()
    except NameError: pass
    return out


def _ug_cmd_ok(c, cids, pic_jobs):
    """the only node commands that go over (out, and again on the way in): a carried run's signed command, a carried picture /
    shape hold's draw command"""
    if not isinstance(c, dict): return False
    if c.get('action') == 'run_ps': return c.get('cmd') in cids and isinstance((c.get('args') or {}).get('signed'), dict)
    if c.get('action') == 'draw_picture': return (c.get('args') or {}).get('job') in pic_jobs
    return False


def ug_carry_leave(tok):
    """the old copy, after the new one's ready mark: stop taking results in, settle, write the carry file. Never longer than
    UG_LEAVE_BUDGET_S (lock waits included), so the new copy (which waits UG_ARRIVE_WAIT_S for this pid) always finds the file."""
    end = time.time() + UG_LEAVE_BUDGET_S
    left = lambda: max(0.05, end - time.time())
    got = UG_CARRY_LOCK.acquire(timeout=left())
    UG['leaving'] = True
    if got: UG_CARRY_LOCK.release()
    time.sleep(min(0.3 if UG_TEST else 1.0, left()))      # a result popped just before this has reached its task's entry by now
    slow = time.time() + float(UG.get('test_slow_leave') or 0) if UG_TEST else 0      # the test's stuck task
    while True:
        if time.time() > end - 3: plog('handoff: leave budget reached; writing the carry file as it is'); break
        if UG_CARRY_LOCK.acquire(timeout=left()):
            try: fin = [e['tag'] for e in UG_CARRY.values() if e.get('phase') in ('finishing', 'queuing')]
            finally: UG_CARRY_LOCK.release()
        else: fin = ['?']
        if not fin and time.time() >= slow: break
        time.sleep(0.2)
    def _saves():
        for fn, a in (('glia_save', (True,)), ('bh_save', ())):
            try: globals()[fn](*a)
            except Exception as e: plog('handoff: %s: %r' % (fn, e))
    if 'glia_save' in globals() or 'bh_save' in globals():
        t = threading.Thread(target=_saves, daemon=True); t.start(); t.join(max(0.05, min(2.0, left() - 1)))     # their own loops save too
    pics = ug_pic_holds_out(left() - 1)
    pic_jobs = {x['h'].get('job') for x in pics}
    if UG_CARRY_LOCK.acquire(timeout=max(0.05, left() - 1)):
        try: cids = {e.get('cid') for e in UG_CARRY.values()}
        finally: UG_CARRY_LOCK.release()
    else: cids = {e.get('cid') for e in list(UG_CARRY.values())}
    ncmds = {}
    if NODE_LOCK.acquire(timeout=max(0.05, left() - 0.5)):
        try: raw = {nid: [c for c in v if _ug_cmd_ok(c, cids, pic_jobs)] for nid, v in NODE_CMDS.items() if v}
        finally: NODE_LOCK.release()
        ncmds = {nid: [x for x in (_ug_jsonable(c, 'command %s' % c.get('cmd')) for c in v) if x] for nid, v in raw.items()}
        ncmds = {k: v for k, v in ncmds.items() if v}
    else: plog('handoff: the node list stayed locked; unfetched commands are not carried (those jobs end "pending")')
    locked = UG_CARRY_LOCK.acquire(timeout=max(0.05, left() - 0.3))     # carry + results in one step when it can
    try:
        q = [x.get('tag') for x in list(UG_CARRY.values()) if x.get('phase') == 'queuing']
        if q: plog('handoff: %s still queuing its command; not carried (shows as cut off)' % ', '.join(q))
        carry = [e for e in (_ug_jsonable(dict(x), 'carried job %s' % x.get('tag')) for x in list(UG_CARRY.values())
                             if x.get('phase') != 'queuing') if e]
        res = _ug_jsonable(dict(NODE_RUN_RESULTS)) or {}
    finally:
        if locked: UG_CARRY_LOCK.release()
    data = {'token': tok, 'pid': os.getpid(), 'at': time.strftime('%Y-%m-%d %H:%M:%S'), 'carry': carry, 'node_cmds': ncmds,
            'node_run_results': res, 'pic': pics}
    os.makedirs(PLOGS, exist_ok=True); save_json(UG_CARRY_FILE, data)
    n = sum(len(v) for v in ncmds.values())
    plog('handoff: carry file written in %.1f s: %d runner job%s waiting on Neurons, %d unfetched command%s, %d picture/shape hold%s' % (
        UG_LEAVE_BUDGET_S - (end - time.time()), len(carry), '' if len(carry) == 1 else 's', n, '' if n == 1 else 's', len(pics), '' if len(pics) == 1 else 's'))


def _ug_pic_still_out(x):
    """a carried picture / shape hold is restored only if its job is still out on that Neuron (Antigravity: an upload that
    landed in the old copy's last second left a ghost hold here)"""
    h = x['h']
    d = J(QUEUE, 'State', str(h.get('name') or ''))
    done = ('raw.glb', 'shape.failed') if h.get('shape') else ('remote.png', 'remote.failed')
    if any(os.path.isfile(J(d, f)) for f in done): return False
    return ug_pic_survives(x['nid'], h)


def ug_carry_arrive(tok):
    """the new copy, once the old one has gone: take the carry file over"""
    d = load_json(UG_CARRY_FILE, None)
    if d is None: return
    try: os.remove(UG_CARRY_FILE)
    except OSError: pass
    if not isinstance(d, dict) or d.get('token') != tok:
        plog('handoff: an old carry file (%s) was not for this handoff; ignored' % (d.get('token') if isinstance(d, dict) else '?')); return
    carry = [e for e in d.get('carry') or [] if isinstance(e, dict) and e.get('tag') and e.get('cid') and e.get('kind') == 'run']
    pics = [x for x in d.get('pic') or [] if isinstance(x, dict) and isinstance(x.get('h'), dict) and ug_pic_plain(x['h'])]
    pics = [x for x in pics if _ug_pic_still_out(x)]
    cids, pic_jobs = {e['cid'] for e in carry}, {x['h'].get('job') for x in pics}
    m = 0
    with NODE_LOCK:                                    # the same filter as on the way out (Fable S6)
        for nid, cs in (d.get('node_cmds') or {}).items():
            ok = [c for c in cs or [] if _ug_cmd_ok(c, cids, pic_jobs)]
            if ok: NODE_CMDS[nid] = ok + list(NODE_CMDS.get(nid) or []); m += len(ok)
    for c, r in (d.get('node_run_results') or {}).items():
        if isinstance(r, dict): NODE_RUN_RESULTS.setdefault(c, r)
    try:
        with PIC_LOCK:
            for x in pics:
                if int(x.get('card') or 0) == 0: PIC_NODE.setdefault(x['nid'], x['h'])
                else: PIC_CARD.setdefault((x['nid'], int(x['card'])), x['h'])
    except NameError: pass
    try: glia_load()                                   # the old copy saved them as it left (this copy read them while it still ran)
    except NameError: pass
    try:
        with BH['lock']: BH['jobs'].clear()
        bh_load()
    except NameError: pass
    n = 0
    for e in carry:
        if not os.path.isfile(str(e.get('path') or '')):
            plog('handoff: carried job %s has no request file any more; dropped' % e['tag']); continue
        e.update(carried=True, phase='waiting')
        with UG_CARRY_LOCK: UG_CARRY[e['tag']] = e
        UG_CARRIED_PATHS.add(_ug_norm(e['path']))
        runner_mark(e['lane'], e['tag'], e['tool'])
        threading.Thread(target=ug_carry_finish, args=(e,), daemon=True, name='carried ' + e['tag']).start(); n += 1
    plog('handoff: took over %d runner job%s waiting on Neurons, %d unfetched command%s, %d picture/shape hold%s' % (
        n, '' if n == 1 else 's', m, '' if m == 1 else 's', len(pics), '' if len(pics) == 1 else 's'))


def ug_carry_finish(e):
    """waits for a carried task's result and answers it exactly as run_task would"""
    tag, cid = e['tag'], e['cid']
    while True:
        leaving = False
        with UG_CARRY_LOCK:
            r = e.get('result')
            if r is None:
                # dict.pop, not UGFrozen's: pop + keep in the entry happen under the lock, so a leaving snapshot sees the
                # result either here or in NODE_RUN_RESULTS, never in neither
                x = dict.pop(NODE_RUN_RESULTS, cid, None)
                if x is not None: r = dict(x, cid=cid, node=e.get('label') or e.get('who'))
                elif time.time() >= float(e.get('deadline') or 0):
                    r = {'cid': cid, 'node': e.get('label') or e.get('who'), 'ok': False, 'pending': True,
                         'note': 'No answer after %d s. It may still be running; the output arrives later in the panel log.' % int(e.get('wait') or 0)}
                if r is not None: e['result'] = r
            if r is not None:
                if UG['leaving']: leaving = True             # carried again, by the next handoff
                else: e['phase'] = 'finishing'
        if leaving: _ug_hang()
        if r is not None: break
        time.sleep(0.5)
    lane, path = e['lane'], e['path']
    res = {'request': tag, 'lane': lane[3:] if lane.startswith('pc:') else lane}
    if e.get('request_sha1'): res['request_sha1'] = e['request_sha1']
    res.update(r); res['carried_over'] = bool(e.get('carried'))
    res['seconds'] = round(time.time() - float(e.get('started') or time.time()), 1)
    try: save_json(J(TASK_OUT, tag + '.json'), res)
    except Exception as ex:
        try:
            with open(J(TASK_OUT, tag + '.json'), 'w', encoding='utf-8') as fh: json.dump(res, fh, indent=1, default=str)
        except Exception as ex2: rlog('%s: the answer could not be saved: %r / %r' % (tag, ex, ex2))
    for dst in ('done', 'failed'):
        try: os.makedirs(J(TASK_IN, dst), exist_ok=True); os.replace(path, J(TASK_IN, dst, os.path.basename(path))); break
        except OSError as ex: rlog('%s: could not move the request to %s\\ (%s)' % (tag, dst, ex))
    last = '%s: %s in %d s' % (tag, 'ok' if res.get('ok') else 'failed - ' + str(res.get('error') or res.get('note') or 'see output')[:120], res['seconds'])
    runner_unmark(lane, tag, last)
    rlog('done [%s] %s%s' % (res['lane'], last, ' (carried over a Local-Brain update)' if e.get('carried') else ''))
    with UG_CARRY_LOCK:
        if UG_CARRY.get(tag) is e: UG_CARRY.pop(tag, None)
    UG_CARRIED_PATHS.discard(_ug_norm(path))


if UG_TEST:                      # Tools\tests\update_gate only: a fake carryable runner job, its result, runner_recover, a look inside
    def _ug_test_api(h, b):
        a = str((b or {}).get('action') or '')
        if a == 'carry':
            tag = re.sub(r'[^\w-]', '', str(b.get('tag') or 'ugtest'))[:40]
            os.makedirs(RUNNER_DIR_RUN, exist_ok=True); path = J(RUNNER_DIR_RUN, tag + '.json')
            save_json(path, {'tool': 'node_run', 'node': 'testpc', 'script': 'echo test'})
            lane = 'pc:TESTPC'; cid = _ug_cid_before('r')
            e = {'tag': tag, 'lane': lane, 'path': path, 'tool': 'node_run', 'kind': 'run', 'cid': cid, 'who': 'testpc', 'label': 'testpc',
                 'started': time.time(), 'deadline': time.time() + float(b.get('wait') or 120), 'wait': int(b.get('wait') or 120),
                 'phase': 'waiting', 'result': None, 'carried': False}
            with UG_CARRY_LOCK: UG_CARRY[tag] = e
            runner_mark(lane, tag, 'node_run')
            threading.Thread(target=ug_carry_finish, args=(e,), daemon=True).start()
            if b.get('cmd_for'):                       # an unfetched command for a fake Neuron (carried as it is)
                with NODE_LOCK: NODE_CMDS.setdefault(str(b['cmd_for']), []).append({'cmd': cid, 'action': 'run_ps', 'args': {'signed': {'body': '{}', 'sig': 'x'}}})
            return {'tag': tag, 'cid': cid}
        if a == 'result':
            NODE_RUN_RESULTS[str(b.get('cid'))] = {'ok': bool(b.get('ok', True)), 'note': 'test', 'out': str(b.get('out') or 'hello'), 'code': 0, 'secs': 1, 'at': now()}
            return {'ok': True}
        if a == 'recover': runner_recover(); return {'ok': True}
        if a == 'approve':                             # accept a fake Neuron (as the Neurons page would)
            with NODE_LOCK: nodes_saved().setdefault(str(b.get('nid')), {})['approved'] = True; _NODE_SAVED['dirty_at'] = time.time()
            nodes_flush(); return {'ok': True}
        if a == 'leaving':                             # the old copy's last second, switched on and off by hand
            with UG_CARRY_LOCK: UG['leaving'] = bool(b.get('on'))
            return {'leaving': UG['leaving']}
        if a == 'slow_leave':                          # the next leave acts as if a task stayed 'finishing' this long
            UG['test_slow_leave'] = float(b.get('secs') or 0); return {'ok': True}
        if a == 'release_swapped':                     # what 87_updates does right after its file swap
            UG['state'] = 'release swapping'; UPDATE['busy'] = 'restarting'
            return {'message': restart_when_idle(1800)}
        if a == 'update_busy':                         # what the release updater shows while it waits at the gate
            UPDATE['busy'] = str(b.get('busy') or ''); return {'ok': True}
        if a == 'take':                                # would the runner take a new request now?
            f = J(TASK_IN, 'ugtake-%d.json' % int(time.time() * 1000)); save_json(f, {'tool': 'runner_status'})
            nf = runner_take(f)
            for p in (nf, f):
                try:
                    if p: os.remove(p)
                except OSError: pass
            return {'taken': bool(nf), 'state': UG['state']}
        if a == 'pop':                                 # what node_run's wait loop does with a result
            r = NODE_RUN_RESULTS.pop(str(b.get('cid')), None)
            return {'popped': r is not None, 'still_there': str(b.get('cid')) in NODE_RUN_RESULTS}
        if a == 'run':                                 # a real request through the real run_task (demo starts no runner loop)
            tag = re.sub(r'[^\w-]', '', str(b.get('tag') or 'ugrun'))[:40]
            os.makedirs(RUNNER_DIR_RUN, exist_ok=True); path = J(RUNNER_DIR_RUN, tag + '.json')
            save_json(path, b.get('request') or {}); lane = runner_lane(b.get('request') or {})
            runner_mark(lane, tag, (b.get('request') or {}).get('tool'))
            threading.Thread(target=runner_go, args=(path, lane), daemon=True).start()
            return {'tag': tag, 'lane': lane}
        if a == 'state':
            with NODE_LOCK: nc = {k: [c.get('cmd') for c in v] for k, v in NODE_CMDS.items()}
            return {'carry': [dict((k, x.get(k)) for k in ('tag', 'cid', 'phase', 'carried', 'deadline', 'lane')) for x in list(UG_CARRY.values())],
                    'paths': sorted(UG_CARRIED_PATHS), 'node_cmds': nc, 'busy': busy_jobs(), 'gate_busy': ug_gate_busy(), 'hub': ug_hub_board_name(),
                    'node_door': {k: NODE_DOOR.get(k) for k in ('tcp', 'udp', 'error')}}
        raise RuntimeError('Unknown action.')
    ext_route('POST', '/api/x/ug-test', _ug_test_api)


# ---------------------------------------------------------------- 8. the NEW copy's side of a handoff (runs as this part loads)
def _ug_argv(name):
    if name in sys.argv:
        i = sys.argv.index(name)
        if i + 1 < len(sys.argv): return sys.argv[i + 1]
    return ''


def _ug_pid_alive(pid):
    if pid <= 0 or pid == os.getpid(): return False
    if WIN:
        import ctypes
        k = ctypes.windll.kernel32
        hnd = k.OpenProcess(0x00100000, False, pid)              # SYNCHRONIZE
        if not hnd: return False
        try: return k.WaitForSingleObject(hnd, 0) == 0x102      # WAIT_TIMEOUT = still running
        finally: k.CloseHandle(hnd)
    try:
        with open('/proc/%d/stat' % pid) as f:
            if f.read().split(')')[-1].split()[0] == 'Z': return False
    except (OSError, IndexError): pass
    try: os.kill(pid, 0); return True
    except OSError: return False


def _ug_handoff_arrive():
    tok = _ug_argv('--handoff')
    if not re.match(r'^[0-9a-f]{12}$', tok or ''): return
    try:
        os.makedirs(PLOGS, exist_ok=True)
        with open(J(PLOGS, 'handoff-%s.ready' % tok), 'w', encoding='utf-8') as f: f.write('%d %s' % (os.getpid(), time.strftime('%Y-%m-%d %H:%M:%S')))
    except OSError as e: plog('handoff: could not write the ready mark: %r' % e); return
    try: old = int(_ug_argv('--old-pid') or 0)
    except ValueError: old = 0
    t0 = time.time()
    while _ug_pid_alive(old) and time.time() - t0 < UG_ARRIVE_WAIT_S: time.sleep(0.1)
    plog('handoff: every part loaded, the old copy (pid %d) %s after %.1f s' % (old, 'is still there' if _ug_pid_alive(old) else 'has gone', time.time() - t0))
    if _ug_pid_alive(old):
        UG['error'] = ('The old copy (pid %d) was still running %d s after the handoff; carried runner jobs may show as cut off. '
                       'Check Task Manager for a second pythonw.exe.' % (old, UG_ARRIVE_WAIT_S))
        ug_say('HANDOFF: the old copy did not quit in time (pid %d)' % old)
    try: ug_carry_arrive(tok)                          # gate 2: before 95 starts runner_loop (runner_recover) and the node door
    except Exception as e: plog('handoff: could not take over the carried jobs: %r' % e)
    for f in glob.glob(J(PLOGS, 'handoff-*')):        # tidy the marks and logs of earlier handoffs
        try:
            if tok not in f and time.time() - os.path.getmtime(f) > 3600: os.remove(f)
        except OSError: pass
    try:                                               # 88_phone opened the phone door as it loaded, while the old copy still had the port
        if CFG.get('phone_on') and not PHONE['srv'] and (not DEMO or '--nodes' in sys.argv): phone_start()
    except NameError: pass


_ug_handoff_arrive()
if not DEMO or UG_TEST: ug_pending_restore()         # round 1: after the handoff mark, so a slow restore never fails a handoff
