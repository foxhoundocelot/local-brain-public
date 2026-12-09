# ----------------------------------------------------------------------------- sensors + graphs for every PC (phone app 2.5 "Cluster" tab)
# A sample of every PC's sensors every 10 s (the hub from its own hardware reader, each Neuron from its heartbeat), one hour kept
# per PC in memory. The phone asks with the 'sensors' op and draws the graphs. Also the account limits from the phone
# (the hub is the master: the phone only asks it to change them, as the owner's own paired device).
SENS = {}                    # pc id -> deque of samples {t, cpu, ct, ram, bat, g: [[temp, util, watts, mem%], ...]}
SENS_LOCK = threading.Lock()
SENS_EVERY = 10
SENS_KEEP = 360


def _sens_add(pid, s):
    with SENS_LOCK:
        d = SENS.setdefault(pid, deque(maxlen=SENS_KEEP))
        if d and s['t'] - d[-1]['t'] < SENS_EVERY - 1: return
        d.append(s)


def sens_sample():
    t = time.time()
    gp = HW.get('gpus') or []
    ct = [c.get('temp') for c in (HW.get('cpus') or []) if c.get('temp') is not None]
    _sens_add('hub', {'t': t, 'cpu': HW.get('cpu_pct'), 'ct': max(ct) if ct else None,
                      'ram': round(HW['ram_used'] / HW['ram_total'] * 100, 1) if HW.get('ram_used') is not None and HW.get('ram_total') else None,
                      'bat': None, 'g': [[g.get('temp'), g.get('util'), g.get('watts'), round(g['mem'] / g['mem_total'] * 100, 1) if g.get('mem_total') else None] for g in gp]})
    for nid, live in list(NODES.items()):
        if not node_online(live): continue
        hw = (live.get('beat') or {}).get('hw') or {}
        _sens_add(nid, {'t': live.get('t') or t, 'cpu': hw.get('cpu'), 'ct': hw.get('cpu_temp'),
                        'ram': round(hw['ram_used'] / hw['ram_total'] * 100, 1) if hw.get('ram_used') is not None and hw.get('ram_total') else None,
                        'bat': hw.get('battery'),
                        'g': [[g.get('temp'), g.get('util'), g.get('watts'), round(g['mem'] / g['mem_total'] * 100, 1) if g.get('mem') is not None and g.get('mem_total') else None]
                              for g in (hw.get('gpus') or [])]})


def sens_loop():
    while True:
        try: sens_sample()
        except Exception as e: plog('sensor sample failed: %r' % e)
        time.sleep(SENS_EVERY)
ext_background(sens_loop)


def sens_now_hub():
    return {'cpu': HW.get('cpu_pct'), 'ram_used': HW.get('ram_used'), 'ram_total': HW.get('ram_total'),
            'cpus': [{k: c.get(k) for k in ('name', 'temp', 'load', 'watts')} for c in (HW.get('cpus') or [])],
            'gpus': [{k: g.get(k) for k in ('name', 'temp', 'util', 'watts', 'limit', 'mem', 'mem_total', 'fan')} for g in (HW.get('gpus') or [])],
            'net_down': HW.get('net_down'), 'net_up': HW.get('net_up'), 'time': HW.get('time')}


def sens_state(points=60):
    """every PC: live sensors and the last `points` samples (10 s apart), for the phone's graphs"""
    try: sens_sample()                                         # fresh even in --demo (no background loop there)
    except Exception: pass
    points = max(6, min(SENS_KEEP, int(points or 60)))
    out = []
    ids = [('hub', _sn('⟨HUB⟩'), True, sens_now_hub())]
    for nid, live in list(NODES.items()):
        b = live.get('beat') or {}; hw = b.get('hw') or {}
        now_ = {'cpu': hw.get('cpu'), 'cpu_temp': hw.get('cpu_temp'), 'cpu_name': hw.get('cpu_name'), 'ram_used': hw.get('ram_used'), 'ram_total': hw.get('ram_total'),
                'battery': hw.get('battery'), 'on_battery': hw.get('on_battery'), 'uptime_h': hw.get('uptime_h'),
                'gpus': [{k: g.get(k) for k in ('name', 'temp', 'util', 'watts', 'limit', 'mem', 'mem_total', 'fan')} for g in (hw.get('gpus') or [])],
                'disks': hw.get('disks') or [], 'net_down': hw.get('net_down'), 'net_up': hw.get('net_up'), 'phone': node_is_phone(nid)}
        ids.append((nid, node_label(nid) or b.get('name') or nid, node_online(live), now_))
    for pid, name, online, now_ in ids:
        with SENS_LOCK: h = list(SENS.get(pid) or [])[-points:]
        ng = max([len(s['g']) for s in h] + [len(now_.get('gpus') or [])] or [0])
        hist = {'t': [int(s['t']) for s in h], 'cpu': [s['cpu'] for s in h], 'ct': [s['ct'] for s in h], 'ram': [s['ram'] for s in h], 'bat': [s['bat'] for s in h],
                'g': [{'temp': [s['g'][i][0] if i < len(s['g']) else None for s in h], 'util': [s['g'][i][1] if i < len(s['g']) else None for s in h],
                       'watts': [s['g'][i][2] if i < len(s['g']) else None for s in h], 'mem': [s['g'][i][3] if i < len(s['g']) else None for s in h]} for i in range(ng)]}
        out.append({'id': pid, 'name': name, 'online': online, 'now': now_, 'hist': hist})
    return {'pcs': out, 'every_s': SENS_EVERY}


_phone_op_before_sens = phone_op
def phone_op(did, op, a):
    if op == 'sensors': return sens_state(a.get('points') or 60)
    if op == 'limits':
        USER_TL.id = OWNER_ID
        return _r_limits(None, {})
    if op == 'limits_set':
        USER_TL.id = OWNER_ID
        return limits_set(a.get('id'), a.get('limits') or {})
    return _phone_op_before_sens(did, op, a)


PHONE_CHANGES = tuple(PHONE_CHANGES) + ('limits_set',)
