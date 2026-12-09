# lb_fs_mcp.py - a tiny MCP server (stdio, JSON-RPC 2.0, one JSON message per line) that lets Local-Brain's chat and agents
# look at files in the project folders, and nothing else. Standard library only, so it needs no Node.js or uv.
#   python lb_fs_mcp.py <root folder> [<root folder> ...]
# Tools: list_dir, read_text, find_files (read-only) and write_text (changes a file: agents only, behind Allow).
import json, os, sys, fnmatch

ROOTS = [os.path.abspath(r) for r in sys.argv[1:] if os.path.isdir(r)]
MAX_READ = 60000


def inside(p):
    p = os.path.abspath(p)
    for r in ROOTS:
        try:
            if os.path.commonpath([p, r]) == r: return True
        except ValueError: pass
    return False


def resolve(path):
    path = str(path or '').strip().strip('"')
    if not path: raise ValueError('give a path')
    if not os.path.isabs(path):
        if not ROOTS: raise ValueError('no project folders are shared')
        path = os.path.join(ROOTS[0], path)
    if not inside(path): raise ValueError('that path is outside the shared project folders')
    return os.path.abspath(path)


def t_list_dir(a):
    p = resolve(a.get('path') or (ROOTS[0] if ROOTS else ''))
    out = []
    for n in sorted(os.listdir(p))[:500]:
        fp = os.path.join(p, n)
        out.append(('[dir]  ' if os.path.isdir(fp) else '[file] ') + n + ('' if os.path.isdir(fp) else '  (%d bytes)' % os.path.getsize(fp)))
    return '\n'.join(out) or '(empty)'


def t_read_text(a):
    p = resolve(a.get('path'))
    with open(p, encoding='utf-8', errors='replace') as f: t = f.read(MAX_READ + 1)
    return t[:MAX_READ] + ('\n...(cut at %d characters)' % MAX_READ if len(t) > MAX_READ else '')


def t_find_files(a):
    pat = str(a.get('pattern') or '*'); hits = []
    for r in ROOTS:
        for b, ds, fs in os.walk(r):
            ds[:] = [d for d in ds if not d.startswith(('.', '_deleted', '_removed')) and d not in ('node_modules', 'Library', 'obj', 'bin', '.pio')]
            for fn in fs:
                if fnmatch.fnmatch(fn.lower(), pat.lower()): hits.append(os.path.join(b, fn))
                if len(hits) >= 200: return '\n'.join(hits) + '\n...(first 200)'
    return '\n'.join(hits) or 'nothing matches'


def t_write_text(a):
    p = resolve(a.get('path'))
    if os.path.exists(p) and not a.get('overwrite'): raise ValueError('the file exists; set overwrite to true to replace it')
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'w', encoding='utf-8') as f: f.write(str(a.get('text') or ''))
    return 'wrote %d characters to %s' % (len(str(a.get('text') or '')), p)


TOOLS = {
    'list_dir': (t_list_dir, 'List one folder inside the shared project folders.', {'path': {'type': 'string', 'description': 'folder path (absolute, or relative to the first project folder)'}}, [], True),
    'read_text': (t_read_text, 'Read a text file inside the shared project folders.', {'path': {'type': 'string', 'description': 'file path'}}, ['path'], True),
    'find_files': (t_find_files, 'Find files by name pattern (e.g. *.cs) in the shared project folders.', {'pattern': {'type': 'string', 'description': 'file name pattern'}}, ['pattern'], True),
    'write_text': (t_write_text, 'Write a text file inside the shared project folders.', {'path': {'type': 'string'}, 'text': {'type': 'string'}, 'overwrite': {'type': 'boolean'}}, ['path', 'text'], False),
}


def reply(mid, result=None, error=None):
    m = {'jsonrpc': '2.0', 'id': mid}
    if error: m['error'] = error
    else: m['result'] = result
    sys.stdout.write(json.dumps(m) + '\n'); sys.stdout.flush()


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line: continue
        try: msg = json.loads(line)
        except ValueError: continue
        mid, meth, p = msg.get('id'), msg.get('method'), msg.get('params') or {}
        if mid is None: continue                                      # a notification
        if meth == 'initialize':
            reply(mid, {'protocolVersion': p.get('protocolVersion') or '2025-06-18', 'capabilities': {'tools': {}},
                        'serverInfo': {'name': 'local-brain-files', 'version': '1.0'}})
        elif meth == 'ping': reply(mid, {})
        elif meth == 'tools/list':
            reply(mid, {'tools': [{'name': n, 'description': d, 'inputSchema': {'type': 'object', 'properties': pr, 'required': rq},
                                   'annotations': {'readOnlyHint': ro}} for n, (fn, d, pr, rq, ro) in TOOLS.items()]})
        elif meth == 'tools/call':
            t = TOOLS.get(p.get('name'))
            if not t: reply(mid, error={'code': -32602, 'message': 'no such tool'}); continue
            try: reply(mid, {'content': [{'type': 'text', 'text': t[0](p.get('arguments') or {})}], 'isError': False})
            except Exception as e: reply(mid, {'content': [{'type': 'text', 'text': str(e)}], 'isError': True})
        else: reply(mid, error={'code': -32601, 'message': 'method not found'})


if __name__ == '__main__':
    main()
