# 94p_vidpeek.py - a small live preview of a running video checker, for the wall board (Dec 8 2026, kiosk 2.7.44).
#
# Owner: "when a vid checker is running could you stream a preview in a small window next to the asset thumbnail preview".
# The video checker (Tools\Unity\Helpers\KCVideo\kc_video_check.py <folder>) works on pictures the game already saved
# (<folder>\video\frames\f_000123.jpg + frames.csv). This part finds a running checker in the process scan
# (89zzzzzza_activity.py, ACT['procs'] with command lines), works out which part of the run it is checking right now
# (the newest clip or sheet in video\clips\ is named ..._0120s...: the run from second 120) and hands out the saved
# picture for that moment, stepping through the clip so the window plays it back slowly. Nothing is decoded or encoded on
# a graphics card: the pictures are already JPEGs, Pillow only makes them smaller (CPU). No checker = no window.
# Only a checker on the hub is seen (a checker on another PC writes its pictures on that PC).
VP = {'at': 0.0, 'hit': None, 'rows': {}, 'lock': threading.Lock()}
VP_SCRIPT = re.compile(r'(?i)kc_video_check\.py')
VP_VALUE_FLAGS = ('--clip', '--max-clips', '--slow', '--max-slow', '--passes', '--vision', '--vision-url', '--sheet-step',
                  '--max-sheets', '--gap', '--grid')
VP_STEP_S = 2.0          # the kiosk asks every 2 s; each answer moves this many seconds on in the run
VP_SIZE_MAX = 480


def _vp_args(cmd):
    return [a if a or not b else b for a, b in re.findall(r'"([^"]*)"|(\S+)', cmd or '')]


def vp_folder(cmd):
    """the <folder> argument of a kc_video_check.py command line ('' = none found)"""
    args = _vp_args(cmd)
    i = next((k for k, x in enumerate(args) if VP_SCRIPT.search(x)), -1)
    if i < 0: return ''
    rest, skip = args[i + 1:], False
    for x in rest:
        if skip: skip = False; continue
        if x.startswith('--'):
            skip = x in VP_VALUE_FLAGS; continue
        return x
    return ''


def vp_vdir(folder):
    if not folder: return ''
    return folder if os.path.isfile(J(folder, 'frames.csv')) else J(folder, 'video') if os.path.isfile(J(folder, 'video', 'frames.csv')) else ''


def vp_find():
    """{'pid', 'vdir', 'name', 'since'} of the newest running checker on this PC, or None (looked up at most every 5 s)"""
    now = time.time()
    if now - VP['at'] < 5.0: return VP['hit']
    hit = None
    if ACT.get('at') and now - ACT['at'] > 120: VP.update(at=now, hit=None); return None      # the process scan stopped: don't trust it
    for p in sorted(ACT.get('procs') or [], key=lambda p: -(p.get('since') or 0)):
        cmd = p.get('cmd') or ''
        if str(p.get('name') or '').lower() not in ('python', 'python.exe', 'pythonw.exe', 'py.exe', 'py') or not VP_SCRIPT.search(cmd): continue
        folder = vp_folder(cmd)
        if folder and not os.path.isabs(folder): continue          # a relative folder: the checker's own folder is not known here
        vd = vp_vdir(folder)
        if vd:
            nm = os.path.basename(os.path.dirname(vd) if os.path.basename(vd).lower() == 'video' else vd)
            hit = {'pid': p.get('pid'), 'vdir': vd, 'name': nm, 'since': p.get('since') or 0}; break
    VP.update(at=now, hit=hit)
    return hit


def vp_rows(vd):
    """[(seconds from the start, jpg path)] from frames.csv, kept until the file changes"""
    f = J(vd, 'frames.csv')
    try: mt = os.path.getmtime(f)
    except OSError: return []
    c = VP['rows'].get(vd)
    if c and c[0] == mt: return c[1]
    out = []
    try:
        import csv
        with open(f, newline='', encoding='utf-8', errors='replace') as fh:
            for r in csv.DictReader(fh):
                try: out.append((float(r.get('real')), J(vd, 'frames', 'f_%06d.jpg' % int(r['frame']))))
                except (TypeError, ValueError, KeyError): continue
    except (OSError, csv.Error): return []
    if out: t0 = out[0][0]; out = [(t - t0, p) for t, p in out]
    VP['rows'] = {vd: (mt, out)}
    return out


