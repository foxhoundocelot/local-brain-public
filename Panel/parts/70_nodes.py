# ----------------------------------------------------------------------------- Neurons: other PCs as nodes (design: C:\LocalAI\Neuron\NEURON-SPEC.md)
# A node runs Neuron (C:\LocalAI\Neuron, copied to a USB stick). It calls in here every few seconds through the "node door":
# a small second web server on port 8191, open to the home network, that knows only two paths (/neuron/ping, /neuron/beat).
# The panel itself (8190) stays on this PC only. Local-Brain sends a node work by calling the node's own engine directly
# (LM Studio's OpenAI-style server on the Surface), at the address the heartbeat CAME FROM, never an address written in it.
# Commands to a node ride back on the heartbeat reply and must be in that node's own list of allowed actions.
NODE_PORT = PORT + 1          # 8191 normally
NODE_FILE = J(PANEL_DIR, 'nodes.json')            # remembered nodes: {id: {name, first_seen, last_seen, last_ip, approved, served, ...}}
NODES = {}                                        # live: {id: {'beat': cleaned heartbeat, 'ip': str, 't': time, 'results': [...]}}
NODE_CMDS = {}                                    # {id: [commands waiting for the next heartbeat]}
NODE_BUSY = {}                                    # {id: answers in progress from here}
NODE_STATS = {}                                   # {id: {'tps': last speed, 'last_used': 'HH:MM'}}
NODE_GIVEN = {}                                   # {id: time it was last handed work}: equally free nodes take turns
NODE_UNREACH = {}                                 # {id: {'until', 'why', 'at'}}: its chat engine could not be reached; skipped until 'until'
def clean_err(e):
    """a network error in plain words, with no [brackets] (chat notes are written in brackets)"""
    if isinstance(e, TimeoutError) and not isinstance(e, urllib.error.URLError): return 'took too long to answer'
    s = str(getattr(e, 'reason', None) or e)
    if '10060' in s or 'timed out' in s.lower(): return 'timed out connecting'
    if '10061' in s or 'refused' in s.lower(): return 'connection refused'
    if '10065' in s or '10051' in s or 'unreachable' in s.lower(): return 'no route to that PC'
    return re.sub(r'[\[\]<>]', '', s)[:100]
def node_unreach(nid, e):
    """its chat engine could not be reached (not just a bad answer): skip it for 2 minutes so every request
    does not wait ~20 s on it, and say why on its card"""
    with NODE_LOCK: NODE_UNREACH[nid] = {'until': time.time() + 120, 'why': clean_err(e), 'at': time.strftime('%H:%M:%S')}
def node_conn_failed(e):
    """True when the connection itself failed (not a slow or bad answer): only then is a node skipped for a while"""
    return isinstance(e, urllib.error.URLError) and not isinstance(e, urllib.error.HTTPError)
def node_unreach_now(nid):
    u = NODE_UNREACH.get(nid)
    return u if u and u['until'] > time.time() else None
NODE_LOCK = threading.RLock()
NODE_OFFLINE_S = 20
NODE_DOOR = {'tcp': False, 'udp': False, 'error': '', 'fw': None, 'fw_at': 0.0}
for _k, _v in (('nodes_on', True), ('nodes_ask', True),      # E4: a new PC waits for the owner's Accept (an existing panel-config.json keeps its own choice)
 ('node_judge', True), ('node_spare', True), ('node_busy', True), ('node_busy_medium', False)): CFG.setdefault(_k, _v)
LOCAL_BUSY = {'n': 0}
def local_busy_add(d):
    with LOCK: LOCAL_BUSY['n'] = max(0, LOCAL_BUSY['n'] + d)
def local_busy():
    """is Minerva writing an answer right now? (one sent from here, or any app, through its own counters)"""
    return LOCAL_BUSY['n'] > 0 or (LIVE.get('tps_now') or 0) > 0
def node_busy_ok(messages, level=None):
    """send this request to a Neuron because Minerva is busy? Light questions by default; medium too if switched on.
    Hard ones wait for the big model."""
    if not CFG.get('node_busy') or not local_busy() or not chat_nodes_ready(): return False
    level = level or difficulty(messages)[0]
    return level == 'light' or (level == 'medium' and CFG.get('node_busy_medium'))
_NODE_SAVED = {'d': None, 'dirty_at': 0.0}

def nodes_saved():
    with NODE_LOCK:
        if _NODE_SAVED['d'] is None: _NODE_SAVED['d'] = load_json(NODE_FILE, {}) or {}
        return _NODE_SAVED['d']
def nodes_flush(force=False):
    with NODE_LOCK:
        if _NODE_SAVED['d'] is not None and (force or _NODE_SAVED['dirty_at']):
            save_json(NODE_FILE, _NODE_SAVED['d']); _NODE_SAVED['dirty_at'] = 0.0
def _s(x, n): return re.sub(r'[\x00-\x1f]', '', str(x if x is not None else ''))[:n]
def _num(x):
    try: return None if x is None or isinstance(x, bool) else round(float(x), 1)
    except (TypeError, ValueError): return None

def _power_clean(pw):
    """Neuron 2.14: the PC's own watts and AC state. None when the Neuron is older (Glia then uses its guess table)."""
    if not isinstance(pw, dict) or _num(pw.get('watts')) is None or not (0 < _num(pw.get('watts')) < 5000): return None
    ac = pw.get('ac')
    return {'watts': _num(pw.get('watts')), 'cpu_w': _num(pw.get('cpu_w')), 'gpu_w': _num(pw.get('gpu_w')), 'base_w': _num(pw.get('base_w')),
            'ac': ac if isinstance(ac, bool) else None, 'src': pw.get('src') if pw.get('src') in ('est', 'ini') else 'est',
            'cpu_src': pw.get('cpu_src') if pw.get('cpu_src') in ('est', 'ini', 'lhm') else 'est', 'class': _s(pw.get('class'), 40)}

