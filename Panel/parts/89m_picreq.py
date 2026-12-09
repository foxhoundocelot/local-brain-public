# ----------------------------------------------------------------------------- Picture requests from chat (H1, 2026-11-16)
# The owner asked: when someone asks the chat for a picture (on the hub, a phone or a Neuron window) and the picture PCs are busy
# making assets, say so with an estimate of when they are free, offer to queue it, and post the picture in that same chat
# when it is ready. His choices (00:58): picture requests get their OWN LANE AHEAD of the asset queue; the notice is a new
# message in the chat itself.
# How: pictures are a new Studio kind ('picture' in CAPS, 75_studio_inventory_files.py), so they ride the existing path to a
# free picture Neuron (MSI, 5060 ...) and the file comes back the same way. Never the P40 (it keeps the asset queue's fast model).
#   * own lane: while a person's picture is waiting, the asset helper leaves the PCs that can draw it alone for that round
#   * chat tool "picture": free PC -> draws now and answers with the picture; busy -> "free at about HH:MM", asks, then queues
#   * when a queued one is done (or fails), a message is added to the chat it was asked in; the Chat page shows it live
#   * other workspaces may use this one tool (account limit "Pictures from chat", on unless switched off); nothing else changes
PICREQ_NOTES = deque(maxlen=200)                 # {'n', 'user', 'chat', 'text', 'at'} for the Chat page's live view
PICREQ = {'n': 0, 'lock': threading.Lock()}
PICREQ_AVG_S = 240                               # a Neuron picture takes ~3-4 min (5060 2.9, MSI 4.2 measured Nov 13)


def _picreq_unet():
    try:
        with open(J(QUEUE, 'wf_picture.json'), encoding='utf-8-sig') as f: return json.load(f)['1']['inputs']['unet_name']
    except Exception: return 'qwen_image_2512_fp8_e4m3fn.safetensors'


def wf_picreq(j):
    """the asset queue's own tuned Qwen-Image workflow (wf_picture.json) with the request's prompt; plain Qwen if it is missing"""
    neg = 'blurry, low quality, watermark, text, signature, deformed, extra fingers'
    try:
        with open(J(QUEUE, 'wf_picture.json'), encoding='utf-8-sig') as f: wf = json.load(f)
        wf = {k: v for k, v in wf.items() if k in ('1', '2', '3', '4', '5', '6', '7', '8', '9', '10')}
        wf['5']['inputs']['text'] = j['prompt']; wf['6']['inputs']['text'] = neg
        wf['8']['inputs']['seed'] = int(j.get('seed') or 0)
        wf['10']['inputs']['filename_prefix'] = 'neuron/req_%s' % j['name']
        return wf
    except Exception:
        return wf_qwen(j['prompt'], neg, 1024, 1024, 20, 2.5, int(j.get('seed') or 0), 'neuron/req_%s' % j['name'], False)


CAPS['picture'] = {'title': 'Picture', 'good': 'a picture from a description (Qwen-Image on a free picture PC)', 'pcs': [], 'ext': ['.png'],
                   'needs': {'engine': 'comfyui', 'files': [_picreq_unet()], 'vram_gb': 6}, 'build': wf_picreq, 'limit_min': 30,
                   'about_min': {'quick': 4}, 'words': ('picture', 'image', 'drawing', 'illustration', 'photo', 'painting', 'portrait', 'wallpaper')}
LIMITS_DEFAULT['pictures'] = True


def picreq_waiting():
    return [j for j in make_jobs() if j.get('kind') == 'picture' and j.get('status') == 'waiting' and j['id'] not in MAKE['running']]


def picreq_avg(pc=''):
    xs = [float(j.get('node_secs') or j.get('secs') or 0) for j in make_jobs()
          if j.get('kind') == 'picture' and j.get('status') == 'done' and (not pc or str(j.get('node') or '').upper() == pc.upper())]
    xs = [x for x in xs if 20 < x < 3600][-8:]
    return sum(xs) / len(xs) if xs else PICREQ_AVG_S


