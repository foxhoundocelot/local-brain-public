# 94sc_staff_remote.py - Dec 8: Staff phase 6 and Dendrites phase 5: the phone, the wall panel and Brainstem.
# Phone ops (over the normal encrypted phone link, like the Board Room ones in 90t):
#   staff        read: the team (name, title, status) and the newest 30 reports (who, subject, where it stands)
#   staff_report read: one report (text, chain of review, trail)
#   staff_do     change: {"action": "signoff" | "archive", "key"}       (a look-only phone away from home can read, not change)
#   dn           read: a room's Dendrites plans and their branches
#   dn_do        change: {"action": "approve" | "cancel" | "retry" | "skip" | "climb_ok", "room", "plan", "branch"?}
#                Approving a card that holds plan seats from a phone needs the hub's "paid answers for phones" switch (as in 90t).
# Wall panel (read only, no names of reports): op 'xstaff' -> counts: working, needs you, ready for you, unread; Dendrites working / needs you.
# Brainstem: an ask or a task from someone on staff is worded with their name ("Bill (AI employee, Code Reviewer) asks to use ...").
# Only the words change: the digest an answer is bound to is the same as before.
PANEL_OPS = tuple(PANEL_OPS) + ('xstaff',)
PHONE_CHANGES = tuple(PHONE_CHANGES) + ('staff_do', 'dn_do')
STAFF_PHONE_TEXT = 6000


def staff_phone_counts():
    C = staff_ctx(); cards = [staff_card(e, C) for e in C['emps']]
    items = staff_inbox(C)
    dn_w = dn_n = 0
    with DN_LOCK:
        for P in list(DN_PLANS.values()):
            if P.get('state') not in ('running', 'needs_you'): continue            # old finished / stopped / cancelled plans are not counted
            for b in P.get('branches') or []:
                if b.get('state') in ('working', 'checking'): dn_w += 1
                elif b.get('state') in ('needs_you', 'blocked', 'interrupted'): dn_n += 1
    return {'staff': len(cards), 'working': sum(1 for c in cards if c['status']['code'] == 'working'), 'needs_you': max(sum(1 for c in cards if c['status']['code'] == 'needs'),
                                                                                          sum(1 for x in items if x['folder'] == 'sign')), 'ready': sum(1 for x in items if x['folder'] == 'inbox' and x['stage']['code'] == 'ready'),
            'unread': sum(1 for x in items if not x['read'] and x['folder'] in ('inbox', 'sign')), 'dendrites_working': dn_w, 'dendrites_needs_you': dn_n,
            'line': staff_phone_line(cards, items, dn_w, dn_n)}


def staff_phone_line(cards, items, dn_w, dn_n):
    w = sum(1 for c in cards if c['status']['code'] == 'working'); n = sum(1 for x in items if x['folder'] == 'sign')
    parts = ['Staff: %d working' % w] + (['%d need%s you' % (n, 's' if n == 1 else '')] if n else []) + (['Dendrites: %d working' % dn_w] if dn_w else []) + (['%d branch%s need%s you' % (dn_n, '' if dn_n == 1 else 'es', 's' if dn_n == 1 else '')] if dn_n else [])
    return ', '.join(parts)


def staff_phone_view():
    C = staff_ctx()
    team = [{'id': c['id'], 'name': c['name'], 'title': c['title'], 'ai': True, 'status': c['status']['pill'], 'line': c['status']['line'], 'colour': c['colour'],
             'dept': c['dept_name'], 'head': bool(c['head_of'])} for c in (staff_card(e, C) for e in C['emps'])]
    items = [{'key': x['key'], 'from': x['from']['name'], 'ai': bool(x['from'].get('ai')), 'subject': x['subject'], 'stage': x['stage']['label'], 'code': x['stage']['code'],
              'at': x['at'], 'needs_sign': x['needs_sign'], 'read': x['read'], 'folder': x['folder']} for x in staff_inbox(C) if x['folder'] != 'archive'][:30]
    return {'team': team, 'items': items, 'counts': staff_phone_counts()}


def staff_phone_report(key):
    r = staff_report(key)
    return {'key': r['key'], 'from': r['from']['name'], 'title': r['from'].get('title', ''), 'subject': r['subject'], 'stage': r['stage']['label'],
            'body': str(r.get('body') or '')[:STAFF_PHONE_TEXT], 'cut': len(str(r.get('body') or '')) > STAFF_PHONE_TEXT,
            'rungs': [{k: g.get(k) for k in ('rung', 'who', 'state', 'ok')} for g in r.get('rungs') or []],
            'trail': [{k: str(t.get(k) or '')[:300] for k in ('who', 'tag', 'what', 'detail', 'at')} for t in r.get('trail') or []][:20],
            'actions': [a for a in r.get('actions') or [] if a in ('signoff',)] + ['archive'], 'atts': len(r.get('atts') or [])}


