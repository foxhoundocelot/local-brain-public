# 94sb_staff_branches.py - Dec 8: Staff phases 4 and 5, on top of Dendrites (94n) and the Staff layer (94s).
# Phase 4, "assign to staff": in a staff meeting (or any room where you tick "Use my staff" on the plan card) each branch of a
# Dendrites plan gets a PERSON instead of a bare lane: the employee whose job fits the branch's kind, who is on hours, not on break
# and whose brain is free. Under the hood an employee is a lane with a name: the branch runs on their brain, with their job
# description and notes in front of it. Their department head checks it (when the head thinks with another model family), else the
# usual second-opinion lane. Each branch comes back as a mail in the Inbox from that employee, with the chain of review on it.
# A branch nobody on staff fits goes to "a temp" (the plain Dendrites lane) and the card says so.
# Phase 5: org chart, timesheets and performance reviews (GET /api/x/staff?view=org), from the real records: agent tasks, branches,
# head reviews and redos. Numbers only; nobody is ranked, and an employee with too little work says "not enough work yet".
STAFF_KIND_JOBS = {'code': ('code-reviewer',), 'review': ('qc-video', 'qc-pictures', 'code-reviewer'), 'lore': ('writer',), 'research': ('researcher',),
                   'plan': ('planner',), 'picture': ('asset-artist', 'qc-pictures'), '3d': ('asset-artist',), 'voice': ('writer',), 'sound': ('asset-artist',),
                   'render': (), 'chore': ('office-assistant',)}
STAFF_KIND_DEPTS = {'code': ('engineering',), 'review': ('quality',), 'lore': ('writing',), 'research': ('research',), 'plan': ('planning',),
                    'picture': ('art',), '3d': ('art',), 'render': ('operations',), 'chore': ('office', 'front-office')}


def staff_dn_on(P):
    """does this plan assign staff? staff meetings always; other rooms when the owner ticked "Use my staff" on the card"""
    if P.get('use_staff') is not None: return bool(P['use_staff'])
    try: return room_id_ok(P['room']) in staff_meetings()
    except Exception: return False


def staff_dn_fit(emp, b):
    """a score for how well this employee fits this branch (0 = not at all)"""
    s = 0; kind = b['kind']
    if emp['job'] in STAFF_KIND_JOBS.get(kind, ()): s += 3
    job = next((j for j in staff_jobs()['jobs'] if staff_id_ok(j.get('id')) == emp['job']), None) or {}
    if kind in (job.get('dendrite_kinds') or []): s += 3                  # a drop-in job file can say which kinds it takes
    if emp['dept'] in STAFF_KIND_DEPTS.get(kind, ()): s += 1
    if kind == 'render' and (emp.get('workloads') or (emp.get('charge') or {}).get('kind') == 'workload'): s += 2
    if s and emp['brain']['seat']:
        tier = dn_lane(emp['brain']['seat'])['tier']
        if DN_LEVELS.index(tier) >= DN_LEVELS.index(b['level']): s += 1      # their brain is up to this level
        elif b['level'] == 'hard': s -= 1
    return s


def staff_dn_pick(P, b, T, taken):
    """(employee or None, why)"""
    best, why = None, 'nobody on staff fits %s work: a temp does it' % b['kind']
    for e in staff_all():
        if e['on_break'] or not staff_on_hours(e) or not e['brain']['seat']: continue
        sc = staff_dn_fit(e, b)
        if sc <= 0: continue
        ok, w = dn_free(e['brain']['seat'], P, T)
        if not ok: why = '%s fits, but their brain is not free (%s): a temp does it' % (e['name'], w); continue
        sc -= taken.count(e['id'])                                            # spread the work a little
        if not best or sc > best[0]: best = (sc, e)
    if best: return best[1], '%s (%s) fits %s work' % (best[1]['name'], best[1]['title'], b['kind'])
    return None, why