def picreq_eta():
    """when could a new picture request be drawn? -> {'free_now', 'none', 'start_s', 'ready_s', 'text', 'pcs'}"""
    free = make_nodes('picture')
    if free: return {'free_now': True, 'none': False, 'start_s': 0, 'ready_s': picreq_avg(free[0][1]), 'pcs': [p for _, p in free],
                     'text': '%s is free now' % (node_label(free[0][0]) or free[0][1])}
    slots, names = [], []
    for pc in cap_pcs('picture'):
        nid = _nid_for(pc); live = NODES.get(nid) if nid else None
        if not live or not node_online(live): continue
        avg = picreq_avg(pc); h = PIC_NODE.get(nid) or {}
        b = live.get('beat') or {}; busy_at = h.get('at') or ((b.get('pic') or {}).get('at') if isinstance(b.get('pic'), dict) else None)
        left = max(30.0, (float(busy_at) + avg - time.time())) if busy_at else avg       # unknown: count one picture
        slots.append([left, avg]); names.append(node_label(nid) or pc)
    if not slots: return {'free_now': False, 'none': True, 'text': 'no picture PC is online right now', 'pcs': []}
    for _ in picreq_waiting():                                     # people already waiting in the picture lane go first
        s = min(slots, key=lambda x: x[0]); s[0] += s[1]
    s = min(slots, key=lambda x: x[0]); start, ready = s[0], s[0] + s[1]
    at = lambda secs: time.strftime('%H:%M', time.localtime(time.time() + secs))
    return {'free_now': False, 'none': False, 'start_s': round(start), 'ready_s': round(ready), 'pcs': names,
            'text': 'the picture PCs (%s) are busy until about %s (in ~%d min); a picture asked for now would be ready around %s'
                    % (', '.join(names), at(start), max(1, round(start / 60)), at(ready))}


# ---- own lane: the asset helper leaves the PCs that can draw a waiting request alone (only that loop; nothing else sees this)
_PICREQ_TL = threading.local()


def _picreq_from_helper():
    """True when the asset helper loop asked: its call is at most 3 frames up (other parts wrap pic_nodes_ready too)"""
    f = sys._getframe(2)
    for _ in range(3):
        if f is None: return False
        if f.f_code.co_name == 'pic_helper_loop': return True
        f = f.f_back
    return False


_pic_nodes_ready_before_picreq = pic_nodes_ready
def pic_nodes_ready():
    r = _pic_nodes_ready_before_picreq()
    if getattr(_PICREQ_TL, 'inside', False): return r          # make_nodes() below calls back in here: no filtering there
    try:
        if r and _picreq_from_helper() and picreq_waiting():
            _PICREQ_TL.inside = True
            try: keep = {p for _, p in make_nodes('picture')}
            finally: _PICREQ_TL.inside = False
            r = [x for x in r if str(x[1]).upper() not in keep]
    except Exception: pass
    return r


# ---- the chat tool
def picreq_allowed():
    lim = limits_of()
    return True if lim is None else bool(lim.get('pictures', True))


def _picreq_link(j): return '/api/made?f=' + urllib.parse.quote(made_rel(j.get('file')))


