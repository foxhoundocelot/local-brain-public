# 94g_panel_usage.py - Dec 6: a short token-log summary for the status panel's top bar: op 'usage' (read only).
# Tokens written / read today and this week (the hub's chat AI + every Neuron), speed, what they would have cost hosted, money saved today,
# and any hosted (paid) AI used today. Same numbers as the Tokens page (/api/tokens), cut down.
PANEL_OPS = tuple(PANEL_OPS) + ('usage',)

# Dec 7: Antigravity / Google AI Pro plan quota from `agy usage --json` (handoff HANDOFF-claude-agy-usage-panel-dec7.md).
# Polled in the background at most every 5 min (the call takes < 1 s); phone_usage() only reads the cache. Wall board only
# (the owner's call, Dec 7): not on the web Status page.
# No agy on this PC (the public setup), a failed call or a non-SUCCESS answer = None, and every readout hides itself.
PU_AGY = {'v': None, 'at': 0.0, 'busy': False}
PU_AGY_TTL = 300


def _pu_pct(b):
    if not isinstance(b, dict) or b.get('disabled'): return None
    try: return max(0, min(100, int(round(float(b.get('remaining_fraction')) * 100))))
    except (TypeError, ValueError): return None


def _pu_agy_parse(d):
    """agy usage --json -> {'gemini_5h': 91, 'gemini_wk': 79, 'tp_5h': None, 'tp_wk': 0, ... resets ..., 'at': 'HH:MM'} or None"""
    if not isinstance(d, dict) or d.get('status') != 'SUCCESS': return None
    groups = ((d.get('command') or {}).get('data') or {}).get('groups') or []
    o = {'gemini_5h': None, 'gemini_5h_reset': '', 'gemini_wk': None, 'gemini_wk_reset': '',
         'tp_5h': None, 'tp_5h_disabled': False, 'tp_5h_reset': '', 'tp_wk': None, 'tp_wk_disabled': False, 'tp_wk_reset': '', 'at': time.strftime('%H:%M')}
    found = False
    for g in groups:
        nm = str((g or {}).get('name') or '').lower()
        pre = 'gemini' if 'gemini' in nm else 'tp' if ('claude' in nm or 'gpt' in nm) else None
        if not pre: continue
        for b in (g.get('buckets') or []):
            w = str((b or {}).get('window') or '').lower()
            k = pre + ('_5h' if w == '5h' else '_wk' if w == 'weekly' else '')
            if k == pre: continue
            o[k] = _pu_pct(b); o[k + '_reset'] = str(b.get('reset_time') or '')[:25]; found = True
            if pre == 'tp': o[k + '_disabled'] = bool(b.get('disabled'))
    return o if found else None


def _pu_agy_run():
    try:
        if DEMO:
            PU_AGY['v'] = None if os.environ.get('LB_DEMO_NO_AGY') else {'gemini_5h': 91, 'gemini_5h_reset': '2026-12-07T10:45:13Z', 'gemini_wk': 79, 'gemini_wk_reset': '2026-12-12T21:54:58Z',
                           'tp_5h': None, 'tp_5h_disabled': True, 'tp_5h_reset': '', 'tp_wk': 0, 'tp_wk_disabled': False, 'tp_wk_reset': '2026-12-10T10:37:17Z', 'at': time.strftime('%H:%M')}
            return
        exe = agy_path()
        if not exe: PU_AGY['v'] = None; return
        r = subprocess.run([exe, 'usage', '--json'], capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=15,
                           creationflags=NOWIN if WIN else 0, stdin=subprocess.DEVNULL)
        try: d = json.loads((r.stdout or '').strip() or '{}')
        except ValueError: d = {}
        PU_AGY['v'] = _pu_agy_parse(d)
    except Exception: PU_AGY['v'] = None
    finally: PU_AGY['at'] = time.time(); PU_AGY['busy'] = False


def pu_agy_usage():
    """the cached quota (None until the first poll answers, or when agy is missing); kicks a background refresh when older than 5 min"""
    if not PU_AGY['busy'] and time.time() - PU_AGY['at'] > PU_AGY_TTL:
        PU_AGY['busy'] = True
        threading.Thread(target=_pu_agy_run, daemon=True, name='agy-usage').start()
    return PU_AGY['v']



