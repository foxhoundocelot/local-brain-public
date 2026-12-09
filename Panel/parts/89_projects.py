# ----------------------------------------------------------------------------- Block F1/F3/F4: projects (BUILD-TASKS-F.md)
# A project = a folder with its own instructions, its own memory, its own files (searched like a library) and its own chats.
#   D:\LocalAI-Projects\<slug>\project.json, instructions.md, memory.md, files\, chats\, artifacts\
# A chat sent with "project": <slug> gets the project's instructions + memory + matching file passages, saves its chats in
# the project's chats\ folder (chat_dir() follows the project bound to the request, like cur_user() follows the workspace),
# and "remember ..." inside it goes to the project's memory instead of the user's.
# Each project belongs to the workspace that made it: another workspace cannot see or open it.
PROJ_MAX_UPLOAD = 25 * 2**20
PROJ_LOCK = threading.Lock()


def proj_root():
    r = site('projects.root')
    if not r:
        r = J(ROOT, 'Projects') if (DEMO or not WIN or not os.path.isdir('D:\\')) else r'D:\LocalAI-Projects'
    os.makedirs(r, exist_ok=True)
    return r


def proj_slug(name):
    s = re.sub(r'[^a-z0-9]+', '-', str(name or '').lower()).strip('-')[:40].strip('-')
    if not s: raise RuntimeError('Give the project a name (letters or numbers).')
    return s


def proj_path(slug):
    slug = re.sub(r'[^a-z0-9-]', '', str(slug or '').lower())[:40]
    if not slug or slug.startswith('_'): raise RuntimeError('No such project.')
    return J(proj_root(), slug)


def _proj_meta(slug):
    return load_json(J(proj_path(slug), 'project.json'), None)


def proj_mine(slug):
    """the project's settings if it exists and belongs to this workspace, else None"""
    try: m = _proj_meta(slug)
    except RuntimeError: return None
    if not isinstance(m, dict): return None
    if (m.get('owner') or OWNER_ID) != cur_user(): return None
    return m


def _proj_text(slug, fn):
    try:
        with open(J(proj_path(slug), fn), encoding='utf-8') as f: return f.read()
    except OSError: return ''


def _proj_write(slug, fn, text):
    p = J(proj_path(slug), fn)
    with open(p, 'w', encoding='utf-8') as f: f.write(text)


def proj_list():
    if cur_user() == GUEST_ID: return []
    out = []
    root = proj_root()
    for d in sorted(os.listdir(root)):
        if d.startswith('_') or not os.path.isdir(J(root, d)): continue
        m = proj_mine(d)
        if not m: continue
        fdir = J(root, d, 'files'); cdir = J(root, d, 'chats')
        nf = sum(1 for _b, _d, fs in os.walk(fdir) for _x in fs) if os.path.isdir(fdir) else 0
        nc = sum(1 for x in os.listdir(cdir) if x.endswith('.json')) if os.path.isdir(cdir) else 0
        out.append({'id': d, 'name': m.get('name', d), 'made': m.get('made', ''), 'files': nf, 'chats': nc, 'model': m.get('model', ''),
                    'checker': m.get('checker', ''), 'updated': m.get('updated', m.get('made', ''))})
    return sorted(out, key=lambda x: x['updated'], reverse=True)


def proj_create(name):
    if cur_user() == GUEST_ID: raise RuntimeError('Guest cannot keep projects: make an account first.')
    slug = proj_slug(name)
    with PROJ_LOCK:
        base = slug; n = 2
        while os.path.exists(J(proj_root(), slug)): slug = ('%s-%d' % (base, n))[:40]; n += 1
        p = J(proj_root(), slug)
        for sub in ('files', 'chats', 'artifacts'): os.makedirs(J(p, sub), exist_ok=True)
        save_json(J(p, 'project.json'), {'name': ' '.join(str(name).split())[:80], 'made': time.strftime('%Y-%m-%d %H:%M'), 'updated': time.strftime('%Y-%m-%d %H:%M:%S'),
                                         'owner': cur_user(), 'model': '', 'checker': '', 'lock': False, 'link': '', 'allow_cmds': []})
        _proj_write(slug, 'instructions.md', '')
        _proj_write(slug, 'memory.md', '# Project memory\n\nFacts for this project only. One per line.\n\n')
    return {'id': slug, 'message': 'Project made.'}


def proj_save(slug, fields):
    m = proj_mine(slug)
    if not m: raise RuntimeError('No such project.')
    if 'instructions' in fields: _proj_write(slug, 'instructions.md', str(fields['instructions'] or '')[:60000])
    if 'memory' in fields: _proj_write(slug, 'memory.md', str(fields['memory'] or '')[:60000])
    for k in ('name', 'model', 'checker'):
        if k in fields: m[k] = ' '.join(str(fields[k] or '').split())[:120]
    if 'lock' in fields: m['lock'] = bool(fields['lock'])
    if 'check_on' in fields: m['check_on'] = bool(fields['check_on'])      # F8: "Check answers" on by default in this project's chats
    if 'link' in fields:                                                   # F9: the code folder the coding agent may work in
        lk = str(fields['link'] or '').strip().strip('"')
        if lk and not os.path.isdir(lk): raise RuntimeError('That folder does not exist on this PC: %s' % lk)
        m['link'] = lk
    if 'allow_cmds' in fields:                                             # F9: commands the coding agent may run
        v = fields['allow_cmds']
        if isinstance(v, str): v = v.splitlines()
        m['allow_cmds'] = [' '.join(str(x).split())[:200] for x in v if str(x).strip()][:20]
    m['updated'] = time.strftime('%Y-%m-%d %H:%M:%S')
    save_json(J(proj_path(slug), 'project.json'), m)
    return {'message': 'Saved.'}


