# 89o_tagteam.py - TAG TEAM on a Neuron with two cards (Nov 16, BLOCK G chat): like the Dell's M40 + P40.
#
# The AM5 has an RTX 5060 (pictures, ComfyUI) and a loaned RTX 2060 Super (chat, LM Studio set to the 2060 only in its GPU
# controls). When no picture work has been waiting for TT_IDLE_MIN minutes, Local-Brain:
#   - stops ComfyUI there (Neuron starts it again on demand for the next picture),
#   - loads the big model with `lms load ... --identifier tagteam`: a load from the command line uses BOTH cards (it does not
#     follow the GPU controls' "5060 off", measured Nov 16: Qwen3 14B split 5.4 + 5.1 GB, 38.8 tok/s against 12.3 tok/s with
#     RAM spill on the 2060 alone),
#   - sends every chat for that PC to the "tagteam" model.
# New picture work (queue pictures / 3D shapes / Studio jobs / picture requests) unloads it first (`lms unload tagteam`), so
# the 5060 is free again; until then the PC gets no picture work. Automatic only (the owner, 03:10): no manual mode.
# Config: CFG['tagteam'] = {PC name: {'model': LM Studio model key, 'gpu': 'auto' (LM Studio decides), 'max' or 0-1, 'ctx': tokens, 'on': bool}}.
TT_IDLE_MIN = 10
TT = {'pcs': {}, 'lock': threading.RLock()}       # RLock: tt_state() is also called with the lock held          # PC -> {'mode': normal|tagteam|switching, 'since', 'idle_since', 'note', 'error'}
CFG.setdefault('tagteam', {})


def tt_cfg():
    return {str(k).upper(): v for k, v in (CFG.get('tagteam') or {}).items() if isinstance(v, dict) and v.get('on', True) and v.get('model')}


def tt_state(pc):
    with TT['lock']:
        return TT['pcs'].setdefault(pc, {'mode': 'normal', 'since': time.time(), 'idle_since': None, 'note': '', 'error': ''})


def tt_busy_pcs():
    """PCs whose 5060 is (or is about to be) the big model's: no picture work for them"""
    with TT['lock']: return {pc for pc, s in TT['pcs'].items() if s['mode'] in ('tagteam', 'switching')}


# ---- the PCs in tag team get no picture / shape / Studio work (every path goes through pic_nodes_ready)
_pic_nodes_ready_before_tt = pic_nodes_ready
def pic_nodes_ready():
    r = _pic_nodes_ready_before_tt()
    busy = tt_busy_pcs()
    return [x for x in r if str(x[1]).upper() not in busy] if busy and r else r


# ---- every chat for a PC in tag team goes to the big model
_node_pick_model_before_tt = node_pick_model
def node_pick_model(nid, role, messages):
    pc = str(((NODES.get(nid) or {}).get('beat') or {}).get('name') or '').upper()
    if pc in tt_cfg() and tt_state(pc)['mode'] == 'tagteam':
        return 'tagteam', 'tag team: both cards hold the big model'
    return _node_pick_model_before_tt(nid, role, messages)


def tt_picture_work():
    """picture work any picture PC could take: then the PCs in tag team hand their 5060 back"""
    n = 0
    try: n += len(pic_jobs_open())
    except Exception: pass
    try: n += len(shape_jobs_open())
    except Exception: pass
    try: n += len([j for j in make_jobs() if j.get('status') == 'waiting'])
    except Exception: pass
    return n


TT_ENTER_PS = r'''
$ErrorActionPreference = 'Continue'
$lms = "$env:USERPROFILE\.lmstudio\bin\lms.exe"
# never stop ComfyUI while it has a job (Nov 16: a test did, two asset-queue 3D shapes died): its queue must be empty
try { $q = Invoke-RestMethod http://127.0.0.1:8188/queue -TimeoutSec 5
      if (@($q.queue_running).Count -or @($q.queue_pending).Count) { "TAGTEAM_BUSY ComfyUI has a job"; return } } catch { }
Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -match 'ComfyUI\\main\.py' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force; "ComfyUI stopped" }
if ((& $lms server status 2>&1 | Out-String) -match 'not running') { & $lms server start 2>&1 | Out-Null; Start-Sleep 4 }
& $lms unload --all 2>&1 | Out-Null; Start-Sleep 2
$o = & $lms load '__MODEL__' __GPU__--context-length __CTX__ --identifier tagteam -y 2>&1 | Out-String
$ps = & $lms ps 2>&1 | Out-String
if ($ps -match 'tagteam') { "TAGTEAM_OK " + ((& nvidia-smi --query-gpu=index,memory.used --format=csv,noheader) -join ' | ') }
else { "TAGTEAM_FAILED " + (($o -replace '\x1b\[[0-9;?]*[a-zA-Z]', '' -split "`r?`n" | Where-Object { $_ -and $_ -notmatch 'Loading .* \d+%' } | Select-Object -Last 4) -join ' ') }
'''

