# 94xb_k8s_round2.py - k8s ideas, round 2 (Dec 8 2026): AUTO-RESTART services, ANY PC THAT FITS, MOVE IF DEAD, PC WARNINGS.
# Loads after round 1 (94x_k8s_pcs.py: Rest this PC, why-waiting) and the heartbeat (94j), before the update gate (94z).
# Plan: Staged\k8s-ideas\PLAN-k8s-ideas.md ideas 3, 4, 5 and 10. Everything here is off until site.json or a request asks for it.
#
# 5. Auto-restart (k8s: liveness probe + restartPolicy). site.json:
#      "heartbeat": {"restart": {"gpuwatch": {"tries": 3, "wait_s": [30, 120, 600]}}}
#    A listed service that goes quiet waits wait_s[0], is restarted (the panel's own stop + start, NOT the Services page's, so it
#    is not marked "off on purpose"), waits wait_s[1] and so on. Back = the count starts again. After the last try: one alert
#    ("did not come back after 3 restarts, stopped trying") + an incident when the incident journal is there. Never: a service
#    that is not listed, one the owner switched off, one whose heartbeat says "paused", the queue while Queue\PAUSED exists.
# 6. Any PC that fits (k8s: labels + node selectors). A runner node_run may say
#      {"tool": "node_run", "node": "any", "needs": {"unity": "6000.6.7f1", "ram_gb": 16}, "script": "..."}
#    Labels per PC: automatic from the Glia capability check (cores, threads, ram_gb, free_gb, unity, blender, ffmpeg, 7zip,
#    fbuild, share, os) plus the owner's own in site.json cluster.labels {"<PC>": ["home-only", "fast-gpu"]} (needs {"label": ...}
#    or {"labels": [...]}). The picker takes the PC that: fits the needs, is online and accepted, is not resting (round 1), has no
#    chat hold on all of it (or on its Unity part for a Unity build), is not one it already failed on, has no warning the job is
#    not OK with; then the least busy, the most free Unity slots, the coolest. It picks again on every runner pass until the job
#    starts. The answer says which PC and why ("picked"). Jobs that name a PC are unchanged.
# 7. Move if dead (k8s: reschedule). A "node": "any" job that also says "rerun_ok": true is watched while it runs: if its PC
#    goes offline (the usual missed-heartbeats rule), the job goes back in the line once, for another PC; the answer shows both
#    tries ("tries"). Named-PC jobs and jobs without rerun_ok wait and fail exactly as before.
# 8. PC warnings (k8s: taints + tolerations). site.json cluster.warnings {"<PC>": "hot", "<PC>:1660": "flaky-riser"}. The any-PC
#    picker and Glia skip a PC with a warning unless the job says "ok_with": ["hot"]. A card warning only counts when the job
#    names that card ("uses": ["1660"] or "needs": {"card": "1660"}).
import threading as _k8_th

K8_NOFIT = 'pc:NO-PC-FITS'
K8 = {'ar': {}, 'lock': _k8_th.Lock(), 'pick_log': {}}
_K8_TL = _k8_th.local()
K8_NUM_LABELS = ('cores', 'threads', 'ram_gb', 'free_gb')
K8_TOOL_LABELS = ('ffmpeg', '7zip', 'fbuild', 'share', 'sevenzip')


# ---------------------------------------------------------------- 5. auto-restart
def k8_restart_cfg():
    r = site('heartbeat.restart') or {}
    out = {}
    if not isinstance(r, dict): return out
    for name, c in r.items():
        if not isinstance(c, dict) or str(name) == 'panel': continue
        try: tries = max(0, min(10, int(c.get('tries', 3))))
        except (TypeError, ValueError): tries = 3
        w = c.get('wait_s', [30, 120, 600])
        if not isinstance(w, list) or not w: w = [30, 120, 600]
        try: w = [max(5.0, min(86400.0, float(x))) for x in w]
        except (TypeError, ValueError): w = [30.0, 120.0, 600.0]
        if tries: out[str(name)] = {'tries': tries, 'wait_s': w}
    return out


