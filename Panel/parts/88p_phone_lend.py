# ----------------------------------------------------------------------------- send a Phone AI model to a lent phone (Nov 24, code chat)
# A lent phone (phone app 2.7.3+) reports its models in each heartbeat (beat extra.phone = {model, models, dl, threads}).
# The owner presses "Send a model" on the Phone app card (Neurons page) and pastes a Hugging Face .gguf link: the next heartbeat
# reply carries get_model {url, use}; the phone downloads it (only from huggingface.co, only while charging on Wi-Fi - the same
# rules as its own lending) and switches its lent model to it. The order is dropped once the phone reports that model running.
# Runner: {"tool":"phone_model","node":"<node id or name>","url":"https://huggingface.co/.../x.gguf"}   (or "action":"state" / "cancel")
PHONE_PUSH = {}     # node id -> {'url', 'file', 'at'}
_HF_GGUF = re.compile(r'^https://huggingface\.co/[\w.-]+/[\w.-]+/resolve/[\w.-]+/[\w./-]+\.gguf$', re.I)


def phone_lent():
    """[{id, name, online, model, models, dl, threads, push}] for every phone lent to the cluster"""
    out = []
    with NODE_LOCK: items = list(NODES.items())
    for nid, live in items:
        if not node_is_phone(nid): continue
        b = live.get('beat') or {}; ph = (b.get('extra') or {}).get('phone') or {}
        m = ''
        for r in b.get('roles') or []:
            if (r.get('models') or []): m = str(r['models'][0]); break
        out.append({'id': nid, 'name': b.get('name') or nid, 'online': node_online(live), 'app': b.get('neuron') or '',
                    'model': ph.get('model') or m, 'models': ph.get('models') or [], 'dl': ph.get('dl') or {}, 'threads': ph.get('threads'),
                    'push': {k: v for k, v in (PHONE_PUSH.get(nid) or {}).items() if k != 'at'}})
    return out


def _phone_find(who):
    who = str(who or '').strip()
    for p in phone_lent():
        if who in (p['id'], p['name']) or who.upper() == str(p['name']).upper(): return p['id']
    raise RuntimeError('No lent phone called %s.' % (who or '(none)'))


def phone_push_set(who, url):
    url = str(url or '').strip().split('?')[0].replace('/blob/', '/resolve/')
    if not _HF_GGUF.match(url): raise RuntimeError('Paste a Hugging Face link to one .gguf file (https://huggingface.co/<maker>/<repo>/resolve/main/<file>.gguf).')
    nid = _phone_find(who)
    PHONE_PUSH[nid] = {'url': url, 'file': url.rsplit('/', 1)[-1], 'at': time.time()}
    plog('phone model: %s will download %s' % (nid, PHONE_PUSH[nid]['file']))
    return PHONE_PUSH[nid]


_node_beat_before_push = node_beat
def node_beat(ip, b):
    reply = _node_beat_before_push(ip, b)
    try:
        nid = str(b.get('id') or ''); p = PHONE_PUSH.get(nid)
        if p and reply.get('accepted') and node_is_phone(nid):
            ph = (b.get('extra') or {}).get('phone') if isinstance(b.get('extra'), dict) else None
            if isinstance(ph, dict) and ph.get('model') == p['file']:
                PHONE_PUSH.pop(nid, None); plog('phone model: %s now runs %s' % (nid, p['file']))
            elif time.time() - p['at'] > 3 * 86400:
                PHONE_PUSH.pop(nid, None); plog('phone model: gave up sending %s to %s after 3 days' % (p['file'], nid))
            else: reply['get_model'] = {'url': p['url'], 'use': True}
    except Exception as e: plog('phone model: %r' % e)
    return reply


_phone_state_before_lend = phone_state
def phone_state():
    d = _phone_state_before_lend()
    try: d['lent'] = phone_lent()
    except Exception as e: d['lent'] = []; plog('phone lent list: %r' % e)
    return d


_phone_api_before_lend = _phone_api
def _phone_api(h, b):
    a = str((b or {}).get('action') or '')
    if a == 'send_model':
        p = phone_push_set(b.get('id'), b.get('url'))
        return dict(phone_state(), message='Sent: the phone downloads %s the next time it is charging on Wi-Fi, then uses it.' % p['file'])
    if a == 'cancel_model':
        PHONE_PUSH.pop(_phone_find(b.get('id')), None); return dict(phone_state(), message='Cancelled.')
    return _phone_api_before_lend(h, b)
ext_route('GET', '/api/e/phone', lambda h, q: phone_state())
ext_route('POST', '/api/e/phone', _phone_api)


def _phone_model_runner(req):
    a = str(req.get('action') or 'send')
    if a == 'state': return {'lent': phone_lent()}
    if a == 'cancel': PHONE_PUSH.pop(_phone_find(req.get('node')), None); return {'lent': phone_lent()}
    return {'sent': phone_push_set(req.get('node'), req.get('url')), 'lent': phone_lent()}
ext_runner_tool('phone_model', _phone_model_runner)


# ---- lent phones take the night shift's small jobs (Nov 24, code chat). The night lanes came from chat_nodes_ready(), which
# leaves phones out (they must never become the main chat), so a lent phone got no work at all. Here they are added as slow
# lanes: night_lane_ok gives slow lanes small jobs only (flavor text, name lists, proofreading), and a phone runs one at a time.
_night_lanes_free_before_phone = night_lanes_free
def night_lanes_free():
    out = _night_lanes_free_before_phone()
    if not CFG.get('night_nodes', True): return out
    have = {l for l, _s in out}
    for nid, name, role in chat_nodes_ready(True):
        if not node_is_phone(nid) or nid in NIGHT['lanes'] or nid in have: continue
        with NODE_LOCK: live = NODES.get(nid) or {}; tps = float((nodes_saved().get(nid) or {}).get('tps') or 0)
        if node_online(live): out.append((nid, min(tps or 1.0, NIGHT_SLOW_TPS - 0.1)))
    return out
_night_is_small_pc_before_phone = night_is_small_pc
def night_is_small_pc(nid, tps=0.0):
    return node_is_phone(nid) or _night_is_small_pc_before_phone(nid, tps)      # a lent phone online: fast lanes leave small jobs to it
