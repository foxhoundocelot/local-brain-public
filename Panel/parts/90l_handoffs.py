# 90l_handoffs.py - Handoffs: one HANDOFF.md per PC, kept by the Claude chats (skill pc-handoff-log) and by Local-Brain (Nov 26).
#
# Where the files are:
#   every PC's own file      C:\Claude Handoffs\<PC-NAME>\HANDOFF.md        (the real one, on that PC's C: drive)
#   Local-Brain's copies     C:\LocalAI\Handoff\PCs\<PC-NAME>\HANDOFF.md    (read-only mirror of every PC, the hub's own included)
# A Neuron (2.12+) puts a fingerprint of its file in each heartbeat; when it differs from the hub's copy, the reply asks for the
# file and the Neuron posts it to the node door (POST /neuron/x/handoff). The hub's own file is copied every 30 s.
# Writing: an entry saved here for the hub goes straight into its own file; for another PC it goes as the signed Neuron command
# "handoff_save" (that PC writes its own file, then sends it back). The copies are never written to by hand.
#
#   GET  /api/x/handoffs                         every PC: entries (date, title, status, resume line)
#   GET  /api/x/handoffs?pc=X&title=Y            one entry in full (markdown)
#   POST /api/x/handoffs {"action":"save", "pc", "title", "status", "where", "done", "next", "gotchas", "resume"}
#   page: TALK > Handoffs (ui\x_handoffs.js); chat tools handoffs_list / handoff_read / handoff_save; runner {"tool":"handoffs"}
# The Neuron / Cortex windows show the same list through the node relay (GET /api/x/handoffs is on the relay's list below).
import datetime as _ho_dt
CFG.setdefault('handoff_dir', r'C:\Claude Handoffs')
HO_MIRROR = J(ROOT, 'Handoff', 'PCs')
HO_HUB = (os.environ.get('COMPUTERNAME') or socket.gethostname() or 'HUB').upper()
HO_MAX = 512 * 1024
HO = {'asked': {}, 'pcs': {}, 'error': '', 'lock': threading.Lock(), 'own_sha': ''}     # pcs: node id -> the PC name its file is under
HO_STATUSES = ('in progress', 'done', 'parked')
HO_HEAD_RE = re.compile(r'^##\s+(\d{4}-\d{2}-\d{2})(?:[ T](\d{1,2}:\d{2}))?\s*[:\-\u2013\u2014]\s*(.+?)\s*$')


def ho_pc_ok(pc):
    pc = re.sub(r'[^A-Za-z0-9_-]', '', str(pc or '')).upper()[:40]
    return pc or None


def ho_src(pc=None): return J(CFG.get('handoff_dir') or r'C:\Claude Handoffs', pc or HO_HUB, 'HANDOFF.md')
def ho_copy(pc): return J(HO_MIRROR, pc, 'HANDOFF.md')


def ho_read(path):
    try:
        with open(path, encoding='utf-8-sig', errors='replace') as f: return f.read(HO_MAX + 1)[:HO_MAX]
    except OSError: return None


