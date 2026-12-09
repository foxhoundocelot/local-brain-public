# 94n_dendrites.py - Dec 8: Dendrites. A Board Room talks a job through; "Branch it" splits the agreed plan into branches (one task
# each, with a kind and a level), the Thalamus router picks the best-fit lane for each one (a local model, a free hosted one, a plan
# seat), branches that don't wait on each other run side by side, a model from ANOTHER family checks each result, and one short line
# per branch lands back in the room. Design: Panel\PLAN-dendrites.md (rev 2). A layer on 90s / 90u / 90x: it wraps none of their
# functions, it only calls them (room_get, room_ask, room_seat_state, room_note...).
#
# Owner answers used (Dec 8, recommended ones): approving the plan card counts as naming every plan seat on it; the planner is the
# room preset's lead seat; the money budget per plan is $0 (no paid API); a /branch command outside a room comes later.
#
# What this first version does NOT do yet (said on the card, never pretended): branches run with tools OFF (text answers: code in
# blocks, plans, writing); picture / 3D / voice / render branches get their prompt or job written, not queued (that is the Engines
# step); no git worktrees yet (nothing is written into a repo, so nothing needs merging).
#
#   GET  /api/x/dendrites?room=ID              the room's plans (newest first), lanes, profile
#   POST /api/x/dendrites {"action": ..., "room", "plan"?, ...}       owner only
#        branch {goal?}          the lead seat writes the plan (or {"plan": {...}} to give it yourself) -> a plan card
#        set {branch, lane? level? drop?} | profile {profile} | allow_climbs {on}
#        approve | cancel | retry {branch} | skip {branch} | climb_ok {branch}
#   Files: Chats\rooms\<room>.dendrites\<plan>\plan.json (+ <branch>.md results). Table: Panel\dendrites\lanes.json.
import threading as _dn_threading, uuid as _dn_uuid

DN_DIR = J(HERE, 'dendrites')
DN_LANES_FILE = J(DN_DIR, 'lanes.json')
DN_KINDS = ('code', 'review', 'lore', 'research', 'plan', 'picture', '3d', 'voice', 'sound', 'render', 'chore')
DN_TEXT_KINDS = ('code', 'review', 'lore', 'research', 'plan', 'chore')
DN_LEVELS = ('easy', 'medium', 'hard')
DN_STATES = ('waiting', 'blocked', 'working', 'checking', 'done', 'failed', 'needs_you', 'skipped', 'cancelled', 'interrupted')
DN_PROFILES = ('thrifty', 'balanced', 'best')
DN_LOCK = _dn_threading.RLock()
DN_LIVE = {}            # (room, plan) -> {'thread', 'turns': {branch: lane}}
DN_PLANS = {}           # (room, plan) -> plan dict (the one in memory; plan.json is written on every change)

DN_DEFAULT = {
    'version': 1,
    'about': 'Dendrites lane table. route[kind][level] = lanes to try, best first; the first one that is free wins. A lane is a Board Room seat id. '
             'Lanes this PC does not have are skipped. family = the model family (a check is always done by another family when one is installed). '
             'bill = whose quota it uses. Cluster extras can be added in site.json under dendrites.route / dendrites.lanes.',
    'lanes': {
        'minerva': {'family': 'local-qwen', 'bill': 'local', 'tier': 'easy'}, 'thoth': {'family': 'local-gpt', 'bill': 'local', 'tier': 'medium'},
        'nemotron': {'family': 'hosted-free', 'bill': 'free', 'tier': 'easy'}, 'openrouter': {'family': 'hosted-free', 'bill': 'free', 'tier': 'easy'},
        'groq': {'family': 'hosted-free', 'bill': 'free', 'tier': 'easy'}, 'cerebras': {'family': 'hosted-free', 'bill': 'free', 'tier': 'easy'},
        'gemini': {'family': 'gemini', 'bill': 'google-plan', 'tier': 'medium'}, 'hydrogen': {'family': 'gemini', 'bill': 'google-plan', 'tier': 'easy'},
        'gempro': {'family': 'gemini', 'bill': 'google-plan', 'tier': 'medium'}, 'carbon': {'family': 'gemini', 'bill': 'google-plan', 'tier': 'hard'},
        'agy-sonnet': {'family': 'claude', 'bill': 'google-plan', 'tier': 'medium'}, 'agy-opus': {'family': 'claude', 'bill': 'google-plan', 'tier': 'hard'},
        'haiku': {'family': 'claude', 'bill': 'claude-plan', 'tier': 'easy'}, 'sonnet': {'family': 'claude', 'bill': 'claude-plan', 'tier': 'medium'},
        'claude': {'family': 'claude', 'bill': 'claude-plan', 'tier': 'medium'}, 'opus': {'family': 'claude', 'bill': 'claude-plan', 'tier': 'hard'},
        'fable': {'family': 'claude', 'bill': 'claude-plan', 'tier': 'hard'}, 'gpt': {'family': 'openai', 'bill': 'chatgpt-plan', 'tier': 'hard'}},
    'route': {
        'code':     {'easy': ['minerva', 'haiku', 'groq', 'cerebras'], 'medium': ['sonnet', 'gemini', 'agy-sonnet', 'thoth'], 'hard': ['opus', 'carbon', 'agy-opus', 'fable']},
        'review':   {'easy': ['groq', 'cerebras', 'nemotron', 'minerva'], 'medium': ['gemini', 'sonnet', 'thoth'], 'hard': ['fable', 'opus', 'gpt', 'carbon']},
        'lore':     {'easy': ['minerva', 'groq', 'openrouter'], 'medium': ['thoth', 'gemini'], 'hard': ['fable', 'opus', 'carbon']},
        'research': {'easy': ['groq', 'cerebras', 'minerva'], 'medium': ['gemini', 'thoth'], 'hard': ['opus', 'carbon']},
        'plan':     {'easy': ['gemini', 'minerva'], 'medium': ['gempro', 'gemini', 'thoth'], 'hard': ['carbon', 'opus']},
        'chore':    {'easy': ['minerva', 'groq'], 'medium': ['minerva', 'thoth'], 'hard': ['thoth', 'sonnet']},
        'picture':  {'easy': ['minerva', 'groq'], 'medium': ['minerva', 'gemini'], 'hard': ['gemini', 'sonnet']},
        '3d':       {'easy': ['minerva', 'groq'], 'medium': ['minerva', 'gemini'], 'hard': ['gemini', 'sonnet']},
        'voice':    {'easy': ['minerva', 'groq'], 'medium': ['minerva'], 'hard': ['minerva', 'gemini']},
        'sound':    {'easy': ['minerva', 'groq'], 'medium': ['minerva'], 'hard': ['minerva', 'gemini']},
        'render':   {'easy': ['minerva', 'groq'], 'medium': ['minerva'], 'hard': ['minerva', 'thoth']}},
    'plan_caps': {'claude-plan': 2, 'google-plan': 2, 'chatgpt-plan': 1},
    'limits': {'branches': 8, 'wall_min': 120, 'climbs': 2, 'plan_calls': 30, 'money_usd': 0},
}

