# 94h_panel_drives_runner.py - Dec 6: two read-only ops for the status panel (wall board).
# 'drives': names for the Z440's drives (its drive picker list, <share>\Drives\drives.json) and which letter holds the cluster share,
#           so the board's Drives tile can say "Cluster drive" / "Asset drive" (free space itself comes from each PC's heartbeat).
#           Also the hub's own fixed drives (hub_disks), which the hub's sensors do not carry.
# 'runner': what the hub's task runner (Claude-Tasks\in) is doing right now: busy lanes, how long, the last job, how many wait.
PANEL_OPS = tuple(PANEL_OPS) + ('drives', 'runner')


def _drives_json_path():
    tries = []
    try:
        s = fm_share_root()
        if s: tries.append(os.path.join(s, 'Drives', 'drives.json'))
    except Exception: pass
    tries.append(r'N:\Drives\drives.json')
    for p in tries:
        try:
            if os.path.isfile(p): return p
        except OSError: pass
    return ''


def _hub_disks():
    """the hub's own fixed drives (its sensors carry none): same shape as a Neuron's heartbeat disks"""
    out = []
    if os.name != 'nt': return out
    import ctypes, shutil, string
    for L in string.ascii_uppercase[2:]:
        root = L + ':\\'
        try:
            if ctypes.windll.kernel32.GetDriveTypeW(root) != 3: continue
            u = shutil.disk_usage(root); out.append({'d': L + ':', 'free': round(u.free / 2**30, 1), 'total': round(u.total / 2**30, 1)})
        except OSError: continue
    return out


_DRV_CACHE = {'at': 0, 'v': None}
def phone_drives():
    if _DRV_CACHE['v'] is not None and time.time() - _DRV_CACHE['at'] < 120: return _DRV_CACHE['v']
    v = {'pc': '', 'cluster': '', 'drives': [], 'hub_disks': _hub_disks()}
    p = _drives_json_path()
    if p:
        try:
            with open(p, encoding='utf-8-sig') as f: d = json.load(f)
            v['pc'] = str(d.get('pc') or '')[:40]
            m = re.match(r'^([A-Za-z]):', str(d.get('cluster_folder') or ''))
            v['cluster'] = m.group(1).upper() if m else ''
            v['drives'] = [{'letter': str(x.get('letter') or '')[:1].upper(), 'label': str(x.get('label') or '')[:40], 'mode': 'rw' if x.get('mode') == 'rw' else 'ro'}
                           for x in (d.get('drives') or [])[:26] if isinstance(x, dict)]
        except Exception: pass
    try:                                                       # which Neuron is that PC (the board matches drives by node id)
        if v['pc']:
            for nid, live in list(NODES.items()):
                if str((live.get('beat') or {}).get('name') or '').upper() == v['pc'].upper(): v['node'] = nid; break
            if 'node' not in v and v['pc'].upper() == (socket.gethostname() or '').upper(): v['node'] = 'hub'
    except Exception: pass
    _DRV_CACHE.update(at=time.time(), v=v)
    return v


def phone_runner():
    s = runner_state()
    try: wait = len([f for f in os.listdir(TASK_IN) if f.lower().endswith('.json')])
    except OSError: wait = 0
    return {'busy': s.get('busy') or '', 'last': s.get('last') or '', 'waiting': wait,
            'lanes': [{'lane': l['lane'], 'busy': l['busy'], 'secs': l['secs'], 'last': l['last']} for l in s.get('lanes') or []]}


_phone_op_before_drv = phone_op
def phone_op(did, op, a):
    if op == 'drives': return phone_drives()
    if op == 'runner': return phone_runner()
    return _phone_op_before_drv(did, op, a)
