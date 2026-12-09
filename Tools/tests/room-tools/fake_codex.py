# fake_codex.py - a stand-in for "codex app-server" in t_room_tools.py: asks to run "npm test", writes ran.txt when accepted.
import json, os, sys
LOG = sys.argv[1]
def log(*a):
    with open(LOG, 'a', encoding='utf-8') as f: f.write(' '.join(str(x) for x in a) + '\n')
def out(o): sys.stdout.write(json.dumps(o) + '\n'); sys.stdout.flush()
def note(m, p): out({'jsonrpc': '2.0', 'method': m, 'params': p})
n = 0
for line in sys.stdin:
    m = json.loads(line); meth = m.get('method'); mid = m.get('id'); prm = m.get('params') or {}
    if meth == 'initialize': out({'jsonrpc': '2.0', 'id': mid, 'result': {'userAgent': 'fake'}})
    elif meth == 'initialized': pass
    elif meth == 'thread/start':
        n += 1; log('start', prm.get('model'), prm.get('approvalPolicy'), prm.get('sandbox'), 'TOOLS ARE ON' in (prm.get('developerInstructions') or ''))
        out({'jsonrpc': '2.0', 'id': mid, 'result': {'thread': {'id': 'th-%d' % n}}})
    elif meth == 'thread/resume':
        log('resume', prm.get('threadId')); out({'jsonrpc': '2.0', 'id': mid, 'result': {'thread': {'id': prm['threadId']}}})
    elif meth == 'turn/start':
        tid = prm['threadId']; text = prm['input'][0]['text']; log('turn', tid, len(text))
        out({'jsonrpc': '2.0', 'id': mid, 'result': {'turn': {'id': 'tu1', 'items': [], 'status': 'inProgress'}}})
        if 'fail please' in text:
            note('turn/completed', {'threadId': tid, 'turn': {'id': 'tu1', 'items': [], 'status': 'failed', 'error': {'message': "The 'gpt-x' model is not supported"}}}); continue
        note('item/started', {'threadId': tid, 'turnId': 'tu1', 'startedAtMs': 0, 'item': {'type': 'commandExecution', 'id': 'i1', 'command': 'npm test', 'cwd': os.getcwd()}})
        if prm.get('approvalPolicy') != 'never':
            pass
        out({'jsonrpc': '2.0', 'id': 700, 'method': 'item/commandExecution/requestApproval', 'params': {'itemId': 'i1', 'threadId': tid, 'turnId': 'tu1', 'startedAtMs': 0, 'command': 'npm test', 'cwd': os.getcwd()}})
        ans = json.loads(sys.stdin.readline()); dec = (ans.get('result') or {}).get('decision'); log('decision', dec)
        if dec == 'accept': open(os.path.join(os.getcwd(), 'ran.txt'), 'a').write('ran\n')
        for d in ('Tests ', 'ran.' if dec == 'accept' else 'were refused.'):
            note('item/agentMessage/delta', {'threadId': tid, 'turnId': 'tu1', 'itemId': 'm1', 'delta': d})
        note('thread/tokenUsage/updated', {'threadId': tid, 'turnId': 'tu1', 'tokenUsage': {'total': {'totalTokens': 77}}})
        note('turn/completed', {'threadId': tid, 'turn': {'id': 'tu1', 'items': [], 'status': 'completed'}})
    elif mid is not None: out({'jsonrpc': '2.0', 'id': mid, 'result': {}})
