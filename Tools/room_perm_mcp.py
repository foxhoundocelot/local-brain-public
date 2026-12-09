# room_perm_mcp.py - the Board Room's "may I?" door for the claude command (Dec 4 2026).
# The panel starts a Claude-plan seat with  --permission-prompt-tool mcp__lbperm__ask  and this tiny MCP server (stdio). Every time
# Claude wants to do something that needs permission, it calls "ask"; this server hands the question to Local-Brain
# (POST /api/x/room_perm on this PC, with the run's token) and waits until the owner clicks Allow once / Allow for this session / Deny
# in the Board Room. No answer, panel gone or any error = "no".
# Env (set by the panel): LB_PANEL, LB_ROOM_TOKEN, LB_ROOM, LB_SEAT, LB_RUN, LB_ASK_WAIT (seconds).
import json, os, sys, urllib.request

PANEL = os.environ.get('LB_PANEL', 'http://127.0.0.1:8190').rstrip('/')
WAIT = int(os.environ.get('LB_ASK_WAIT') or 1800) + 60


def out(o):
    sys.stdout.write(json.dumps(o) + '\n'); sys.stdout.flush()


def ask(args):
    body = {'token': os.environ.get('LB_ROOM_TOKEN', ''), 'room': os.environ.get('LB_ROOM', ''), 'seat': os.environ.get('LB_SEAT', ''),
            'run': os.environ.get('LB_RUN', ''), 'tool_name': args.get('tool_name'), 'input': args.get('input') or {}}
    try:
        req = urllib.request.Request(PANEL + '/api/x/room_perm', data=json.dumps(body).encode('utf-8'), headers={'Content-Type': 'application/json'})
        with urllib.request.urlopen(req, timeout=WAIT) as r: res = json.loads(r.read().decode('utf-8'))
    except Exception as e:
        res = {'behavior': 'deny', 'message': 'Local-Brain did not answer the permission question (%s).' % str(e)[:150]}
    if res.get('behavior') == 'allow': res = {'behavior': 'allow', 'updatedInput': args.get('input') or {}}
    else: res = {'behavior': 'deny', 'message': str(res.get('message') or 'The owner said no.')}
    return res


TOOL = {'name': 'ask', 'description': 'Asks the owner in the Board Room whether a tool may run.',
        'inputSchema': {'type': 'object', 'properties': {'tool_name': {'type': 'string'}, 'input': {'type': 'object'}, 'tool_use_id': {'type': 'string'}}}}

for line in sys.stdin:
    try: m = json.loads(line)
    except ValueError: continue
    mid, meth = m.get('id'), m.get('method')
    if meth == 'initialize':
        out({'jsonrpc': '2.0', 'id': mid, 'result': {'protocolVersion': (m.get('params') or {}).get('protocolVersion', '2024-11-05'),
             'capabilities': {'tools': {}}, 'serverInfo': {'name': 'lbperm', 'version': '1.0'}}})
    elif meth == 'tools/list':
        out({'jsonrpc': '2.0', 'id': mid, 'result': {'tools': [TOOL]}})
    elif meth == 'tools/call':
        res = ask((m.get('params') or {}).get('arguments') or {})
        out({'jsonrpc': '2.0', 'id': mid, 'result': {'content': [{'type': 'text', 'text': json.dumps(res)}]}})
    elif mid is not None:
        out({'jsonrpc': '2.0', 'id': mid, 'result': {}})