def node_clean(b):
    """keeps only the fields Local-Brain uses, with sane sizes and types (a heartbeat is untrusted input)"""
    roles = []
    for r in (b.get('roles') or [])[:8]:
        if not isinstance(r, dict): continue
        try: port = int(r.get('port') or 0)
        except (TypeError, ValueError): port = 0
        path = str(r.get('path') or '/v1')
        if not re.match(r'^/[\w./-]{0,40}$', path) or '..' in path: path = '/v1'
        try: ctx = int(r.get('ctx')) if r.get('ctx') is not None else None
        except (TypeError, ValueError): ctx = None
        hints = {}
        for k, v in list((r.get('hints') or {}).items())[:8] if isinstance(r.get('hints'), dict) else []:
            if isinstance(v, list): hints[_s(k, 100)] = [t for t in (str(x) for x in v[:6]) if t in ('light', 'medium', 'hard', 'code', 'vision')]
        roles.append({'role': _s(r.get('role'), 20), 'engine': _s(r.get('engine'), 30), 'port': port if 0 < port < 65536 else 0, 'path': path, 'hints': hints,
                      'models': [_s(m, 100) for m in (r.get('models') or [])[:20] if isinstance(m, str)],
                      'state': r.get('state') if r.get('state') in ('ready', 'down', 'starting', 'no model', 'paused', 'local only', 'standby', 'drawing') else 'down', 'busy': bool(r.get('busy')), 'ctx': ctx,
                      'max_jobs': max(1, min(4, int(r.get('max_jobs') or 1))) if str(r.get('max_jobs') or '1').isdigit() else 1})
    hw = b.get('hw') if isinstance(b.get('hw'), dict) else {}
    gpus = [{'name': _s(g.get('name'), 40), 'temp': _num(g.get('temp')), 'util': _num(g.get('util')), 'mem': _num(g.get('mem')), 'mem_total': _num(g.get('mem_total')),
             'watts': _num(g.get('watts')), 'limit': _num(g.get('limit')), 'fan': _num(g.get('fan'))}
            for g in (hw.get('gpus') or [])[:8] if isinstance(g, dict)]
    extra = b.get('extra') if isinstance(b.get('extra'), dict) else {}
    net = b.get('net') if isinstance(b.get('net'), dict) else {}
    upd = b.get('upd') if isinstance(b.get('upd'), dict) else {}
    pic = b.get('pic') if isinstance(b.get('pic'), dict) else None
    if pic: pic = {'job': _s(pic.get('job'), 64), 'name': _s(pic.get('name'), 64), 'step': _s(pic.get('step'), 40), 'secs': _num(pic.get('secs')), 'done': _num(pic.get('done'))}
    if len(json.dumps(extra)) > 2000: extra = {'note': 'plug-in status too big to show'}
    return {'name': _s(b.get('name'), 40) or 'NODE', 'neuron': _s(b.get('neuron'), 12), 'os': _s(b.get('os'), 60), 'arch': _s(b.get('arch'), 20),
            'profile': _s(b.get('profile'), 40), 'profile_title': _s(b.get('profile_title'), 100), 'work_on_battery': bool(b.get('work_on_battery')),
            'roles': roles, 'hw': {'cpu': _num(hw.get('cpu')), 'cpu_temp': _num(hw.get('cpu_temp')), 'temp_src': hw.get('temp_src') if hw.get('temp_src') in ('lhm', 'approx') else '', 'ram_used': _num(hw.get('ram_used')), 'ram_total': _num(hw.get('ram_total')),
                                   'battery': _num(hw.get('battery')), 'on_battery': bool(hw.get('on_battery')), 'gpus': gpus,
                                   'ac': hw.get('ac') if isinstance(hw.get('ac'), bool) else None, 'power': _power_clean(hw.get('power')),     # Neuron 2.14
                                   'net_down': _num(hw.get('net_down')), 'net_up': _num(hw.get('net_up')), 'uptime_h': _num(hw.get('uptime_h')),
                                   'cpu_name': _s(hw.get('cpu_name'), 48), 'pagefile_gb': _num(hw.get('pagefile_gb')),     # E4: for E2's routing
                                   'disks': [{'d': _s(k.get('d'), 3), 'free': _num(k.get('free')), 'total': _num(k.get('total'))}
                                             for k in (hw.get('disks') or [])[:8] if isinstance(k, dict)]},
            'actions': [_s(a, 40) for a in (b.get('actions') or [])[:30] if isinstance(a, str)], 'extra': extra,
            'net': {'hub_ms': _num(net.get('hub_ms')), 'hub_avg': _num(net.get('hub_avg')), 'hub_max': _num(net.get('hub_max'))},
            'link': {'beat_every': _num((b.get('link') or {}).get('beat_every')) if isinstance(b.get('link'), dict) else None,
                     'slow': bool((b.get('link') or {}).get('slow')) if isinstance(b.get('link'), dict) else False},
            'upd': {'state': _s(upd.get('state'), 30), 'note': _s(upd.get('note'), 200), 'sha': _s(upd.get('sha'), 16), 'at': _s(upd.get('at'), 20)}, 'pic': pic,
            'tags': [_s(t, 20) for t in (b.get('tags') or [])[:12] if isinstance(t, str)],     # E4: jobs ticked in this PC's profile (bench, storage)
            'pair': {'code': _s((b.get('pair') or {}).get('code'), 8), 'pinned': bool((b.get('pair') or {}).get('pinned')),
                     'broken': (b.get('pair') or {}).get('broken') if (b.get('pair') or {}).get('broken') in ('missing', 'unreadable') else ''} if isinstance(b.get('pair'), dict) else None,     # E4; 2.14: A45
            'access': (lambda ac: {'read': [_s(x, 200) for x in (ac.get('read') or [])[:20]], 'work': _s(ac.get('work'), 200), 'files': _num(ac.get('files')),
                                   'busy': bool(ac.get('busy')), 'note': _s(ac.get('note'), 120), 'at': _s(ac.get('at'), 20)})(b.get('access') if isinstance(b.get('access'), dict) else {})}

def node_beat(ip, b):
    nid = str(b.get('id') or '')
    if not re.match(r'^[\w-]{4,64}$', nid): raise ValueError('bad node id')
    beat = node_clean(b)
    with NODE_LOCK:
        saved = nodes_saved(); rec = saved.get(nid)
        if rec is None:
            rec = saved[nid] = {'name': beat['name'], 'first_seen': time.strftime('%Y-%m-%d %H:%M'), 'approved': not CFG.get('nodes_ask'), 'served': 0}
            _NODE_SAVED['dirty_at'] = time.time()
            plog('Neuron: new node %s at %s%s' % (beat['name'], ip, '' if rec['approved'] else ' (waiting for you to accept it on the Neurons page)'))
        if rec.get('name') != beat['name'] or rec.get('last_ip') != ip: rec.update(name=beat['name'], last_ip=ip); _NODE_SAVED['dirty_at'] = time.time()
        rec['last_seen'] = time.strftime('%Y-%m-%d %H:%M')
        if rec.get('approved') and beat.get('tags'):                    # E4: a PC's own jobs (bench, storage) go into site.json once accepted
            pc = SITE.setdefault('pcs', {}).setdefault(beat['name'].upper(), {})
            new = sorted(set(pc.get('tags') or []) | set(beat['tags']))
            if new != sorted(pc.get('tags') or []): pc['tags'] = new; site_save(); plog('site.json: %s does %s' % (beat['name'], ', '.join(new)))
        live = NODES.get(nid) or {}
        was_on = live and time.time() - live.get('t', 0) < NODE_OFFLINE_S
        results = [{'cmd': _s(x.get('cmd'), 20), 'ok': bool(x.get('ok')), 'note': _s(x.get('note'), 300), 'at': now()} for x in (b.get('results') or [])[:10] if isinstance(x, dict)]
        NODES[nid] = {'beat': beat, 'ip': ip, 't': time.time(), 'results': (results + live.get('results', []))[:10]}
        if not was_on and live: plog('Neuron: %s is back (%s)' % (beat['name'], ip))
        for x in results: plog('Neuron %s: %s %s %s' % (beat['name'], x['cmd'], 'ok' if x['ok'] else 'failed', x['note'][:120]))
        for x in (b.get('results') or [])[:10]:                     # output of signed "run" commands (Neuron 1.9)
            if isinstance(x, dict) and str(x.get('cmd') or '').startswith('f'): xfer_result(x)        # v31: a pushed file arrived (or not)
            if isinstance(x, dict) and str(x.get('cmd') or '').startswith('r'):
                NODE_RUN_RESULTS[_s(x.get('cmd'), 20)] = {'ok': bool(x.get('ok')), 'note': _s(x.get('note'), 300), 'out': str(x.get('out') or '')[-16000:],
                                                          'code': x.get('code'), 'secs': x.get('secs'), 'at': now()}
        while len(NODE_RUN_RESULTS) > 50: NODE_RUN_RESULTS.pop(next(iter(NODE_RUN_RESULTS)))
        cmds = [cmd_sign(nid, beat, c) for c in (NODE_CMDS.pop(nid, []) if rec.get('approved') else [])]
        st = NODE_STATS.get(nid, {})
        reply = {'ok': True, 'hub': (socket.gethostname() or 'Local-Brain').upper(), 'accepted': bool(rec.get('approved')), 'beat_s': 5, 'commands': cmds,
                 'pair': pair_code(),                                              # E4: the node pins the hub's key once accepted, if the codes match
                 'stats': {'roles': {'chat': {'served': rec.get('served', 0), 'tps': st.get('tps_now') or st.get('tps') or rec.get('tps'),
                                              'live': bool(st.get('tps_now')), 'last_used': st.get('last_used') or rec.get('last_used', ''),
                                              'ttft': st.get('ttft') or rec.get('ttft'),
                                              'best': (rec.get('best') or {}).get(st.get('last_model') or rec.get('last_model') or '')}},
                           'ping': node_ping_sum(nid)},
                 'update': neuron_update_offer(nid, rec, beat.get('neuron'))}
        if (beat.get('upd') or {}).get('state') in ('restarting', 'up to date') and nid in NODE_UPDATE_NOW: NODE_UPDATE_NOW.discard(nid)
    if _NODE_SAVED['dirty_at'] and time.time() - _NODE_SAVED['dirty_at'] > 0: nodes_flush()
    if reply.get('accepted') and b.get('cluster'):                  # Neuron 1.8+ asks for it (its Cluster tab)
        try: reply['cluster'] = cluster_summary()
        except Exception as e: plog('cluster view: %r' % e)
    return reply

# ----------------------------------------------------------------------------- the cluster view for every Neuron (v29)
# Each heartbeat reply carries a small read-only summary of the whole cluster (this PC's GPUs, the asset queue, every
# Neuron's state), so the Cluster tab in any Neuron's window shows the entire system. Only approved nodes get it. No keys,
# no addresses, no file paths, nothing that can be acted on: just names, states, temperatures and progress.
_CLUSTER = {'at': 0.0, 'data': None}
def _gpu_short(g):
    return {'name': _s(g.get('name'), 40).replace('NVIDIA ', '').replace('GeForce ', ''), 'temp': g.get('temp'), 'util': g.get('util'),
            'mem': g.get('mem'), 'mem_total': g.get('mem_total'), 'watts': g.get('watts')}
