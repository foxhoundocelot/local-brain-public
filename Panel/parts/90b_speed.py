# ----------------------------------------------------------------------------- speed fixes for the status feed (2026-11-19)
# Found with {"tool": "speed_profile"} (below): /api/state took 9 s on a quiet hub (40-100 s with several windows open) and
# the Neurons' heartbeat summary 4 s, so every PC dropped "offline" for a moment about every 40 s. Causes:
#   1. LibreHardwareMonitor starts a new log file every few seconds: Tools\LibreHardwareMonitor held ~29,400 CSVs, and the
#      CPU reader (every 4 s) and the status feed each listed and stat'ed all of them (~6 s a time).
#   2. The status feed checked every service's port one after another; each closed port costs ~0.45 s on Windows.
#   3. ComfyUI's queue was asked every time even while ComfyUI is off (2 s to give up).
#   4. Every heartbeat (cached 4 s) rebuilt the cluster summary, which scans all ~400 asset-queue jobs (~4 s).
# Fixes: find the newest log with one directory pass and remember it; keep only the last hour of those logs (the old
# tidy kept a whole day); read service states in the background; remember for 5 s that ComfyUI is off; build the
# cluster summary in the background and hand out the latest one. The values shown are the same, only fresher and faster.
import concurrent.futures as _speed_cf

_LHM = {'f': None, 'scan': 0.0}
def lhm_newest():
    """the log LibreHardwareMonitor is writing now: one directory pass (DirEntry carries the times on Windows), remembered"""
    now = time.time(); f = _LHM['f']
    if f and now - _LHM['scan'] < 30:
        try:
            if now - os.path.getmtime(f) < 15: return f
        except OSError: pass
    best, bm = None, 0.0
    try:
        with os.scandir(LHM_DIR) as it:
            for e in it:
                if e.name.startswith('LibreHardwareMonitorLog-') and e.name.endswith('.csv'):
                    try: m = e.stat().st_mtime
                    except OSError: continue
                    if m > bm: best, bm = e.path, m
    except OSError: pass
    _LHM.update(f=best, scan=now)
    return best


def read_cpu_sensors():
    """same as before (10_hardware_services.py), but finds the newest log with lhm_newest() instead of a glob of every file"""
    if DEMO:
        return [{'name': 'CPU 1', 'temp': 44, 'load': 18.0, 'watts': 41.2}, {'name': 'CPU 2', 'temp': 49, 'load': 9.5, 'watts': 33.0}], ''
    try:
        newest = lhm_newest()
        if not newest: return [], 'CPU temperatures need LibreHardwareMonitor running with "Log Sensors" on (Setup-HardwareLog).'
        if time.time() - os.path.getmtime(newest) > 120:
            return [], 'LibreHardwareMonitor is not logging right now, so CPU temperatures are unavailable.'
        with open(newest, newline='', encoding='utf-8', errors='replace') as f: rows = list(csv.reader(f))
        if len(rows) < 3: return [], ''
        ids, names, last = rows[0], rows[1], rows[-1]
        cpus = {}
        for i, sid in enumerate(ids):
            m = re.match(r'/(?:intel|amd)cpu/(\d+)/(temperature|load|power)/', sid or '')
            if not m or i >= len(last) or i >= len(names): continue
            key = {('temperature', 'CPU Package'): 'temp', ('load', 'CPU Total'): 'load', ('power', 'CPU Package'): 'watts'}.get((m.group(2), names[i]))
            if not key: continue
            try: cpus.setdefault(int(m.group(1)), {})[key] = round(float(last[i]), 1)
            except ValueError: pass
        return [dict(name='CPU %d' % (n + 1), **cpus[n]) for n in sorted(cpus)], ''
    except (OSError, csv.Error, IndexError) as e:
        return [], 'Could not read the hardware log: %s' % e


def lhm_tidy():
    """LibreHardwareMonitor starts a new log file very often: keep the newest 5 and the last hour (was: the last day)"""
    try:
        keep = lhm_newest(); now = time.time(); files = []
        with os.scandir(LHM_DIR) as it:
            for e in it:
                if e.name.startswith('LibreHardwareMonitorLog-') and e.name.endswith('.csv'):
                    try: files.append((e.stat().st_mtime, e.path))
                    except OSError: pass
        files.sort(); gone = 0
        for m, f in files[:-5]:
            if f != keep and now - m > 3600:
                try: os.remove(f); gone += 1
                except OSError: pass
        if gone: plog('hardware monitor: tidied %d old log files' % gone)
    except OSError: pass


