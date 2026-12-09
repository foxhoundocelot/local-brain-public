# 89zzz_cards.py - PER-CARD CLAIMS (Nov 24, Claude; plan Panel\PLAN-per-card-claims.md). Loads after 89zz_gpuslots.
#
# The owner (Nov 24): "the 2060 and the 5060 need to run at the same time in the future". The holds themselves (PIC_CARD,
# card_hold / card_release / card_free_mb / pc_busy / card_for / chat_card) are in 70_nodes.py next to pic_hold; TripoSG
# (89z) and the 6-view paint (89v) hold only the card they run on. This part does the rest:
#   - chat: no chat is sent to a PC while a job holds the card chat lives on (chat_card; unset = chat may be on every card,
#     so a job on card 1 or up pauses chat there - card 0 jobs behave exactly as before);
#   - tag team: holds EVERY card of the PC while the big model is on them (both or none), and frees them when it ends;
#   - the cards page (gpuslots_state): one row per card for a PC with two or more cards.
# A PC with one card: nothing here changes anything for it.


# ---- chat
def card_chat_blocked(nid):
    """'' when chat may go to this PC, else the job on its chat card"""
    pc = str(((NODES.get(nid) or {}).get('beat') or {}).get('name') or '')
    cc = chat_card(pc)
    with PIC_LOCK:
        if cc is None: hs = [v for (i, n), v in PIC_CARD.items() if i == nid]          # card 0 jobs: as before (they unload chat themselves)
        elif cc == 0: hs = [PIC_NODE.get(nid)]
        else: hs = [PIC_CARD.get((nid, cc))]
    h = next((x for x in hs if x and not x.get('tt')), None)
    return str(h.get('name') or 'a GPU job') if h else ''


_chat_nodes_ready_before_cards = chat_nodes_ready
def chat_nodes_ready(even_unreachable=False):
    r = _chat_nodes_ready_before_cards(even_unreachable)
    if not PIC_CARD and not CFG.get('chat_card'): return r       # the usual case: nothing to filter
    return [x for x in r if not card_chat_blocked(x[0])]


# ---- Nov 26: pictures leave chat alone when it lives on another card. Every picture / shape / edit job reaches a Neuron as
# draw_picture through node_cmd, and runs on card 0 (the Neuron's ComfyUI). The profile's before_picture used to unload
# LM Studio every time (both cards). Now, when chat is pinned to another card (chat_card), the job carries keep_chat and
# Neuron 2.11.2+ skips that unload and keeps taking chat while it draws. chat_card unset (today) = nothing changes.
_node_cmd_before_cards = node_cmd
def node_cmd(nid, action, args=None):
    if action == 'draw_picture' and isinstance(args, dict) and 'keep_chat' not in args:
        b = (NODES.get(nid) or {}).get('beat') or {}
        if ver_tuple(b.get('neuron')) >= (2, 11, 2) and not card_unloads_chat(str(b.get('name') or ''), 0): args = dict(args, keep_chat=True)
    return _node_cmd_before_cards(nid, action, args)


# ---- Nov 26: a PC whose chat is pinned to one card (chat_card) gets no tag team: its LM Studio sees only that card, so the
# big model can't spread over both (Qwen3 14B on the 2060 alone spills to RAM, 12 tok/s). Unpin chat to get tag team back.
_tt_cfg_before_cards = tt_cfg
def tt_cfg():
    return {pc: v for pc, v in _tt_cfg_before_cards().items() if chat_card(pc) is None}


# ---- tag team: both cards or none
def _tt_cards(nid):
    return max(1, len(node_gpus(nid)))


def _tt_job(pc): return 'tagteam-' + str(pc).upper()


def tt_release_cards(nid, pc):
    for n in range(0, 8): card_release(nid, n, _tt_job(pc))


def tt_hold_cards(nid, pc):
    """take every card of the PC for tag team; False (and nothing held) if any is taken"""
    rec = {'job': _tt_job(pc), 'name': 'tag team chat model', 'node': pc, 'at': time.time(), 'edit': True, 'tt': True}
    for n in range(_tt_cards(nid)):
        if not card_hold(nid, n, rec):
            tt_release_cards(nid, pc); return False
    return True


_tt_pc_busy_before_cards = tt_pc_busy
def tt_pc_busy(pc):
    why = _tt_pc_busy_before_cards(pc)
    if why: return why
    try: nid = node_find(pc)[0]
    except RuntimeError: return 'offline'
    b = pc_busy(nid)                                   # Nov 24: a job on card 1 (TripoSG on the 2060) also keeps tag team off
    return ('busy with %s' % b) if b else ''


_tt_enter_before_cards = tt_enter
def tt_enter(pc, c):
    st = tt_state(pc)
    why = tt_pc_busy(pc)
    if why: return _tt_enter_before_cards(pc, c)       # it notes "waiting: ..." itself
    try: nid = node_find(pc)[0]
    except RuntimeError: return
    with TT['lock']: st['entering'] = True
    try:
        if not tt_hold_cards(nid, pc):
            with TT['lock']: st.update(idle_since=None, note='waiting: a card was taken just now')
            return
        try: _tt_enter_before_cards(pc, c)
        finally:
            if st.get('mode') != 'tagteam': tt_release_cards(nid, pc)
    finally:
        with TT['lock']: st['entering'] = False