def cluster_summary():
    if _CLUSTER['data'] is not None and time.time() - _CLUSTER['at'] < 4: return _CLUSTER['data']
    with LOCK: hw = dict(HW)
    q = None if DEMO else queue_now(); qj = []
    try:
        for j in queue_jobs():
            if j['stage'] == 'done' or j['failed']: continue
            qj.append({'name': j['name'], 'stage': j['stage'], 'where': j.get('where', ''), 'pct': j.get('pct'), 'step_pct': j.get('step_pct')})
    except Exception: pass
    nodes = []
    for n in node_list():
        if not n['approved']: continue
        b_hw = n.get('hw') or {}
        roles = [{'role': r.get('role'), 'engine': r.get('engine'), 'state': r.get('state'), 'note': _s(r.get('note'), 120)} for r in (n.get('roles') or [])]
        pk = ((NODES.get(n['id']) or {}).get('beat') or {}).get('pic') or {}
        nodes.append({'name': node_label(n['id']), 'pc': n['name'], 'online': n['online'], 'neuron': n.get('neuron', ''), 'last_seen': n.get('last_seen', ''),
                      'cpu': b_hw.get('cpu'), 'cpu_temp': b_hw.get('cpu_temp'), 'temp_src': b_hw.get('temp_src'), 'ram_used': b_hw.get('ram_used'), 'ram_total': b_hw.get('ram_total'), 'on_battery': b_hw.get('on_battery'),
                      'gpus': [_gpu_short(g) for g in (b_hw.get('gpus') or [])][:4], 'roles': roles, 'busy': n.get('busy', 0), 'tps_now': n.get('tps_now'),
                      'drawing': {'name': pk.get('name'), 'step': pk.get('step'), 'secs': pk.get('secs')} if pk.get('job') else None,
                      'upd': (n.get('upd') or {}).get('state', '')})
    cx = None
    try:
        c = cortex_now()
        if c: cx = {'problems': [str(x)[:140] for x in (c.get('problems') or [])][:8]}
    except Exception: pass
    _ct = [c.get('temp') for c in (hw.get('cpus') or []) if c.get('temp') is not None]     # v46d: the Dell's Xeons, from LibreHardwareMonitor's log
    data = {'at': now(), 'hub': {'name': (socket.gethostname() or 'Local-Brain').upper(), 'cpu': hw.get('cpu_pct'), 'ram_used': hw.get('ram_used'),
                                 'cpu_temp': round(max(_ct)) if _ct else None, 'temp_src': 'lhm' if _ct else '',
                                 'ram_total': hw.get('ram_total'), 'gpus': [_gpu_short(g) for g in (hw.get('gpus') or [])]},
            'queue': {'now': {'name': q['name'], 'step': q['step'], 'mins': round((time.time() - q['since']) / 60)} if q else None, 'jobs': qj[:12], 'left': len(qj)},
            'pictures': {'done': PIC_STATS['done'], 'failed': PIC_STATS['failed'], 'last': PIC_STATS['last']},
            'nodes': nodes, 'storage': cx}
    _CLUSTER.update(at=time.time(), data=data)
    return data
def node_offline_limit(live):
    """v31d: a node is offline after 3 missed heartbeats on ITS link (a PC behind two access points and a mesh can take
    10-30 s per heartbeat), never less than NODE_OFFLINE_S and never more than 150 s"""
    b = (live or {}).get('beat') or {}; ln = b.get('link') if isinstance(b.get('link'), dict) else {}
    every = _num(ln.get('beat_every')) or 5; rtt = (_num((b.get('net') or {}).get('hub_avg')) or 0) / 1000.0
    return max(NODE_OFFLINE_S, min(150, 3 * (every + rtt)))
def node_online(live): return bool(live) and time.time() - live.get('t', 0) < node_offline_limit(live)
def node_link_note(live):
    b = (live or {}).get('beat') or {}; avg = _num((b.get('net') or {}).get('hub_avg'))
    if avg and avg > 1500: return 'slow link: heartbeats take %.0f s (Neuron 2.1+ slows its heartbeat down and stays online)' % (avg / 1000.0)
    return ''
def node_list():
    with NODE_LOCK:
        saved = dict(nodes_saved()); out = []
        for nid, rec in saved.items():
            live = NODES.get(nid) or {}; b = live.get('beat') or {}
            on = node_online(live)
            out.append({'id': nid, 'name': rec.get('name') or b.get('name') or nid[:8], 'online': on, 'approved': bool(rec.get('approved')), 'pair': b.get('pair'),
                        'ip': live.get('ip') or rec.get('last_ip', ''), 'last_seen': rec.get('last_seen', ''), 'first_seen': rec.get('first_seen', ''),
                        'served': rec.get('served', 0), 'tps': (NODE_STATS.get(nid) or {}).get('tps') or rec.get('tps'), 'busy': NODE_BUSY.get(nid, 0),
                        'tps_now': (NODE_STATS.get(nid) or {}).get('tps_now'),
                        'ping': node_ping_sum(nid) if on else None, 'net': b.get('net', {}) if on else {},
                        'ttft': (NODE_STATS.get(nid) or {}).get('ttft') or rec.get('ttft'),
                        'beat_age': round(time.time() - live['t'], 1) if live.get('t') else None,
                        'upd': b.get('upd', {}) if on else {}, 'update_asked': nid in NODE_UPDATE_NOW, 'link_note': node_link_note(live) if on else '',
                        'speed': node_speed(nid, rec, b if on else {}),
                        'profile': b.get('profile', ''), 'profile_title': b.get('profile_title', ''), 'os': b.get('os', ''), 'arch': b.get('arch', ''),
                        'neuron': b.get('neuron', ''), 'roles': b.get('roles', []) if on else [], 'hw': b.get('hw', {}) if on else {},
                        'actions': b.get('actions', []) if on else [], 'extra': b.get('extra', {}) if on else {}, 'results': live.get('results', [])[:5], 'access': b.get('access', {}) if on else {},
                        'usable': bool(node_pick_ok(nid, live, rec, True)),
                        'problem': ('This PC could not reach its LM Studio at %s (%s, %s). On that PC: network set to Private, and port %s open?'
                                    % (live.get('ip', '?'), (node_unreach_now(nid) or {}).get('why'), (node_unreach_now(nid) or {}).get('at'),
                                       (node_chat_role(live) or {}).get('port', 1234))) if node_unreach_now(nid) and on else '',
                        'scores': {m: {'passed': v.get('passed'), 'total': v.get('total'), 'seconds': v.get('seconds'), 'at': v.get('at')} for m, v in node_scores(nid).items()}})
    out.sort(key=lambda n: (not n['online'], n['name'].lower()))
    return out

def node_speed(nid, rec, beat):
    """speed now (or last) against the best this model has done on this PC, and whether the GPU's memory is full.
    A model that no longer fits in GPU memory spills into system RAM and runs several times slower."""
    st = NODE_STATS.get(nid) or {}
    model = st.get('last_model') or rec.get('last_model') or ''
    best = (rec.get('best') or {}).get(model)
    now_t = st.get('tps_now') or st.get('tps') or rec.get('tps')
    gp = [g for g in ((beat.get('hw') or {}).get('gpus') or []) if g.get('mem_total')]
    full = any(g.get('mem') and g['mem'] / g['mem_total'] >= 0.95 for g in gp)
    pct = round(now_t / best * 100) if now_t and best else None
    note = ''
    if full and pct is not None and pct < 60: note = 'likely spilling into system RAM (GPU memory full, %d%% of best speed)' % pct
    elif full: note = 'GPU memory full: more would spill into system RAM'
    elif pct is not None and pct < 60: note = 'running at %d%% of its best: something else may be using the GPU' % pct
    return {'model': model.split('/')[-1], 'now': now_t, 'best': best, 'pct': pct, 'vram_full': full, 'note': note}
CORTEX_ALERTS = {'seen': {}, 'log': []}      # problem text -> first seen; log = last 30 changes (shown on the Storage tile)
def cortex_watch_loop():
    """every 30 s: logs drive problems Cortex reports the moment they appear or clear, so a failing drive is in panel.log
    (and in the Storage tile's history) even when nobody was looking at the top strip"""
    while True:
        time.sleep(30)
        try:
            c = cortex_now()
            if not c: continue
            now_p = set(str(x) for x in (c.get('problems') or []))
            for x in sorted(now_p - set(CORTEX_ALERTS['seen'])):
                CORTEX_ALERTS['seen'][x] = time.strftime('%m-%d %H:%M'); CORTEX_ALERTS['log'] = (CORTEX_ALERTS['log'] + [time.strftime('%m-%d %H:%M') + '  ' + x])[-30:]
                plog('Cortex ALERT: %s' % x)
            for x in sorted(set(CORTEX_ALERTS['seen']) - now_p):
                CORTEX_ALERTS['seen'].pop(x, None); CORTEX_ALERTS['log'] = (CORTEX_ALERTS['log'] + [time.strftime('%m-%d %H:%M') + '  cleared: ' + x])[-30:]
                plog('Cortex: cleared - %s' % x)
        except Exception as e: plog('Cortex watch: %s' % e)
