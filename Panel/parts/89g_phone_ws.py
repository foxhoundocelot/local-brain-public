# ----------------------------------------------------------------------------- phone app 2.4: workspaces, projects and saved chats on the phone
# The paired phone is the owner's own device (its key needs his fingerprint or PIN), so the owner's workspace needs no
# workspace PIN from it. Another workspace still needs that workspace's PIN, sent inside the encrypted phone link.
# Phone chats are saved in the same chat list as the hub's (and in the project when one is picked), and past-chat search is on.
# New ops: workspaces, chats, chat_get, chat_save. The 'chat' op takes user / pin / project / chat_id / check and returns chat_id.


def _pws_bind(a):
    uid = user_id_norm(a.get('user')) or OWNER_ID
    if uid == OWNER_ID: USER_TL.id = OWNER_ID
    else: USER_TL.caller = 'phone'; user_bind(uid, a.get('pin'))      # PermissionError on a wrong PIN (counted for the lockout)
    USER_TL.proj = None
    if a.get('project'): proj_bind(a.get('project'))
    return uid


def _pws_save(a, msgs, answer):
    """saves the conversation (with the new answer) in the bound workspace / project; returns the chat id"""
    if cur_user() == GUEST_ID: return ''
    allm = [m for m in msgs if m.get('role') in ('user', 'assistant')] + ([{'role': 'assistant', 'content': answer}] if answer else [])
    try: return chat_save({'id': a.get('chat_id') or '', 'messages': allm, 'model': 'phone:' + str(a.get('where') or 'auto')}).get('id', '')
    except Exception as e: plog('phone chat save failed: %r' % e); return ''


def _pws_chat(msgs, a):
    effort = a.get('effort') if a.get('effort') in ('auto', 'light', 'medium', 'hard') else 'auto'
    where = a.get('where') if a.get('where') in ('auto', 'local', 'free', 'paid') else 'auto'
    if where == 'paid' and not user_may_pay(): return '[Paid models are not allowed for this workspace (hub: Users page).]'
    if where in ('free', 'paid'):
        b0 = {'kind': 'openai', 'web': 'off', 'preset': 'phone-' + where}
        stop = limits_gate(b0)                               # account limits (the hub chat below checks them itself)
        if stop: return stop
        if b0.get('_local_only'): return '[This workspace is set to local only: pick Auto or Local.]'
        return _phone_hosted(msgs, effort, where)
    import io as _io
    h = RemoteHandler.__new__(RemoteHandler)
    h.wfile = _io.BytesIO(); h.request_version = 'HTTP/1.0'; h.requestline = 'POST /phone'; h.command = 'POST'; h.client_address = ('phone', 0)
    h.no_paid = not CFG.get('remote_paid') or not user_may_pay()
    b = {'kind': 'escalate' if where != 'local' else 'local', 'messages': msgs, 'effort': effort, 'memory': True, 'library': '',
         'past': cur_user() != GUEST_ID, 'web': 'off', 'chat_id': a.get('chat_id') or None, 'artifacts': False}
    if 'check' in a: b['check'] = bool(a.get('check'))
    if proj_cur(): b['project'] = proj_cur()
    h.chat(b)
    raw = h.wfile.getvalue().decode('utf-8', 'replace')
    body = raw.split('\r\n\r\n', 1)[-1]
    return re.sub('\x1e[^\x1f]*\x1f', '', body).strip()


_phone_op_before_ws = phone_op
def phone_op(did, op, a):
    if op == 'workspaces':
        out = {'users': [{'id': u['id'], 'name': u['name'], 'pin': bool(u.get('pin')), 'owner': bool(u.get('owner'))} for u in users_public() if not u.get('guest')],
               'projects': [], 'user': OWNER_ID}
        try:
            out['user'] = _pws_bind({'user': a.get('user'), 'pin': a.get('pin')})
            out['projects'] = [{'id': p['id'], 'name': p['name'], 'chats': p['chats']} for p in proj_list()]
        except PermissionError as e: out['error'] = str(e)
        finally: USER_TL.id = OWNER_ID; USER_TL.proj = None
        return out
    if op in ('chats', 'chat_get', 'chat_save') or (op == 'chat' and any(k in a for k in ('user', 'project', 'chat_id', 'save'))):
        try: _pws_bind(a)
        except PermissionError as e: return {'error': str(e)}
        try:
            if op == 'chats': return {'chats': chats_list()[:60], 'project': proj_cur() or ''}
            if op == 'chat_get':
                c = load_json(chat_file(a.get('id')), None)
                if not isinstance(c, dict): return {'error': 'No such chat.'}
                return {'id': c.get('id'), 'title': c.get('title'), 'messages': (c.get('messages') or [])[-60:]}
            msgs = [{'role': m['role'], 'content': m['content'][:20000]} for m in (a.get('messages') or [])[-40:]
                    if isinstance(m, dict) and m.get('role') in ('user', 'assistant') and isinstance(m.get('content'), str)]
            if op == 'chat_save':                    # an answer the phone's own model gave: kept in the same list
                if not msgs: return {'error': 'nothing to save'}
                return {'chat_id': _pws_save(a, msgs, '')}
            if not phone_count(did): return {'error': 'Daily limit for this phone reached.'}
            if not msgs or msgs[-1]['role'] != 'user': return {'error': 'no question'}
            ans = _pws_chat(msgs, a)
            return {'answer': ans, 'chat_id': _pws_save(a, msgs, ans) if a.get('save', True) else ''}
        finally: USER_TL.id = OWNER_ID; USER_TL.proj = None
    return _phone_op_before_ws(did, op, a)


PHONE_CHANGES = tuple(PHONE_CHANGES) + ('chat_save',)
