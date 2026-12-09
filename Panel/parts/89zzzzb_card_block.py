# 89zzzzb_card_block.py - blocked cards on the board + an alarm when one is used anyway (Dec 8, crash-check chat). Loads after
# 89zzzz_callosum. The hiding itself is cuda_env() in 10_hardware_services (every CUDA program the panel starts) and, machine-wide,
# Panel\Block-1660.bat (CUDA_VISIBLE_DEVICES for every program, LB_BLOCKED_CARDS for the panel).
#   - the board: while a card on this PC is blocked, Local-Brain posts lb-blocked holding it (e.g. dell:1660), refreshed like the
#     other lb-* posts, so every chat's cluster-check sees "taken" and callosum.py pick never hands it out.
#   - the alarm: every 5 s, a blocked card at >= 50 % load or >= 60 W twice in a row (10 s), or with more than
#     hub.blocked_mem_alarm_mb (default 2500) MB in use for 30 s, raises an alarm: panel.log, Logs\card-block-alarm.json (last 20)
#     and GET /api/x/cardblock, with the programs that have the card open (nvidia-smi compute apps on its bus, screen programs left
#     out). If the panel's own vision checker is one of those programs it is unloaded and switched off (vision_auto = False).
import socket as _kb_sock
KB = {'alarms': [], 'hot': {}, 'mem': {}, 'last_alarm': {}, 'error': ''}
KB_FILE = J(LOGS, 'card-block-alarm.json')
KB_SCREEN = re.compile(r'(explorer|dwm|searchhost|startmenuexperiencehost|shellexperiencehost|textinputhost|systemsettings|msedge|msedgewebview2|'
                       r'chrome|opera|firefox|brave|parsecd|claude|code|galaxyclient|gog galaxy|steam\w*|discord|teams|obs\w*|nvcontainer|'
                       r'applicationframehost|lockapp|widgets|phoneexperiencehost|creative cloud|adobe\w*)', re.I)


def kb_blocked_here():
    """[(resource name on the board, card)] for blocked cards on this PC"""
    toks = blocked_tokens()
    if not toks: return []
    pc = cb_pc(_kb_sock.gethostname()) if 'cb_pc' in globals() else 'hub'
    out = []
    for c in cuda_cards():
        if card_blocked(c['name'], toks):
            key = next((t for t in toks if card_blocked(c['name'], [t])), 'gpu')
            out.append(('%s:%s' % (pc, re.sub(r'[^a-z0-9]+', '', key) or 'gpu'), c))
    return out


if 'cb_panel_holds' in globals():
    _cb_panel_holds_before_block = cb_panel_holds

    def cb_panel_holds():
        out = _cb_panel_holds_before_block()
        try:
            b = kb_blocked_here()
            out['lb-blocked'] = ([r for r, _ in b], '; '.join('BLOCKED for good: %s (bad riser, crashes the PC). Never use it.' % c['name'] for _, c in b))
        except Exception as e: KB['error'] = 'board: %s' % str(e)[:200]
        return out


def kb_suspects(bus_or_index):
    """programs nvidia-smi lists on that card, minus the screen / desktop ones"""
    if DEMO or not SMI: return []
    idx_bus = {}
    for line in run([SMI, '--query-gpu=index,pci.bus_id', '--format=csv,noheader'], 10).splitlines():
        p = [x.strip() for x in line.split(',')]
        if len(p) >= 2: idx_bus[p[0]] = p[1].lower()
    bus = idx_bus.get(str(bus_or_index), str(bus_or_index).lower())
    out = []
    for line in run([SMI, '--query-compute-apps=pid,process_name,gpu_bus_id,used_memory', '--format=csv,noheader'], 10).splitlines():
        p = [x.strip() for x in line.split(',')]
        if len(p) < 4 or p[2].lower() != bus: continue
        name = os.path.basename(p[1].replace('\\', '/'))
        if KB_SCREEN.search(name) or 'insufficient permissions' in p[1].lower(): continue
        out.append({'pid': p[0], 'program': p[1], 'mem': p[3]})
    return out


def kb_alarm(card, why):
    sus = []
    try: sus = kb_suspects(card.get('index'))
    except Exception as e: KB['error'] = 'suspects: %s' % str(e)[:200]
    acted = ''
    try:
        pr = (PROCS.get('vision') if 'PROCS' in globals() else None)
        if pr is not None and pr.poll() is None and str(pr.pid) in {str(x['pid']) for x in sus}:     # only when the checker is really on that card
            if True:
                CFG['vision_auto'] = False; save_json(CFG_FILE, CFG)
                vision_unload('the %s is a blocked card' % card.get('name')); acted = 'vision checker unloaded and switched off'
    except Exception as e: KB['error'] = 'vision stop: %s' % str(e)[:200]
    a = {'at': now(), 'card': card.get('name'), 'index': card.get('index'), 'why': why, 'programs': sus, 'acted': acted}
    KB['alarms'] = (KB['alarms'] + [a])[-20:]
    try: save_json(KB_FILE, {'alarms': KB['alarms']})
    except Exception: pass
    plog('BLOCKED CARD IN USE: %s - %s. Programs on it: %s%s' % (card.get('name'), why, ', '.join('%s (pid %s)' % (os.path.basename(x['program']), x['pid']) for x in sus) or 'none listed',
                                                             ('. ' + acted) if acted else ''))
    return a


def kb_tick(gpus=None):
    toks = blocked_tokens()
    if not toks: return None
    lim = int(site('hub.blocked_mem_alarm_mb', 2500) or 2500)
    fired = None
    for g in (gpus if gpus is not None else (HW.get('gpus') or [])):
        if not card_blocked(g.get('name'), toks): continue
        k = str(g.get('index'))
        busy = (g.get('util') or 0) >= 50 or (g.get('watts') or 0) >= 60
        KB['hot'][k] = KB['hot'].get(k, 0) + 1 if busy else 0
        KB['mem'][k] = KB['mem'].get(k, 0) + 1 if (g.get('mem') or 0) >= lim else 0
        why = ''
        if KB['hot'][k] >= 2: why = 'working at %s %% / %s W' % (g.get('util'), g.get('watts'))
        elif KB['mem'][k] >= 6: why = '%s MB in use (alarm above %d)' % (g.get('mem'), lim)
        if why and time.time() - KB['last_alarm'].get(k, 0) >= 600:
            KB['last_alarm'][k] = time.time(); fired = kb_alarm(g, why)
    return fired


def kb_loop():
    time.sleep(20)
    while True:
        try: kb_tick()
        except Exception as e: KB['error'] = 'tick: %s' % str(e)[:200]
        time.sleep(5)


def _cardblock(h, args):
    return {'blocked': blocked_tokens(), 'cards': [{'name': c['name'], 'index': c['index'], 'board': r} for r, c in kb_blocked_here()],
            'alarms': KB['alarms'][-10:], 'problem': KB['error'], 'machine_mask': machine_env('CUDA_VISIBLE_DEVICES')}


ext_route('GET', '/api/x/cardblock', _cardblock)
if not DEMO: ext_background(kb_loop)