TT_EXIT_PS = r'''
$lms = "$env:USERPROFILE\.lmstudio\bin\lms.exe"
& $lms unload tagteam 2>&1 | Out-Null
Start-Sleep 2
$ps = & $lms ps 2>&1 | Out-String
if ($ps -match 'tagteam') { & $lms unload --all 2>&1 | Out-Null; Start-Sleep 2 }
"TAGTEAM_OFF " + ((& nvidia-smi --query-gpu=index,memory.used --format=csv,noheader) -join ' | ')
'''


def tt_claims(pc):
    """asset-queue work this PC holds right now: picture / 3D shape claims (picture.claim / shape.claim name the node)"""
    held = []
    for f in glob.glob(J(QUEUE, 'State', '*', 'picture.claim')) + glob.glob(J(QUEUE, 'State', '*', 'shape.claim')):
        try:
            with open(f, encoding='utf-8') as fh: t = fh.read(400)
            if t.lstrip().startswith('{') and str(json.loads(t).get('node') or '').upper() == pc and not os.path.exists(J(os.path.dirname(f), 'remote.png')) \
                    and not os.path.exists(J(os.path.dirname(f), 'raw.glb' if f.endswith('shape.claim') else 'cut.png')):
                held.append(os.path.basename(os.path.dirname(f)))
        except (OSError, ValueError): pass
    return held


def tt_pc_busy(pc):
    """why this PC's 5060 must not be taken now ('' = free)"""
    try: nid, live = node_find(pc)
    except RuntimeError: return 'offline'
    b = (live or {}).get('beat') or {}
    if nid in PIC_NODE or (b.get('pic') or {}).get('job'): return 'drawing %s' % ((b.get('pic') or {}).get('name') or (PIC_NODE.get(nid) or {}).get('name') or 'something')
    held = tt_claims(pc)
    if held: return 'holds queue work: %s' % ', '.join(held[:3])
    return ''


def tt_enter(pc, c):
    st = tt_state(pc)
    why = tt_pc_busy(pc)
    if why:
        with TT['lock']: st.update(idle_since=None, note='waiting: %s' % why)
        return
    with TT['lock']: st.update(mode='switching', note='loading %s on both cards' % c['model'], error='')
    plog('Tag team: %s - loading %s on both cards' % (pc, c['model']))
    gpu = str(c.get('gpu') or 'auto')                   # auto = no --gpu: LM Studio picks how much goes on the cards
    gpu = ('--gpu %s ' % gpu) if re.fullmatch(r'max|0?\.\d+|1(\.0)?', gpu) else ''
    ps = TT_ENTER_PS.replace('__MODEL__', re.sub(r"[^\w./:@-]", '', c['model'])).replace('__GPU__', gpu).replace('__CTX__', str(int(c.get('ctx') or 16384)))
    try: r = node_run(pc, ps, 900, 930)
    except Exception as e: r = {'ok': False, 'out': str(e)}
    out = str(r.get('out') or r.get('note') or '')
    with TT['lock']:
        if 'TAGTEAM_BUSY' in out:
            st.update(mode='normal', since=time.time(), idle_since=None, note='waiting: ComfyUI still had a job')
            plog('Tag team: %s - ComfyUI still has a job, not switching' % pc)
        elif 'TAGTEAM_OK' in out:
            st.update(mode='tagteam', since=time.time(), note='both cards: ' + out.split('TAGTEAM_OK', 1)[1].strip()[:120])
            plog('Tag team: %s is on both cards (%s)' % (pc, st['note']))
        else:
            st.update(mode='normal', since=time.time(), idle_since=time.time(), error=('could not load it: ' + out[-300:]).strip(), note='')
            plog('Tag team: %s could not switch: %s' % (pc, out[-300:]))


def tt_exit(pc, why):
    st = tt_state(pc)
    with TT['lock']: st.update(mode='switching', note='handing the 5060 back (%s)' % why)
    plog('Tag team: %s back to normal (%s)' % (pc, why))
    try: r = node_run(pc, TT_EXIT_PS, 120, 150)
    except Exception as e: r = {'ok': False, 'out': str(e)}
    with TT['lock']:
        st.update(mode='normal', since=time.time(), idle_since=None, note='normal: %s' % why)
        if 'TAGTEAM_OFF' not in str(r.get('out') or ''): st['error'] = 'unload may not have worked: ' + str(r.get('out') or r.get('note') or '')[-200:]