def staff_phone_do(a):
    act = a.get('action'); key = str(a.get('key') or '')
    if act not in ('signoff', 'archive'): return {'error': 'signoff or archive'}
    r = staff_inbox_act({'action': act, 'key': key})
    return {'message': (r or {}).get('message', 'Done.'), 'view': staff_phone_view()}


def dn_phone_view(rid):
    out = []
    for P in dn_list(rid)[:8]:
        v = dn_view(P)
        out.append({'id': v['id'], 'goal': v['goal'], 'state': v['state'], 'plan_seats': v.get('plan_seats') or [], 'totals': v['totals'],
                    'branches': [{k: b.get(k) for k in ('id', 'title', 'kind', 'level', 'state', 'lane_name', 'checker_name', 'note', 'verdict', 'emp_name', 'ask_climb')} for b in v['branches']]})
    return {'room': room_id_ok(rid), 'plans': out}


def dn_phone_do(a):
    act = a.get('action')
    if act not in ('approve', 'cancel', 'retry', 'skip', 'climb_ok'): return {'error': 'approve, cancel, retry, skip or climb_ok'}
    rid = room_id_ok(a.get('room') or 'main'); P = dn_get(rid, a.get('plan'))
    if not P: return {'error': 'No such plan.'}
    T = dn_table()
    plan_seats = [s for s in (P.get('on_card') or []) if dn_lane(s, T)['plan']]
    if act == 'climb_ok':
        b = next((x for x in P['branches'] if x['id'] == str(a.get('branch') or '')), None)
        if b and b.get('ask_climb') and dn_lane(b['ask_climb'], T)['plan'] and not phone_room_paid_ok():
            return {'error': 'Climbing onto a plan seat from the phone needs "paid answers for phones" on the hub. Do it on the hub instead.'}
    if act == 'approve' and plan_seats and not phone_room_paid_ok():
        return {'error': 'This card holds plan seats (%s). Approving it from the phone needs "paid answers for phones" on the hub. Approve it on the hub instead.'
                % ', '.join(ROOM_SEATS[s]['name'] for s in plan_seats)}
    if act == 'approve' and P.get('allow_climbs') and not phone_room_paid_ok():         # agy review B4: "Allow plan climbs" could reach plan seats later
        return {'error': 'This card allows plan climbs. Approving it from the phone needs "paid answers for phones" on the hub. Approve it on the hub instead.'}
    if act == 'retry' and (plan_seats or P.get('allow_climbs')) and not phone_room_paid_ok():     # Codex re-check: a retry can climb when climbs are allowed
        return {'error': 'This plan uses plan seats. Retrying a branch from the phone needs "paid answers for phones" on the hub. Retry it on the hub instead.'}
    dn_act({'action': act, 'room': rid, 'plan': P['id'], 'branch': a.get('branch')})      # a paired phone is the owner's (the same rule as 90t's room_do)
    return dn_phone_view(rid)


_staff_phone_op_before = phone_op
def phone_op(did, op, a):
    try:
        if op == 'xstaff': return staff_phone_counts()
        if op == 'staff': return staff_phone_view()
        if op == 'staff_report': return staff_phone_report(a.get('key'))
        if op == 'staff_do': return staff_phone_do(a)
        if op == 'dn': return dn_phone_view(a.get('room') or 'main')
        if op == 'dn_do': return dn_phone_do(a)
    except Exception as e: return {'error': str(e)[:200]}
    return _staff_phone_op_before(did, op, a)


# ---- Brainstem wording
if 'bs_items' in globals():
    _staff_bs_items_before = bs_items
    def bs_items():
        out = _staff_bs_items_before()
        try:
            emps = staff_all(); by_room = {e['room']: e for e in emps}; by_agent = {e['agent']: e for e in emps if e['agent']}
            for it in out:
                e = by_room.get(it.get('room')) if it.get('kind') == 'room' else None
                if it.get('kind') == 'room' and not e:
                    e = next((x for x in emps if x['brain']['seat'] and it.get('room') in staff_meetings() and ROOM_SEATS.get(x['brain']['seat'], {}).get('name') == it.get('by')), None)
                if it.get('kind') == 'task':
                    t = next((x for x in tasks_load() if x.get('id') == it.get('id')), None)
                    e = by_agent.get((t or {}).get('agent'))
                if not e: continue
                who = '%s (AI employee, %s)' % (e['name'], e['title'])
                if it['kind'] == 'room': it['title'] = '%s asks to use %s' % (who, str(it.get('title', '')).split(' asks to use ', 1)[-1])
                elif it['kind'] == 'task': it['title'] = '%s: a task waits for your Allow' % who
                it['by'] = who
        except Exception as ex: plog('Staff: Brainstem wording skipped: %r' % ex)
        return out