# Dec 7: Claude + Gemini plan usage pages (Tools\plan_usage.py reads them in a hidden Edge window with its own profile, which
# the owner signs into once with Tools\Usage-Browser-Signin.bat). Run every 30 min, only when that profile exists (so a
# setup without it never starts a browser); the board reads Logs\plan-usage.json. Wall board only.
PU_PLANS = {'at': 0.0, 'busy': False}
PU_PLANS_EVERY = 600       # Owner, Dec 7: every 10 min


def _pu_plans_profile():
    for d in (os.environ.get('LB_USAGE_PROFILE') or '', r'D:\LocalBrain-UsageBrowser', J(ROOT, 'UsageBrowser')):
        if d and os.path.isdir(d): return d
    return ''


def _pu_plans_run():
    try:
        subprocess.run([sys.executable, J(ROOT, 'Tools', 'plan_usage.py'), '--once'], capture_output=True, text=True, timeout=240,
                       creationflags=NOWIN if WIN else 0, stdin=subprocess.DEVNULL, cwd=J(ROOT, 'Tools'))
    except Exception as e: plog('plan usage: %s' % e)
    finally: PU_PLANS['at'] = time.time(); PU_PLANS['busy'] = False


def pu_plans():
    """{'claude': [{'label','used','resets'}] or {'error'}, 'gemini': ..., 'at'} from the last read (under 3 h old), else None"""
    if DEMO:
        return None if os.environ.get('LB_DEMO_NO_AGY') else {'at': time.time(), 'claude': {'ok': True, 'items': [{'label': 'This week', 'used': 58, 'resets': 'Tuesday 4:00 AM'}, {'label': 'Fable', 'used': 61, 'resets': 'Tuesday 4:00 AM'}]},
                                                               'gemini': {'ok': True, 'items': [{'label': 'Current usage', 'used': 0, 'resets': 'at 3:23 AM'}, {'label': 'Weekly limit', 'used': 0, 'resets': 'Dec 9 at 7:23 AM'}]}}
    if not _pu_plans_profile(): return None
    if not PU_PLANS['busy'] and time.time() - PU_PLANS['at'] > PU_PLANS_EVERY:
        PU_PLANS['busy'] = True; threading.Thread(target=_pu_plans_run, daemon=True, name='plan-usage').start()
    try:
        with open(J(ROOT, 'Logs', 'plan-usage.json'), encoding='utf-8') as f: d = json.load(f)
    except Exception: return None
    if time.time() - float(d.get('at') or 0) > 3 * 3600: return None
    return {k: d.get(k) for k in ('at', 'claude', 'gemini', 'error')}


def phone_usage():
    t = tokens_report() or {}
    def add(*xs):
        o = {'out': 0, 'in': 0, 'secs': 0.0}
        for x in xs:
            for k in o: o[k] += (x or {}).get(k) or 0
        o['tps'] = round(o['out'] / o['secs'], 1) if o['secs'] > 0.5 else None
        return o
    nodes = t.get('nodes') or []
    today = add(t.get('today'), *[n.get('today') for n in nodes]); week = add(t.get('week'), *[n.get('week') for n in nodes]); alls = add(t.get('all'), *[n.get('all') for n in nodes])
    s = (t.get('savings') or {})
    hosted = {}
    try:
        for k, v in usage_summary().items():
            if k != 'local' and v.get('today'): hosted[k] = v['today']
    except Exception: pass
    return {'today': today, 'week': week, 'worth_week': ((t.get('week') or {}).get('worth') or {}).get('premium'),
            'saved_today': (s.get('today') or {}).get('net'), 'power_usd_today': (s.get('today') or {}).get('power_usd'),
            'glia_today': (t.get('glia') or {}).get('today'), 'hosted_today': hosted, 'agy': pu_agy_usage(), 'plans': pu_plans(), 'all': alls,
            'savings': {k: s.get(k) for k in ('today', 'week', 'all', 'since')}}      # Dec 7: the Token Log's 'saved by doing it at home' box, for the board's tile


_phone_op_before_usage = phone_op
def phone_op(did, op, a):
    if op == 'usage': return phone_usage()
    return _phone_op_before_usage(did, op, a)