def cortex_now():
    """the storage summary from a linked Cortex node (the Z440), for Local-Brain's own top strip; None when none is linked"""
    with NODE_LOCK:
        for nid, live in NODES.items():
            cx = ((live.get('beat') or {}).get('extra') or {}).get('cortex')
            if node_online(live) and isinstance(cx, dict):
                return dict(cx, node=(live.get('beat') or {}).get('name', ''), since={x: CORTEX_ALERTS['seen'].get(str(x), '') for x in (cx.get('problems') or [])[:10]},
                            history=CORTEX_ALERTS['log'][-8:])
    return None
def node_chat_role(live):
    return next((r for r in (live.get('beat') or {}).get('roles', []) if r['role'] == 'chat' and r['state'] == 'ready' and r['models'] and r['port']), None)
def node_pick_ok(nid, live, rec, even_unreachable=False):
    if not CFG.get('nodes_on') or not rec or not rec.get('approved') or not node_online(live): return None
    if not even_unreachable and node_unreach_now(nid): return None
    b = live['beat']
    if b['hw'].get('on_battery') and not b.get('work_on_battery'): return None
    return node_chat_role(live)
def chat_nodes_ready(even_unreachable=False):
    """[(id, name, role)] nodes that can take a chat request right now, least recently used first. A node works on one
    request at a time (a laptop's LM Studio answers them one by one and swaps models between them, so a second request
    only waits behind the first). even_unreachable=True (a node picked by name): also nodes marked unreachable or busy."""
    with NODE_LOCK:
        saved = nodes_saved(); out = []
        for nid, live in NODES.items():
            r = node_pick_ok(nid, live, saved.get(nid), even_unreachable)
            if r and (even_unreachable or NODE_BUSY.get(nid, 0) < int(r.get('max_jobs') or 1)): out.append((nid, live['beat']['name'], r))
    out.sort(key=lambda x: (NODE_BUSY.get(x[0], 0) / float(x[2].get('max_jobs') or 1), node_eta(x[0]), NODE_GIVEN.get(x[0], 0)))
    return out
def node_eta(nid):
    """v32e: about how many seconds this node takes for a ~300-word answer (its first-word wait + 400 tokens at its measured
    speed). Free nodes are tried fastest first; a node drawing a picture right now counts as slow (it shares the card)."""
    rec = nodes_saved().get(nid) or {}; st = NODE_STATS.get(nid) or {}
    tps = st.get('tps') or rec.get('tps'); ttft = st.get('ttft') or rec.get('ttft') or 3
    eta = (float(ttft) + 400.0 / float(tps)) if tps else 600.0
    if (((NODES.get(nid) or {}).get('beat') or {}).get('pic') or {}).get('job'): eta += 300
    return eta
CFG.setdefault('node_wait_s', 20)
def chat_nodes_wait():
    """like chat_nodes_ready(), but when every usable Neuron is busy, waits up to node_wait_s seconds for one to free up
    (a few seconds' wait beats falling back to a slower or paid answer). Returns [] at once when no Neuron could take it."""
    ready = chat_nodes_ready()
    if ready: return ready
    with NODE_LOCK:                                # is any reachable Neuron merely busy (worth waiting for)?
        saved = nodes_saved()
        busy = any(node_pick_ok(nid, live, saved.get(nid)) for nid, live in NODES.items())
    if not busy: return []
    t0 = time.time(); limit = float(CFG.get('node_wait_s') or 0)
    while time.time() - t0 < limit:
        time.sleep(0.5)
        ready = chat_nodes_ready()
        if ready:
            plog('Neuron: waited %.0f s for a free node' % (time.time() - t0)); return ready
    return []
def node_scores(nid):
    """{model: scorecard} measured for this node (Neurons page: Score models)"""
    cards = load_json(SCORE_FILE, {})
    return {k.split('|', 2)[2]: v for k, v in cards.items() if k.startswith('node|%s|' % nid)}
def node_best(nid, models):
    sc = node_scores(nid)
    rated = [m for m in models if m in sc]
    if not rated: return None
    return max(rated, key=lambda m: (sc[m].get('passed', 0), -(sc[m].get('seconds') or 1e9)))
def node_pick_model(nid, role, messages):
    """(model, why): picks the node model for this request. The profile's good_for hints decide by request type
    (pictures, code, light / medium / hard from the difficulty cheat sheet); a tie, or no hint, goes to the model with
    the best scorecard on this node; with no scores yet, the first model the node offers."""
    models = [m for m in role['models'] if 'embed' not in m.lower()] or role['models']
    hints = role.get('hints') or {}
    pics = any(isinstance(m.get('content'), list) and any(isinstance(x, dict) and x.get('type') in ('image_url', 'input_image') for x in m['content']) for m in messages)
    level, score, reasons = difficulty(messages)
    q = next((m.get('content') for m in reversed(messages) if m.get('role') == 'user' and isinstance(m.get('content'), str)), '') or ''
    code = any(w in q.lower() for w in diff_sheet().get('code_words', [])) or '```' in q
    want = ['vision'] if pics else (['code'] if code and level != 'light' else []) + [level]
    for tag in want:
        cands = [m for m in models if tag in (hints.get(m) or [])]
        if cands:
            best = node_best(nid, cands) if len(cands) > 1 else cands[0]
            return best or cands[0], '%s request' % ('a picture' if tag == 'vision' else 'a ' + tag)
    best = node_best(nid, models)
    if best: return best, 'best scorecard on this node'
    return models[0], 'first model the node offers (no scores yet)'
NODE_SCORE = {}            # {node id: {'name', 'done', 'total', 'running'}}: several nodes can be scored at once (the big test)
def node_score_run(nid):
    if (NODE_SCORE.get(nid) or {}).get('running'): raise RuntimeError('Already scoring that node.')
    r = next((x for x in chat_nodes_ready(True) if x[0] == nid), None)
    if not r: raise RuntimeError('That node is not ready to chat.')
    _, name, role = r
    models = [m for m in role['models'] if 'embed' not in m.lower()][:4]
    st = NODE_SCORE[nid] = {'name': name, 'running': True, 'done': 0, 'total': len(models) * len(SCORE_TESTS), 'started': time.strftime('%H:%M')}
    def work():
        try:
            for m in models:
                res, t00 = [], time.time()
                for tname, prompt, check in SCORE_TESTS:
                    t0 = time.time()
                    try: a = node_chat_once([{'role': 'user', 'content': prompt}], nid, max_tokens=400, timeout=600, model=m)[0]; ok = bool(check(a))
                    except Exception as e: a, ok = 'error: %s' % e, False
                    res.append({'name': tname, 'ok': ok, 'secs': round(time.time() - t0, 1), 'answer': a[:300]}); st['done'] += 1
                with LOCK:          # several nodes may finish at once: read-change-write in one go
                    cards = load_json(SCORE_FILE, {})
                    cards['node|%s|%s' % (nid, m)] = {'at': time.strftime('%Y-%m-%d %H:%M'), 'node': name, 'model': m, 'passed': sum(x['ok'] for x in res), 'total': len(res),
                                                      'seconds': round(time.time() - t00, 1), 'tps': (NODE_STATS.get(nid) or {}).get('tps'), 'results': res}
                    save_json(SCORE_FILE, cards)
                plog('scorecard Neuron %s %s: %d/%d in %.0f s' % (name, m, cards['node|%s|%s' % (nid, m)]['passed'], len(res), time.time() - t00))
        except Exception as e: plog('node scorecard failed: %s' % e)
        finally: st['running'] = False; st['ended'] = time.strftime('%H:%M')
    threading.Thread(target=work, daemon=True).start()
    return 'Scoring %d model(s) on %s with %d prompts each. The node swaps models as it goes, so give it a few minutes.' % (len(models), name, len(SCORE_TESTS))

NODE_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))      # home network only: skip Windows proxy lookups
def node_score_all():
    """the big test: score every ready node at the same time (each node works through its own models)"""
    ready = chat_nodes_ready()
    if not ready: raise RuntimeError('No node is ready to chat.')
    started, skipped = [], []
    for nid, name, _ in ready:
        try: node_score_run(nid); started.append(name)
        except RuntimeError as e: skipped.append('%s (%s)' % (name, e))
    plog('big test: scoring %s at once' % ', '.join(started))
    return 'Scoring %d node(s) at once: %s.%s Every node swaps through its models, so give it several minutes; results show on each card.' % (
        len(started), ', '.join(started), (' Skipped: ' + '; '.join(skipped) + '.') if skipped else '')

def node_url(nid, role):
    with NODE_LOCK: ip = (NODES.get(nid) or {}).get('ip')
    if not ip: raise RuntimeError('That node is not online.')
    return 'http://%s:%d%s/chat/completions' % (ip, role['port'], role['path'])