def _t_picture(a, ctx):
    if not picreq_allowed(): return {'error': 'pictures from chat are switched off for this account (Users page > Account limits)'}
    prompt = ' '.join(str(a.get('prompt') or '').split())
    if len(prompt) < 3: return {'error': 'say what the picture should show'}
    queue = str(a.get('queue')).strip().lower() in ('true', 'yes', '1', 'on')
    eta = picreq_eta()
    if not eta['free_now'] and not queue:
        if eta['none']: return {'busy': True, 'free_at': 'unknown', 'note': eta['text'],
                                'say': 'Tell the user no picture PC is online right now, and ask whether to queue it anyway (it is drawn when one comes back, and posted in this chat). If yes, call picture again with queue true.'}
        return {'busy': True, 'free_at': time.strftime('%H:%M', time.localtime(time.time() + eta['start_s'])), 'ready_around': time.strftime('%H:%M', time.localtime(time.time() + eta['ready_s'])),
                'note': eta['text'],
                'say': 'Warn the user: picture services are busy making assets until about the free_at time. Ask whether to add it to the queue; it will be posted in this chat when it is ready (around ready_around). If yes, call picture again with the same prompt and queue true.'}
    try: r = make_add('picture', prompt, {}, by='chat %s' % user_name())
    except Exception as e: return {'error': str(e)[:300]}
    note = {'user': cur_user(), 'chat_id': (ctx or {}).get('chat_id') if isinstance(ctx, dict) else None, 'proj': getattr(USER_TL, 'proj', None), 'prompt': prompt}
    make_update(r['id'], notify=note)
    if eta['free_now']:
        j = make_wait(r['id'], 200)
        if j and j.get('status') == 'done':
            make_update(r['id'], notified=True)
            return {'done': True, 'link': _picreq_link(j), 'made_by': j.get('node'), 'took_s': j.get('secs'),
                    'say': 'Give the link exactly as it is: the chat shows the picture under it.'}
        if j and j.get('status') == 'failed': make_update(r['id'], notified=True); return {'error': j.get('note') or 'the picture failed'}
        return {'queued': True, 'id': r['id'], 'say': 'It is still being drawn. Tell the user it will be posted in this chat when it is ready.'}
    return {'queued': True, 'id': r['id'], 'ready_around': time.strftime('%H:%M', time.localtime(time.time() + eta['ready_s'])) if not eta['none'] else 'when a picture PC is back',
            'say': 'Tell the user it is in the picture queue (ahead of the asset jobs) and will be posted in this chat when it is ready.'}


CHAT_TOOLS['picture'] = {'fn': _t_picture, 'desc': 'Make a picture from a description on a free picture PC. If the picture PCs are busy it says when they will be free: '
                         'then ask the user whether to queue it (it is posted in this chat when ready) and call again with queue true.',
                         'params': {'prompt': {'type': 'string', 'description': 'what the picture shows, in detail (subject, style, setting, colours)'},
                                    'queue': {'type': 'boolean', 'description': 'true only after the user agreed to wait in the queue'}},
                         'required': ['prompt']}
CHAT_TOOL_SAY['picture'] = 'the picture PCs'


# ---- other workspaces: this one tool only (they get no other tools, as before)
_chat_tools_spec_before_picreq = chat_tools_spec
def chat_tools_spec():
    spec = _chat_tools_spec_before_picreq()
    if is_owner(): return spec
    return [s for s in spec if s['function']['name'] == 'picture'] if picreq_allowed() else []


_call_chat_tool_before_picreq = call_chat_tool
def call_chat_tool(name, args, ctx, who='local-brain-chat'):
    if not is_owner() and name != 'picture': return json.dumps({'error': 'that tool is only for the owner\'s workspace'})
    return _call_chat_tool_before_picreq(name, args, ctx, who)


def picreq_others_tools():
    """for Handler.chat: a workspace other than the owner's gets the tool loop only for pictures"""
    return picreq_allowed()


# ---- the finished picture goes into the chat it was asked in
def _picreq_find_chat(cid, since):
    d = chat_dir()
    if cid and os.path.isfile(chat_file(cid)): return chat_file(cid)
    best, best_u = None, ''
    for fn in os.listdir(d) if os.path.isdir(d) else []:
        if not fn.endswith('.json'): continue
        c = load_json(J(d, fn), None)
        if isinstance(c, dict) and str(c.get('updated', '')) >= since[:16] and str(c.get('updated', '')) > best_u: best, best_u = J(d, fn), str(c['updated'])
    return best