def k8_restart_skip(name, r):
    """'' = may be restarted now; else why not"""
    if name not in SERVICES: return 'not a service Local-Brain can start'
    if name in hb_off_set(): return 'switched off on purpose'
    if 'paused' in str(r.get('said') or '').lower(): return 'its heartbeat says it is paused'
    if name == 'queue' and os.path.exists(J(ROOT, 'Queue', 'PAUSED')): return 'the queue is paused (Queue\\PAUSED)'
    return ''


def k8_incident(where, title, detail):
    """hand a problem to the incident journal (incident-log branch) when it is there; else the panel log only"""
    for n in ('incident_report', 'inc_report', 'inc_raise'):
        fn = globals().get(n)
        if callable(fn):
            try: return fn(where=where, title=title, detail=detail, kind='service')
            except TypeError:
                try: return fn(where, title, detail)
                except Exception as e: plog('k8s: incident not saved: %r' % e)
            except Exception as e: plog('k8s: incident not saved: %r' % e)
            return None
    return None


def k8_restart_one(name, why):
    """the panel's own stop + start (not the Services page path, which marks the service off on purpose)"""
    try: swap_why(name, why)
    except Exception: pass
    msgs = []
    try:
        if svc_running(name): msgs.append(str(_hb_svc_stop(name))); time.sleep(3)
    except Exception as e: msgs.append('stop: %s' % str(e)[:100])
    try: msgs.append(str(_hb_svc_start(name)))
    except Exception as e: msgs.append('start: %s' % str(e)[:100])
    return '; '.join(m for m in msgs if m)[:300]


def k8_restart_tick(res, t=None):
    """after each heartbeat check: restart quiet services that site.json lists, with the waits between tries"""
    t = time.time() if t is None else t
    cfg = k8_restart_cfg()
    with K8['lock']:
        for name in [n for n in K8['ar'] if n not in cfg or (res.get(n) or {}).get('status') in ('ok', 'off')]:
            st = K8['ar'].pop(name)
            if st.get('tries') and (res.get(name) or {}).get('status') == 'ok':
                hb_alert('Service back after %d automatic restart%s: %s.' % (st['tries'], '' if st['tries'] == 1 else 's', hb_title(name)))
        for name, c in cfg.items():
            r = res.get(name) or {}
            if r.get('status') != 'quiet': continue
            st = K8['ar'].setdefault(name, {'tries': 0, 'next': t + c['wait_s'][0], 'gave_up': False, 'since': t, 'last': ''})
            if st['gave_up'] or t < st['next']: continue
            skip = k8_restart_skip(name, r)
            if skip: st['last'] = 'not restarted: %s' % skip; st['next'] = t + 60; continue
            if st['tries'] >= c['tries']:
                st['gave_up'] = True
                msg = 'Service ALERT: %s did not come back after %d automatic restart%s; stopped trying. %s' % (
                    hb_title(name), st['tries'], '' if st['tries'] == 1 else 's', r.get('note') or '')
                hb_alert(msg)
                k8_incident('service:%s' % name, '%s keeps stopping' % hb_title(name), {'service': name, 'tries': st['tries'], 'note': r.get('note'), 'last': st.get('last')})
                continue
            st['tries'] += 1
            why = 'automatic restart %d of %d (quiet: %s)' % (st['tries'], c['tries'], r.get('note') or '')
            st['last'] = k8_restart_one(name, why)
            plog('heartbeat: %s %s -> %s' % (hb_title(name), why, st['last']))
            w = c['wait_s']
            st['next'] = t + w[min(st['tries'], len(w) - 1)]


_k8_hb_tick_before = hb_tick
def hb_tick(t=None):
    res = _k8_hb_tick_before(t)
    try: k8_restart_tick(res, t)
    except Exception as e: plog('heartbeat: automatic restart check failed: %r' % e)
    return res


_k8_hb_state_before = hb_state
def hb_state():
    s = _k8_hb_state_before()
    with K8['lock']:
        s['restart'] = {'rules': k8_restart_cfg(), 'now': {n: {k: v for k, v in st.items() if k != 'next'} for n, st in K8['ar'].items()}}
    return s


# ---------------------------------------------------------------- 6. labels
def k8_site_list(key, name):
    """site.json cluster.<key> entry for a PC, by its name or its board name"""
    d = site('cluster.%s' % key) or {}
    if not isinstance(d, dict): return None
    k = pcs_key(name)
    for kk, v in d.items():
        if str(kk).upper() == str(name).upper() or pcs_key(kk) == k: return v
    return None