def tt_tick():
    cfgs = tt_cfg()
    if not cfgs or not CFG.get('nodes_on'): return
    work = tt_picture_work()
    for pc, c in cfgs.items():
        st = tt_state(pc)
        if st['mode'] == 'switching' or pc not in TT.get('synced', set()): continue
        try: nid, live = node_find(pc)
        except RuntimeError: continue
        b = (live or {}).get('beat') or {}
        online = node_online(live)
        if st['mode'] == 'tagteam':
            if not online:
                with TT['lock']: st.update(mode='normal', note='went offline', idle_since=None)
                continue
            if work: threading.Thread(target=tt_exit, args=(pc, '%d picture job%s waiting' % (work, '' if work == 1 else 's')), daemon=True).start()
            continue
        # normal: count idle time (no picture work anywhere, this PC not drawing, not answering)
        drawing = pc_busy(nid)                     # Nov 24: any card (TripoSG may be on the 2060)
        if not online or work or drawing or NODE_BUSY.get(nid) or (b.get('hw') or {}).get('on_battery'):
            with TT['lock']: st['idle_since'] = None
            continue
        if st['idle_since'] is None:
            with TT['lock']: st['idle_since'] = time.time()
        if time.time() - st['idle_since'] >= TT_IDLE_MIN * 60:
            threading.Thread(target=tt_enter, args=(pc, c), daemon=True).start()


TT_PS_CHECK = r'''
$ps = & "$env:USERPROFILE\.lmstudio\bin\lms.exe" ps 2>&1 | Out-String
if ($ps -match 'tagteam') { 'TAGTEAM_LOADED' } else { 'TAGTEAM_NONE' }
'''


def tt_resync():
    """after a panel restart: a PC may still have the big model loaded from before - pick its mode up again (each PC once,
    as soon as it is online: right after a restart the Neurons have not checked in yet)"""
    for pc in tt_cfg():
        if pc in TT.setdefault('synced', set()): continue
        try:
            nid, live = node_find(pc)
            if not node_online(live): continue
        except RuntimeError: continue
        TT['synced'].add(pc)
        try: r = node_run(pc, TT_PS_CHECK, 60, 70)
        except Exception: continue
        if 'TAGTEAM_LOADED' in str(r.get('out') or ''):
            st = tt_state(pc)
            with TT['lock']: st.update(mode='tagteam', since=time.time(), note='both cards (still loaded from before a restart)')
            plog('Tag team: %s still has the big model loaded - back in tag team' % pc)


def tt_loop():
    time.sleep(60)
    try: tt_resync()
    except Exception as e: plog('Tag team: %s' % e)
    while True:
        try: tt_resync()
        except Exception as e: plog('Tag team: %s' % e)
        try: tt_tick()
        except Exception as e: plog('Tag team: %s' % e)
        time.sleep(20)


ext_background(tt_loop)


def tt_view():
    out = []
    for pc, c in tt_cfg().items():
        st = tt_state(pc)
        idle = round((time.time() - st['idle_since']) / 60, 1) if st.get('idle_since') else None
        out.append({'pc': pc, 'model': c['model'], 'mode': st['mode'], 'note': st['note'], 'error': st['error'], 'idle_min': idle, 'after_min': TT_IDLE_MIN})
    return out


# the cluster snapshot (Cluster tab) and the Neurons page: say when a PC is in tag team
_cluster_summary_before_tt = cluster_summary
def cluster_summary():
    data = _cluster_summary_before_tt()
    try:
        modes = {v['pc']: v for v in tt_view()}
        for n in data.get('nodes') or []:
            v = modes.get(str(n.get('pc') or '').upper())
            if v and v['mode'] != 'normal':
                n.setdefault('work', []).append({'what': 'tagteam', 'name': 'tag team', 'step': v['note'][:60] if v['mode'] == 'switching' else 'big model on both cards',
                                                 'pct': None, 'est': False, 'mins': None})
    except Exception: pass
    return data


def _tt_runner(req):
    """Claude-Tasks: {"tool":"tagteam","action":"state|set|enter|exit","pc":..,"model":..,"gpu":..,"ctx":..,"on":true}"""
    a = str(req.get('action') or 'state')
    pc = str(req.get('pc') or '').upper()
    if a == 'set':
        t = dict(CFG.get('tagteam') or {})
        cur = dict(t.get(pc) or {})
        for k in ('model', 'gpu', 'ctx', 'on'):
            if k in req: cur[k] = req[k]
        t[pc] = cur; CFG['tagteam'] = t; save_json(CFG_FILE, CFG)
    elif a == 'enter':
        c = tt_cfg().get(pc)
        if not c: return {'error': 'no tag team set up for %s' % pc}
        tt_enter(pc, c)
    elif a == 'exit':
        tt_exit(pc, 'asked')
    return {'tagteam': tt_view()}


ext_runner_tool('tagteam', _tt_runner)
ext_route('GET', '/api/g/tagteam', lambda h, q: {'tagteam': tt_view()})
