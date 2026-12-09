# ----------------------------------------------------------------------------- Code tab: Claude Code + OpenCode in real terminals (idea 16, 2026-11-19)
# A "Code" page with terminal tabs: Claude Code (the owner's Claude plan, already installed for the Coder agent) and OpenCode,
# the open-source equivalent (MIT, works with local models), wired to Minerva and the Neurons' chat models.
# The terminal is a real Windows console (ConPTY, through the pywinpty package) shown with xterm.js in the page.
# Rules: this PC only (never through a Neuron's relay, never from the network, even with LAN use on); the owner's workspace;
# the program runs in one project folder from cc_folders (the Coder's list, Projects / Workspace); at most 4 sessions.
# There is no plain shell here: only the two coding programs, with their own permission prompts.
# Install the two missing pieces once with Tools\Install-Code-Suite.bat (pywinpty for this Python, OpenCode on D:).
CODE_TOOLS = {'claude': 'Claude Code', 'opencode': 'OpenCode'}
CODE_MAX = 4
CODE = {'sessions': {}, 'n': 0, 'lock': threading.Lock()}
CODE_OC_DIR = r'D:\LocalAI-Tools\opencode' if (WIN and os.path.isdir('D:\\')) else J(ROOT, 'Tools', 'opencode')
CODE_OC_CFG = J(ROOT, 'Tools', 'opencode-config')            # XDG_CONFIG_HOME for OpenCode started here: its own config, yours untouched


def code_pty_mod():
    try:
        import winpty
        return winpty, ''
    except Exception as e: return None, 'pywinpty is not installed for this Python (%s). Run C:\\LocalAI\\Tools\\Install-Code-Suite.bat once.' % str(e)[:80]


def opencode_exe():
    for c in (J(CODE_OC_DIR, 'opencode.exe'), J(CODE_OC_DIR, 'opencode.cmd'), shutil.which('opencode'), J(os.environ.get('APPDATA', ''), 'npm', 'opencode.cmd'),
              J(os.path.expanduser('~'), '.opencode', 'bin', 'opencode.exe')):
        if c and os.path.isfile(c): return c
    return None


def code_exe(tool):
    return claude_code_exe() if tool == 'claude' else opencode_exe() if tool == 'opencode' else None


def code_oc_config():
    """OpenCode's config for sessions started here: the hub's chat AI (llama.cpp) and every Neuron chat model that is ready"""
    prov = {'localbrain': {'name': 'Local-Brain chat AI (%s)' % (CFG.get('llm_model') or 'local model'), 'package': '@opencode/ai/providers/openai-compatible',
                           'settings': {'baseURL': LLAMA + '/v1'}, 'models': {'local': {'name': CFG.get('llm_model') or 'local model'}}}}
    try:
        for nid, name, role in chat_nodes_ready(True):
            ip = (NODES.get(nid) or {}).get('ip'); port = role.get('port')
            models = {str(m.get('id') if isinstance(m, dict) else m): {'name': str(m.get('id') if isinstance(m, dict) else m)} for m in (role.get('models') or [])[:8]}
            if ip and port and models:
                prov['neuron-' + re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')[:24]] = {
                    'name': 'Neuron %s' % node_label(nid), 'package': '@opencode/ai/providers/openai-compatible',
                    'settings': {'baseURL': 'http://%s:%s/v1' % (ip, port)}, 'models': models}
    except Exception as e: plog('code tab: neuron models: %r' % e)
    cfg = {'$schema': 'https://opencode.ai/config.json', 'providers': prov, 'model': 'localbrain/local'}
    os.makedirs(J(CODE_OC_CFG, 'opencode'), exist_ok=True)
    with open(J(CODE_OC_CFG, 'opencode', 'opencode.json'), 'w', encoding='utf-8') as f: json.dump(cfg, f, indent=1)
    return sorted(prov)


def code_check(h):
    if h.client_address[0] not in ('127.0.0.1', '::1') or getattr(h, '_nui', None):
        raise PermissionError('The Code tab works only on %s itself.' % (socket.gethostname() or 'the hub').upper())
    if not is_owner(): raise PermissionError('The Code tab is for the owner\'s workspace.')


def code_state_pub():
    mod, why = code_pty_mod()
    with CODE['lock']:
        ss = [{'id': s['id'], 'tool': s['tool'], 'title': CODE_TOOLS[s['tool']], 'folder': s['folder'], 'alive': s['proc'].isalive() if s.get('proc') else False,
               'started': s['started'], 'seq': s['seq']} for s in CODE['sessions'].values()]
    st = claude_code_status()
    return {'pty': bool(mod), 'pty_note': why, 'tools': {'claude': bool(code_exe('claude')), 'opencode': bool(code_exe('opencode'))},
            'folders': st.get('projects') or [], 'roots': st.get('folders_allowed') or [], 'sessions': ss,
            'install': J(ROOT, 'Tools', 'Install-Code-Suite.bat'), 'opencode_dir': CODE_OC_DIR}