# ---- service states: read in the background (in parallel), the status feed takes the latest
_SVC_CACHE = {'at': 0.0, 'data': None, 'busy': False}
_svc_state_ext_before_speed = svc_state_ext
def _svc_one(name):
    s = SERVICES[name]; p = PROCS.get(name); mine = p is not None and p.poll() is None
    up = svc_running(name)
    return {'name': name, 'title': s['title'], 'what': s['what'], 'up': up, 'starting': mine and not up and 'port' in s,
            'owned': mine or DEMO, 'note': SVC_NOTE.get(name, '')}
def _svc_refresh():
    if _SVC_CACHE['busy']: return
    _SVC_CACHE['busy'] = True
    try:
        names = list(SERVICES)
        with _speed_cf.ThreadPoolExecutor(max_workers=max(1, min(12, len(names)))) as ex: rows = list(ex.map(_svc_one, names))
        _SVC_CACHE.update(at=time.time(), data=rows)
    except Exception as e: plog('service states: %r' % e)
    finally: _SVC_CACHE['busy'] = False
def svc_state_ext():
    if DEMO: return _svc_state_ext_before_speed()
    d = _SVC_CACHE['data']
    if d is None or time.time() - _SVC_CACHE['at'] > 15: _svc_refresh(); d = _SVC_CACHE['data'] or []
    return [dict(x, note=SVC_NOTE.get(x['name'], x['note'])) for x in d]


# ---- ComfyUI's queue: while ComfyUI is off, remember that for 5 s instead of waiting 2 s on every ask
_COMFYQ = {'down_at': 0.0}
_comfy_queue_before_speed = comfy_queue
def comfy_queue():
    if not DEMO and time.time() - _COMFYQ['down_at'] < 5: return None
    q = _comfy_queue_before_speed()
    if q is None and not DEMO: _COMFYQ['down_at'] = time.time()
    return q


# ---- the cluster summary for every heartbeat: built in the background, the latest one handed out at once
_CLSUM = {'at': 0.0, 'data': None, 'busy': False}
_cluster_summary_before_speed = cluster_summary
def _clsum_refresh():
    if _CLSUM['busy']: return
    _CLSUM['busy'] = True
    try:
        _CLUSTER['at'] = 0.0                                   # the original's own 4 s cache: always build fresh here
        _CLSUM.update(at=time.time(), data=_cluster_summary_before_speed())
    except Exception as e: plog('cluster view: %r' % e)
    finally: _CLSUM['busy'] = False
def cluster_summary():
    if _CLSUM['data'] is None: _clsum_refresh()
    return _CLSUM['data']


def speed_loop():
    while True:
        try: _svc_refresh()
        except Exception: pass
        try:
            if time.time() - _CLSUM['at'] > 5: _clsum_refresh()
        except Exception: pass
        time.sleep(3)
ext_background(speed_loop)


# ---- the check that found all this: {"tool": "speed_profile"} (read-only)
def speed_profile(req):
    import cProfile, pstats, io, traceback
    out = {'threads': []}
    for k in range(int(req.get('samples', 3) or 0)):
        snap = []
        for tid, fr in sys._current_frames().items():
            st = traceback.extract_stack(fr)[-4:]
            snap.append(' <- '.join('%s:%d %s' % (os.path.basename(x.filename), x.lineno, x.name) for x in reversed(st)))
        out['threads'].append(sorted(snap)); time.sleep(1)
    t = time.time()
    with LOCK: pass
    out['lock_wait_s'] = round(time.time() - t, 3)
    t = time.time()
    with NODE_LOCK: pass
    out['node_lock_wait_s'] = round(time.time() - t, 3)
    for name, fn in (('state', state), ('cluster_summary', cluster_summary), ('read_cpu_sensors', read_cpu_sensors)):
        pr = cProfile.Profile(); t = time.time(); pr.enable()
        try: fn()
        except Exception as e: out[name + '_error'] = repr(e)[:300]
        pr.disable(); out[name + '_s'] = round(time.time() - t, 3)
        s = io.StringIO(); pstats.Stats(pr, stream=s).sort_stats('cumulative').print_stats(15)
        out[name] = s.getvalue()[-4000:]
    return out
ext_runner_tool('speed_profile', speed_profile)