def vp_now(vd, length, now=None, since=0.0):
    """(second of the run to show, plain-words step): the newest clip / sheet, played back from its start; before the first
    clip the whole run is stepped through"""
    now = now or time.time()
    newest = None
    try:
        for e in os.scandir(J(vd, 'clips')):
            m = re.search(r'_(\d{1,5})s', e.name)
            if m and e.name.lower().endswith(('.mp4', '.jpg')):
                mt = e.stat().st_mtime
                if since and mt < since - 5: continue          # a clip of an earlier run in the same folder
                if not newest or mt > newest[0]: newest = (mt, int(m.group(1)), e.name)
    except OSError: pass
    if newest:
        nm = newest[2].lower(); span = 1.2 if 'dense' in nm else 6.0 if nm.startswith(('slow_', 'sheet_')) else 30.0
        start = min(float(newest[1]), max(0.0, length - 1.0))
        step = 'slow motion at ' if nm.startswith('slow_') else 'checking from '
        return start + ((now - newest[0]) * (VP_STEP_S / 2.0)) % max(1.0, min(span, length - start)), step + '%d:%02d' % divmod(int(start), 60)
    return (now * (VP_STEP_S / 2.0) * 4) % max(1.0, length), 'local checks'


def vp_info():
    """the light part, sent with every panel poll: None when no checker runs"""
    h = vp_find()
    if not h: return None
    rows = vp_rows(h['vdir'])
    if not rows: return None
    t, step = vp_now(h['vdir'], rows[-1][0], since=h['since'])
    return {'name': h['name'], 'step': step, 'at': '%d:%02d' % divmod(int(t), 60), 'len': '%d:%02d' % divmod(int(rows[-1][0]), 60)}


def vp_frame(a):
    """{'type', 'data', 'name', 'step', 'at'}: the picture for this moment, made small; {'off': True} when no checker runs"""
    h = vp_find()
    if not h: return {'off': True}
    rows = vp_rows(h['vdir'])
    if not rows: return {'off': True}
    t, step = vp_now(h['vdir'], rows[-1][0], since=h['since'])
    lo, hi = 0, len(rows) - 1
    while lo < hi:
        mid = (lo + hi) // 2
        if rows[mid][0] < t: lo = mid + 1
        else: hi = mid
    size = max(120, min(VP_SIZE_MAX, int(a.get('size') or 320)))
    for k in [lo + d * s for d in range(13) for s in ((1,) if d == 0 else (-1, 1))]:     # a picture the game did not save: the nearest one
        if not 0 <= k < len(rows) or not os.path.isfile(rows[k][1]): continue
        try:
            from PIL import Image
            import io
            im = Image.open(rows[k][1]).convert('RGB'); im.thumbnail((size, size)); buf = io.BytesIO(); im.save(buf, 'JPEG', quality=70)
            data = buf.getvalue()
        except Exception:
            try:
                with open(rows[k][1], 'rb') as fh: data = fh.read()
            except OSError: continue
            if len(data) > 400000: return {'error': 'picture too big without Pillow'}
        return {'type': 'image/jpeg', 'data': base64.b64encode(data).decode(), 'name': h['name'], 'step': step,
                'at': '%d:%02d' % divmod(int(rows[k][0]), 60)}
    return {'off': True}


PANEL_OPS = tuple(PANEL_OPS) + ('vidpeek',)
_phone_op_before_vidpeek = phone_op
def phone_op(did, op, a):
    if op == 'vidpeek': return vp_frame(a or {})
    return _phone_op_before_vidpeek(did, op, a)
_VP_PREV_POLL = panel_poll
def panel_poll(did, a):
    r = _VP_PREV_POLL(did, a)
    try: r['vidpeek'] = vp_info()
    except Exception as e: plog('video preview: panel data failed: %r' % e)
    return r