# the easy-tier Claude option the design asked for (claude command, Claude plan, only when named - like the other Claude seats)
if 'haiku' not in ROOM_SEATS:
    ROOM_SEATS['haiku'] = {'name': 'Haiku', 'alias': (), 'paid': True, 'cli': 'claude-haiku-5-5', 'what': 'Haiku on your Claude plan: only when you name it (quick, light work)'}
    ROOM_HANDLE['haiku'] = 'haiku'
    _dn_o = list(ROOM_ORDER)
    _dn_at = _dn_o.index('sonnet') + 1 if 'sonnet' in _dn_o else len(_dn_o)
    ROOM_ORDER = tuple(_dn_o[:_dn_at] + ['haiku'] + _dn_o[_dn_at:])


# ----------------------------------------------------------------------------- the lane table
def dn_table():
    d = load_json(DN_LANES_FILE, None)
    if not isinstance(d, dict) or not isinstance(d.get('route'), dict): d = DN_DEFAULT
    T = {'lanes': dict(DN_DEFAULT['lanes']), 'route': {k: dict(v) for k, v in DN_DEFAULT['route'].items()}, 'plan_caps': dict(DN_DEFAULT['plan_caps']), 'limits': dict(DN_DEFAULT['limits'])}
    for src in (d, {'lanes': site('dendrites.lanes') or {}, 'route': site('dendrites.route') or {}}):
        for k, v in (src.get('lanes') or {}).items():
            if isinstance(v, dict) and k in ROOM_SEATS: T['lanes'][k] = dict(T['lanes'].get(k, {}), **{a: str(b) for a, b in v.items() if a in ('family', 'bill', 'tier')})
        for kind, lv in (src.get('route') or {}).items():
            if kind in DN_KINDS and isinstance(lv, dict):
                for lev, ls in lv.items():
                    if lev in DN_LEVELS and isinstance(ls, list): T['route'].setdefault(kind, {})[lev] = [str(x) for x in ls if str(x) in ROOM_SEATS][:12]
    for k in ('plan_caps', 'limits'):
        if isinstance(d.get(k), dict): T[k].update({a: b for a, b in d[k].items() if isinstance(b, (int, float))})
    caps = CFG.get('dendrites_plan_caps')
    if isinstance(caps, dict): T['plan_caps'].update({a: int(b) for a, b in caps.items() if isinstance(b, int)})
    return T


def dn_lane(seat, T=None):
    T = T or dn_table(); L = T['lanes'].get(seat) or {}
    S = ROOM_SEATS.get(seat) or {}
    fam = L.get('family') or ('claude' if 'cli' in S else 'gemini' if S.get('agy') else 'openai' if S.get('acp') == 'codex' else 'hosted-free' if S.get('prov') else 'local')
    bill = L.get('bill') or ('claude-plan' if 'cli' in S else 'google-plan' if S.get('agy') else 'chatgpt-plan' if S.get('acp') == 'codex' else 'free' if S.get('prov') else 'local')
    return {'id': seat, 'name': S.get('name', seat), 'family': fam, 'bill': bill, 'tier': L.get('tier') or 'medium', 'plan': bill.endswith('-plan')}


DN_BILL_WORDS = {'local': 'this PC (power only)', 'free': 'free online service', 'claude-plan': 'your Claude plan', 'google-plan': 'your Google AI plan', 'chatgpt-plan': 'your ChatGPT plan'}


def dn_money_lane(seat):
    """a lane that costs real dollars (a paid hosted model, e.g. OpenRouter without :free) - never with the $0 default budget"""
    S = ROOM_SEATS.get(seat) or {}
    if not S.get('prov'): return False
    try: return room_paid(seat)
    except Exception: return False


# ----------------------------------------------------------------------------- plan fields + checks
def dn_plan_check(d, limit=8):
    """(clean plan, [errors]). Unknown needs ids and dependency loops are refused before any card is shown."""
    errs = []
    if not isinstance(d, dict): return None, ['The plan is not a JSON object.']
    goal = ' '.join(str(d.get('goal') or '').split())[:400]
    if not goal: errs.append('The plan has no goal.')
    raw = d.get('branches') if isinstance(d.get('branches'), list) else []
    if not raw: errs.append('The plan has no branches.')
    if len(raw) > limit: errs.append('The plan has %d branches; at most %d.' % (len(raw), limit)); raw = raw[:limit]
    out, ids = [], []
    for n, b in enumerate(raw, 1):
        if not isinstance(b, dict): errs.append('Branch %d is not an object.' % n); continue
        bid = re.sub(r'[^a-z0-9_-]', '', str(b.get('id') or n).lower())[:20] or str(n)
        if bid in ids: errs.append('Two branches are called "%s".' % bid); continue
        ids.append(bid)
        kind = str(b.get('kind') or 'chore').lower().strip()
        if kind not in DN_KINDS: errs.append('Branch %s: kind "%s" is not one of %s.' % (bid, kind[:20], ', '.join(DN_KINDS))); kind = 'chore'
        lev = str(b.get('level') or '').lower().strip()
        lev = {'light': 'easy', 'med': 'medium', 'difficult': 'hard'}.get(lev, lev)
        task = str(b.get('task') or '').strip()[:4000]
        if not task: errs.append('Branch %s has no task.' % bid)
        if lev not in DN_LEVELS:
            try: lev = {'light': 'easy'}.get(difficulty([{'role': 'user', 'content': task}])[0], difficulty([{'role': 'user', 'content': task}])[0])
            except Exception: lev = 'medium'
            if lev not in DN_LEVELS: lev = 'medium'
        needs = [re.sub(r'[^a-z0-9_-]', '', str(x).lower())[:20] for x in (b.get('needs') if isinstance(b.get('needs'), list) else [])][:8]
        out.append({'id': bid, 'title': ' '.join(str(b.get('title') or task[:60] or bid).split())[:80], 'kind': kind, 'level': lev, 'task': task,
                    'needs': [x for x in dict.fromkeys(needs) if x], 'done_when': ' '.join(str(b.get('done_when') or '').split())[:300]})
    have = {b['id'] for b in out}
    for b in out:
        for x in b['needs']:
            if x == b['id']: errs.append('Branch %s waits on itself.' % b['id'])
            elif x not in have: errs.append('Branch %s waits on "%s", which is not in the plan.' % (b['id'], x))
    if not errs:                                             # a loop: a -> b -> a
        state = {}
        def visit(i, path):
            if state.get(i) == 1: errs.append('The branches wait on each other in a loop: %s.' % ' -> '.join(path + [i])); return
            if state.get(i) == 2: return
            state[i] = 1
            for x in next(b for b in out if b['id'] == i)['needs']:
                visit(x, path + [i])
                if errs: return
            state[i] = 2
        for b in out:
            visit(b['id'], [])
            if errs: break
    return {'goal': goal, 'branches': out}, errs


