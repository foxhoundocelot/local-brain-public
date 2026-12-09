# fake_acp.py - a stand-in ACP agent for t_room_tools.py: asks to run "git status", writes ran.txt when allowed.
import json, os, sys, time
LOG = sys.argv[1]
def log(*a):
    with open(LOG, 'a', encoding='utf-8') as f: f.write(' '.join(str(x) for x in a) + '\n')
def out(o): sys.stdout.write(json.dumps(o) + '\n'); sys.stdout.flush()
def upd(sid, u): out({'jsonrpc': '2.0', 'method': 'session/update', 'params': {'sessionId': sid, 'update': u}})
n = 0
for line in sys.stdin:
    m = json.loads(line); meth = m.get('method'); mid = m.get('id')
    if meth == 'initialize': out({'jsonrpc': '2.0', 'id': mid, 'result': {'protocolVersion': 1, 'agentCapabilities': {'loadSession': True}}})
    elif meth == 'session/new':
        n += 1; log('new', m['params']['cwd']); out({'jsonrpc': '2.0', 'id': mid, 'result': {'sessionId': 'fake-%d' % n}})
    elif meth == 'session/load':
        sid = m['params']['sessionId']; log('load', sid)
        upd(sid, {'sessionUpdate': 'agent_message_chunk', 'content': {'type': 'text', 'text': 'OLD TALK '}})
        out({'jsonrpc': '2.0', 'id': mid, 'result': {}})
    elif meth == 'session/set_model': log('model', m['params']['modelId']); out({'jsonrpc': '2.0', 'id': mid, 'result': {}})
    elif meth == 'session/prompt':
        sid = m['params']['sessionId']; text = m['params']['prompt'][0]['text']
        log('prompt', sid, 'TOOLS ARE ON' in text, len(text))
        if 'slow please' in text: time.sleep(60)
        upd(sid, {'sessionUpdate': 'tool_call', 'toolCallId': 't1', 'title': 'git status', 'kind': 'execute', 'rawInput': {'CommandLine': 'git status'}})
        out({'jsonrpc': '2.0', 'id': 900 + n, 'method': 'session/request_permission', 'params': {'sessionId': sid,
             'toolCall': {'toolCallId': 't1', 'name': 'run_command', 'title': 'git status', 'kind': 'execute', 'rawInput': {'CommandLine': 'git status'}},
             'options': [{'optionId': 'yes', 'name': 'Allow', 'kind': 'allow_once'}, {'optionId': 'no', 'name': 'Deny', 'kind': 'reject_once'}]}})
        ans = json.loads(sys.stdin.readline())
        pick = ((ans.get('result') or {}).get('outcome') or {}).get('optionId')
        log('perm', pick)
        if pick == 'yes': open(os.path.join(os.getcwd(), 'ran.txt'), 'a').write('ran\n')
        upd(sid, {'sessionUpdate': 'agent_message_chunk', 'content': {'type': 'text', 'text': 'I ran it.' if pick == 'yes' else 'I was told no.'}})
        out({'jsonrpc': '2.0', 'id': mid, 'result': {'stopReason': 'end_turn', 'usage': {'totalTokens': 42}}})
    elif mid is not None: out({'jsonrpc': '2.0', 'id': mid, 'result': {}})