def _code_reader(s):
    p = s['proc']
    while True:
        try: data = p.read(4096)
        except EOFError: break
        except Exception:
            if not p.isalive(): break
            time.sleep(0.05); continue
        if not data:
            if not p.isalive(): break
            time.sleep(0.02); continue
        with s['cv']:
            s['seq'] += 1; s['buf'].append((s['seq'], data)); s['last'] = time.time()
            while len(s['buf']) > 4000: s['buf'].popleft()
            s['cv'].notify_all()
    with s['cv']:
        s['seq'] += 1; s['buf'].append((s['seq'], '\r\n\x1b[90m[%s ended]\x1b[0m\r\n' % CODE_TOOLS[s['tool']])); s['ended'] = True; s['cv'].notify_all()


def code_start(tool, folder, cols, rows):
    mod, why = code_pty_mod()
    if not mod: raise RuntimeError(why)
    if tool not in CODE_TOOLS: raise RuntimeError('Pick Claude Code or OpenCode.')
    exe = code_exe(tool)
    if not exe: raise RuntimeError('%s is not installed. Run C:\\LocalAI\\Tools\\Install-Code-Suite.bat once.' % CODE_TOOLS[tool])
    f = cc_folder_ok(folder)
    if not f: raise RuntimeError('Pick a project folder from the list (allowed: %s).' % ', '.join(CFG.get('cc_folders') or []))
    with CODE['lock']:
        live = [s for s in CODE['sessions'].values() if s['proc'].isalive()]
        if len(live) >= CODE_MAX: raise RuntimeError('%d sessions are open already: close one first.' % CODE_MAX)
    env = dict(os.environ)
    if tool == 'opencode': code_oc_config(); env['XDG_CONFIG_HOME'] = CODE_OC_CFG
    cmd = ('cmd.exe /c "%s"' % exe) if exe.lower().endswith(('.cmd', '.bat')) else '"%s"' % exe
    cols = max(40, min(400, int(cols or 120))); rows = max(10, min(200, int(rows or 34)))
    proc = mod.PtyProcess.spawn(cmd, cwd=f, env=env, dimensions=(rows, cols))
    with CODE['lock']:
        CODE['n'] += 1; sid = 'c%d' % CODE['n']
        s = {'id': sid, 'tool': tool, 'folder': f, 'proc': proc, 'buf': deque(), 'seq': 0, 'cv': threading.Condition(), 'started': time.strftime('%H:%M'),
             'last': time.time(), 'ended': False}
        CODE['sessions'][sid] = s
    threading.Thread(target=_code_reader, args=(s,), daemon=True).start()
    plog('code tab: %s started in %s' % (CODE_TOOLS[tool], f))
    return {'id': sid, 'message': '%s started in %s.' % (CODE_TOOLS[tool], f)}


def _code_get(h, q):
    code_check(h)
    g = lambda k, d='': (q.get(k) or [d])[0]
    if urllib.parse.urlparse(h.path).path == '/api/x/code/out':
        s = CODE['sessions'].get(g('id'))
        if not s: return {'_status': 404, 'error': 'no such session'}
        since = int(g('since', '0') or 0)
        with s['cv']:
            if s['seq'] <= since and not s['ended']: s['cv'].wait(20)
            out = [d for n, d in s['buf'] if n > since]
            return {'seq': s['seq'], 'data': ''.join(out), 'ended': s['ended'] and s['seq'] <= since + len(out)}
    return code_state_pub()


def _code_post(h, b):
    code_check(h)
    a = b.get('action')
    if a == 'start': return code_start(b.get('tool'), b.get('folder'), b.get('cols'), b.get('rows'))
    s = CODE['sessions'].get(str(b.get('id') or ''))
    if not s: raise RuntimeError('No such session.')
    if a == 'input':
        d = str(b.get('data') or '')
        if d and s['proc'].isalive(): s['proc'].write(d[:20000])
        return {'ok': True}
    if a == 'resize':
        try: s['proc'].setwinsize(max(10, min(200, int(b.get('rows') or 34))), max(40, min(400, int(b.get('cols') or 120))))
        except Exception: pass
        return {'ok': True}
    if a == 'close':
        try:
            if s['proc'].isalive(): s['proc'].terminate(force=True)
        except Exception: pass
        with CODE['lock']: CODE['sessions'].pop(s['id'], None)
        return {'message': 'Closed.'}
    raise RuntimeError('Unknown action.')


def code_busy():
    with CODE['lock']:
        n = sum(1 for s in CODE['sessions'].values() if s['proc'].isalive() and time.time() - s['last'] < 600)
    return ['Code tab: %d terminal session(s) in use' % n] if n else []


ext_route('GET', '/api/x/code', _code_get)
ext_route('GET', '/api/x/code/out', _code_get)
ext_route('POST', '/api/x/code', _code_post)
ext_busy_check(code_busy)
for _p, _f in (('/h/code.js', 'h_code.js'), ('/h/xterm.js', J('xterm', 'xterm.js')), ('/h/xterm.css', J('xterm', 'xterm.css')), ('/h/xterm-fit.js', J('xterm', 'addon-fit.js'))):
    ext_route('GET', _p, (lambda f: (lambda h, q: ('FILE', J(HERE, 'ui', f))))(_f))
ext_page_script('/h/code.js')