# ----------------------------------------------------------------------------- the Thalamus: which lane does a branch get?
def dn_running_by_bill():
    n = {}
    with DN_LOCK:
        for (rid, pid), live in DN_LIVE.items():
            for bid, seat in (live.get('turns') or {}).items(): b = dn_lane(seat)['bill']; n[b] = n.get(b, 0) + 1
    return n


def dn_free(seat, P, T, busy_seats=(), on_card=None, asking=False):
    """(free?, why not). The checks, in the design's order. asking=True: a climb that will ask you first (agy review B4)."""
    if seat not in ROOM_SEATS: return False, 'not a seat here'
    if ROOM_SEATS[seat].get('acp'): return False, 'works only inside a room (agent mode), not as a branch yet'
    try:
        if not room_seat_installed(seat): return False, 'not set up on this PC'
    except Exception: pass
    on, why = room_seat_state(seat)
    if not on: return False, why
    L = dn_lane(seat, T)
    if P.get('local_only') and L['bill'] not in ('local',): return False, 'this room is set to local only'
    if dn_money_lane(seat) and float(P.get('budget', {}).get('money_usd', T['limits'].get('money_usd', 0)) or 0) <= 0: return False, 'costs money; the money budget is $0'
    if L['plan'] and not user_may_pay(): return False, 'plan seats are not allowed for this account'
    if L['plan'] and P.get('approved') and seat not in (P.get('on_card') or []) and not asking:     # Codex re-check: "Allow plan climbs" covers climbs only
        return False, 'a plan seat that was not on the card you approved'
    if seat in busy_seats: return False, 'already busy on another branch of this plan'
    if L['plan']:
        calls = int(P.get('totals', {}).get('plan_calls', 0)); cap = int(P.get('budget', {}).get('plan_calls', T['limits'].get('plan_calls', 30)))
        if calls >= cap: return False, 'skipped: budget (%d plan calls used of %d)' % (calls, cap)
    return True, ''


def dn_route(b, P, T=None, busy_seats=(), skip=()):
    """-> {'lane', 'why', 'skipped': [[seat, why]], 'climb'}. Picks the first free lane for the branch's kind and level (profile applied)."""
    T = T or dn_table()
    lev = b.get('level_set') or b['level']
    prof = P.get('profile') or 'balanced'
    if prof == 'best' and lev != 'hard': lev = DN_LEVELS[DN_LEVELS.index(lev) + 1]
    order = list((T['route'].get(b['kind']) or T['route']['chore']).get(lev) or [])
    if prof == 'thrifty' and lev != 'hard': order.sort(key=lambda s: 0 if dn_lane(s, T)['bill'] in ('local', 'free') else 1)
    skipped, lane = [], ''
    for s in order:
        if s in skip: continue
        ok, why = dn_free(s, P, T, busy_seats)
        if ok: lane = s; break
        skipped.append([s, why])
    if not lane:                                              # nothing in the row is free: any free lane of that tier or below, so a 1-PC install still works
        for s in ROOM_ORDER:
            if s in skip or s in order or s not in ROOM_SEATS: continue
            if DN_LEVELS.index(dn_lane(s, T)['tier']) > DN_LEVELS.index(lev): continue
            ok, why = dn_free(s, P, T, busy_seats)
            if ok: lane = s; break
    climb = ''
    if lane and lev != 'hard':
        up = (T['route'].get(b['kind']) or T['route']['chore']).get(DN_LEVELS[DN_LEVELS.index(lev) + 1]) or []
        climb = next((s for s in up if s != lane and dn_free(s, P, T)[0]), '')
    elif lane:
        climb = next((s for s in order if s != lane and dn_free(s, P, T)[0]), '')
    why = ('first free lane for %s / %s' % (b['kind'], lev)) if lane in order else ('nothing in the %s / %s row is free here, so the nearest free lane' % (b['kind'], lev)) if lane else 'no lane is free'
    return {'lane': lane, 'why': why, 'skipped': skipped[:8], 'climb': climb}


def dn_checker(b, P, T=None):
    """a lane from ANOTHER family than the one that did the work; when only one family is here, a fresh same-family critic, labelled so"""
    T = T or dn_table(); fam = dn_lane(b['lane'], T)['family'] if b.get('lane') else ''
    lev = b['level']
    rows = [T['route']['review'].get(lev) or [], T['route']['review'].get('easy') or [], T['route']['review'].get('medium') or []]
    seen = []
    for s in [x for r in rows for x in r] + list(ROOM_ORDER):
        if s in seen or s not in ROOM_SEATS: continue
        seen.append(s)
        if dn_lane(s, T)['family'] == fam: continue
        if dn_lane(s, T)['plan'] and s not in (P.get('on_card') or []) and lev == 'easy': continue     # an easy branch is not checked on a plan seat
        if dn_free(s, P, T)[0]: return s, False
    return (b['lane'], True) if b.get('lane') else ('', True)


# ----------------------------------------------------------------------------- plans on disk
def dn_dir(rid, pid=None):
    d = J(room_dir(), room_id_ok(rid) + '.dendrites')
    return J(d, pid) if pid else d


def dn_save(P):
    P['updated'] = time.strftime('%Y-%m-%d %H:%M:%S')
    os.makedirs(dn_dir(P['room'], P['id']), exist_ok=True)
    save_json(J(dn_dir(P['room'], P['id']), 'plan.json'), P)          # save_json writes to a temp file and swaps it in


