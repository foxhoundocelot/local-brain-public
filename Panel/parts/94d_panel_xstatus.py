# 94d_panel_xstatus.py - Dec 6: the wall status panel (and the phone app) get the hub's Status page over the phone door: op 'xstatus'.
# Same data as GET /api/x/status (which PC is doing what: each job with %, step, model, time so far / left; card uses; engines;
# Callosum holds such as "Held by kc-build (am5:unity)"), read only. The Stop-build handles are left out: a panel can not stop anything.
PANEL_OPS = tuple(PANEL_OPS) + ('xstatus',)


def phone_xstatus():
    d = st_state()
    pcs = []
    for p in d.get('pcs') or []:
        q = {k: v for k, v in p.items() if k not in ('jobs', 'board', 'cards', 'engines')}
        q['jobs'] = [{k: v for k, v in (j or {}).items() if k != 'stop'} for j in p.get('jobs') or []]
        q['board'] = [{k: h.get(k) for k in ('chat', 'holds', 'doing', 'until', 'panel_job')} for h in p.get('board') or []]
        q['cards'] = [dict(c) for c in p.get('cards') or []]
        q['engines'] = [{k: e.get(k) for k in ('role', 'engine', 'state', 'model')} for e in p.get('engines') or []]
        pcs.append(q)
    return {'at': d.get('at'), 'pcs': pcs, 'jobs': d.get('jobs'), 'working': d.get('working'), 'waiting': d.get('waiting')}


_phone_op_before_xstatus = phone_op
def phone_op(did, op, a):
    if op == 'xstatus': return phone_xstatus()
    return _phone_op_before_xstatus(did, op, a)