_staff_dn_route_all_before = dn_route_all
def dn_route_all(P, T=None):
    _staff_dn_route_all_before(P, T)
    T = T or dn_table()
    if not staff_dn_on(P):
        for b in P['branches']: b.pop('emp', None)
        return
    taken = []
    for b in P['branches']:
        if b['state'] in ('skipped', 'done'): continue
        e, why = None, ''
        if b.get('lane_set'): b['emp'] = ''; b['emp_why'] = 'you picked a lane by hand'; continue
        if b.get('emp_set') is not None:                                      # the owner picked (or picked "a temp")
            e = staff_load(b['emp_set']) if b['emp_set'] else None
            why = ('you picked %s' % e['name']) if e else 'you picked a temp'
            if e:
                ok, w = dn_free(e['brain']['seat'], P, T) if e['brain']['seat'] and not e['on_break'] else (False, 'on break or no brain')
                if not ok:
                    why = '%s cannot take it now (%s): a temp does it' % (e['name'], w)
                    e = None
        else: e, why = staff_dn_pick(P, b, T, taken)
        if e:
            b.update(emp=e['id'], lane=e['brain']['seat'], why=why); taken.append(e['id'])
            b['climb'] = dn_route(b, P, T, skip=(b['lane'],))['climb']                      # the climb fits their lane, not the temp's
            c, same = dn_checker(b, P, T); b.update(checker=c, same_family=same); b['estimate'] = dn_estimate(b, T)
        else: b['emp'] = ''; b['emp_why'] = why
    P['on_card'] = sorted({b['lane'] for b in P['branches'] if b['lane']} | {b['checker'] for b in P['branches'] if b['checker']})


_staff_dn_checker_before = dn_checker
def dn_checker(b, P, T=None):
    """an employee's work is checked by their department head when the head thinks with another model family (the chain of review)"""
    e = staff_load(b.get('emp')) if b.get('emp') else None
    if e and e['dept']:
        d = staff_dept(e['dept'])
        h = staff_load(d['head']) if d and d.get('head') and d['head'] != e['id'] else None
        if h and not h['on_break'] and staff_on_hours(h) and h['brain']['seat'] and b.get('lane'):
            T2 = T or dn_table()
            if dn_lane(h['brain']['seat'], T2)['family'] != dn_lane(b['lane'], T2)['family'] and dn_free(h['brain']['seat'], P, T2)[0]:
                b['checker_emp'] = h['id']; return h['brain']['seat'], False
    b['checker_emp'] = ''
    return _staff_dn_checker_before(b, P, T)


_staff_dn_msgs_before = dn_branch_msgs
def dn_branch_msgs(P, b):
    m = _staff_dn_msgs_before(P, b)
    e = staff_load(b.get('emp')) if b.get('emp') else None
    if not e: return m
    a = agent_load(e['agent']) if e['agent'] else None
    play = str((a or {}).get('playbook') or '')[:3000]
    notes = staff_notes(e['id'])[:1500]
    m[0]['content'] = ('Work for %s, done by %s (%s), one of %s\'s AI staff. The name is a label, not a character to play.\n%s\n'
                       'Job description (rules for this job):\n%s\n%s\n'
                       'Attach the proof in the answer (the code, the output, the table the numbers came from). A report with no proof is incomplete.\n\n'
                       % (staff_line(b.get('title') or 'this branch', 80), e['name'], e['title'], owner_name(), staff_process_text(e, []),
                          play or '(none written)', ('Notes from the manager:\n' + notes) if notes.strip() else '')) + m[0]['content']
    return m


_staff_dn_check_msgs_before = dn_check_msgs
def staff_dn_head_msgs(P, b, h):
    return [{'role': 'system', 'content': 'Head review by %s, head of a department on %s\'s AI staff, of one piece of work from the team. Process: 1. read the task '
             'and its "done when"; 2. read the result; 3. check that proof is attached and supports the result. First line: PASS or REDO. '
             'Then one or two sentences why.' % (h['name'], owner_name())},
            _staff_dn_check_msgs_before(P, b)[1]]


def dn_check_msgs(P, b):
    """when the department head is this branch's checker, the check prompt is written in their name (agy review B5: built per branch, never guessed)"""
    h = staff_load(b['checker_emp']) if b.get('checker_emp') else None
    return staff_dn_head_msgs(P, b, h) if h else _staff_dn_check_msgs_before(P, b)


_staff_dn_view_before = dn_view
def dn_view(P):
    v = _staff_dn_view_before(P)
    on = staff_dn_on(P); emps = {}
    v['use_staff'] = on
    for b, src in zip(v['branches'], P['branches']):
        e = emps.get(src.get('emp')) or (staff_load(src['emp']) if src.get('emp') else None)
        if e: emps[e['id']] = e
        h = staff_load(src['checker_emp']) if src.get('checker_emp') else None
        b.update(emp=src.get('emp', ''), emp_name=e['name'] if e else '', emp_title=e['title'] if e else '', emp_pic=staff_look_url(e) if e and 'staff_look_url' in globals() else '',
                 emp_why=src.get('emp_why', ''), head_name=h['name'] if h else '')
    if on and P.get('state') in ('card', 'needs_you'):
        v['staff'] = [{'id': e['id'], 'name': e['name'], 'title': e['title']} for e in staff_all() if not e['on_break']]
    return v