def k8_labels(name):
    """{'cores':..., 'unity': [...], 'blender': [...], 'ffmpeg': bool, 'share': bool, 'os': 'windows', 'labels': [...], 'checked': bool}"""
    caps = {}
    try: caps = (GL.get('caps') or {}).get(name) or next((v for k, v in list((GL.get('caps') or {}).items()) if str(k).upper() == str(name).upper()), {}) or {}
    except Exception: caps = {}
    out = {'checked': caps.get('state') == 'ok'}
    for k in K8_NUM_LABELS:
        v = caps.get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool): out[k] = v
    out['unity'] = [str(x) for x in caps.get('unity') or []] if isinstance(caps.get('unity'), list) else []
    try: out['blender'] = glia_blender_vers(name)
    except Exception: out['blender'] = []
    out['ffmpeg'] = bool(caps.get('ffmpeg')); out['7zip'] = bool(caps.get('sevenzip')); out['fbuild'] = bool(caps.get('fbuild'))
    out['share'] = bool(caps.get('share'))
    out['os'] = str(caps.get('os') or 'windows').lower()
    own = k8_site_list('labels', name) or []
    out['labels'] = sorted({str(x).strip().lower() for x in (own if isinstance(own, list) else [own]) if str(x).strip()})
    return out


def k8_label_words(lb):
    unit = {'ram_gb': 'GB RAM', 'free_gb': 'GB free', 'cores': 'cores', 'threads': 'threads'}
    w = ['%g %s' % (lb[k], unit[k]) for k in K8_NUM_LABELS if k in lb]
    w += ['unity:%s' % v for v in lb.get('unity') or []] + ['blender:%s' % v for v in lb.get('blender') or []]
    w += [k for k in ('ffmpeg', '7zip', 'fbuild', 'share') if lb.get(k)] + ['os:%s' % lb.get('os')] + list(lb.get('labels') or [])
    return w


def _k8_ver_ok(have, want):
    want = str(want).strip().lower()
    return any(str(h).lower() == want or str(h).lower().startswith(want + '.') or str(h).lower().startswith(want) and want[-1:] in '.f' for h in have)


def k8_fits(lb, needs):
    """'' = fits; else the first thing missing, in plain words"""
    if not isinstance(needs, dict) or not needs: return ''
    if not lb.get('checked'): return 'capability check not done yet'
    for k, v in needs.items():
        k = str(k).lower()
        if k in K8_NUM_LABELS:
            try: v = float(v)
            except (TypeError, ValueError): return 'needs %s = %r is not a number' % (k, v)
            have = lb.get(k)
            unit = {'ram_gb': ' GB RAM', 'free_gb': ' GB free', 'cores': ' cores', 'threads': ' threads'}[k]
            if have is None or have < v: return 'has %s%s, needs %g%s' % ('?' if have is None else '%g' % have, unit, v, unit)
        elif k in ('unity', 'blender'):
            have = lb.get(k) or []
            if v is True:
                if not have: return 'has no %s' % k.capitalize()
            elif v not in (False, None, '') and not _k8_ver_ok(have, v): return 'has %s %s, needs %s' % (k.capitalize(), '/'.join(have) or 'none', v)
        elif k in K8_TOOL_LABELS:
            k = '7zip' if k == 'sevenzip' else k
            if v and not lb.get(k): return 'has no %s' % k
        elif k == 'os':
            if str(v).lower() != lb.get('os'): return 'runs %s, needs %s' % (lb.get('os'), v)
        elif k in ('label', 'labels'):
            want = [v] if isinstance(v, str) else list(v or [])
            miss = [str(x).lower() for x in want if str(x).lower() not in (lb.get('labels') or [])]
            if miss: return 'has no label %s' % ', '.join(miss)
        elif k == 'card': continue                             # only for warnings (8)
        else: return 'does not know the need "%s"' % k
    return ''