def ho_write_file(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8', newline='\n') as f: f.write(text)
    os.replace(tmp, path)


def ho_sha(text): return hashlib.sha256((text or '').encode('utf-8')).hexdigest()[:16]


# ---------------------------------------------------------------- the file format (same code in neuron.py)
def ho_parse(text):
    """HANDOFF.md -> list of entries, newest first as written: {date, time, title, status, resume, md}"""
    out, cur = [], None
    for line in (text or '').splitlines():
        m = HO_HEAD_RE.match(line)
        if m:
            cur = {'date': m.group(1), 'time': m.group(2) or '', 'title': m.group(3), 'lines': [line]}; out.append(cur); continue
        if line.startswith('## ') or line.startswith('# '): cur = None; continue          # "## Index" and the top line
        if cur is not None: cur['lines'].append(line)
    for e in out:
        while e['lines'] and e['lines'][-1].strip() in ('', '---'): e['lines'].pop()
        e['md'] = '\n'.join(e.pop('lines'))
        m = re.search(r'(?im)^\*\*Status:\*\*\s*(.+)$', e['md']); e['status'] = m.group(1).strip() if m else ''
        m = re.search(r'(?im)^\*\*Resume prompt:\*\*\s*(.+)$', e['md']); e['resume'] = m.group(1).strip() if m else ''
    return out


def ho_render(pc, entries):
    idx = '\n'.join('- %s: %s%s' % (e['date'], e['title'], ' (%s)' % e['status'] if e.get('status') else '') for e in entries)
    body = '\n\n---\n\n'.join(e['md'] for e in entries)
    return '# Handoffs: %s\n\n## Index\n%s\n\n---\n\n%s\n' % (pc, idx, body)


def _ho_block(label, v):
    if isinstance(v, (list, tuple)): v = '\n'.join('- %s' % str(x).strip() for x in v if str(x).strip())
    v = str(v or '').strip()
    if not v: return ''
    return '**%s:**\n%s\n' % (label, v) if '\n' in v or v.startswith('- ') or re.match(r'^\d+\.', v) else '**%s:** %s\n' % (label, v)


def ho_entry_md(a):
    title = re.sub(r'[\r\n#]+', ' ', str(a.get('title') or '')).strip()[:120]
    if not title: raise ValueError('give the entry a title (the project or chat)')
    status = str(a.get('status') or 'in progress').strip().lower()
    if status not in HO_STATUSES: status = 'in progress'
    t = _ho_dt.datetime.now()
    md = '## %s %s: %s\n**Status:** %s\n' % (t.strftime('%Y-%m-%d'), t.strftime('%H:%M'), title, status)
    for label, key in (('Where things are', 'where'), ('Done so far', 'done'), ('Next steps', 'next'), ('Gotchas / decisions', 'gotchas'), ('Resume prompt', 'resume')):
        md += _ho_block(label, a.get(key))
    if re.search(r'(?i)(api[_ -]?key|password|passwd|secret|token)\s*[:=]\s*\S{6,}', md): raise ValueError('that looks like it holds a key or password; handoffs never keep those')
    if len(md) > 24000: raise ValueError('that entry is too long (24 000 characters at most)')
    return title, md.rstrip('\n')


def ho_save_text(old, pc, a):
    """old file text -> new file text with the entry on top (an entry with the same title is replaced)"""
    title, md = ho_entry_md(a)
    entries = [e for e in ho_parse(old or '') if e['title'].strip().lower() != title.lower()]
    new = ho_parse(md)[0]
    return title, ho_render(pc, [new] + entries)


# ---------------------------------------------------------------- the hub's own file and the copies
def ho_own_sync():
    """create the hub's own file if missing; copy it to the mirror when it changed"""
    p = ho_src()
    t = ho_read(p)
    if t is None:
        t = ho_render(HO_HUB, []); ho_write_file(p, t)
    s = ho_sha(t)
    if s != HO['own_sha'] or not os.path.isfile(ho_copy(HO_HUB)):
        ho_write_file(ho_copy(HO_HUB), t); HO['own_sha'] = s


def ho_loop():
    time.sleep(10)
    while True:
        try: ho_own_sync(); HO['error'] = ''
        except Exception as e: HO['error'] = 'own file: %s' % str(e)[:200]
        time.sleep(30)


def ho_pc_nid(pc):
    pc = str(pc or '').upper()
    for nid, p in list(HO['pcs'].items()):
        if p == pc and node_online(NODES.get(nid)): return nid
    for nid, live in list(NODES.items()):
        if str(((live or {}).get('beat') or {}).get('name') or '').upper() == pc: return nid
    return None


def ho_all():
    pcs = set()
    if os.path.isdir(HO_MIRROR): pcs |= {d.upper() for d in os.listdir(HO_MIRROR) if os.path.isfile(ho_copy(d))}
    pcs.add(HO_HUB)
    out = []
    for pc in sorted(pcs):
        path = ho_src() if pc == HO_HUB else ho_copy(pc)
        t = ho_read(path)
        nid = None if pc == HO_HUB else ho_pc_nid(pc)
        online = True if pc == HO_HUB else bool(nid and node_online(NODES.get(nid)))
        try: at = time.strftime('%Y-%m-%d %H:%M', time.localtime(os.path.getmtime(path)))
        except OSError: at = ''
        es = ho_parse(t or '')
        out.append({'pc': pc, 'hub': pc == HO_HUB, 'online': online, 'at': at, 'count': len(es),
                    'entries': [{k: e[k] for k in ('date', 'time', 'title', 'status', 'resume')} for e in es]})
    return {'pcs': out, 'hub': HO_HUB, 'statuses': list(HO_STATUSES), 'folder': CFG.get('handoff_dir'), 'copies': HO_MIRROR, 'problem': HO['error'], 'at': now()}


def ho_find(pc, title='', query=''):
    pc = ho_pc_ok(pc) or HO_HUB
    t = ho_read(ho_src() if pc == HO_HUB else ho_copy(pc))
    if t is None: raise ValueError('no handoff file from %s yet' % pc)
    es = ho_parse(t)
    if title:
        for e in es:
            if e['title'].strip().lower() == str(title).strip().lower(): return pc, e
    if query:
        words = [w for w in re.findall(r'\w+', str(query).lower()) if len(w) > 1]
        best = max(es, key=lambda e: sum(w in (e['title'] + ' ' + e['md']).lower() for w in words) * 3 + sum(w in e['title'].lower() for w in words), default=None)
        if best and words and any(w in (best['title'] + ' ' + best['md']).lower() for w in words): return pc, best
    raise ValueError('no entry like that in %s\'s handoffs' % pc)


def ho_save(a):
    pc = ho_pc_ok(a.get('pc')) or HO_HUB
    fields = {k: a.get(k) for k in ('title', 'status', 'where', 'done', 'next', 'gotchas', 'resume')}
    if pc == HO_HUB:
        with HO['lock']:
            title, text = ho_save_text(ho_read(ho_src()), pc, fields)
            ho_write_file(ho_src(), text)
        try: ho_own_sync()
        except Exception: pass
        return {'ok': True, 'pc': pc, 'title': title, 'message': 'Saved to %s' % ho_src()}
    ho_entry_md(fields)                                     # check it here first, so a bad entry fails now and not on the PC
    nid = ho_pc_nid(pc)
    if not nid or not node_online(NODES.get(nid)): raise ValueError('%s is offline: its handoff file can only be written while it is on' % pc)
    if 'handoff_save' not in ((NODES.get(nid) or {}).get('beat') or {}).get('actions', []):
        raise ValueError('%s needs Neuron 2.12 or newer to take handoff entries' % pc)
    node_cmd(nid, 'handoff_save', fields)
    HO['asked'].pop(pc, None)
    return {'ok': True, 'pc': pc, 'title': fields['title'], 'message': 'Sent to %s; it lands in its file within a few seconds' % pc}


# ---------------------------------------------------------------- Neurons send their file
_ho_node_beat_before = node_beat
def node_beat(ip, b):
    reply = _ho_node_beat_before(ip, b)
    try:
        h = b.get('handoff') if isinstance(b, dict) else None
        pc = ho_pc_ok((h or {}).get('pc') if isinstance(h, dict) else None)
        if pc and b.get('id'): HO['pcs'][str(b.get('id'))] = pc
        if reply.get('accepted') and pc and pc != HO_HUB and isinstance(h, dict) and h.get('sha'):
            if ho_sha(ho_read(ho_copy(pc)) or '') != str(h['sha'])[:16] and time.time() - HO['asked'].get(pc, 0) > 30:
                reply['handoff_send'] = True; HO['asked'][pc] = time.time()
    except Exception as e: HO['error'] = 'beat: %s' % str(e)[:200]
    return reply


def ho_door(door):
    """POST /neuron/x/handoff on the node door: {"text": the PC's HANDOFF.md}"""
    nid = node_caller(door.client_address[0], door.headers.get('X-Neuron-Id'))
    try: n = int(door.headers.get('Content-Length') or 0)
    except ValueError: n = -1
    if n <= 0 or n > 2 * HO_MAX + 4096: return door.send(413, {'error': 'too big'})
    b = json.loads(door.body_bytes(n).decode('utf-8'))
    if not isinstance(b, dict) or not isinstance(b.get('text'), str): raise ValueError('not a handoff file')
    pc = HO['pcs'].get(nid)                             # the name this Neuron's own heartbeat gave, never the posted one
    if not pc or pc == HO_HUB: raise ValueError('no handoff fingerprint from this PC yet')
    ho_write_file(ho_copy(pc), b['text'][:HO_MAX])
    HO['asked'].pop(pc, None)
    return door.send(200, {'ok': True, 'sha': ho_sha(b['text'][:HO_MAX])})


# ---------------------------------------------------------------- page, relay, chat tools, runner
def ho_get(h, q):
    pc = (q.get('pc') or [''])[0]; title = (q.get('title') or [''])[0]
    if pc and title:
        p, e = ho_find(pc, title=title)
        return {'pc': p, 'entry': {k: e[k] for k in ('date', 'time', 'title', 'status', 'resume', 'md')}}
    return ho_all()


def ho_post(h, b):
    if str((b or {}).get('action') or '') != 'save': raise ValueError('unknown action')
    return ho_save(b)


ext_route('GET', '/api/x/handoffs', ho_get)
ext_route('POST', '/api/x/handoffs', ho_post)
ext_route('GET', '/x/handoffs.js', lambda h, q: ('FILE', J(HERE, 'ui', 'x_handoffs.js')))
ext_page_script('/x/handoffs.js')
ext_door_route('POST', '/neuron/x/handoff', ho_door)
NUI_GET.add('/api/x/handoffs')                         # Neuron / Cortex windows: read the list (each PC saves to its own file itself)
ext_runner_tool('handoffs', lambda req: ho_get(None, {k: [str(v)] for k, v in req.items() if k in ('pc', 'title')}))
RUNNER_READ_ONLY['handoffs'] = lambda r: True
ext_background(ho_loop)


def _ho_t_list(a, ctx):
    d = ho_all()
    return {'pcs': [{'pc': p['pc'], 'online': p['online'], 'entries': ['%s: %s (%s)' % (e['date'], e['title'], e['status'] or '?') for e in p['entries'][:15]]}
                    for p in d['pcs'] if p['entries']] or 'no handoffs written yet'}


def _ho_t_read(a, ctx):
    q = a.get('query') or a.get('title') or ''
    pc, e = ho_find(a['pc'], title=a.get('title') or '', query=q) if a.get('pc') else _ho_find_any(a)
    md = e['md']
    return {'pc': pc, 'title': e['title'], 'status': e['status'], 'text': md if len(md) <= 2000 else md[:2000] + ' ...(cut)'}


def _ho_find_any(a):
    last = None
    for p in ho_all()['pcs']:
        try: return ho_find(p['pc'], title=a.get('title') or '', query=a.get('query') or a.get('title') or '')
        except ValueError as e: last = e
    raise last or ValueError('no handoffs written yet')


def _ho_t_save(a, ctx):
    return ho_save(dict(a, pc=a.get('pc') or HO_HUB))


CHAT_TOOLS['handoffs_list'] = {'fn': _ho_t_list, 'desc': 'List the handoff notes every PC keeps (one HANDOFF.md per PC, written by Claude chats and by you): date, project and status of each.', 'params': {}}
CHAT_TOOLS['handoff_read'] = {'fn': _ho_t_read, 'desc': 'Read one handoff entry in full (where things are, what is done, next steps, gotchas, resume prompt). Use it when the user says "pick up the X handoff" or asks where a project was left.',
                              'params': {'query': {'type': 'string', 'description': 'project or chat name, a few words'}, 'pc': {'type': 'string', 'description': 'optional PC name, e.g. DESKTOP-ABC123'},
                                         'title': {'type': 'string', 'description': 'optional exact entry title from handoffs_list'}}, 'required': ['query']}
CHAT_TOOLS['handoff_save'] = {'fn': _ho_t_save, 'desc': _sn('Save a handoff entry for a project so a later chat can carry on (an entry with the same title is replaced). Only when ⟨OWNER⟩ asks for a handoff. Never put keys or passwords in it.'),
                              'params': {'title': {'type': 'string', 'description': 'project or chat name'}, 'status': {'type': 'string', 'enum': list(HO_STATUSES)},
                                         'where': {'type': 'string', 'description': 'full paths, folders, servers, file names'}, 'done': {'type': 'string', 'description': 'what is finished, one line each'},
                                         'next': {'type': 'string', 'description': 'numbered next steps'}, 'gotchas': {'type': 'string', 'description': 'decisions and traps'},
                                         'resume': {'type': 'string', 'description': 'one line to paste into the next chat'},
                                         'pc': {'type': 'string', 'description': 'whose file (default: the hub)'}}, 'required': ['title', 'next', 'resume']}
CHAT_TOOL_SAY.update(handoffs_list='the handoffs', handoff_read='a handoff', handoff_save='the handoffs (saving one)')