_staff_dn_post_before = dn_api_post
def dn_api_post(h, b):
    b = b or {}; act = b.get('action')
    if act in ('use_staff', 'set_emp'):
        if not is_owner(): raise PermissionError('Only the owner can use Dendrites.')
        P = dn_get(room_id_ok(b.get('room') or 'main'), b.get('plan'))
        if not P: raise ValueError('No such plan.')
        if P['state'] not in ('card', 'needs_you'): raise ValueError('Change who does it before Approve, or when it waits on you.')
        if act == 'use_staff': P['use_staff'] = bool(b.get('on'))
        else:
            br = next((x for x in P['branches'] if x['id'] == str(b.get('branch') or '')), None)
            if not br: raise ValueError('No such branch.')
            eid = staff_id_ok(b.get('emp'))
            if eid and not staff_load(eid): raise ValueError('No such employee.')
            br['emp_set'] = eid; br.pop('lane_set', None)
        dn_route_all(P); dn_save(P)
        return {'plan': dn_view(P)}
    return _staff_dn_post_before(h, b)


# ---- the Inbox: one mail per staff branch
def staff_dn_branches(limit_plans=12):
    out = []
    try: rooms = [f[:-10] for f in os.listdir(room_dir()) if f.endswith('.dendrites')]
    except OSError: rooms = []
    for rid in rooms:
        for P in dn_list(rid)[:limit_plans]:
            for b in P['branches']:
                if b.get('emp') and b['state'] not in ('waiting', 'skipped', 'cancelled') and (b.get('result') or b['state'] in ('working', 'checking', 'failed', 'needs_you', 'blocked')):
                    out.append((P, b))
    return out


def staff_dn_stage(P, b):
    st, v = b['state'], b.get('verdict')
    if st in ('working', 'checking'): return {'code': 'working', 'label': 'Checking' if st == 'checking' else 'Working on it'}
    if st == 'done' and v == 'PASS': return {'code': 'ready', 'label': ('Head checked it: ready for you' if b.get('checker_emp') else 'Second opinion passed it: ready for you')}
    if st == 'done': return {'code': 'unclear', 'label': 'The check gave no clear answer'}
    if v == 'REDO': return {'code': 'sent_back', 'label': 'Sent back twice: needs you'}
    return {'code': 'failed', 'label': {'needs_you': 'Needs you', 'blocked': 'Blocked: waits on another branch', 'interrupted': 'Interrupted by a restart'}.get(st, 'Did not finish')}


def staff_dn_key(P, b): return 'dn:%s:%s:%s' % (P['room'], P['id'], b['id'])


_staff_dn_inbox_before = staff_inbox
def staff_inbox(C=None):
    C = C or staff_ctx(); out = _staff_dn_inbox_before(C); F = C['flags']
    for P, b in staff_dn_branches():
        try:
            key = staff_dn_key(P, b); f = F.get(key) if isinstance(F.get(key), dict) else {}
            e = C['by_id'].get(b['emp']) or staff_load(b['emp'], alumni=True)
            body, atts = staff_extract(b.get('result') or b.get('note') or '')
            needs = b['state'] in ('needs_you', 'blocked', 'failed', 'interrupted')
            out.append({'key': key, 'kind': 'branch', 'from': staff_who(e) if e else staff_who(name=b['emp']), 'subject': staff_line('Plan branch: %s' % b['title'], 120),
                        'preview': staff_line(body or b.get('note') or '', 200), 'at': staff_when(P.get('updated') or P.get('created')), 'needs_sign': False,
                        'folder': 'archive' if f.get('archived') or f.get('signed') else 'inbox', 'read': bool(f.get('read')), 'stage': staff_dn_stage(P, b),
                        'att': len(atts), 'forwarded': len(f.get('forwarded_to') or [])})
        except Exception as ex: plog('Staff: branch %s could not be shown: %r' % (b.get('id'), ex))
    out.sort(key=lambda x: x['at'], reverse=True)
    return out