def node_probe(nid, role):
    """a 3-second connection check before sending work: on a home network a reachable PC answers in milliseconds,
    while a blocked port otherwise costs Windows' ~21 s connect timeout. Raises URLError (a connection failure)."""
    with NODE_LOCK: ip = (NODES.get(nid) or {}).get('ip')
    try: socket.create_connection((ip, int(role['port'])), 3).close()
    except OSError as e: raise urllib.error.URLError(e)
def node_done(nid, ok, tokens=0, secs=0.0, tin=0, model=''):
    with NODE_LOCK:
        NODE_BUSY[nid] = max(0, NODE_BUSY.get(nid, 1) - 1)
        if ok:
            NODE_UNREACH.pop(nid, None)
            rec = nodes_saved().get(nid)
            st = NODE_STATS.setdefault(nid, {}); st['last_used'] = time.strftime('%H:%M')
            if tokens and secs > 0.2: st['tps'] = round(tokens / secs, 1)
            if model: st['last_model'] = model
            if rec is not None:                           # kept in nodes.json so the speed survives a restart
                rec['served'] = rec.get('served', 0) + 1; rec['last_used'] = st['last_used']
                if st.get('tps'): rec['tps'] = st['tps']
                if st.get('tps') and model and tokens >= 40:          # best speed per model (short answers time badly)
                    best = rec.setdefault('best', {})
                    if st['tps'] > (best.get(model) or 0): best[model] = st['tps']
                    rec['last_model'] = model
                _NODE_SAVED['dirty_at'] = time.time()
        else:
            live = NODES.get(nid)
            r = node_chat_role(live) if live else None
            if r: r['state'] = 'down'                     # until its next heartbeat says otherwise
    if ok:
        usage_add('local', 'node_answers', secs)
        try:
            with NODE_LOCK: nm = (nodes_saved().get(nid) or {}).get('name') or nid[:8]
            node_tok_log(nid, nm, model, tokens, tin, secs)
        except Exception as e: plog('node token log failed: %s' % e)

