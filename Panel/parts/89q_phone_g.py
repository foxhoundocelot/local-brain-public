# ----------------------------------------------------------------------------- phone app 2.7: tonight's hub features on the phone (2026-11-16)
# The owner asked for "all the upgrades we put in the PC version" on the phone. New ops for the encrypted phone link:
#   gwork        each PC's current job and % (like the Cluster view), tag team mode, Blender builds (cooling down / resting)
#   made_pic     a picture the chat made (the "/api/made?f=..." link in an answer), sent small through the phone link
#   picreq_notes pictures from chat that finished later (posted in the chat they were asked in), so the phone can show them live
# Read only: none of these change anything, so they are fine for look-only phones away from home.


def _pg_nid_by_pc():
    out = {}
    for nid, live in list(NODES.items()):
        nm = str((live.get('beat') or {}).get('name') or '').upper()
        if nm: out[nm] = nid
    return out


def phone_gwork():
    data = cluster_summary()
    by_pc = _pg_nid_by_pc()
    try: bh = bh_state()
    except Exception: bh = {'pcs': [], 'jobs': [], 'on': False}
    bjobs = {}
    for j in bh.get('jobs') or []:
        bjobs.setdefault(str(j.get('pc') or '').upper(), j)
    bpcs = {str(p.get('name') or '').upper(): p for p in bh.get('pcs') or []}
    pcs = {}
    for n in data.get('nodes') or []:
        pc = str(n.get('pc') or '').upper()
        nid = by_pc.get(pc)
        if not nid: continue
        e = {'pc': pc, 'work': [{k: w.get(k) for k in ('what', 'name', 'step', 'pct', 'est', 'mins')} for w in (n.get('work') or [])]}
        try:
            if pc in tt_cfg(): e['tagteam'] = tt_state(pc).get('mode')
        except Exception: pass
        b = bpcs.get(pc)
        if b and bh.get('on') and b.get('state') == 'ready':
            job = bjobs.get(pc)
            lim = b.get('limits') or {}
            e['blend'] = {'job': job.get('name') if job else '', 'mins': job.get('mins') if job else None, 'hot': bool(b.get('hot')),
                          'resting_s': int(b.get('resting_s') or 0), 'resume': lim.get('resume'), 'max_temp': lim.get('max_temp'),
                          'threads': lim.get('threads') or 0}
        pcs[nid] = e
    hub = data.get('hub') if isinstance(data.get('hub'), dict) else {}
    return {'pcs': pcs, 'hub': {'work': hub.get('work') or []}, 'blend_open': bh.get('open', 0)}


def phone_made_pic(a):
    rel = urllib.parse.unquote(str(a.get('f') or ''))
    f = os.path.abspath(J(MADE_DIR, rel))
    if not inside(f, MADE_DIR) or not os.path.isfile(f) or not f.lower().endswith(('.png', '.jpg', '.jpeg', '.webp')):
        return {'error': 'no such picture'}
    try:
        from PIL import Image
        import io
        im = Image.open(f).convert('RGB')
        im.thumbnail((max(200, min(1600, int(a.get('size') or 900))),) * 2)
        buf = io.BytesIO(); im.save(buf, 'JPEG', quality=85)
        return {'type': 'image/jpeg', 'data': base64.b64encode(buf.getvalue()).decode()}
    except Exception as e:
        return {'error': 'could not read the picture (%s)' % str(e)[:60]}


def phone_picreq_notes(a):
    try: _pws_bind(a)
    except PermissionError as e: return {'error': str(e)}
    try:
        me = cur_user(); since = int(a.get('since') or 0); cid = str(a.get('chat') or '')
        with PICREQ['lock']:
            notes = [x for x in PICREQ_NOTES if x['n'] > since and x['user'] == me and (not cid or x['chat'] == cid)]
            n = PICREQ['n']
        waiting = len([j for j in picreq_waiting() if (j.get('notify') or {}).get('user') == me])
        return {'n': n, 'notes': notes, 'waiting': waiting}
    finally:
        USER_TL.id = OWNER_ID; USER_TL.proj = None


_phone_op_before_g = phone_op
def phone_op(did, op, a):
    if op == 'gwork': return phone_gwork()
    if op == 'made_pic': return phone_made_pic(a)
    if op == 'picreq_notes': return phone_picreq_notes(a)
    return _phone_op_before_g(did, op, a)
