# 94i_panel_extras.py - Dec 7: one read-only op 'extras' for the status panel (wall board):
#  backup  - the nightly backup (Panel\backup-status.json via backup_status()): when, ok, error, target reachable
#  sync    - the asset sync to the storage PC (Logs\Asset-Sync-Log.txt): the last line and when it was written
#  hub_up_h - how long the hub PC has been up (the hub's own sensors carry no uptime)
#  drops   - per PC: when it last went offline and how many times in the last 24 h (watched here every 20 s,
#            kept in Logs\node-drops.json so a panel swap does not forget them) - spots a flaky PC.
PANEL_OPS = tuple(PANEL_OPS) + ('extras',)
_DROPS_F = J(ROOT, 'Logs', 'node-drops.json')
_DROPS = {'seen': {}, 'pcs': {}}
try:
    with open(_DROPS_F, encoding='utf-8') as _f: _DROPS['pcs'] = json.load(_f).get('pcs') or {}
except Exception: pass


def _drops_watch():
    while True:
        try:
            now = time.time(); changed = False
            for nid, live in list(NODES.items()):
                on = bool(node_online(live)); was = _DROPS['seen'].get(nid)
                if was is True and not on:
                    d = _DROPS['pcs'].setdefault(nid, {'t': 0, 'list': []})
                    d['t'] = now; d['list'] = [x for x in d['list'] if now - x < 86400][-50:] + [now]; changed = True
                _DROPS['seen'][nid] = on
            if changed:
                tmp = _DROPS_F + '.tmp'
                with open(tmp, 'w', encoding='utf-8') as f: json.dump({'pcs': _DROPS['pcs']}, f)
                os.replace(tmp, _DROPS_F)
        except Exception: pass
        time.sleep(20)
threading.Thread(target=_drops_watch, daemon=True, name='node-drops').start()


def _hub_up_h():
    try:
        import ctypes
        k = ctypes.windll.kernel32; k.GetTickCount64.restype = ctypes.c_ulonglong
        return round(k.GetTickCount64() / 3600000.0, 1)
    except Exception: return None



# 2.7.41 (Owner): the Gemini mailbox (Tools\Gemini-Mailbox.ps1: Claude asks Gemini on the Dell through Ask-Gemini\in -> out) on the
# wall board's side column: running or not, questions waiting, the last question, and a quota limit with its reset when the last
# answer says Gemini hit one (429 / RESOURCE_EXHAUSTED / out of quota, "reset ~4h45m").
_MB_LIM = re.compile(r'429|RESOURCE_EXHAUSTED|QUOTA_EXHAUSTED|out of quota|quota exceeded|rate limit', re.I)
_MB_RST = re.compile(r'reset[s]?\s*(?:in\s*)?~?\s*(?:(\d+)\s*h)?\s*(?:(\d+)\s*m)?', re.I)


def _mb_status():
    box = J(ROOT, 'Ask-Gemini'); o = {'up': False, 'waiting': 0, 'last': '', 'last_at': 0, 'secs': None, 'code': None, 'limit': '', 'reset_at': 0}
    try: o['up'] = bool(svc_running('mailbox'))
    except Exception: pass
    try: o['waiting'] = len([f for f in os.listdir(J(box, 'in')) if f.lower().endswith('.txt')])
    except Exception: pass
    try:
        with open(J(box, 'Mailbox-Log.txt'), 'rb') as f:
            f.seek(0, 2); n = f.tell(); f.seek(max(0, n - 6000)); tail = f.read().decode('utf-8', 'replace').splitlines()
        for l in tail:
            m = re.match(r'(\d\d-\d\d \d\d:\d\d:\d\d)\s+(.*)$', l.strip())
            if not m: continue
            t, msg = m.groups()
            if msg.startswith('Question:'):
                o['last'] = msg[9:].strip()[:60]; o['secs'] = None; o['code'] = None
                try: o['last_at'] = time.mktime(time.strptime('%d-%s' % (time.localtime().tm_year, t), '%Y-%m-%d %H:%M:%S'))
                except Exception: pass
            a = re.search(r'answered in ([\d,]+) s \(exit code (-?\d+)\)', msg)
            if a: o['secs'] = int(a.group(1).replace(',', '')); o['code'] = int(a.group(2))
    except Exception: pass
    try:
        outs = [J(box, 'out', f) for f in os.listdir(J(box, 'out')) if f.lower().endswith('.txt')]
        if outs:
            nf = max(outs, key=os.path.getmtime); mt = os.path.getmtime(nf)
            if time.time() - mt < 24 * 3600:
                with open(nf, encoding='utf-8', errors='replace') as f: txt = f.read(20000)
                if _MB_LIM.search(txt):
                    o['limit'] = 'Gemini quota used up'
                    r = _MB_RST.search(txt)
                    if r and (r.group(1) or r.group(2)): o['reset_at'] = mt + int(r.group(1) or 0) * 3600 + int(r.group(2) or 0) * 60
                    if o['reset_at'] and o['reset_at'] < time.time(): o['limit'] = ''; o['reset_at'] = 0
    except Exception: pass
    return o


def phone_extras():
    o = {'hub_up_h': _hub_up_h(), 'backup': None, 'sync': None, 'drops': {}}
    try:
        b = backup_status()
        o['backup'] = {k: b.get(k) for k in ('last', 'ok', 'error', 'zip_mb', 'mirrored', 'why', 'running', 'step', 'test_ok', 'free_gb')}
        o['backup']['error'] = str(o['backup'].get('error') or '')[:160]
    except Exception: pass
    try:
        p = J(ROOT, 'Logs', 'Asset-Sync-Log.txt')
        with open(p, 'rb') as f:
            f.seek(0, 2); n = f.tell(); f.seek(max(0, n - 4000)); tail = f.read().decode('utf-8', 'replace').strip().splitlines()
        o['sync'] = {'line': (tail[-1] if tail else '')[:160], 'at': os.path.getmtime(p)}
    except Exception: pass
    try: o['mailbox'] = _mb_status()
    except Exception: pass
    now = time.time()
    for nid, d in list(_DROPS['pcs'].items()):
        o['drops'][nid] = {'t': d.get('t'), 'n24': len([x for x in d.get('list') or [] if now - x < 86400])}
    return o


_phone_op_before_extras = phone_op
def phone_op(did, op, a):
    if op == 'extras': return phone_extras()
    return _phone_op_before_extras(did, op, a)