_tt_exit_before_cards = tt_exit
def tt_exit(pc, why):
    try: _tt_exit_before_cards(pc, why)
    finally:
        try: tt_release_cards(node_find(pc)[0], pc)
        except RuntimeError: pass


_tt_tick_before_cards = tt_tick
def tt_tick():
    _tt_tick_before_cards()
    # holds left by a tag team that ended another way (the PC went offline): free them
    with PIC_LOCK:
        held = {(i, h['node']) for i, h in list(PIC_NODE.items()) + [(k[0], v) for k, v in PIC_CARD.items()] if (h or {}).get('tt')}
    for nid, pc in held:
        st = tt_state(str(pc).upper())
        if st.get('mode') == 'normal' and not st.get('entering'): tt_release_cards(nid, pc)


# ---- the cards page: one row per card on a PC with two or more cards
_gpuslots_state_before_cards = gpuslots_state
def gpuslots_state():
    r = _gpuslots_state_before_cards()
    rows = []
    for row in r.get('cards') or []:
        nm = str(row.get('card') or '')
        try: nid = node_find(nm)[0] if nm and not nm.startswith('P40') else None
        except RuntimeError: nid = None
        gpus = node_gpus(nid) if nid else []
        if len(gpus) < 2: rows.append(row); continue
        rows.append(dict(row, card='%s card 0 (%s)' % (nm, str(gpus[0].get('name') or '?').replace('GeForce ', ''))))
        for n in range(1, len(gpus)):
            h = card_held(nid, n)
            kind = ('chat model' if h.get('tt') else 'shape' if h.get('shape') else 'paint' if h.get('mv') else 'job') if h else ''
            free = card_free_mb(nid, n)
            rows.append({'card': '%s card %d (%s)' % (nm, n, str(gpus[n].get('name') or '?').replace('GeForce ', '')),
                         'doing': ('%s: %s' % (kind, h.get('name'))) if h else '',
                         'secs': round(time.time() - float(h.get('at') or time.time())) if h else 0,
                         'why_not': '' if h else ('free, %d MB' % free if free is not None else 'not in the heartbeat'),
                         'last': '', 'done': None, 'failed': None})
    r['cards'] = rows
    return r


# ---- {"tool":"cards"}: see and set which card does what (no need to touch panel-config.json)
#   {"tool":"cards"}                                                   = the holds and both settings
#   {"tool":"cards","pc":"PC-NAME","job":"triposg","card":1}   = send TripoSG there to card 1 ("card": null = back to card 0)
#   {"tool":"cards","pc":"PC-NAME","chat_card":1}              = chat is pinned to card 1 there ("all" = not pinned)
CARD_JOB_KINDS = ('triposg', 'paint')
def cards_state():
    with PIC_LOCK:
        held = [{'pc': h.get('node') or nid[:8], 'card': 0, 'job': h.get('name')} for nid, h in PIC_NODE.items()] + \
               [{'pc': h.get('node') or k[0][:8], 'card': k[1], 'job': h.get('name')} for k, h in PIC_CARD.items()]
    return {'card_jobs': CFG.get('card_jobs') or {}, 'chat_card': CFG.get('chat_card') or {}, 'held': held, 'kinds': list(CARD_JOB_KINDS)}


def _cards_runner(req):
    pc = str(req.get('pc') or '').strip().upper()
    if 'job' in req or 'chat_card' in req:
        if not pc: raise RuntimeError('Say which PC ("pc").')
        if 'job' in req:
            kind = str(req.get('job') or '')
            if kind not in CARD_JOB_KINDS: raise RuntimeError('job must be one of: %s' % ', '.join(CARD_JOB_KINDS))
            t = CFG.setdefault('card_jobs', {}).setdefault(pc, {})
            if req.get('card') in (None, '', 0, '0'): t.pop(kind, None)
            else: t[kind] = max(0, min(7, int(req['card'])))
            if not t: CFG['card_jobs'].pop(pc, None)
        if 'chat_card' in req:
            v = req.get('chat_card')
            if v in (None, '', 'all'): CFG.setdefault('chat_card', {}).pop(pc, None)
            else: CFG.setdefault('chat_card', {})[pc] = max(0, min(7, int(v)))
            if v not in (None, '', 'all') and tt_state(pc).get('mode') == 'tagteam':      # Nov 26: pinned chat = no tag team there
                try: tt_exit(pc, 'chat pinned to card %s' % v)
                except Exception as e: plog('Cards: could not end tag team on %s: %s' % (pc, e))
        save_json(CFG_FILE, CFG)
        plog('Cards: %s now %s, chat card %s' % (pc, (CFG['card_jobs'] or {}).get(pc) or 'all on card 0', (CFG.get('chat_card') or {}).get(pc, 'not pinned')))
    return dict(cards_state(), ok=True)


ext_runner_tool('cards', _cards_runner)
RUNNER_READ_ONLY['cards'] = lambda r: 'job' not in r and 'chat_card' not in r
ext_route('GET', '/api/g/cards', lambda h, q: cards_state())
