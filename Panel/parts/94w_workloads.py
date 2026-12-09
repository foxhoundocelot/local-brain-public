# 94w_workloads.py - the cluster's non-AI workloads in one list (Dec 8, glia-plugins branch)
# Each workload part (94wa_... 94wg_...) adds one entry; the Staff wizard and Claude chats read the list.
#   workload_add({'id': 'render-farm', 'name': 'Blender render farm', 'what': 'one plain sentence', 'kind': 'render',
#                 'ok': fn() -> (True, '') | (False, 'why it cannot run yet'),
#                 'start': fn(goal, by) -> {'id': job_id, 'text': 'what was started'}        (optional: watch-only workloads)
#                 'status': fn(job_id) -> {'state': 'queued|running|done|failed', 'text': '...', 'files': [paths]}})  (optional)
#   GET /api/x/workloads           every workload with its ok() answer
#   runner {"tool":"workloads","action":"list|start|status","id":"render-farm","goal":"...","job":"..."}
WORKLOADS = globals().setdefault('WORKLOADS', [])
WL_KINDS = ('build', 'render', 'transcode', 'backup', 'drives', 'scan', 'game-server')


def workload_add(entry):
    """add or replace one workload entry (by id)"""
    if not isinstance(entry, dict) or not re.match(r'^[a-z0-9][a-z0-9-]{1,40}$', str(entry.get('id') or '')):
        raise ValueError('a workload needs an id (a-z, 0-9, -)')
    if not callable(entry.get('ok')): raise ValueError('a workload needs ok()')
    WORKLOADS[:] = [w for w in WORKLOADS if w.get('id') != entry['id']] + [entry]
    return entry


def workload_get(wid):
    for w in WORKLOADS:
        if w.get('id') == wid: return w
    return None


def _wl_ok(w):
    try:
        r = w['ok']()
        ok, why = (r[0], r[1]) if isinstance(r, (list, tuple)) else (bool(r), '')
        return bool(ok), str(why or '')[:300]
    except Exception as e: return False, 'check failed: %s' % str(e)[:200]


def workloads_list():
    out = []
    for w in WORKLOADS:
        ok, why = _wl_ok(w)
        out.append({'id': w['id'], 'name': w.get('name') or w['id'], 'what': w.get('what') or '', 'kind': w.get('kind') or '',
                    'ok': ok, 'why': why, 'can_start': callable(w.get('start')), 'has_status': callable(w.get('status'))})
    return out


def workloads_action(b, by='runner'):
    a = str(b.get('action') or 'list')
    if a == 'list': return {'ok': True, 'workloads': workloads_list()}
    w = workload_get(str(b.get('id') or ''))
    if not w: raise RuntimeError('no workload called %s (have: %s)' % (b.get('id'), ', '.join(x['id'] for x in WORKLOADS) or 'none'))
    if a == 'start':
        if not callable(w.get('start')): raise RuntimeError('%s only watches; it has nothing to start' % w['id'])
        ok, why = _wl_ok(w)
        if not ok: raise RuntimeError('%s cannot run yet: %s' % (w['id'], why))
        return dict({'ok': True}, **(w['start'](str(b.get('goal') or ''), by) or {}))      # an entry may answer ok False itself
    if a == 'status':
        if not callable(w.get('status')): raise RuntimeError('%s has no job status' % w['id'])
        return dict({'ok': True}, **(w['status'](str(b.get('job') or '')) or {}))
    raise RuntimeError('unknown workloads action: %s' % a)


def _wl_runner(req):
    try: return workloads_action(req, str(req.get('by') or 'runner')[:20])
    except Exception as e: return {'ok': False, 'error': str(e)[:300]}


ext_route('GET', '/api/x/workloads', lambda h, q: {'ok': True, 'workloads': workloads_list()})
ext_runner_tool('workloads', _wl_runner)
RUNNER_READ_ONLY['workloads'] = lambda r: str(r.get('action') or 'list') != 'start'