_staff_dn_report_before = staff_report
def staff_report(key):
    key = str(key or '')
    if not key.startswith('dn:'): return _staff_dn_report_before(key)
    _, rid, pid, bid = (key.split(':') + ['', '', ''])[:4]
    P = dn_get(rid, pid); b = next((x for x in (P or {}).get('branches', []) if x['id'] == bid), None)
    if not b: raise ValueError('That report is gone (the plan underneath was removed).')
    C = staff_ctx(); it = next((x for x in staff_inbox(C) if x['key'] == key), None)
    if not it: raise ValueError('That report is gone.')
    f = C['flags'].get(key) or {}
    body, atts = staff_extract(b.get('result') or '')
    e = C['by_id'].get(b['emp']); h = staff_load(b['checker_emp']) if b.get('checker_emp') else None
    ck = h['name'] if h else ROOM_SEATS.get(b.get('checker'), {}).get('name', b.get('checker') or 'nobody')
    trail = [{'who': owner_name(), 'tag': 'you', 'at': staff_when(P.get('approved')), 'what': 'Approved the plan card', 'detail': staff_line(P['goal'], 300)},
             {'who': it['from']['name'], 'tag': 'AI', 'brain': staff_brain(b.get('worked_by') or b['lane'])['short'], 'at': '', 'what': 'Did the branch (%s, %s)' % (b['kind'], b['level']),
              'detail': staff_line(b['task'], 300)}]
    trail += [{'who': 'Dendrites', 'tag': 'rule', 'at': x.get('ts', ''), 'what': 'Climb', 'detail': staff_line(x['text'], 300)} for x in P.get('log') or [] if ('Branch %s climbs' % bid) in x.get('text', '')]
    if b.get('verdict'): trail.append({'who': ck, 'tag': 'AI', 'brain': staff_brain(b.get('checker') or '')['short'] if b.get('checker') else '', 'at': '',
                                       'what': ('Department head review: ' if h else 'Second opinion: ') + b['verdict'] + (' (same model family: no 2nd family here)' if b.get('same_family') else ''),
                                       'detail': staff_line(b.get('check_note'), 400)})
    if isinstance(f.get('signed'), dict): trail.append({'who': owner_name(), 'tag': 'you', 'at': staff_when(f['signed'].get('at')), 'what': 'Signed off', 'detail': ''})
    ok_ck = b['state'] == 'done' and b.get('verdict') == 'PASS'
    d = dict(it, body=body or b.get('note') or it['subject'], atts=atts, goal=b['task'], trail=trail, can_session=False, raw=None, signoff_note='' if ok_ck else 'The check did not pass this branch.',
             rungs=[{'rung': 'Employee', 'who': it['from']['name'], 'state': 'Did it' if b.get('result') else STATE_WORDS_DN.get(b['state'], b['state']), 'ok': bool(b.get('result'))},
                    {'rung': 'Department head' if h else 'Second opinion', 'who': ck, 'state': b.get('verdict') or 'Not checked yet', 'ok': ok_ck},
                    {'rung': 'You', 'who': owner_name(), 'state': 'Signed off' if f.get('signed') else 'Not signed off', 'ok': bool(f.get('signed'))}],
             actions=(['forward', 'signoff'] if b['state'] == 'done' and not f.get('signed') else ['forward']),
             targets=[{'id': x['id'], 'name': x['name'], 'title': x['title']} for x in C['emps'] if not x['on_break']])
    d['raw'] = {'title': 'Dendrites branch %s of plan %s' % (bid, pid), 'where': 'Chats\\rooms\\%s.dendrites\\%s\\plan.json' % (rid, pid),
                'text': json.dumps(b, indent=1, ensure_ascii=False, default=str)[:60000]}
    if not f.get('read'): staff_flag(key, read=True)
    d['read'] = True; d['flags'] = {k: f.get(k) for k in ('archived', 'signed', 'forwarded_to') if f.get(k)}
    return d


STATE_WORDS_DN = {'working': 'Working on it', 'checking': 'Being checked', 'failed': 'Did not finish', 'needs_you': 'Needs you', 'blocked': 'Waiting on another branch'}


_staff_dn_status_before = staff_status
def staff_status(emp, C):
    with DN_LOCK:
        for (rid, pid), live in DN_LIVE.items():
            for bid, seat in (live.get('turns') or {}).items():
                P = DN_PLANS.get((rid, pid)); b = next((x for x in (P or {}).get('branches', []) if x['id'] == bid), None)
                if not b: continue
                if b.get('emp') == emp['id'] and b['state'] == 'working': return 'working', 'Working', 'On plan branch "%s"' % staff_line(b['title'], 50)
                if b.get('checker_emp') == emp['id'] and b['state'] == 'checking':
                    w = staff_load(b.get('emp')) if b.get('emp') else None
                    return 'working', 'Working', 'Reviewing %s\'s branch "%s"' % (w['name'] if w else 'a', staff_line(b['title'], 40))
    return _staff_dn_status_before(emp, C)


