# 89p_clusterwork.py - WHAT EACH PC IS DOING, for the Cluster tab in every Neuron / Cortex window (Nov 16, BLOCK G chat)
# Adds 'work' to each PC in cluster_summary(): [{what, name, pct, est, mins}] - a picture / 3D shape it is drawing, an asset
# build (Blender, parts\89n_blendhelp.py), a chat answer; for the hub its asset-queue step. ComfyUI and Blender report no
# progress to Local-Brain, so pct is an ESTIMATE (est=True): time so far against how long that PC took last time
# (learned here; starting guesses below), held under 95% until the job really ends.
CW_GUESS = {'picture': 240.0, 'shape': 120.0, 'build': 300.0}
CW = {'took': {}, 'seen': {}}          # (pc, what) -> seconds it took last time;  pc -> (what, name, start time) now


def _cw_pct(pc, what, secs):
    took = CW['took'].get((pc, what)) or CW_GUESS.get(what) or 300.0
    return max(1, min(95, int(100 * secs / took)))


def _cw_learn(pc, what, name, secs):
    """a job this PC was doing has gone: remember how long it took (an average, so one odd job does not swing it)"""
    if secs < 10: return
    old = CW['took'].get((pc, what))
    CW['took'][(pc, what)] = secs if old is None else 0.6 * old + 0.4 * secs


def cw_node_work(nid, pc, drawing, busy=0, tps_now=None):
    out, now_t = [], time.time()
    if drawing and drawing.get('name'):
        step = str(drawing.get('step') or '')
        what = 'shape' if '3D' in step or 'shape' in step else 'picture'
        secs = float(drawing.get('secs') or 0)
        out.append({'what': what, 'name': drawing.get('name'), 'step': step, 'pct': _cw_pct(pc, what, secs), 'est': True, 'mins': round(secs / 60, 1)})
    try:
        with BH['lock']: bj = [j for j in BH['jobs'].values() if j.get('pc') == pc]
        for j in bj:
            secs = now_t - j['t']
            out.append({'what': 'build', 'name': j['name'], 'step': 'Blender build', 'pct': _cw_pct(pc, 'build', secs), 'est': True, 'mins': round(secs / 60, 1)})
    except NameError: pass
    if busy or tps_now:
        out.append({'what': 'chat', 'name': 'answering', 'step': ('%s tok/s' % tps_now) if tps_now else '', 'pct': None, 'est': False, 'mins': None})
    # learn durations: whatever this PC was doing last time and is not doing now has finished
    cur = {(w['what'], w['name']) for w in out if w['what'] in ('picture', 'shape', 'build')}
    for key, (start, last_secs) in list(CW['seen'].get(pc, {}).items()):
        if key not in cur:
            _cw_learn(pc, key[0], key[1], last_secs); CW['seen'][pc].pop(key, None)
    for w in out:
        if w['what'] in ('picture', 'shape', 'build'):
            CW['seen'].setdefault(pc, {})[(w['what'], w['name'])] = (now_t, (w['mins'] or 0) * 60)
    return out


_cluster_summary_before_cw = cluster_summary
def cluster_summary():
    data = _cluster_summary_before_cw()
    try:
        for n in data.get('nodes') or []:
            nid = next((i for i, live in NODES.items() if str((live.get('beat') or {}).get('name') or '').upper() == str(n.get('pc') or '').upper()), None)
            n['work'] = (cw_node_work(nid, str(n.get('pc') or '').upper(), n.get('drawing'), n.get('busy'), n.get('tps_now')) if n.get('online') else []) + [w for w in (n.get('work') or []) if w.get('what') == 'tagteam']
        q = (data.get('queue') or {}).get('now')
        hub_work = []
        if q:
            pct = next((j.get('pct') for j in (data.get('queue') or {}).get('jobs') or [] if j.get('name') == q.get('name')), None)
            hub_work.append({'what': 'queue', 'name': q.get('name'), 'step': q.get('step'), 'pct': pct, 'est': False, 'mins': q.get('mins')})
        if LIVE.get('tps_now'):
            hub_work.append({'what': 'chat', 'name': 'answering', 'step': '%s tok/s' % LIVE.get('tps_now'), 'pct': None, 'est': False, 'mins': None})
        if isinstance(data.get('hub'), dict): data['hub']['work'] = hub_work
    except Exception as e:
        plog('cluster work summary: %s' % e)
    return data