# ---------------------------------------------------------------- 8. warnings
def k8_warnings(name, cards=()):
    """the warning words on this PC (and the named cards of it)"""
    d = site('cluster.warnings') or {}
    out = []
    if not isinstance(d, dict): return out
    k = pcs_key(name); cards = {str(c).lower() for c in cards if c}
    for kk, word in d.items():
        pc, _, card = str(kk).partition(':')
        if not (pc.upper() == str(name).upper() or pcs_key(pc) == k): continue
        if card and card.lower() not in cards: continue
        out.append(str(word).strip().lower())
    return [w for w in out if w]


def k8_all_warnings(name):
    """every warning on a PC for the page: ['hot', '1660: flaky-riser']"""
    d = site('cluster.warnings') or {}
    out, k = [], pcs_key(name)
    for kk, word in (d.items() if isinstance(d, dict) else []):
        pc, _, card = str(kk).partition(':')
        if pc.upper() == str(name).upper() or pcs_key(pc) == k: out.append(('%s: %s' % (card, word)) if card else str(word))
    return out


def k8_warn_why(name, req_or_job):
    j = req_or_job if isinstance(req_or_job, dict) else {}
    ok_with = {str(x).strip().lower() for x in (j.get('ok_with') or []) if str(x).strip()} if isinstance(j.get('ok_with'), list) else set()
    cards = []
    u = j.get('uses')
    if isinstance(u, str): u = re.split(r'[\s,]+', u)
    if isinstance(u, list): cards += [str(x).split(':')[-1] for x in u]
    if isinstance(j.get('needs'), dict) and j['needs'].get('card'): cards.append(str(j['needs']['card']))
    bad = [w for w in k8_warnings(name, cards) if w not in ok_with]
    return 'has a warning: %s (the job does not say "ok_with")' % ', '.join(bad) if bad else ''


try:
    _k8b_glia_pc_why_before = glia_pc_why
    def glia_pc_why(nid, name, job=None):
        why = _k8b_glia_pc_why_before(nid, name, job)
        if why or job is None: return why
        return k8_warn_why(name, job)
except NameError: pass


# ---------------------------------------------------------------- 6. the any-PC picker
def k8_is_any(req):
    return isinstance(req, dict) and req.get('tool') == 'node_run' and str(req.get('node') or '').strip().lower() == 'any'


def _k8_snapshot(d):
    for _ in range(3):
        try: return list(d.items())
        except RuntimeError: time.sleep(0.01)
    return []


def k8_pick(req):
    """(PC name or None, why it was picked, [why each other PC was not]). No RUNNER_LOCK / NODE_LOCK taken (the runner may hold
    RUNNER_LOCK when it asks)."""
    needs = req.get('needs') if isinstance(req.get('needs'), dict) else {}
    tried = {str(x).upper() for x in (req.get('_any_tries') or []) if x}
    try: saved = nodes_saved()
    except Exception: saved = {}
    lanes = dict(_k8_snapshot(RUNNER_LANES))
    fit, skipped = [], []
    for nid, live in _k8_snapshot(NODES):
        b = (live or {}).get('beat') or {}
        name = str(b.get('name') or '').upper()
        if not name: continue
        try:
            if node_is_phone(nid): continue
        except Exception: pass
        if not (saved.get(nid) or {}).get('approved'): continue
        if name in tried: skipped.append('%s: tried it already' % name); continue
        if not node_online(live): skipped.append('%s: offline' % name); continue
        w = pc_rest_why(name)
        if w: skipped.append('%s: %s' % (name, w)); continue
        lb = k8_labels(name)
        miss = k8_fits(lb, needs)
        if miss: skipped.append('%s: %s' % (name, miss)); continue
        w = k8_warn_why(name, req)
        if w: skipped.append('%s: %s' % (name, w)); continue
        short = cb_pc(name) if 'cb_pc' in globals() else name.lower()
        try: unity = runner_unity_info(dict(req, node=name), 'pc:' + name)
        except Exception: unity = None
        try:
            e = cb_chat_holder('%s:*' % short) or (cb_chat_holder('%s:unity' % short) if unity is not None else None)
        except Exception: e = None
        if e: skipped.append('%s: %s holds it on the board (%s)' % (name, e.get('chat'), e.get('doing') or '')); continue
        busy = sum(1 for l in runner_pc_lanes(name) if (lanes.get(l) or {}).get('busy'))
        try: slots = runner_unity_slots(name)[0] if unity else 1
        except Exception: slots = 1
        free = max(0, slots - busy)
        hw = b.get('hw') or {}
        temps = [g.get('temp') for g in (hw.get('gpus') or []) if isinstance(g.get('temp'), (int, float))] + ([hw['cpu_temp']] if isinstance(hw.get('cpu_temp'), (int, float)) else [])
        temp = max(temps) if temps else 999
        why = 'fits%s; %s; %s' % ((' (%s)' % ', '.join('%s %s' % (k, v) for k, v in needs.items())) if needs else '',
                                    ('%d of %d Unity slots free' % (free, slots)) if unity else ('idle' if not busy else '%d job%s running' % (busy, '' if busy == 1 else 's')),
                                    ('%d C' % temp) if temp != 999 else 'temperature not known')
        fit.append(((0 if free else 1, busy, -free, temp, name), name, why))
    if not fit: return None, '', skipped
    fit.sort()
    best = fit[0]
    others = ['%s: also fits (%s)' % (n, w) for _, n, w in fit[1:]]
    return best[1], best[2], others + skipped