def proj_delete(slug):
    """never deletes: the folder moves to <root>\\_deleted\\<slug>-<time>"""
    if not proj_mine(slug): raise RuntimeError('No such project.')
    dd = J(proj_root(), '_deleted'); os.makedirs(dd, exist_ok=True)
    dst = J(dd, '%s-%s' % (slug, time.strftime('%Y%m%d-%H%M%S')))
    shutil.move(proj_path(slug), dst)
    return {'message': 'Moved to %s (nothing was deleted).' % dst}


def proj_files(slug):
    fdir = J(proj_path(slug), 'files'); out = []
    for b, _d, fs in os.walk(fdir):
        for fn in fs:
            fp = J(b, fn)
            try: out.append({'name': os.path.relpath(fp, fdir).replace('\\', '/'), 'size': os.path.getsize(fp),
                             'at': time.strftime('%Y-%m-%d %H:%M', time.localtime(os.path.getmtime(fp))), 'searched': fn.lower().endswith(LIB_EXT)})
            except OSError: pass
    return sorted(out, key=lambda x: x['name'].lower())


def proj_upload(slug, name, b64):
    if not proj_mine(slug): raise RuntimeError('No such project.')
    fn = re.sub(r'[^A-Za-z0-9 ._()-]', '_', os.path.basename(str(name or '').replace('\\', '/'))).strip(' .')[:120]
    if not fn: raise RuntimeError('The file needs a name.')
    try: data = base64.b64decode(str(b64 or ''), validate=False)
    except Exception: raise RuntimeError('The file could not be read.')
    if len(data) > PROJ_MAX_UPLOAD: raise RuntimeError('Files up to 25 MB can be added here.')
    fdir = J(proj_path(slug), 'files'); dst = J(fdir, fn)
    if not inside(dst, fdir): raise RuntimeError('Bad file name.')
    with open(dst, 'wb') as f: f.write(data)
    return {'message': 'Added %s (%s).' % (fn, ('%.1f MB' % (len(data) / 2**20)) if len(data) > 2**20 else '%d KB' % max(1, len(data) // 1024)),
            'searched': fn.lower().endswith(LIB_EXT)}


def proj_remove_file(slug, name):
    if not proj_mine(slug): raise RuntimeError('No such project.')
    fdir = J(proj_path(slug), 'files'); fp = J(fdir, str(name or '').replace('/', os.sep))
    if not inside(fp, fdir) or not os.path.isfile(fp): raise RuntimeError('No such file in this project.')
    old = J(proj_path(slug), '_removed'); os.makedirs(old, exist_ok=True)
    shutil.move(fp, J(old, time.strftime('%Y%m%d-%H%M%S-') + os.path.basename(fp)))
    return {'message': 'Removed (kept in the project\'s _removed folder).'}


def proj_lib(slug):
    """the project's files as a hidden library (LIB_DIR\\_proj-<slug>), so the library search (words + meaning) is reused as is"""
    n = '_proj-' + slug
    d = J(LIB_DIR, n); os.makedirs(d, exist_ok=True)
    want = {'links': [J(proj_path(slug), 'files')], 'project': slug}
    if load_json(J(d, 'library.json'), {}) != want: save_json(J(d, 'library.json'), want)
    return n


def proj_mem_facts(slug):
    return [l[2:].strip() for l in _proj_text(slug, 'memory.md').splitlines() if l.startswith('- ') and l[2:].strip()]


def proj_mem_add(slug, facts):
    have = {x.lower() for x in proj_mem_facts(slug)}; new = []
    for x in facts:
        x = ' '.join(str(x).split()).strip(' -*•')
        if len(x) > 2 and x.lower() not in have: new.append(x[:400]); have.add(x.lower())
    if new:
        t = _proj_text(slug, 'memory.md') or '# Project memory\n\n'
        _proj_write(slug, 'memory.md', (t if t.endswith('\n') else t + '\n') + ''.join('- %s\n' % x for x in new))
    return new


def proj_context(slug, query, budget=9000):
    m = proj_mine(slug)
    if not m: return ''
    out = ['This chat is inside the project "%s". Stay inside it: its instructions and memory below come first.' % m.get('name', slug)]
    ins = _proj_text(slug, 'instructions.md').strip()
    if ins: out.append('Project instructions (follow them):\n' + ins[:8000])
    facts = proj_mem_facts(slug)
    if facts: out.append('Project memory (facts saved for this project only):\n' + '\n'.join('- ' + x for x in facts)[-6000:])
    if query and proj_files(slug):
        try:
            lc = lib_context(proj_lib(slug), query, budget=budget)
            if lc: out.append(lc.replace('library "_proj-%s"' % slug, 'project files').replace(J(proj_path(slug), 'files') + os.sep, ''))
            else: out.append('The project has files, but none of them matched this message.')
        except Exception as e: plog('project file search failed: %r' % e)
    return '\n\n'.join(out)


# ---- binding a request to a project (thread-local, next to the workspace)
def proj_bind(slug):
    USER_TL.proj = None
    slug = re.sub(r'[^a-z0-9-]', '', str(slug or '').lower())[:40]
    if not slug: return None
    if not proj_mine(slug): raise PermissionError('No such project in this workspace.')
    USER_TL.proj = slug
    return slug


def proj_cur(): return getattr(USER_TL, 'proj', None)


def proj_chat_dir():
    d = J(proj_path(proj_cur()), 'chats'); os.makedirs(d, exist_ok=True); return d


# ---- the hooks Handler.chat calls (one line each in 90_web.py)
def fx_remember(facts):
    """'remember ...' in a project chat goes to the project's memory"""
    p = proj_cur()
    return proj_mem_add(p, facts) if p else mem_add(facts)


def fx_chat_parts(b, q, last, parts, st):
    """everything Block F adds to the chat's system prompt: project, skill, artifacts. Never raises."""
    for name, fn in FX_PARTS:
        try: fn(b, q, last, parts, st)
        except Exception as e: plog('chat part %s failed: %r' % (name, e))


def _fx_project(b, q, last, parts, st):
    p = proj_cur()
    if not p: return
    st('Reading the project')
    t = proj_context(p, q)
    if t: parts.insert(1 if parts else 0, t)
FX_PARTS = [('project', _fx_project)]


# ---- F4: the past-chats tool (chats_search already follows chat_dir(), so it is project-scoped by itself)
def _t_past_chats(a, ctx):
    q = str(a.get('query') or '').strip()
    if not q: return {'error': 'give a few words to look for'}
    hits = chats_search(q, (ctx or {}).get('chat_id') if isinstance(ctx, dict) else None, k=5, budget=5000, min_score=0.8)
    if not hits: return {'matches': [], 'note': 'no earlier chat%s matches those words' % (' in this project' if proj_cur() else '')}
    return {'scope': 'this project' if proj_cur() else 'all your chats', 'matches': [{'chat': ch['title'], 'when': ch['when'], 'text': ch['text'][:1400]} for sc, ch in hits]}
CHAT_TOOLS['past_chats'] = {'fn': _t_past_chats, 'desc': 'Search earlier conversations (other chats, not this one) for decisions, names, numbers and ideas. '
                            'Use it when the user asks "what did we decide/say about X" or refers to an earlier chat.',
                            'params': {'query': {'type': 'string', 'description': 'a few words to look for'}}, 'required': ['query']}
CHAT_TOOL_SAY['past_chats'] = 'earlier chats'


# ---- routes
def _f_bind(h, args, post):
    g = (lambda k: args.get(k)) if post else (lambda k: (args.get(k) or [''])[0])
    user_bind(g('user'), g('pin'))


def _r_projects(h, q):
    _f_bind(h, q, False)
    return {'projects': proj_list(), 'root': proj_root(), 'owner': is_owner()}


def _r_project_get(h, q):
    _f_bind(h, q, False)
    slug = (q.get('id') or [''])[0]
    m = proj_mine(slug)
    if not m: return {'_status': 404, 'error': 'No such project.'}
    proj_bind(slug)
    try: chats = chats_list()
    finally: USER_TL.proj = None
    return {'id': slug, 'project': m, 'instructions': _proj_text(slug, 'instructions.md'), 'memory': _proj_text(slug, 'memory.md'),
            'files': proj_files(slug), 'chats': chats, 'folder': proj_path(slug),
            'artifacts': art_list(slug) if 'art_list' in globals() else []}


def _r_project_post(h, b):
    _f_bind(h, b, True)
    a = b.get('action'); slug = b.get('id')
    if a == 'create': return proj_create(b.get('name'))
    if a == 'save': return proj_save(slug, b)
    if a == 'delete': return proj_delete(slug)
    if a == 'upload': return proj_upload(slug, b.get('name'), b.get('b64'))
    if a == 'remove_file': return proj_remove_file(slug, b.get('name'))
    raise RuntimeError('Unknown action.')

ext_route('GET', '/api/f/projects', _r_projects)
ext_route('GET', '/api/f/project', _r_project_get)
ext_route('POST', '/api/f/project', _r_project_post)
ext_route('GET', '/f/projects.js', lambda h, q: ('FILE', J(HERE, 'ui', 'f_projects.js')))
ext_page_script('/f/projects.js')
if 'projects' not in NAV_PINNED: NAV_PINNED.append('projects')          # The owner: Projects is the 3rd tab