def picreq_post(j):
    n = j.get('notify') or {}
    ok = j.get('status') == 'done' and j.get('file') and os.path.isfile(j['file'])
    text = ('Your picture is ready: "%s" (drawn by %s in %d s)\n%s\n(picture request %s)' % (n.get('prompt') or j.get('prompt'), j.get('node') or 'a picture PC', int(j.get('secs') or 0), _picreq_link(j), j['id'])
            if ok else 'Sorry, your picture "%s" could not be made: %s\n(picture request %s)' % (n.get('prompt') or j.get('prompt'), j.get('note') or 'it failed', j['id']))
    USER_TL.id = n.get('user') or OWNER_ID; USER_TL.proj = n.get('proj') or None; cid = n.get('chat_id') or ''
    try:
        if cur_user() != GUEST_ID:
            f = _picreq_find_chat(cid, str(j.get('added') or ''))
            if f:
                c = load_json(f, {}); c.setdefault('messages', []).append({'role': 'assistant', 'content': text})
                c['updated'] = time.strftime('%Y-%m-%d %H:%M:%S'); save_json(f, c); cid = c.get('id') or cid
            else:
                cid = chat_save({'messages': [{'role': 'user', 'content': 'Picture: ' + str(n.get('prompt') or j.get('prompt'))}, {'role': 'assistant', 'content': text}]}).get('id', '')
        with PICREQ['lock']:
            PICREQ['n'] += 1; PICREQ_NOTES.append({'n': PICREQ['n'], 'user': n.get('user') or OWNER_ID, 'chat': cid, 'text': text, 'at': now()})
        plog('picture request %s: %s, posted in chat %s of %s' % (j['id'], 'ready' if ok else 'failed', cid or '-', user_name()))
    finally:
        USER_TL.id = OWNER_ID; USER_TL.proj = None


def picreq_tick():
    for j in make_jobs():
        if j.get('kind') == 'picture' and j.get('notify') and not j.get('notified') and j.get('status') in ('done', 'failed', 'cancelled'):
            make_update(j['id'], notified=True)
            if j['status'] != 'cancelled':
                try: picreq_post(j)
                except Exception as e: plog('picture request %s: could not post it in the chat: %r' % (j['id'], e))


def picreq_loop():
    time.sleep(30)
    while True:
        try: picreq_tick()
        except Exception as e: plog('picture requests: %r' % e)
        time.sleep(8)


ext_background(picreq_loop)


# ---- a chat started before the picture arrived keeps the picture when the page saves its own copy of the chat
_chat_save_before_picreq = chat_save
def chat_save(b):
    try:
        cid = re.sub(r'[^A-Za-z0-9_-]', '', str(b.get('id') or ''))[:40]
        if cid and isinstance(b.get('messages'), list):
            old = load_json(chat_file(cid), {}) or {}
            have = '\n'.join(str(m.get('content') or '') for m in b['messages'])
            extra = [m for m in old.get('messages') or [] if m.get('role') == 'assistant' and '(picture request make-picture-' in str(m.get('content') or '')
                     and str(m['content']).rsplit('(picture request ', 1)[-1] not in have]
            if extra: b = dict(b, messages=list(b['messages']) + extra)
    except Exception: pass
    return _chat_save_before_picreq(b)


# ---- routes: the live notices for the Chat page, and pictures with the right type
def _r_picreq_notes(h, q):
    _f_bind(h, q, False)
    since = int((q.get('since') or ['0'])[0] or 0); cid = (q.get('chat') or [''])[0]; me = cur_user()
    with PICREQ['lock']:
        out = [x for x in PICREQ_NOTES if x['n'] > since and x['user'] == me and (not cid or x['chat'] == cid)]
    return {'n': PICREQ['n'], 'notes': out, 'waiting': len([j for j in picreq_waiting() if (j.get('notify') or {}).get('user') == me])}


def _r_picreq_img(h, q):
    f = os.path.abspath(J(MADE_DIR, urllib.parse.unquote((q.get('f') or [''])[0])))
    if not inside(f, MADE_DIR) or not os.path.isfile(f) or not f.lower().endswith(('.png', '.jpg', '.jpeg', '.webp')): return {'_status': 404, 'error': 'not found'}
    return ('FILE', f)


def _r_picreq_state(h, q):
    _f_bind(h, q, False)
    e = picreq_eta()
    return {'eta': e, 'waiting': [{k: j.get(k) for k in ('id', 'prompt', 'added', 'by')} for j in picreq_waiting()], 'allowed': picreq_allowed()}


ext_route('GET', '/api/g/picreq/notes', _r_picreq_notes)
ext_route('GET', '/api/g/picreq/img', _r_picreq_img)
ext_route('GET', '/api/g/picreq', _r_picreq_state)
ext_route('GET', '/g/picreq.js', lambda h, q: ('FILE', J(HERE, 'ui', 'g_picreq.js')))
ext_page_script('/g/picreq.js')
