# ----------------------------------------------------------------------------- PC help account approvals (2026-11-19, the owner)
# "The Dell only needs to approve PC help on an account once, from and on any PC", with a time limit: 1 week, 1 month,
# 6 months or 1 year. Approvals are made ONLY on the Dell itself (this PC, not through a Neuron's relay) in the owner's
# workspace, and kept in panel-config.json (pchelp_grants). A task from an approved account then runs on any PC where
# PC help is off (or on "approved tasks"), without anyone switching it on there. The approval rides inside the signed
# command to the Neuron, and the PC's own pc_help.py (1.2) keeps its rules: red bar, risky steps refused (nobody said
# yes), mouse movement pauses it, Pause/Break blocks approvals there for an hour, and each PC can refuse approvals.
# Accounts other than the owner could not use PC help at all before; with an approval they can, for their own tasks only.
CFG.setdefault('pchelp_grants', {})
PCH_GRANT_DAYS = {'1w': (7, '1 week'), '1m': (30, '1 month'), '6m': (182, '6 months'), '1y': (365, '1 year')}


def pch_grant(uid):
    """the account's approval if it is still valid, else None"""
    uid = user_id_norm(uid) if uid else ''
    if not uid or uid == GUEST_ID: return None
    g = (CFG.get('pchelp_grants') or {}).get(uid)
    if not isinstance(g, dict): return None
    try:
        if float(g.get('until') or 0) <= time.time(): return None
    except (TypeError, ValueError): return None
    return g


def pch_grant_for_task(t):
    uid = str((t or {}).get('account') or '')
    g = pch_grant(uid) if uid else None
    return {'account': uid, 'name': str(g.get('name') or uid)[:40], 'until': float(g['until'])} if g else None