def dn_get(rid, pid):
    rid = room_id_ok(rid); pid = re.sub(r'[^a-z0-9-]', '', str(pid or ''))[:40]
    with DN_LOCK:
        P = DN_PLANS.get((rid, pid))
        if P: return P
        P = load_json(J(dn_dir(rid, pid), 'plan.json'), None)
        if not isinstance(P, dict) or P.get('id') != pid: return None
        if (rid, pid) not in DN_LIVE:                         # read after a restart: a branch that was mid-turn died with the old panel
            for b in P.get('branches') or []:
                if b.get('state') in ('working', 'checking'):
                    b['state'] = 'interrupted'; b['note'] = 'The panel restarted while this branch was running. It re-runs from the start of its step.'
        DN_PLANS[(rid, pid)] = P
        return P


def dn_list(rid):
    try: ids = [x for x in os.listdir(dn_dir(rid)) if os.path.isfile(J(dn_dir(rid), x, 'plan.json'))]
    except OSError: ids = []
    out = [dn_get(rid, x) for x in ids]
    return sorted([P for P in out if P], key=lambda P: P.get('created', ''), reverse=True)


def dn_new_plan(R, plan, by, errs=()):
    T = dn_table()
    pid = time.strftime('%m%d-%H%M') + '-' + _dn_uuid.uuid4().hex[:4]
    P = {'id': pid, 'room': R['id'], 'room_name': R.get('name') or R['id'], 'created': time.strftime('%Y-%m-%d %H:%M:%S'), 'by': by, 'state': 'card',
         'goal': plan['goal'], 'profile': 'balanced', 'allow_climbs': False, 'local_only': False, 'climbs': 0,
         'budget': {'money_usd': T['limits'].get('money_usd', 0), 'plan_calls': T['limits'].get('plan_calls', 30)},
         'limits': {'wall_min': T['limits'].get('wall_min', 120), 'climbs': T['limits'].get('climbs', 2)},
         'totals': {'tokens': 0, 'plan_calls': 0, 'cost_usd': 0.0, 'secs': 0}, 'branches': [], 'log': []}
    for b in plan['branches']:
        P['branches'].append(dict(b, state='waiting', lane='', why='', skipped=[], climb='', checker='', same_family=False, result='', verdict='', note='',
                                  tokens=0, plan_calls=0, secs=0, tries=0, climbed=False, level_set=''))
    dn_route_all(P, T)
    with DN_LOCK: DN_PLANS[(R['id'], pid)] = P
    dn_save(P)
    return P


def dn_route_all(P, T=None):
    """(re)pick lanes for the card. A lane the owner set by hand is kept while it is free."""
    T = T or dn_table(); taken = []
    for b in P['branches']:
        if b['state'] in ('skipped', 'done'): continue
        if b.get('lane_set') and dn_free(b['lane_set'], P, T)[0]:
            b.update(lane=b['lane_set'], why='you picked it', skipped=[]); b['climb'] = dn_route(b, P, T)['climb']
        else:
            r = dn_route(b, P, T); b.update(lane=r['lane'], why=r['why'], skipped=r['skipped'], climb=r['climb'])
        c, same = dn_checker(b, P, T) if b['lane'] else ('', False)
        b.update(checker=c, same_family=same)
        b['estimate'] = dn_estimate(b, T)
    P['on_card'] = sorted({b['lane'] for b in P['branches'] if b['lane']} | {b['checker'] for b in P['branches'] if b['checker']})


DN_KIND_MULT = {'code': 6, 'review': 3, 'lore': 5, 'research': 5, 'plan': 4, 'chore': 2}