# ---- phase 5: org chart, timesheets, performance
def staff_org():
    C = staff_ctx(); emps = C['emps']; depts = C['depts']
    branches = staff_dn_branches(limit_plans=50)
    week_ago = time.time() - 7 * 86400
    def ts(s):
        try: return time.mktime(time.strptime(str(s)[:19], '%Y-%m-%d %H:%M:%S'))
        except (ValueError, OverflowError): return 0
    rows = []
    for e in emps:
        tasks = [t for t in C['tasks'] if (e['agent'] and t.get('agent') == e['agent']) or t.get('staff_emp') == e['id']]
        fin = [t for t in tasks if t.get('status') in ('done', 'failed', 'stopped')]
        done = [t for t in fin if t.get('status') == 'done']
        brs = [b for P, b in branches if b.get('emp') == e['id'] and b['state'] in ('done', 'failed', 'needs_you')]
        first = [b for b in brs if b['state'] == 'done' and not b.get('climbed') and b.get('verdict') == 'PASS']
        rc = lambda v: len(v) if isinstance(v, list) else int(v) if isinstance(v, (int, float)) else 0       # redos are kept as a list of redo records
        redos = sum(rc((C['flags'].get('task:' + t['id']) or {}).get('redos')) for t in tasks) + sum(1 for b in brs if b.get('climbed'))
        def first_pass(t):
            rv = [r for r in ((C['flags'].get('task:' + t['id']) or {}).get('reviews') or []) if isinstance(r, dict) and r.get('verdict') in ('pass', 'send_back')]
            return rv[0]['verdict'] == 'pass' if rv else (t.get('check') or {}).get('pass') is True
        passed = sum(1 for t in done if first_pass(t)) + len(first)
        n = len(fin) + len(brs)
        secs = sum(int(b.get('secs') or 0) for b in brs) + sum(max(0, int(ts(t.get('finished')) - ts(t.get('started')))) for t in fin if t.get('started') and t.get('finished'))
        week = sum(1 for t in fin if ts(t.get('finished')) > week_ago) + sum(1 for P, b in branches if b.get('emp') == e['id'] and ts(P.get('updated')) > week_ago and b['state'] == 'done')
        reviewed = sum(1 for P, b in branches if b.get('checker_emp') == e['id'] and b.get('verdict'))
        rows.append({'id': e['id'], 'name': e['name'], 'title': e['title'], 'pic': staff_look_url(e) if 'staff_look_url' in globals() else '', 'colour': e['colour'],
                     'av': staff_initials(e['name']), 'dept': e['dept'], 'tasks_done': len(done) + sum(1 for b in brs if b['state'] == 'done'), 'finished': n, 'this_week': week,
                     'passed_first_time': passed, 'redos': redos, 'reviews_done': reviewed, 'hours': round(secs / 3600, 1),
                     'tokens': sum(int(b.get('tokens') or 0) for b in brs),
                     'rate': ('%d%%' % round(100 * passed / n)) if n >= 3 else 'not enough work yet', 'hired': e['hired']})
    org = []
    for d in depts:
        head = C['by_id'].get(d['head'])
        org.append({'id': d['id'], 'name': d['name'], 'colour': d['colour'], 'head': {'id': head['id'], 'name': head['name'], 'title': head['title']} if head else None,
                    'staff': [{'id': e['id'], 'name': e['name'], 'title': e['title'], 'reports_to': e['reports_to']} for e in emps if e['dept'] == d['id'] and e['id'] != d['head']]})
    loose = [{'id': e['id'], 'name': e['name'], 'title': e['title'], 'reports_to': e['reports_to']} for e in emps if not e['dept']]
    return {'owner': owner_name(), 'org': org, 'no_dept': loose, 'rows': rows,
            'about': 'Numbers from the real records: finished tasks and plan branches, head reviews and redos. Hours are time spent working, not time on the clock. '
                     'Pass rate shows from 3 finished pieces of work on.'}


_staff_dn_get_before = staff_api_get
def staff_api_get(h, q):
    g = lambda k, d='': (q.get(k) or [d])[0] if isinstance(q.get(k), list) else (q.get(k) or d)
    if g('view') == 'org':
        if not is_owner(): raise PermissionError('The Staff tab is for the owner of this Local-Brain.')
        return staff_org()
    return _staff_dn_get_before(h, q)


ext_route('GET', '/api/x/staff', staff_api_get)
ext_route('POST', '/api/x/dendrites', dn_api_post)          # the wrapped one ("Use my staff", who does a branch)
