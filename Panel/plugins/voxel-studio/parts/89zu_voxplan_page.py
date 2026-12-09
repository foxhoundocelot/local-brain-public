# ----------------------------------------------------------------------------- Voxel plans page (Dec 4 2026, branch voxplan-make)
# the owner's decision (MORNING-voxel notes): give the plan writer its own page (K4). A "Voxel plans" tab next to
# 3D engines: type a request, pick the writer and the build PC, Make; the recent requests with their status and sheets.
# Uses 89zt_voxplan.py as it is (vp_make, vp_state, VP_WORK). One request at a time, like the runner tool.
#   GET  /api/x/voxplan               -> vp_state() + writers + build PCs
#   POST /api/x/voxplan {request, writer, on}   owner only: starts vp_make in the background -> {message}
#   GET  /api/x/voxplan/sheet?id=<id> -> that request's sheet.png
# Dec 5 (Fable review): this file moved into the voxel-studio add-on (it used to sit in Panel\parts and showed the tab even
# with the add-on off); the busy check and the claim are one step under VP_LOCK; a request is at most 600 characters.
VP_PAGE = {'running': None, 'error': ''}
VP_PAGE_MAX = 600


def _vp_page_state(h, q):
    st = vp_state()
    nodes = CFG.get('voxplan_nodes') or VP_NODES
    st.update(writers=[w for w in VP_WRITERS if w != 'antigravity'], build_pcs=list(nodes), running=VP_PAGE['running'],
              error=VP_PAGE['error'])
    for it in st.get('recent') or []:
        it['has_sheet'] = bool(it.get('id')) and os.path.isfile(J(VP_WORK, it['id'], 'sheet.png'))
    return st


def _vp_page_make(h, b):
    if not is_owner(): raise PermissionError('Only the owner can make voxel plans.')
    b = b or {}
    req = str(b.get('request') or '').strip()
    writer = str(b.get('writer') or 'opus')
    on = b.get('on') or None
    if len(req) < 4: raise RuntimeError('Say what to make.')
    if len(req) > VP_PAGE_MAX: raise RuntimeError('Keep the request under %d characters (it has %d).' % (VP_PAGE_MAX, len(req)))
    if writer not in VP_WRITERS or writer == 'antigravity': raise RuntimeError('Writer is one of opus, local.')
    if on and on not in (CFG.get('voxplan_nodes') or VP_NODES): raise RuntimeError('No build PC "%s".' % on)
    with VP_LOCK:                                                # Dec 5 (Fable F5e): check and claim in one step
        if VP_STATE['busy'] or VP_PAGE['running']:
            raise RuntimeError('A voxel plan is already being made: %s' % (VP_STATE['busy'] or VP_PAGE['running']))
        VP_PAGE.update(running='%s (%s)' % (req[:60], writer), error='')

    def go():
        try:
            vp_make(req, writer, True, True, on, page=True)
        except Exception as e:
            VP_PAGE['error'] = str(e)[:300]; vp_log('page make failed: %s' % e)
        finally:
            VP_PAGE['running'] = None
    threading.Thread(target=go, daemon=True, name='voxplan-page').start()
    plog('voxel plan from the page: %s (%s)' % (req[:80], writer))
    return {'message': 'Making: %s' % req[:80]}


def _vp_page_sheet(h, q):
    rid = (q.get('id') or [''])[0]
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,120}', rid or ''): return {'_status': 404, 'error': 'not found'}
    f = J(VP_WORK, rid, 'sheet.png')
    if not os.path.isfile(f): return {'_status': 404, 'error': 'not found'}
    return ('FILE', f)


ext_route('GET', '/api/x/voxplan', _vp_page_state)
ext_route('POST', '/api/x/voxplan', _vp_page_make)
ext_route('GET', '/api/x/voxplan/sheet', _vp_page_sheet)
ext_route('GET', '/x/voxplan.js', lambda h, q: ('FILE', J(HERE, 'ui', 'x_voxplan.js')))
ext_page_script('/x/voxplan.js')