def pch_grants_list():
    out = []
    for uid, g in sorted((CFG.get('pchelp_grants') or {}).items()):
        if not isinstance(g, dict): continue
        left = float(g.get('until') or 0) - time.time()
        out.append({'account': uid, 'name': g.get('name') or uid, 'until': time.strftime('%Y-%m-%d %H:%M', time.localtime(float(g.get('until') or 0))),
                    'made': g.get('made', ''), 'length': g.get('length', ''), 'days_left': max(0, int(left // 86400)), 'valid': left > 0})
    return out


def pch_call(pc, op, args=None, t=None, who='Local-Brain'):
    """one PC help step on a PC (same as 89k_pchelp.py, plus the account approval of the task's account, if it has one)"""
    args = args if isinstance(args, dict) else {}
    approved = pch_task_approved(t, pc)
    grant = pch_grant_for_task(t)
    tid = str((t or {}).get('id') or '')
    PCH_STATE['busy'] += 1
    try:
        if pch_is_hub(pc):
            if not PCH_LOCAL: raise RuntimeError(PCH_ERR or 'PC help is not available on the hub')
            ctx = {'approved': approved, 'who': who, 'task': tid}
            if grant: ctx['grant'] = grant
            r = PCH_LOCAL.do(op, args, ctx)
            if isinstance(r, dict) and isinstance(r.get('png'), (bytes, bytearray)): r = pch_keep_shot(pch_hub_name(), r.pop('png'), r)
            if isinstance(r, dict): r.pop('shots', None)
            pch_log(pch_hub_name(), op, json.dumps(args)[:120]); return r
        nid, live = node_find(pc)
        if not node_online(live): raise RuntimeError('%s is offline.' % node_label(nid))
        b = live['beat']
        if ver_tuple(b.get('neuron')) < (2, 9): raise RuntimeError('%s runs Neuron %s; PC help needs 2.9 (it updates itself when idle).' % (node_label(nid), b.get('neuron')))
        with NODE_LOCK:
            if not nodes_saved().get(nid, {}).get('approved'): raise RuntimeError('%s is not accepted on the Neurons page.' % node_label(nid))
        hs = b.get('help') or {}
        if op != 'status' and not hs.get('mode') in ('watch', 'away'):
            if not grant:
                raise RuntimeError('PC help is off on %s. Someone at that PC has to switch it on (Neuron window > PC help), or the account needs an approval on the Dell.' % node_label(nid))
            if ver_tuple(b.get('neuron')) < (2, 10): raise RuntimeError('%s runs Neuron %s; account approvals need 2.10 (it updates itself when idle).' % (node_label(nid), b.get('neuron')))
        cid = _cid('rh')
        body = {'k': 'help', 'cid': cid, 'node': str(b.get('id') or nid), 'exp': int(time.time()) + 300, 'op': op, 'args': args,
                'approved': approved, 'who': who, 'task': tid}
        if grant: body['grant'] = grant
        cmd = signed(body)
        PCH_STATE['pending'][cid] = nid
        with NODE_LOCK: NODE_CMDS.setdefault(nid, []).append({'cmd': cid, 'action': 'help', 'args': {'signed': cmd}})
        wait = {'click': 150, 'type': 150, 'key': 150, 'open': 60, 'wait': 90, 'tree': 70, 'shot': 50}.get(op, 45)
        t0 = time.time(); r = None
        while time.time() - t0 < wait:
            r = NODE_RUN_RESULTS.pop(cid, None)
            if r: break
            time.sleep(0.3)
        if not r: raise RuntimeError('no answer from %s after %d s (it may still be doing it; look before trying again)' % (node_label(nid), wait))
        try: res = json.loads(r.get('out') or '{}')
        except ValueError: res = {'error': r.get('note') or 'unreadable answer'}
        if not r.get('ok') or (isinstance(res, dict) and res.get('error')): raise RuntimeError((res or {}).get('error') or r.get('note') or 'refused')
        if isinstance(res, dict) and res.get('shot'):
            with PCH_STATE['ev']:
                PCH_STATE['ev'].wait_for(lambda: cid in PCH_STATE['shots'], 20)
            got = PCH_STATE['shots'].pop(cid, None)
            if got: res['cid'] = cid; pch_keep_shot(node_label(nid), got[1], res)
            else: res['shot_error'] = 'the picture did not arrive'
        if isinstance(res, dict): res.pop('shots', None)
        pch_log(node_label(nid), op, json.dumps(args)[:120]); return res
    except Exception as e:
        pch_log(pc, op, 'refused: %s' % str(e)[:160]); raise
    finally: PCH_STATE['busy'] -= 1


_pch_post_before_grants = pch_post
def pch_post(h, b):
    a = b.get('action'); uid = cur_user(); local = h.client_address[0] in ('127.0.0.1', '::1') and not getattr(h, '_nui', None)
    if a in ('grant_set', 'grant_revoke'):
        if not (local and is_owner()): raise PermissionError('Account approvals are made only on %s itself, in the owner\'s workspace.' % pch_hub_name())
        who = user_id_norm(b.get('account'))
        acc = next((u for u in users_public() if u['id'] == who and not u.get('guest')), None)
        if not acc: raise RuntimeError('Pick an account (Guest cannot be approved).')
        g = CFG.setdefault('pchelp_grants', {})
        if a == 'grant_revoke':
            g.pop(who, None); save_json(CFG_FILE, CFG); alog('PC help: approval taken back from %s' % acc['name'])
            return {'message': 'PC help approval taken back from %s.' % acc['name']}
        days, label = PCH_GRANT_DAYS.get(str(b.get('length') or ''), (None, None))
        if not days: raise RuntimeError('Pick 1 week, 1 month, 6 months or 1 year.')
        until = time.time() + days * 86400
        g[who] = {'name': acc['name'], 'until': until, 'made': time.strftime('%Y-%m-%d %H:%M'), 'length': label}
        save_json(CFG_FILE, CFG); alog('PC help: %s approved for %s (any PC, until %s)' % (acc['name'], label, time.strftime('%Y-%m-%d', time.localtime(until))))
        return {'message': '%s may use PC help on any PC for %s (until %s). Red bar, Pause/Break and the no-risky-steps rule still apply.' % (acc['name'], label, time.strftime('%Y-%m-%d', time.localtime(until)))}
    if a == 'ask':
        g = pch_grant(uid)
        if not is_owner() and not g: raise PermissionError('PC help is not approved for %s. The owner can approve this account on the Dell (PC help page).' % user_name())
        goal = str(b.get('goal') or '').strip(); pc = str(b.get('pc') or '').strip()
        if len(goal) < 6: raise RuntimeError('Say what it should do.')
        if not pc: raise RuntimeError('Pick a PC.')
        if APPROVED_RE.match(goal): raise RuntimeError('Run approved tasks from the approved list.')
        pch_seed()
        t = task_add(PCH_AGENT, goal, by='you' if is_owner() else user_name(), status='approved'); task_update(t['id'], pc=pc, account=uid)
        return {'message': 'Task %s started for %s.%s' % (t['id'], pc, ' Your account approval lets it run there without anyone switching PC help on.' if g else ' It works only while PC help is on there.'), 'id': t['id']}
    if a == 'stop_task' and not is_owner():
        t = task_get(b.get('id'))
        if not t or t.get('agent') != PCH_AGENT or t.get('account') != uid: raise PermissionError('Not your task.')
        AGENT['stop'].add(t['id']); return {'message': 'Stopping after the current step. (Pause/Break at the PC stops it at once.)'}
    return _pch_post_before_grants(h, b)


_pch_state_pub_before_grants = pch_state_pub
def pch_state_pub(h):
    r = _pch_state_pub_before_grants(h)
    uid = cur_user(); g = pch_grant(uid)
    r['grant'] = {'until': time.strftime('%Y-%m-%d', time.localtime(float(g['until']))), 'length': g.get('length', '')} if g else None
    if r.get('local') and is_owner() and not getattr(h, '_nui', None):
        r['grants'] = pch_grants_list()
        r['accounts'] = [{'id': u['id'], 'name': u['name']} for u in users_public() if not u.get('guest')]
    if not is_owner() and g:
        mine = {t['id'] for t in tasks_load() if t.get('agent') == PCH_AGENT and t.get('account') == uid}
        r['tasks'] = [x for x in pch_tasks() if x['id'] in mine]
    return r


ext_route('GET', '/h/grants.js', lambda h, q: ('FILE', J(HERE, 'ui', 'h_grants.js')))
ext_page_script('/h/grants.js')