def node_chat_once(messages, nid=None, max_tokens=2048, timeout=300, model=None):
    """one whole answer from a node. Returns (text, node name, node id, model). model=None: picked for the request. Raises RuntimeError."""
    ready = chat_nodes_ready(True) if nid else chat_nodes_wait()
    if nid: ready = [x for x in ready if x[0] == nid]
    if not ready: raise RuntimeError('No Neuron node is ready to chat.')
    nid, name, role = ready[0]
    if model not in role['models']: model = node_pick_model(nid, role, messages)[0]
    with NODE_LOCK: NODE_BUSY[nid] = NODE_BUSY.get(nid, 0) + 1; NODE_GIVEN[nid] = time.time()
    t0 = time.time()
    try:
        node_probe(nid, role)
        req = urllib.request.Request(node_url(nid, role), headers={'Content-Type': 'application/json', 'User-Agent': 'Local-Brain'},
                                     data=json.dumps({'model': model, 'messages': messages, 'max_tokens': max_tokens, 'temperature': 0.4, 'stream': False}).encode())
        with NODE_OPENER.open(req, timeout=timeout) as r: d = json.loads(r.read().decode('utf-8', 'replace'))
        ans = (d.get('choices') or [{}])[0].get('message', {}).get('content') or ''
        if not isinstance(ans, str) or not ans.strip(): raise ValueError('empty answer')
    except Exception as e:
        node_done(nid, False)
        if node_conn_failed(e): node_unreach(nid, e); raise RuntimeError('Neuron %s could not be reached: %s' % (name, clean_err(e)))
        raise RuntimeError('Neuron %s could not answer: %s' % (name, clean_err(e)))
    u = d.get('usage') or {}
    toks = u.get('completion_tokens') or guess_tokens(ans)
    node_done(nid, True, toks, time.time() - t0, u.get('prompt_tokens') or msg_chars(messages) // 4, model)
    return ans, name, nid, model

def cmd_sign(nid, beat, c):
    """audit A33: every plain command gets csig (Neuron 2.10.4 refuses commands without it); signed ones (run, files, help,
    get_file) already carry their own signature in args. If signing is stopped (no key), the command goes unsigned and
    a 2.10.4 Neuron refuses it - better than a fake hub's commands being run."""
    try:
        if not isinstance(c, dict) or 'csig' in c: return c
        args = c.get('args') if isinstance(c.get('args'), dict) else {}
        c = dict(c, csig=signed({'k': 'cmd', 'cid': str(c.get('cmd')), 'node': str((beat or {}).get('id') or nid), 'exp': int(time.time()) + 900,
                                 'action': str(c.get('action')), 'args': hashlib.sha256(json.dumps(args, sort_keys=True, separators=(',', ':')).encode('utf-8')).hexdigest()}))
    except Exception as e: plog('Neuron command not signed (%s): %s' % (c.get('action') if isinstance(c, dict) else '?', e))
    return c
def node_cmd(nid, action, args=None):
    with NODE_LOCK:
        live = NODES.get(nid)
        if not node_online(live): raise RuntimeError('That node is offline.')
        if action not in live['beat'].get('actions', []): raise RuntimeError('That node does not allow "%s".' % action)
        cid = 'c%d' % int(time.time() * 1000 % 1e9)
        NODE_CMDS.setdefault(nid, []).append({'cmd': cid, 'action': action, 'args': args or {}})
    return 'Sent to the node; it runs on its next heartbeat (a few seconds).'

# ----------------------------------------------------------------------------- pictures on other PCs (Neuron 1.6 "pictures" role)
# The asset queue (Run-Queue.ps1) writes Queue\State\<name>\picjob.json (prompt, seed, order) for every picture it still has
# to draw, and claims each one (picture.claim = "p40") just before drawing it, front to back. This loop hands the LAST
# unclaimed ones to Neurons that can draw (the MSI, the 5060): it claims the job for the node, sends the Dell's own Qwen
# workflow, and the Neuron uploads the PNG to the node door (/neuron/picture), saved as remote.png. The queue then makes
# the cut-out on the Dell, runs the usual picture check, and carries on. A node that fails, goes offline or takes over
# 45 minutes gets remote.failed, and the queue draws that one on the P40 instead. Never more than one job per node.
PIC_LOCK = threading.Lock()
PIC_NODE = {}            # nid -> {'job', 'name', 'at'} handed out, not yet back
PIC_STATS = {'done': 0, 'failed': 0, 'last': '', 'error': ''}
PIC_TIMEOUT_S = 45 * 60
CFG.setdefault('node_pictures', True)
CFG.setdefault('pic_max_temp', 80)        # a helper's GPU must be at or under this (°C) before it gets the next picture
def pic_hot(b):
    t = [g.get('temp') for g in (b.get('hw') or {}).get('gpus') or [] if isinstance(g.get('temp'), (int, float))]
    return max(t) if t and max(t) > float(CFG.get('pic_max_temp') or 80) else None
# v29x: per-PC rest between pictures (pic_rest in panel-config.json, by PC name). The MSI laptop ran at ~87 C during
# pictures: it now gets at least 3 minutes off after each one and must be at or under 75 C before the next.
CFG.setdefault('pic_rest', {h.upper(): p['pic_rest'] for h, p in (site('pcs', {}) or {}).items() if isinstance(p, dict) and p.get('pic_rest')})     # E1
PIC_LAST = {}            # nid -> when its last picture came back (or failed)
def pic_resting(nid, b):
    rule = (CFG.get('pic_rest') or {}).get(str(b.get('name') or '').upper())
    if not isinstance(rule, dict): return False
    if time.time() - PIC_LAST.get(nid, 0) < float(rule.get('rest_min') or 0) * 60: return True
    t = [g.get('temp') for g in (b.get('hw') or {}).get('gpus') or [] if isinstance(g.get('temp'), (int, float))]
    return bool(t) and max(t) > float(rule.get('max_temp') or 999)
def pic_claim_read(d):
    try:
        with open(J(d, 'picture.claim'), encoding='utf-8') as f: t = f.read().strip()
    except OSError: return None
    if t.startswith('{'):
        try: return json.loads(t)
        except ValueError: return {'by': 'p40'}
    return {'by': t.split()[0] if t else 'p40'}
def pic_jobs_open():
    """picjob.json files still waiting for anyone to draw them, newest batch, in queue order"""
    out = []
    sd = J(QUEUE, 'State')
    try: names = os.listdir(sd)
    except OSError: return out
    for nm in names:
        d = J(sd, nm); f = J(d, 'picjob.json')
        if not os.path.isfile(f) or os.path.isfile(J(d, 'cut.png')) or os.path.exists(J(d, 'picture.claim')) or os.path.isfile(J(d, 'remote.failed')): continue
        try:
            with open(f, encoding='utf-8-sig') as fh: j = json.load(fh)
        except (OSError, ValueError): continue
        if time.time() - os.path.getmtime(f) > 2 * 86400: continue          # left over from an old batch
        j['dir'] = d; j['name'] = nm; out.append(j)
    out.sort(key=lambda j: (str(j.get('batch') or ''), int(j.get('order') or 0)))
    return out
def pic_workflow(job):
    with open(J(QUEUE, 'wf_picture.json'), encoding='utf-8-sig') as f: wf = json.load(f)
    wf = {k: v for k, v in wf.items() if k in ('1', '2', '3', '4', '5', '6', '7', '8', '9', '10')}     # Qwen only; the cut-out is made on the Dell
    wf['5']['inputs']['text'] = str(job.get('pos') or '')
    wf['6']['inputs']['text'] = str(job.get('neg') or '')
    wf['8']['inputs']['seed'] = int(job.get('seed') or 0)
    wf['10']['inputs']['filename_prefix'] = 'neuron/%s_pic' % job['name']
    return wf
def pic_nodes_ready():
    """[(nid, name)] online, approved Neurons with a pictures role that can take a picture now"""
    out = []
    with NODE_LOCK:
        saved = nodes_saved()
        for nid, live in NODES.items():
            rec = saved.get(nid)
            if not rec or not rec.get('approved') or not node_online(live) or nid in PIC_NODE: continue
            b = live['beat']
            if b['hw'].get('on_battery') and not b.get('work_on_battery'): continue
            r = next((x for x in b.get('roles', []) if x.get('engine') == 'comfyui'), None)
            if r and r.get('state') in ('ready', 'standby') and 'draw_picture' in b.get('actions', []) and not (b.get('pic') or {}).get('job') and not pic_hot(b) \
                    and not pic_resting(nid, b):
                out.append((nid, b['name']))
    return out
def pic_fail(d, name, why):
    try:
        with open(J(d, 'remote.failed'), 'w', encoding='utf-8') as f: f.write(why[:300])
    except OSError: pass
    PIC_STATS['failed'] += 1; PIC_STATS['error'] = '%s: %s' % (name, why[:200])
    plog(_sn('Pictures: %s goes back to the ⟨PIC⟩ (%s)') % (name, why[:160]))
def pic_hold(nid, rec):
    """Nov 22 (audit S10): take a PC's card only if nobody holds it - check and set under one lock. The free check
    (pic_nodes_ready) ran earlier, so the 6-view paint or TripoSG could take the card in between: both ran on the 5060."""
    with PIC_LOCK:
        if nid in PIC_NODE: return False
        PIC_NODE[nid] = rec; return True
def pic_release(nid, job):
    """Nov 22 (audit K13): free a PC's card only if this job still holds it. A late result (a shape that came after its
    timeout) used to pop whatever held the card by then - the 6-view paint's or TripoSG's hold - and a second GPU job
    landed on the same 8 GB card (OOM, node_fails, skip)."""
    with PIC_LOCK:
        if (PIC_NODE.get(nid) or {}).get('job') == job: PIC_NODE.pop(nid, None); return True
    return False
# ---- Nov 24 (per-card claims, Panel\PLAN-per-card-claims.md): a PC with two cards runs two jobs at once.
# PIC_NODE[nid] stays exactly what it was and means "card 0 of this PC" (the Neuron's ComfyUI card). Cards 1 and up are held
# in PIC_CARD[(nid, n)]. A PC with one card never touches PIC_CARD, so every old "nid in PIC_NODE" check is unchanged for it.
# card_jobs (by PC name) sends a job type to a card: {"PC-NAME": {"triposg": 1}}; anything not listed = card 0.
# chat_card (by PC name) = the card LM Studio is pinned to; unset = chat may be on every card (old behaviour: GPU jobs unload it).
PIC_CARD = {}            # (nid, card) -> hold record, cards 1 and up
CFG.setdefault('card_jobs', {})
CFG.setdefault('chat_card', {})
def card_hold(nid, n, rec):
    """take card n of a PC only if nobody holds it (card 0 = PIC_NODE, as pic_hold)"""
    n = int(n or 0)
    if n == 0: return pic_hold(nid, rec)
    with PIC_LOCK:
        if (nid, n) in PIC_CARD: return False
        PIC_CARD[(nid, n)] = dict(rec, card=n); return True
def card_release(nid, n, job):
    """free card n only if this job still holds it"""
    n = int(n or 0)
    if n == 0: return pic_release(nid, job)
    with PIC_LOCK:
        if (PIC_CARD.get((nid, n)) or {}).get('job') == job: PIC_CARD.pop((nid, n), None); return True
    return False
def card_held(nid, n):
    with PIC_LOCK: return PIC_NODE.get(nid) if int(n or 0) == 0 else PIC_CARD.get((nid, int(n)))
def node_gpus(nid):
    return list((((NODES.get(nid) or {}).get('beat') or {}).get('hw') or {}).get('gpus') or [])
def card_free_mb(nid, n):
    """free memory of card n from the last heartbeat; None when the heartbeat does not show that card (card dropped off, PC off)"""
    g = node_gpus(nid)
    n = int(n or 0)
    if n < 0 or n >= len(g): return None
    try: return float(g[n].get('mem_total')) - float(g[n].get('mem') or 0)
    except (TypeError, ValueError): return None
def pc_busy(nid):
    """'' when no card of this PC is held and the Neuron draws nothing, else what holds it. Tag team's own holds ('tt')
    don't count: the model parked on both cards is not a job (it gives the cards back as soon as work comes)."""
    with PIC_LOCK:
        hs = [PIC_NODE.get(nid)] + [v for (i, _n), v in sorted(PIC_CARD.items(), key=lambda kv: kv[0][1]) if i == nid]
        h = next((x for x in hs if x and not x.get('tt')), None)
    if h: return str(h.get('name') or 'a GPU job')
    p = ((NODES.get(nid) or {}).get('beat') or {}).get('pic') or {}
    return str(p.get('name') or 'a picture') if p.get('job') else ''
def _pc_cfg(table, pc):
    t = CFG.get(table) or {}
    return next((v for k, v in t.items() if str(k).upper() == str(pc or '').upper()), None)
def card_for(pc, kind, default=0):
    """the card a job type goes to on this PC (card_jobs), else default"""
    try: return int((_pc_cfg('card_jobs', pc) or {}).get(kind, default))
    except (TypeError, ValueError): return int(default or 0)
def chat_card(pc):
    """the card chat is pinned to on this PC, or None (= chat may sit on every card)"""
    v = _pc_cfg('chat_card', pc)
    try: return None if v is None or v == 'all' else int(v)
    except (TypeError, ValueError): return None
def card_unloads_chat(pc, n):
    """True when a GPU job on card n must throw LM Studio off first (always, unless chat is pinned to another card)"""
    c = chat_card(pc)
    return c is None or c == int(n or 0)
def _claim_drop(path):
    try: os.remove(path)
    except OSError: pass
def pic_helper_loop():
    while True:
        time.sleep(10)
        try:
            # 1. jobs handed out that went quiet: the node went offline, or it has taken far too long
            with PIC_LOCK:
                for nid, h in list(PIC_NODE.items()):
                    if h.get('edit') or h.get('shape'): continue     # node_edit / shape_watch watch their own
                    live = NODES.get(nid)
                    d = J(QUEUE, 'State', h['name'])
                    if os.path.isfile(J(d, 'remote.png')) or os.path.isfile(J(d, 'remote.failed')): PIC_NODE.pop(nid, None); continue
                    gone = not node_online(live) and time.time() - (live or {}).get('t', 0) > 120
                    if gone or time.time() - h['at'] > PIC_TIMEOUT_S:
                        PIC_NODE.pop(nid, None); pic_fail(d, h['name'], '%s went offline' % h['node'] if gone else 'no picture from %s after 45 minutes' % h['node'])
            # claims left by a Local-Brain restart (PIC_NODE empty): give them the same 45 minutes
            sd = J(QUEUE, 'State')
            for nm in (os.listdir(sd) if os.path.isdir(sd) else []):
                d = J(sd, nm); c = pic_claim_read(d)
                if not c or c.get('by') != 'node' or os.path.isfile(J(d, 'cut.png')) or os.path.isfile(J(d, 'remote.png')) or os.path.isfile(J(d, 'remote.failed')): continue
                if c.get('nid') not in PIC_NODE and time.time() - float(c.get('t') or 0) > PIC_TIMEOUT_S: pic_fail(d, nm, 'no picture from %s after 45 minutes' % c.get('node', 'the node'))
            try: shape_watch()
            except Exception as e: plog('3D shapes helper: %s' % e)
            if not CFG.get('nodes_on'): continue
            try: shape_handout()                                  # v32: shapes first - the P40 is slowest at those
            except Exception as e: plog('3D shapes helper: %s' % e)
            if not CFG.get('node_pictures', True): continue
            # 2. hand out work: the queue takes jobs from the front, the helpers from the back
            for nid, nname in pic_nodes_ready():
                jobs = pic_jobs_open()
                if not jobs: break
                job = jobs[-1]
                claim = {'by': 'node', 'nid': nid, 'node': nname, 't': time.time(), 'at': now()}
                try:
                    fd = os.open(J(job['dir'], 'picture.claim'), os.O_CREAT | os.O_EXCL | os.O_WRONLY)       # the queue may have just taken it
                    with os.fdopen(fd, 'w', encoding='utf-8') as f: f.write(json.dumps(claim))
                except FileExistsError: continue
                jid = '%s-%d' % (job['name'][:40], int(time.time()))
                try:
                    wf = pic_workflow(job)
                    if not pic_hold(nid, {'job': jid, 'name': job['name'], 'node': nname, 'at': time.time()}):
                        _claim_drop(J(job['dir'], 'picture.claim')); continue          # Nov 22: the card was taken meanwhile
                    claim['job'] = jid
                    with open(J(job['dir'], 'picture.claim'), 'w', encoding='utf-8') as f: f.write(json.dumps(claim))
                    node_cmd(nid, 'draw_picture', {'job': jid, 'name': job['name'], 'workflow': wf})
                    plog('Pictures: %s is drawing %s' % (nname, job['name']))
                except Exception as e:
                    pic_release(nid, jid)
                    pic_fail(job['dir'], job['name'], 'could not send it to %s: %s' % (nname, e))
        except Exception as e: plog('Pictures helper: %s' % e)
# ----------------------------------------------------------------------------- v32: 3D shapes on other PCs (Neuron 2.2)
# Phase 2 of the queue (Run-Queue.ps1) writes Queue\State\<name>\shapejob.json for every 3D shape still to make and claims
# each one (shape.claim = "p40") just before the P40 starts it, front to back. Here the LAST unclaimed ones go to the
# PCs listed in shape_nodes (the RTX 5060: ~1.5 min a shape against 12-17 on the P40). The Neuron runs the Dell's own
# Hunyuan workflow on the cut-out we send it and uploads the .glb to the node door; it is saved as raw.glb, which is all
# the queue needs to move on. Error / offline / 30 minutes -> shape.failed, and the P40 makes that one instead.
CFG.setdefault('node_shapes', True)
CFG.setdefault('shape_nodes', site_pcs('shapes'))     # E1: from site.json
SHAPE_TIMEOUT_S = 60 * 60          # Nov 20: was 30 - slow 8 GB / 6 GB cards finished after being failed
SHAPE_STATS = {'done': 0, 'failed': 0, 'last': '', 'error': ''}
def shape_claim_read(d):
    try:
        with open(J(d, 'shape.claim'), encoding='utf-8') as f: t = f.read().strip()
    except OSError: return None
    if t.startswith('{'):
        try: return json.loads(t)
        except ValueError: return {'by': 'p40'}
    return {'by': t.split()[0] if t else 'p40'}
def shape_fail(d, name, why):
    try:
        with open(J(d, 'shape.failed'), 'w', encoding='utf-8') as f: f.write(why[:300])
    except OSError: pass
    SHAPE_STATS['failed'] += 1; SHAPE_STATS['error'] = '%s: %s' % (name, why[:200])
    plog(_sn('3D shapes: %s goes back to the ⟨PIC⟩ (%s)') % (name, why[:160]))
def shape_jobs_open():
    out = []; sd = J(QUEUE, 'State')
    try: names = os.listdir(sd)
    except OSError: return out
    for nm in names:
        d = J(sd, nm); f = J(d, 'shapejob.json')
        if not os.path.isfile(f) or not os.path.isfile(J(d, 'cut.png')) or os.path.isfile(J(d, 'raw.glb')) \
                or os.path.exists(J(d, 'shape.claim')) or os.path.isfile(J(d, 'shape.failed')): continue
        if time.time() - os.path.getmtime(f) > 2 * 86400: continue
        try:
            with open(f, encoding='utf-8-sig') as fh: j = json.load(fh)
        except (OSError, ValueError): continue
        j['dir'] = d; j['name'] = nm; out.append(j)
    out.sort(key=lambda j: (str(j.get('batch') or ''), int(j.get('order') or 0)))
    return out
def shape_workflow(job, img):
    with open(J(QUEUE, 'wf_shape.json'), encoding='utf-8-sig') as f: wf = json.load(f)
    wf['2']['inputs']['image'] = img
    wf['37']['inputs']['seed'] = int(job.get('seed') or 12345)
    wf['40']['inputs']['filename_prefix'] = '3d/neuron_%s' % job['name']
    return wf
def shape_nodes_ready():
    want = {str(x).upper() for x in (CFG.get('shape_nodes') or [])}
    return [(nid, nm) for nid, nm in pic_nodes_ready() if str(nm).upper() in want
            and ver_tuple(((NODES.get(nid) or {}).get('beat') or {}).get('neuron')) >= (2, 2)]     # 2.1 can't send a .glb back
def shape_watch():
    """step 1 of the helper loop for shapes: claims that went quiet"""
    with PIC_LOCK:
        for nid, h in list(PIC_NODE.items()):
            if not h.get('shape'): continue
            d = J(QUEUE, 'State', h['name']); live = NODES.get(nid)
            if os.path.isfile(J(d, 'raw.glb')) or os.path.isfile(J(d, 'shape.failed')): PIC_NODE.pop(nid, None); continue
            gone = not node_online(live) and time.time() - (live or {}).get('t', 0) > 120
            if gone or time.time() - h['at'] > SHAPE_TIMEOUT_S:
                PIC_NODE.pop(nid, None); shape_fail(d, h['name'], '%s went offline' % h['node'] if gone else 'no shape from %s after 60 minutes' % h['node'])
    sd = J(QUEUE, 'State')
    for nm in (os.listdir(sd) if os.path.isdir(sd) else []):
        d = J(sd, nm); c = shape_claim_read(d)
        if not c or c.get('by') != 'node' or os.path.isfile(J(d, 'raw.glb')) or os.path.isfile(J(d, 'shape.failed')): continue
        if c.get('nid') not in PIC_NODE and time.time() - float(c.get('t') or 0) > SHAPE_TIMEOUT_S: shape_fail(d, nm, 'no shape from %s after 60 minutes' % c.get('node', 'the node'))
def shape_handout():
    if not CFG.get('node_shapes', True): return
    for nid, nname in shape_nodes_ready():
        jobs = shape_jobs_open()
        if not jobs: return
        job = jobs[-1]
        claim = {'by': 'node', 'nid': nid, 'node': nname, 't': time.time(), 'at': now()}
        try:
            fd = os.open(J(job['dir'], 'shape.claim'), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            with os.fdopen(fd, 'w', encoding='utf-8') as f: f.write(json.dumps(claim))
        except FileExistsError: continue
        try:
            img = 'lb_shape_%s.png' % re.sub(r'[^\w-]', '', job['name'])[:50]
            with open(J(job['dir'], 'cut.png'), 'rb') as f: data = f.read()
            jid = 'shape-%s-%d' % (job['name'][:40], int(time.time()))
            if not pic_hold(nid, {'job': jid, 'name': job['name'], 'node': nname, 'at': time.time(), 'shape': True}):
                _claim_drop(J(job['dir'], 'shape.claim')); continue          # Nov 22: the card was taken meanwhile
            claim['job'] = jid
            with open(J(job['dir'], 'shape.claim'), 'w', encoding='utf-8') as f: f.write(json.dumps(claim))
            node_cmd(nid, 'draw_picture', {'job': jid, 'name': job['name'], 'want': '3d', 'workflow': shape_workflow(job, img), 'timeout_min': SHAPE_TIMEOUT_S // 60 - 2,
                                          'images': {img: base64.b64encode(data).decode('ascii')}})
            plog('3D shapes: %s is making %s' % (nname, job['name']))
        except Exception as e:
            pic_release(nid, jid)
            shape_fail(job['dir'], job['name'], 'could not send it to %s: %s' % (nname, e))
def shape_receive(nid, node, name, b):
    """the .glb (or the error) for a shape job; called from pic_receive"""
    d = J(QUEUE, 'State', name); c = shape_claim_read(d)
    if not c or c.get('nid') != nid or c.get('job') != b.get('job'): raise ValueError('that shape was not asked of this node (any more)')
    pic_release(nid, b.get('job'))
    PIC_LAST[nid] = time.time()
    if b.get('error'): shape_fail(d, name, '%s: %s' % (node, _s(b.get('error'), 250))); return {'ok': True}
    try: glb = base64.b64decode(str(b.get('glb') or ''), validate=True)
    except (ValueError, TypeError): raise ValueError('bad shape data')
    if glb[:4] != b'glTF' or len(glb) < 2000: raise ValueError('not a .glb')
    tmp = J(d, 'raw.glb.part')
    with open(tmp, 'wb') as f: f.write(glb)
    os.replace(tmp, J(d, 'raw.glb'))
    secs = _num(b.get('seconds'))
    SHAPE_STATS['done'] += 1; SHAPE_STATS['last'] = '%s by %s%s' % (name, node, ' in %.1f min' % (secs / 60) if secs else '')
    plog('3D shapes: %s made %s%s (%d KB)' % (node, name, ' in %.1f min' % (secs / 60) if secs else '', len(glb) // 1024))
    return {'ok': True}
def pic_receive(ip, b):
    """POST /neuron/picture from a Neuron: the finished picture (base64 PNG) or the reason it failed"""
    nid = str(b.get('id') or ''); name = re.sub(r'[^A-Za-z0-9_-]', '', str(b.get('name') or ''))[:64]
    with NODE_LOCK:
        rec = nodes_saved().get(nid); live = NODES.get(nid)
    if not rec or not rec.get('approved') or not name: raise ValueError('unknown node or job')
    if str(b.get('job') or '').startswith('make-'): return make_receive(nid, b)        # v44: a Studio job (video / music / sound)
    w = EDIT_WAIT.get(str(b.get('job') or ''))
    if w is not None:                                            # a Qwen-Image-Edit redraw (node_edit is waiting for it)
        if w['nid'] != nid: raise ValueError('that picture was not asked of this node')
        if b.get('error'): w['err'] = _s(b.get('error'), 250)
        else:
            try: png = base64.b64decode(str(b.get('png') or ''), validate=True)
            except (ValueError, TypeError): raise ValueError('bad picture data')
            if png[:8] != b'\x89PNG\r\n\x1a\n': raise ValueError('not a PNG')
            with open(w['out'] + '.part', 'wb') as f: f.write(png)
            os.replace(w['out'] + '.part', w['out']); w['secs'] = _num(b.get('seconds'))
            plog('Pictures: %s redrew %s (edit)%s' % (nid[:8], name, ' in %.1f min' % (w['secs'] / 60) if w['secs'] else ''))
        w['ev'].set(); return {'ok': True}
    if str(b.get('job') or '').startswith('shape-'):            # v32: a 3D shape
        node = (live or {}).get('beat', {}).get('name') or rec.get('name') or nid[:8]
        return shape_receive(nid, node, name, b)
    d = J(QUEUE, 'State', name); c = pic_claim_read(d)
    if not c or c.get('nid') != nid or c.get('job') != b.get('job'): raise ValueError('that picture was not asked of this node (any more)')
    node = (live or {}).get('beat', {}).get('name') or rec.get('name') or nid[:8]
    pic_release(nid, b.get('job'))
    PIC_LAST[nid] = time.time()
    if b.get('error'): pic_fail(d, name, '%s: %s' % (node, _s(b.get('error'), 250))); return {'ok': True}
    try: png = base64.b64decode(str(b.get('png') or ''), validate=True)
    except (ValueError, TypeError): raise ValueError('bad picture data')
    if png[:8] != b'\x89PNG\r\n\x1a\n' or len(png) < 2000: raise ValueError('not a PNG')
    tmp = J(d, 'remote.png.part')
    with open(tmp, 'wb') as f: f.write(png)
    os.replace(tmp, J(d, 'remote.png'))
    secs = _num(b.get('seconds'))
    PIC_STATS['done'] += 1; PIC_STATS['last'] = '%s by %s%s' % (name, node, ' in %.1f min' % (secs / 60) if secs else '')
    try: node_pic_log(node, secs or (time.time() - float(c.get('t') or time.time())))
    except Exception as e: plog('Pictures: could not count %s: %r' % (name, e))
    plog('Pictures: %s drew %s%s (%d KB)' % (node, name, ' in %.1f min' % (secs / 60) if secs else '', len(png) // 1024))
    return {'ok': True}
P40_FAST_FILE = J(QUEUE, 'p40_fast.txt')      # "on" = the P40 draws queue pictures with the Lightning workflow (Run-Queue checks it per picture)
def p40fast_state():
    try:
        with open(P40_FAST_FILE, encoding='utf-8', errors='replace') as f: on = f.read(10).strip().lower().startswith('on')
    except OSError: on = False
    lora = ''
    try:
        d = J(ROOT, 'ComfyUI', 'models', 'loras')
        c = sorted([f for f in os.listdir(d) if f.lower().endswith('.safetensors') and re.search(r'lightning|turbo', f, re.I) and not re.search('edit', f, re.I)],
                   key=lambda f: ('2512' not in f, f))
        lora = c[0] if c else ''
    except OSError: pass
    return {'on': on, 'lora': lora, 'workflow': os.path.isfile(J(QUEUE, 'wf_picture_fast.json'))}
def pic_state():
    with NODE_LOCK:
        nodes = []
        for nid, live in NODES.items():
            b = live.get('beat') or {}
            r = next((x for x in b.get('roles', []) if x.get('engine') == 'comfyui'), None)
            if not r or not node_online(live): continue
            pk = b.get('pic') or {}
            nodes.append({'name': b.get('name', '?'), 'state': r.get('state'), 'job': pk.get('name') or (PIC_NODE.get(nid) or {}).get('name', ''),
                          'step': pk.get('step', ''), 'secs': pk.get('secs'), 'hot': pic_hot(b), 'max_temp': CFG.get('pic_max_temp'), 'on_battery': bool(b['hw'].get('on_battery')) and not b.get('work_on_battery')})
    return {'on': bool(CFG.get('node_pictures', True)), 'nodes': nodes, 'p40fast': p40fast_state(), **PIC_STATS}

# ----------------------------------------------------------------------------- Qwen-Image-Edit on the Neurons (v29)
# A Neuron whose ComfyUI has Qwen-Image-Edit (Add-Qwen-Edit.bat, role model "qwen-image-edit") redraws pictures from a
# reference: the creature's concept art -> a clean front render, the front -> a back view. ~1-2 min each with the 4-step
# Lightning LoRA, against ~10 min on the P40 views model, and it doesn't spend Gemini's allowance. Tried first; if the node
# fails, drops off or is busy, the old order (Gemini, then the views model here) carries on as before.
EDIT_WAIT = {}           # job id -> {'nid', 'out', 'ev', 'err', 'secs'}
EDIT_MODEL = 'qwen_image_edit_2511_fp8mixed.safetensors'
EDIT_LORA = 'Qwen-Image-Edit-2511-Lightning-4steps-V1.0-bf16.safetensors'
CFG.setdefault('node_edit', True)
def edit_nodes():
    if not CFG.get('node_edit', True) or not CFG.get('nodes_on'): return []
    return [(nid, nm) for nid, nm in pic_nodes_ready()
            if 'qwen-image-edit' in (next((x for x in NODES[nid]['beat'].get('roles', []) if x.get('engine') == 'comfyui'), {}).get('models') or [])]
def wf_edit(prompt, img, seed, prefix, denoise=1.0):
    wf = {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": EDIT_MODEL, "weight_dtype": "default"}},
        "2": {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["1", 0], "lora_name": EDIT_LORA, "strength_model": 1.0}},
        "3": {"class_type": "ModelSamplingAuraFlow", "inputs": {"model": ["2", 0], "shift": 3.1}},
        "4": {"class_type": "CLIPLoader", "inputs": {"clip_name": "qwen_2.5_vl_7b_fp8_scaled.safetensors", "type": "qwen_image", "device": "default"}},
        "5": {"class_type": "VAELoader", "inputs": {"vae_name": "qwen_image_vae.safetensors"}},
        "6": {"class_type": "LoadImage", "inputs": {"image": img}},
        "7": {"class_type": "TextEncodeQwenImageEditPlus", "inputs": {"clip": ["4", 0], "prompt": prompt, "vae": ["5", 0], "image1": ["6", 0]}},
        "8": {"class_type": "TextEncodeQwenImageEditPlus", "inputs": {"clip": ["4", 0], "prompt": "", "vae": ["5", 0], "image1": ["6", 0]}},
        "9": {"class_type": "EmptySD3LatentImage", "inputs": {"width": 1024, "height": 1024, "batch_size": 1}},
        "10": {"class_type": "KSampler", "inputs": {"model": ["3", 0], "positive": ["7", 0], "negative": ["8", 0], "latent_image": ["9", 0],
                                                    "seed": int(seed), "steps": 4, "cfg": 1.0, "sampler_name": "euler", "scheduler": "simple", "denoise": 1.0}},
        "11": {"class_type": "VAEDecode", "inputs": {"samples": ["10", 0], "vae": ["5", 0]}},
        "12": {"class_type": "SaveImage", "inputs": {"images": ["11", 0], "filename_prefix": prefix}}}
    if denoise < 1.0:      # v30f: start from the reference picture itself, so the result keeps its shape (lower = closer)
        wf["9"] = {"class_type": "VAEEncode", "inputs": {"pixels": ["6", 0], "vae": ["5", 0]}}
        wf["10"]["inputs"]["denoise"] = float(denoise)
    return wf