def dn_estimate(b, T):
    tok = (len(b['task']) // 4 + 400) * DN_KIND_MULT.get(b['kind'], 3)
    L = dn_lane(b['lane'], T) if b.get('lane') else None
    return {'tokens': tok, 'bill': L['bill'] if L else '', 'words': '~%dk tokens on %s' % (max(1, round(tok / 1000)), DN_BILL_WORDS.get(L['bill'], '?')) if L else 'no lane free'}


def dn_note(P, text):
    P.setdefault('log', []).append({'ts': time.strftime('%H:%M:%S'), 'text': str(text)[:400]})
    P['log'] = P['log'][-200:]


# ----------------------------------------------------------------------------- planning ("Branch it")
DN_PLAN_ASK = ('Split the work this room agreed on into branches that different AI models can do on their own. Answer with ONE JSON object and nothing else:\n'
               '{"goal": "one sentence", "branches": [{"id": "1", "title": "2 to 6 words", "kind": "code|review|lore|research|plan|picture|3d|voice|sound|render|chore", '
               '"level": "easy|medium|hard", "task": "what to do, complete enough for someone who did not read the room", "needs": ["ids this waits on"], '
               '"done_when": "how to tell it is finished"}]}\n'
               'Rules: at most %d branches; most branches should NOT wait on others; "needs" only lists ids from this plan; keep each task self-contained; '
               'pick the lowest level that will do. Branches run without tools: they answer with text and code blocks.')


def dn_lead(R):
    """the room's lead seat: a TICKED seat that is free to answer (agy review B1: not an agent-mode seat, not a plan seat this account may not use).
    The one whose role says lead / architect first, else the first ticked plan seat, else the first ticked seat. '' when none fits."""
    T = dn_table(); P0 = {'local_only': False, 'budget': {}, 'totals': {}}
    ch = [s for s in ROOM_ORDER if s in (R.get('checked') or []) and s in ROOM_SEATS]
    if not ch: ch = [s for s in ROOM_ORDER if s in ROOM_SEATS and not dn_lane(s, T)['plan']]     # nothing ticked: a house or free seat writes it
    free = [s for s in ch if dn_free(s, P0, T)[0]]
    roles = R.get('roles') or {}
    lead = next((s for s in free if re.search(r'\blead|architect|planner|orchestrat', str(roles.get(s) or ''), re.I)), '')
    return lead or next((s for s in free if room_plan(s)), '') or (free[0] if free else '')


def dn_mock_plan(goal):
    return {'goal': goal or 'demo plan', 'branches': [
        {'id': '1', 'title': 'Write the code', 'kind': 'code', 'level': 'medium', 'task': 'Write the code for: ' + (goal or 'the demo'), 'needs': [], 'done_when': 'code compiles'},
        {'id': '2', 'title': 'Write the blurb', 'kind': 'lore', 'level': 'easy', 'task': 'Write a short blurb for: ' + (goal or 'the demo'), 'needs': [], 'done_when': 'two sentences'},
        {'id': '3', 'title': 'Review it all', 'kind': 'review', 'level': 'easy', 'task': 'Check the code and the blurb fit together.', 'needs': ['1', '2'], 'done_when': 'a PASS or a list of fixes'}]}


def dn_branch_it(R, goal='', given=None):
    """-> the new plan (a card), or raises with what went wrong. The lead seat writes it; one try to fix an error."""
    T = dn_table(); limit = int(T['limits'].get('branches', 8))
    if given is not None:
        plan, errs = dn_plan_check(given, limit)
        if errs: raise ValueError('The plan has problems: ' + ' '.join(errs[:4]))
        return dn_new_plan(R, plan, 'you')
    seat = dn_lead(R)
    if not seat: raise ValueError('No ticked seat in this room can write the plan right now (agent-mode seats like ChatGPT cannot yet). Tick another seat, or give the plan yourself.')
    with ROOM_LOCK: last = [x for x in R['lines'] if x['from'] != 'room'][-40:]
    nm = lambda w: owner_name() if w == OWNER_ID else ROOM_SEATS.get(w, {}).get('name', w)
    talk = '\n'.join('[%s] %s' % (nm(x['from']), str(x['text'])[:2500]) for x in last)
    goal = ' '.join(str(goal or '').split())[:400]
    if not talk and not goal: raise ValueError('Nothing was said in this room yet. Talk it through first, or give a goal.')
    if DEMO:
        mine = [x['text'] for x in last if x['from'] == OWNER_ID]
        plan, errs = dn_plan_check(dn_mock_plan(goal or (mine[-1][:120] if mine else '')), limit)
        return dn_new_plan(R, plan, ROOM_SEATS[seat]['name'])
    ask = DN_PLAN_ASK % limit + (('\nThe goal, from %s: %s' % (owner_name(), goal)) if goal else '')
    msgs = [{'role': 'system', 'content': 'You are the lead in %s\'s Board Room "%s". You turn what the room agreed on into a plan of branches. You answer with one JSON object and nothing else.'
             % (owner_name(), R.get('name') or R['id'])}, {'role': 'user', 'content': (talk or '(no talk yet)') + '\n\n' + ask}]
    errs = ['no answer']
    for attempt in (1, 2):
        text, tok, cost = dn_ask({'id': 'plan-' + R['id'], 'room': R['id'], 'branches': []}, seat, msgs)     # tools off, never the room's own tools or folder
        with ROOM_LOCK: R['tokens'] += int(tok or 0); R['cost'] += float(cost or 0)
        m = re.search(r'\{.*\}', text or '', re.S)
        try: d = json.loads(m.group(0)) if m else None
        except ValueError: d = None
        plan, errs = dn_plan_check(d, limit) if isinstance(d, dict) else (None, ['The answer was not one JSON object.'])
        if not errs: return dn_new_plan(R, plan, ROOM_SEATS[seat]['name'])
        msgs = msgs + [{'role': 'assistant', 'content': (text or '')[:6000]}, {'role': 'user', 'content': 'That plan has problems: ' + ' '.join(errs[:6]) + '\nAnswer again with the fixed JSON object only.'}]
    raise ValueError('%s could not write a plan that checks out: %s' % (ROOM_SEATS[seat]['name'], ' '.join(errs[:4])))


# ----------------------------------------------------------------------------- running
def dn_branch_msgs(P, b):
    done = {x['id']: x for x in P['branches']}
    got = '\n\n'.join('Result of branch %s "%s":\n%s' % (x, done[x]['title'], str(done[x].get('result') or '')[:3000]) for x in b['needs'] if x in done)
    eng = ''
    if b['kind'] not in DN_TEXT_KINDS:
        eng = ('\nThis is a %s branch. You cannot make the %s yourself here: write the exact prompt or job description the %s tool needs '
               '(subject, style, size, length, file name), ready to paste, and say which tool it is for.' % (b['kind'], b['kind'], b['kind']))
    sys_ = ('You do ONE part of a bigger plan from %s\'s Board Room "%s". Do only your part, completely. You have no tools: answer with the result itself '
            '(code in fenced blocks, text, lists). Do not ask questions back; if something is missing, make a sensible choice and say which.%s\nEnd with one line: DONE: <one sentence>.'
            % (owner_name(), P.get('room_name') or P['room'], eng))
    user = 'The whole plan\'s goal: %s\n\nYour branch: %s (%s, %s)\nTask: %s\n%s%s' % (P['goal'], b['title'], b['kind'], b['level'], b['task'],
                                                                                    ('Done when: %s\n' % b['done_when']) if b['done_when'] else '', ('\n' + got) if got else '')
    if b.get('redo_note'): user += '\n\nA checker sent your last answer back: %s\nYour last answer:\n%s\nFix it.' % (b['redo_note'][:600], str(b.get('result') or '')[:3000])
    return [{'role': 'system', 'content': sys_}, {'role': 'user', 'content': user}]


def dn_ask(P, seat, msgs):
    """one answer from one lane, tools off, with the plan's own throwaway room state (never the real room's tools or context)"""
    rid = 'dn-' + P['id']
    R = room_get(rid)                                          # in memory only: nothing is written unless a line is added, and none is
    with ROOM_LOCK: R['checked'] = [seat]; R['name'] = 'Dendrites %s' % P['id']; R['tools'] = False
    if DEMO:
        last = msgs[-1]['content']
        if 'PASS or REDO' in msgs[0]['content']: return 'PASS\nLooks complete for the task (demo check).', 60, 0.0
        time.sleep(float(CFG.get('dn_mock_delay', 0.05)))
        return '(demo) %s did this branch.\n```\nprint("demo")\n```\nDONE: demo result for %s' % (ROOM_SEATS[seat]['name'], last[:40].replace('\n', ' ')), 200, 0.0
    return room_ask(R, seat, msgs)


def dn_check_msgs(P, b):
    return [{'role': 'system', 'content': 'You check one result from a plan. First line: PASS or REDO. Then one or two sentences why. Be strict about the task and "done when", '
             'not about style.'},
            {'role': 'user', 'content': 'Plan goal: %s\nBranch: %s\nTask: %s\nDone when: %s\n\nThe result:\n%s' % (P['goal'], b['title'], b['task'], b['done_when'] or '(not given)',
                                                                                                                  str(b.get('result') or '')[:8000])}]


def dn_book(P, b, seat, tok, cost, secs):
    L = dn_lane(seat)
    with DN_LOCK:
        b['tokens'] += int(tok or 0); b['secs'] += int(secs)
        P['totals']['tokens'] += int(tok or 0); P['totals']['cost_usd'] = round(P['totals']['cost_usd'] + float(cost or 0), 5); P['totals']['secs'] += int(secs)
        if L['plan']: b['plan_calls'] += 1; P['totals']['plan_calls'] += 1
    try:
        if L['bill'] in ('free', 'claude-plan', 'google-plan', 'chatgpt-plan'): model_use_add('dendrites', seat, tok // 2, tok - tok // 2, guessed=True, secs=secs)
        else: usage_add('dendrites', 'local', seconds=secs, tokens_guessed=tok)
    except Exception: pass


def dn_branch_run(P, b):
    """one branch, start to end: work -> check -> maybe one climb. Runs in its own thread."""
    key = (P['room'], P['id']); T = dn_table()
    def turn(seat):
        with DN_LOCK: DN_LIVE.setdefault(key, {}).setdefault('turns', {})[b['id']] = seat
    def unturn():
        with DN_LOCK: (DN_LIVE.get(key) or {}).get('turns', {}).pop(b['id'], None)
    try:
        while True:
            if P['state'] != 'running': return
            seat = b['lane']
            ok, why = dn_free(seat, P, T) if seat else (False, 'no lane is free')
            if not ok:
                b.update(state='needs_you', note='Its lane is not free: %s. Retry, pick another lane, or Skip.' % why); dn_save(P); return
            b.update(state='working', note='', tries=b['tries'] + 1); dn_save(P); turn(seat); t0 = time.time()
            try: text, tok, cost = dn_ask(P, seat, dn_branch_msgs(P, b))
            except Exception as e: text, tok, cost = '', 0, 0.0; b['note'] = '%s could not answer: %s' % (ROOM_SEATS[seat]['name'], str(e)[:200])
            unturn(); dn_book(P, b, seat, tok, cost, time.time() - t0)
            if P['state'] != 'running': return
            if not str(text or '').strip():
                if dn_climb(P, b, T, b.get('note') or 'empty answer'): continue
                if b['state'] == 'needs_you': return                     # the climb asks you first
                b.update(state='failed', note=b.get('note') or '%s gave an empty answer.' % ROOM_SEATS[seat]['name']); dn_save(P); return
            b['result'] = str(text)[:60000]; b['worked_by'] = seat
            try:
                with open(J(dn_dir(P['room'], P['id']), '%s.md' % b['id']), 'w', encoding='utf-8') as f: f.write('# %s\n\n%s\n' % (b['title'], b['result']))
            except OSError: pass
            chk, same = dn_checker(b, P, T)
            b.update(state='checking', checker=chk, same_family=same); dn_save(P)
            verdict, vnote = 'PASS', 'no checker was free, so it was not checked'
            if chk:
                turn(chk); t0 = time.time()
                try:
                    v, tok, cost = dn_ask(P, chk, dn_check_msgs(P, b))
                    first = (str(v or '').strip().split('\n') or [''])[0].upper()
                    verdict = 'REDO' if 'REDO' in first else 'PASS' if 'PASS' in first else 'UNCLEAR'
                    vnote = ' '.join(str(v or '').split())[:400]
                except Exception as e: verdict, vnote, tok, cost = 'UNCLEAR', 'the check failed: %s' % str(e)[:160], 0, 0.0
                unturn(); dn_book(P, b, chk, tok, cost, time.time() - t0)
            b.update(verdict=verdict, check_note=vnote)
            if verdict == 'REDO':
                b['redo_note'] = vnote
                if dn_climb(P, b, T, 'the checker sent it back'): continue
                if b['state'] == 'needs_you': dn_report(P, b); return
                b.update(state='needs_you', note='The checker sent it back twice (or no climb was allowed): %s' % vnote[:200]); dn_save(P); dn_report(P, b); return
            b.update(state='done', note='' if verdict == 'PASS' else 'The check gave no clear answer.'); dn_save(P); dn_report(P, b); return
    except Exception as e:
        plog('Dendrites: branch %s/%s failed: %r' % (P['id'], b['id'], e))
        b.update(state='failed', note='Something broke: %s' % str(e)[:200]); dn_save(P)
    finally: unturn()


def dn_climb(P, b, T, why):
    """one tier up, once per branch, at most limits.climbs per plan. A climb onto a plan seat that is not on the approved card asks first."""
    if b.get('climbed') or P['climbs'] >= int(P['limits'].get('climbs', 2)): return False
    up = b.get('climb') or ''
    if not up or not dn_free(up, P, T, asking=True)[0]: return False
    if dn_lane(up, T)['plan'] and up not in (P.get('on_card') or []) and not P.get('allow_climbs'):
        b.update(state='needs_you', note='%s; climbing to %s needs your OK (it is a plan seat that was not on the card).' % (why, ROOM_SEATS[up]['name']), ask_climb=up); dn_save(P)
        return False
    with DN_LOCK:
        P['climbs'] += 1
        if up not in (P.get('on_card') or []): P['on_card'] = sorted(set(P.get('on_card') or []) | {up})     # allowed by "Allow plan climbs": now on the card
    dn_note(P, 'Branch %s climbs from %s to %s (%s).' % (b['id'], ROOM_SEATS.get(b['lane'], {}).get('name', b['lane']), ROOM_SEATS[up]['name'], why))
    b.update(lane=up, climbed=True, climb=''); dn_save(P)
    return True


def dn_report(P, b):
    try:
        R = room_get(P['room'])
        L = dn_lane(b.get('worked_by') or b['lane'])
        ck = (' checked by %s%s (%s)' % (ROOM_SEATS.get(b['checker'], {}).get('name', b['checker']), ', same family: no 2nd family here' if b['same_family'] else '', b['verdict'])) if b.get('checker') else ' not checked'
        room_note(R, 'Dendrite %s "%s": %s on %s,%s. %s tokens%s, %s.' % (b['id'], b['title'], {'done': 'done', 'needs_you': 'needs you'}.get(b['state'], b['state']), L['name'], ck,
                                                                           '{:,}'.format(b['tokens']), (', %d plan call%s' % (b['plan_calls'], '' if b['plan_calls'] == 1 else 's')) if b['plan_calls'] else '',
                                                                           '%d min' % max(1, round(b['secs'] / 60)) if b['secs'] >= 30 else '%d s' % b['secs']))
    except Exception as e: plog('Dendrites: report line failed: %r' % e)


def dn_runner(P):
    """the plan's loop: starts every branch whose needs are done, side by side (one seat once per plan, hub-wide plan caps), until all end"""
    key = (P['room'], P['id']); T = dn_table(); t_end = time.time() + 60 * int(P['limits'].get('wall_min', 120))
    threads = {}
    try:
        while P['state'] == 'running':
            if time.time() > t_end:
                P['state'] = 'stopped'; dn_note(P, 'Stopped: the plan ran past its time limit (%d min).' % P['limits'].get('wall_min', 120)); break
            by = {b['id']: b for b in P['branches']}
            for b in P['branches']:
                if b['state'] in ('waiting', 'blocked'):
                    bad = [x for x in b['needs'] if by[x]['state'] in ('failed', 'needs_you', 'cancelled', 'interrupted')]
                    if bad: b.update(state='blocked', note='waiting on #%s' % ', #'.join(bad)); continue
                    if any(by[x]['state'] not in ('done', 'skipped') for x in b['needs']): b.update(state='waiting', note=''); continue
                    busy = [by[i]['lane'] for i, t in threads.items() if t.is_alive()]
                    with DN_LOCK: busy += [x for live in DN_LIVE.values() for x in (live.get('turns') or {}).values()]     # agy review 6: a checker or another plan using it
                    if b['lane'] in busy: continue                       # one seat at a time
                    L = dn_lane(b['lane'], T) if b['lane'] else None
                    if L and L['plan'] and dn_running_by_bill().get(L['bill'], 0) >= int(T['plan_caps'].get(L['bill'], 2)):
                        b['note'] = 'waiting: plan busy (%s)' % DN_BILL_WORDS[L['bill']]; continue
                    t = _dn_threading.Thread(target=dn_branch_run, args=(P, b), daemon=True, name='dn-%s-%s' % (P['id'], b['id']))
                    threads[b['id']] = t; b['state'] = 'working'; t.start()
            live = [t for t in threads.values() if t.is_alive()]
            open_ = [b for b in P['branches'] if b['state'] in ('waiting', 'working', 'checking')]
            if not live and not open_:
                stuck = [b for b in P['branches'] if b['state'] in ('needs_you', 'blocked', 'interrupted', 'failed')]
                P['state'] = 'needs_you' if any(b['state'] in ('needs_you', 'blocked', 'interrupted') for b in stuck) else 'finished'
                dn_finish(P); break
            time.sleep(0.05 if DEMO else 1.0)
    except Exception as e:
        plog('Dendrites: plan %s runner failed: %r' % (P['id'], e)); P['state'] = 'failed'
    finally:
        with DN_LOCK:
            live = DN_LIVE.get(key)
            if live and live.get('thread') is _dn_threading.current_thread(): DN_LIVE.pop(key, None)
        dn_save(P)


def dn_finish(P):
    done = [b for b in P['branches'] if b['state'] == 'done']; other = [b for b in P['branches'] if b['state'] not in ('done', 'skipped')]
    t = P['totals']
    try:
        room_note(room_get(P['room']), 'Dendrites plan "%s" %s: %d of %d branches done%s. %s tokens, %d plan call%s%s. Results: Chats\\rooms\\%s.dendrites\\%s.'
                  % (P['goal'][:80], 'finished' if P['state'] == 'finished' else 'needs you', len(done), len(P['branches']),
                     ('; waiting on you: ' + ', '.join('#%s %s' % (b['id'], b['state'].replace('_', ' ')) for b in other)) if other else '',
                     '{:,}'.format(t['tokens']), t['plan_calls'], '' if t['plan_calls'] == 1 else 's', (', $%.2f' % t['cost_usd']) if t['cost_usd'] else '', P['room'], P['id']))
    except Exception as e: plog('Dendrites: finish line failed: %r' % e)


def dn_start(P):
    key = (P['room'], P['id'])
    with DN_LOCK:
        live = DN_LIVE.get(key)
        if live and live.get('thread') and live['thread'].is_alive(): return
        P['state'] = 'running'
        t = _dn_threading.Thread(target=dn_runner, args=(P,), daemon=True, name='dn-plan-%s' % P['id'])
        DN_LIVE[key] = {'thread': t, 'turns': {}}
    dn_save(P); t.start()


def dn_resume_all():
    """after a restart (Update Gate handoff): plans that were running pick up again. An interrupted chat turn is re-run once by itself."""
    try: rooms = [f[:-10] for f in os.listdir(room_dir()) if f.endswith('.dendrites')]
    except OSError: return 0
    n = 0
    for rid in rooms:
        for P in dn_list(rid):
            if P.get('state') != 'running': continue
            for b in P['branches']:
                if b['state'] == 'interrupted' and not b.get('auto_retried'): b.update(state='waiting', auto_retried=True, note='re-run after a restart')
            dn_note(P, 'Picked up again after a panel restart.'); dn_start(P); n += 1
    return n


# ----------------------------------------------------------------------------- the API
def dn_view(P):
    T = dn_table()
    return {**{k: P.get(k) for k in ('id', 'room', 'created', 'by', 'state', 'goal', 'profile', 'allow_climbs', 'climbs', 'budget', 'limits', 'totals', 'log', 'on_card', 'updated', 'local_only')}, **{
        'branches': [dict({k: b.get(k) for k in ('id', 'title', 'kind', 'level', 'task', 'needs', 'done_when', 'state', 'lane', 'why', 'skipped', 'climb', 'checker', 'same_family',
                                                  'verdict', 'check_note', 'note', 'tokens', 'plan_calls', 'secs', 'tries', 'climbed', 'estimate', 'worked_by', 'ask_climb')},
                         result=str(b.get('result') or '')[:20000], lane_name=ROOM_SEATS.get(b['lane'], {}).get('name', b['lane']),
                         checker_name=ROOM_SEATS.get(b.get('checker'), {}).get('name', b.get('checker') or ''),
                         climb_name=ROOM_SEATS.get(b.get('climb'), {}).get('name', b.get('climb') or ''), bill=dn_lane(b['lane'], T)['bill'] if b['lane'] else '')
                     for b in P['branches']],
        'plan_seats': [ROOM_SEATS[s]['name'] for s in (P.get('on_card') or []) if dn_lane(s, T)['plan']]}}


def dn_api_get(h, q):
    if not is_owner(): raise PermissionError('Only the owner can see Dendrites plans.')
    g = lambda k, d='': (q.get(k) or [d])[0] if isinstance(q.get(k), list) else (q.get(k) or d)
    rid = room_id_ok(g('room', 'main'))
    T = dn_table()
    return {'room': rid, 'plans': [dn_view(P) for P in dn_list(rid)[:20]], 'profiles': list(DN_PROFILES), 'kinds': list(DN_KINDS), 'levels': list(DN_LEVELS),
            'lanes': [{'id': s, 'name': ROOM_SEATS[s]['name'], 'family': dn_lane(s, T)['family'], 'bill': dn_lane(s, T)['bill'], 'on': room_seat_state(s)[0]} for s in ROOM_ORDER if s in ROOM_SEATS],
            'bill_words': DN_BILL_WORDS, 'demo': bool(DEMO), 'lead': ROOM_SEATS.get(dn_lead(room_get(rid)), {}).get('name', ''),
            'limits_note': 'First version: branches run with tools off (text and code blocks); picture / 3D / voice branches get their prompt written, not queued.'}


def dn_api_post(h, b):
    if not is_owner(): raise PermissionError('Only the owner can use Dendrites.')
    return dn_act(b)


def dn_act(b):
    """the actions, after the caller checked who may do them (the page: the owner; the phone: a paired phone, 94sc)"""
    b = b or {}; act = b.get('action'); R = room_get(b.get('room') or 'main')
    if act == 'branch':
        P = dn_branch_it(R, b.get('goal') or '', b.get('plan') if isinstance(b.get('plan'), dict) else None)
        room_note(R, 'Plan card ready: %d branches for "%s". Look it over in the Dendrites column, then Approve.' % (len(P['branches']), P['goal'][:80]))
        return {'plan': dn_view(P), 'message': 'Plan card ready.'}
    P = dn_get(R['id'], b.get('plan'))
    if not P: raise ValueError('No such plan.')
    br = next((x for x in P['branches'] if x['id'] == str(b.get('branch') or '')), None)
    if act in ('set', 'retry', 'skip', 'climb_ok') and not br: raise ValueError('No such branch.')
    if act == 'set':
        if P['state'] not in ('card', 'needs_you', 'finished', 'stopped'): raise ValueError('Change a branch before Approve, or when it waits on you.')
        if b.get('drop'):
            if any(br['id'] in x['needs'] for x in P['branches'] if x['state'] != 'skipped'): raise ValueError('Another branch waits on this one. Drop that one first.')
            br.update(state='skipped', note='dropped by you')
        if b.get('level'):
            if b['level'] not in DN_LEVELS: raise ValueError('Level is easy, medium or hard.')
            br['level'] = b['level']; br['level_set'] = b['level']
        if 'lane' in b:
            s = str(b.get('lane') or '')
            if s and s not in ROOM_SEATS: raise ValueError('No such lane.')
            if s:
                ok, why = dn_free(s, P, dn_table())
                if not ok: raise ValueError('%s is not free: %s' % (ROOM_SEATS[s]['name'], why))
            br['lane_set'] = s
        dn_route_all(P)
    elif act == 'profile':
        if b.get('profile') not in DN_PROFILES: raise ValueError('Profile is thrifty, balanced or best.')
        if P['state'] != 'card': raise ValueError('Pick the profile before Approve.')
        P['profile'] = b['profile']; dn_route_all(P)
    elif act == 'allow_climbs': P['allow_climbs'] = bool(b.get('on'))
    elif act == 'local_only':
        if P['state'] != 'card': raise ValueError('Set this before Approve.')
        P['local_only'] = bool(b.get('on')); dn_route_all(P)
    elif act == 'approve':
        if P['state'] not in ('card',): raise ValueError('This plan was approved already.')
        shown = set(P.get('on_card') or [])
        dn_route_all(P)
        new = [s for s in P['on_card'] if s not in shown and dn_lane(s)['plan']]
        if new:                                                   # agy review B4: never approve a plan seat you were not shown
            dn_save(P)
            raise ValueError('The lanes changed since you looked: %s is now on the card (a plan seat). Look the card over again, then Approve.' % ', '.join(ROOM_SEATS[s]['name'] for s in new))
        if any(not x['lane'] for x in P['branches'] if x['state'] != 'skipped'): raise ValueError('A branch has no free lane. Drop it or pick a lane.')
        P['approved'] = time.strftime('%Y-%m-%d %H:%M:%S')
        dn_note(P, 'Approved by %s. Plan seats named by approving: %s.' % (owner_name(), ', '.join(ROOM_SEATS[s]['name'] for s in P['on_card'] if dn_lane(s)['plan']) or 'none'))
        room_note(R, 'Dendrites plan approved: %d branches running.' % len([x for x in P['branches'] if x['state'] != 'skipped']))
        dn_start(P)
    elif act == 'cancel':
        P['state'] = 'cancelled'
        for x in P['branches']:
            if x['state'] in ('waiting', 'blocked', 'working', 'checking', 'needs_you', 'interrupted'): x.update(state='cancelled')
        dn_note(P, 'Cancelled by you.'); room_note(R, 'Dendrites plan cancelled. A model already answering finishes its sentence, and its answer is dropped.')
    elif act in ('retry', 'skip', 'climb_ok'):
        if act == 'skip': br.update(state='skipped', note='skipped by you')
        else:
            if act == 'climb_ok' and br.get('ask_climb'):
                with DN_LOCK: P['climbs'] += 1
                br.update(lane=br['ask_climb'], climbed=True, ask_climb='', climb='')
                if br['lane'] not in P['on_card']: P['on_card'] = sorted(set(P['on_card']) | {br['lane']})
            elif act == 'retry':
                r = dn_route(br, P); br.update(lane=br.get('lane_set') or r['lane'] or br['lane'], climb=r['climb'])
            br.update(state='waiting', note='')
            for x in P['branches']:
                if x['state'] == 'blocked': x.update(state='waiting', note='')
        if P['state'] in ('needs_you', 'finished', 'stopped', 'running'): dn_start(P)
    else: raise ValueError('Unknown action.')
    dn_save(P)
    return {'plan': dn_view(P)}


def dn_busy():
    """the Update Gate waits for a branch with a live chat turn; one only waiting on others does not hold an update"""
    out = []
    with DN_LOCK:
        for (rid, pid), live in DN_LIVE.items():
            for bid, seat in (live.get('turns') or {}).items(): out.append('Dendrites: %s is working on branch %s in "%s"' % (ROOM_SEATS.get(seat, {}).get('name', seat), bid, rid))
    return out


ext_route('GET', '/api/x/dendrites', dn_api_get)
ext_route('POST', '/api/x/dendrites', dn_api_post)
ext_busy_check(dn_busy)
def _dn_resume_later():
    try:
        n = dn_resume_all()
        if n: plog('Dendrites: %d plan(s) picked up after the restart.' % n)
    except Exception as e: plog('Dendrites: resume failed: %r' % e)


if not DEMO and not CFG.get('dendrites_no_resume'):
    _dn_t = _dn_threading.Timer(8.0, _dn_resume_later); _dn_t.daemon = True; _dn_t.start()
ext_route('GET', '/x/dendrites.js', lambda h, q: ('FILE', J(HERE, 'ui', 'x_dendrites.js')))
ext_page_script('/x/dendrites.js')
