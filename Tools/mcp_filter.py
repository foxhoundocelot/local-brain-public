# mcp_filter.py - sits between the chat AI and another MCP server and hides tools it must not use.
#   python mcp_filter.py --deny PowerShell,FileSystem,Registry,Process --log C:\LocalAI\Logs\windows-mcp-tools.txt -- windows-mcp.exe serve
# Hidden tools are removed from the tool list, and any call to them is refused here, so they never reach the server.
# Names are matched without caring about case, "-Tool" endings or spaces ("Powershell-Tool" = "PowerShell").
import json, os, subprocess, sys, threading, time

def norm(n): return ''.join(ch for ch in str(n).lower() if ch.isalnum()).removesuffix('tool')

args = sys.argv[1:]
cut = args.index('--') if '--' in args else len(args)
opts, cmd = args[:cut], args[cut + 1:]
deny, log, calllog, sname = set(), None, None, 'mcp'
pending = {}
for i, a in enumerate(opts):
    if a == '--calllog' and i + 1 < len(opts): calllog = opts[i + 1]
    if a == '--name' and i + 1 < len(opts): sname = opts[i + 1]
    if a == '--deny' and i + 1 < len(opts): deny = {norm(x) for x in opts[i + 1].split(',') if x.strip()}
    if a == '--log' and i + 1 < len(opts): log = opts[i + 1]
if not cmd: sys.stderr.write('mcp_filter: no server command given\n'); sys.exit(2)

if log:
    try:
        with open(log + '.start', 'w', encoding='utf-8') as f: f.write('started %s\n%r\n' % (time.strftime('%H:%M:%S'), cmd))
    except Exception as e:
        try:
            with open(os.path.join(os.environ.get('TEMP', '.'), 'mcp_filter_error.txt'), 'a', encoding='utf-8') as f: f.write('start %s %r\n' % (log, e))
        except Exception: pass
child = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=sys.stderr, bufsize=0)
out_lock = threading.Lock(); list_ids = set()

def emit(obj_or_line):
    line = obj_or_line if isinstance(obj_or_line, bytes) else (json.dumps(obj_or_line) + '\n').encode()
    with out_lock: sys.stdout.buffer.write(line); sys.stdout.buffer.flush()

def log_call(tool, args, ok, text, secs):
    if not calllog: return
    try:
        rec = {'at': time.strftime('%Y-%m-%d %H:%M:%S'), 'server': sname, 'tool': tool, 'args': json.dumps(args)[:300], 'ok': ok, 'result': str(text)[:300], 'secs': round(secs, 1)}
        with open(calllog, 'a', encoding='utf-8') as f: f.write(json.dumps(rec) + '\n')
    except Exception: pass

def result_text(res):
    try: return ' '.join(c.get('text', '[%s]' % c.get('type')) for c in res.get('content', []))
    except Exception: return ''

def from_server():
    for raw in iter(child.stdout.readline, b''):
        try: m = json.loads(raw)
        except ValueError: emit(raw); continue
        if isinstance(m, dict) and m.get('id') in pending:
            tool, args, t0 = pending.pop(m['id']); r = m.get('result') or {}
            log_call(tool, args, 'error' not in m and not r.get('isError'), result_text(r) if r else json.dumps(m.get('error'))[:300], time.time() - t0)
        if isinstance(m, dict) and m.get('id') in list_ids and isinstance(m.get('result'), dict) and 'tools' in m['result']:
            list_ids.discard(m['id'])
            tools = m['result']['tools']; kept = [t for t in tools if norm(t.get('name')) not in deny]
            m['result']['tools'] = kept
            if log:
                try:
                    with open(log, 'w', encoding='utf-8') as f:
                        f.write('%s\nshown to the chat AI (%d):\n  %s\nhidden (%d):\n  %s\n' % (time.strftime('%Y-%m-%d %H:%M:%S'), len(kept),
                                '\n  '.join(t.get('name', '?') for t in kept), len(tools) - len(kept),
                                '\n  '.join(t.get('name', '?') for t in tools if t not in kept)))
                except Exception as e:
                    try:
                        with open(os.path.join(os.environ.get('TEMP', '.'), 'mcp_filter_error.txt'), 'a', encoding='utf-8') as f: f.write('%s %r\n' % (log, e))
                    except Exception: pass
            emit(m)
        else: emit(raw)
    os._exit(0)

threading.Thread(target=from_server, daemon=True).start()
for raw in iter(sys.stdin.buffer.readline, b''):
    try: m = json.loads(raw)
    except ValueError: child.stdin.write(raw); child.stdin.flush(); continue
    if isinstance(m, dict) and m.get('method') == 'tools/list' and 'id' in m: list_ids.add(m['id'])
    if isinstance(m, dict) and m.get('method') == 'tools/call' and norm((m.get('params') or {}).get('name')) in deny:
        emit({'jsonrpc': '2.0', 'id': m.get('id'), 'result': {'content': [{'type': 'text', 'text': 'That tool is switched off on this PC.'}], 'isError': True}})
        log_call((m.get('params') or {}).get('name'), (m.get('params') or {}).get('arguments'), False, 'refused: switched off', 0)
        continue
    if isinstance(m, dict) and m.get('method') == 'tools/call' and 'id' in m:
        pending[m['id']] = ((m.get('params') or {}).get('name'), (m.get('params') or {}).get('arguments'), time.time())
    child.stdin.write(raw); child.stdin.flush()
child.stdin.close(); child.wait()