_k8b_runner_lane_before = runner_lane
def runner_lane(req):
    if k8_is_any(req):
        pc, _why, _skip = k8_pick(req)
        return 'pc:' + pc if pc else K8_NOFIT
    return _k8b_runner_lane_before(req)


_k8b_runner_admit_before = runner_admit
def runner_admit(req, lane, held, held_proj):
    if lane == K8_NOFIT: return None                                 # no PC fits now: it waits (why_waiting says what is missing)
    return _k8b_runner_admit_before(req, lane, held, held_proj)


_k8b_why_runner_before = why_runner
def why_runner(tag, req, ahead=None):
    if k8_is_any(req):
        pc, _w, skip = k8_pick(req)
        if not pc: return 'Waiting: no PC fits it now: ' + ('; '.join(skip[:5]) if skip else 'no helper PC is online and accepted')
    return _k8b_why_runner_before(tag, req, ahead)


# ---------------------------------------------------------------- 6 + 7. running an any-PC job, and moving it once if its PC dies
_k8b_cid_before = _cid
def _cid(p):
    c = _k8b_cid_before(p)
    w = getattr(_K8_TL, 'watch', None)
    if w is not None and p == 'r' and not w.get('cid'): w['cid'] = c
    return c


def _k8_watch(w):
    """while an any-PC rerun_ok job runs: its PC going offline ends the wait at once (the usual missed-heartbeat rule)"""
    while not w.get('done'):
        time.sleep(w.get('every', 5))
        cid = w.get('cid')
        if not cid or w.get('done'): continue
        live = NODES.get(w['nid'])
        if live is not None and node_online(live): continue
        w['offline_at'] = time.strftime('%H:%M')
        NODE_RUN_RESULTS[cid] = {'ok': False, 'went_offline': True,
                                 'error': '%s went offline at %s while it ran (no heartbeat)' % (w['pc'], w['offline_at'])}
        return


_k8b_run_task_before = run_task
def run_task(path, lane=None):
    req = load_json(path, None)
    if not k8_is_any(req): return _k8b_run_task_before(path, lane)
    tag = os.path.splitext(os.path.basename(path))[0]
    pc = str(lane or '')[3:].split('#')[0] if str(lane or '').startswith('pc:') else ''
    _p, why, skipped = k8_pick(dict(req, _any_tries=[]))
    if not pc or lane == K8_NOFIT: pc = _p or ''
    picked = {'pc': pc, 'why': why if _p == pc else 'its turn came on %s' % pc, 'not': skipped[:8], 'at': time.strftime('%H:%M')}
    tries = list(req.get('_any_log') or [])
    run = dict(req, node=pc or 'any', _any=picked)                    # the request in in\running\ names the PC from now on
    try: save_json(path, run)
    except Exception as e: rlog('%s: could not note the picked PC: %r' % (tag, e))
    w = None
    if req.get('rerun_ok') is True and pc:
        nid = ''
        for n, live in _k8_snapshot(NODES):
            if str(((live or {}).get('beat') or {}).get('name') or '').upper() == pc.upper(): nid = n; break
        if nid:
            w = {'nid': nid, 'pc': pc, 'done': False, 'every': float(CFG.get('k8_watch_s', 5) or 5)}
            _K8_TL.watch = w
            _k8_th.Thread(target=_k8_watch, args=(w,), daemon=True, name='k8s watch ' + tag).start()
    try: r = _k8b_run_task_before(path, lane)
    finally:
        _K8_TL.watch = None
        if w: w['done'] = True
    out_f = J(TASK_OUT, tag + '.json')
    out = load_json(out_f, None)
    if not isinstance(out, dict): return r
    gone = bool(w and w.get('offline_at')) and (out.get('went_offline') or 'went offline' in str(out.get('error') or ''))
    this_try = ('%s went offline at %s' % (pc, w['offline_at'])) if gone else ('%s on %s at %s' % ('finished' if out.get('ok') else 'failed', pc or '?', time.strftime('%H:%M')))
    tries.append(this_try)
    out['picked'] = picked; out['tries'] = tries
    moved = False
    if gone and len(tries) < 2:                                       # once: back in the line for another PC
        again = {k: v for k, v in req.items() if not k.startswith('_any')}
        again.update(node='any', _any_tries=list(req.get('_any_tries') or []) + [pc], _any_log=tries)
        dst = J(TASK_IN, tag + '.json')
        if not os.path.exists(dst):
            try:
                save_json(dst, again); moved = True
                out.update(ok=False, pending=True, moving=True, note='%s; sent back in the line for another PC. The answer comes when it is done.' % this_try)
                rlog('%s: %s, back in the line for another PC (move if dead)' % (tag, this_try))
            except Exception as e: rlog('%s: could not move it: %r' % (tag, e))
    if not moved and gone: out['note'] = '%s; already moved once, so it stops here.' % this_try if len(tries) >= 2 else this_try
    try: save_json(out_f, out)
    except Exception as e: rlog('%s: could not write the picked PC into the answer: %r' % (tag, e))
    return r


# a crash while an any-PC job ran: round 1's rerun (94z runner_rerun_cut_off) asks this first, so the job goes back as "any",
# not stuck on the PC it had picked
def k8_rerun_prepare(req):
    if isinstance(req, dict) and isinstance(req.get('_any'), dict):
        req = {k: v for k, v in req.items() if k != '_any'}
        req['node'] = 'any'
    return req


# ---------------------------------------------------------------- shown: labels on the Rest-a-PC card, runner + MCP tool
_k8b_pcs_view_before = pcs_view
def pcs_view():
    v = _k8b_pcs_view_before()
    for p in v.get('pcs') or []:
        try:
            lb = k8_labels(p.get('name'))
            p['labels'] = k8_label_words(lb) if lb.get('checked') or lb.get('labels') else list(lb.get('labels') or [])
            p['warnings'] = k8_all_warnings(p.get('name'))
        except Exception: p['labels'], p['warnings'] = [], []
    return v


def k8_pick_text(req):
    pc, why, skip = k8_pick(req if isinstance(req, dict) else {})
    return ('Would pick %s: %s' % (pc, why) if pc else 'No PC fits now.') + ('\n' + '\n'.join('  - ' + s for s in skip) if skip else '')


ext_runner_tool('pc_pick', lambda r: {'ok': True, 'text': k8_pick_text(dict(r, tool='node_run', node='any')), 'pc': k8_pick(dict(r, tool='node_run', node='any'))[0]})
RUNNER_READ_ONLY['pc_pick'] = lambda r: True
try:
    ext_mcp_tool('pc_pick', {'description': 'Which cluster PC Local-Brain would pick for a runner job with "node": "any" and these needs '
                                            '(e.g. {"unity": "6000.6.7f1", "ram_gb": 16}), and why every other PC was not. Changes nothing.',
                             'schema': {'type': 'object', 'properties': {'needs': {'type': 'object'}, 'ok_with': {'type': 'array', 'items': {'type': 'string'}},
                                                                         'rerun_ok': {'type': 'boolean'}}},
                             'fn': lambda a: k8_pick_text(dict(a or {}, tool='node_run', node='any'))}, by='k8s')
except Exception as _e: plog('k8s: MCP tool pc_pick not added: %s' % _e)
