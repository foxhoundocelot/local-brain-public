# fake_claude.py - a stand-in for "claude -p --output-format stream-json" in t_room_tools.py. It starts the permission server
# named in --mcp-config (the real Tools\room_perm_mcp.py), asks for "npm run build" through it, and prints stream-json lines.
import json, os, subprocess, sys
a = sys.argv[1:]
cfg = json.load(open(a[a.index('--mcp-config') + 1], encoding='utf-8'))
resume = a[a.index('--resume') + 1] if '--resume' in a else ''
prompt = sys.stdin.read()
log = os.environ.get('FAKE_CLAUDE_LOG')
if log:
    with open(log, 'a', encoding='utf-8') as f: f.write(json.dumps({'resume': resume, 'cwd': os.getcwd(), 'prompt_len': len(prompt),
                                                                    'tool': a[a.index('--permission-prompt-tool') + 1], 'sys': 'TOOLS ARE ON' in a[a.index('--append-system-prompt') + 1]}) + '\n')
srv = cfg['mcpServers']['lbperm']
p = subprocess.Popen([srv['command']] + srv['args'], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=dict(os.environ, **srv['env']))
def rpc(i, meth, params):
    p.stdin.write(json.dumps({'jsonrpc': '2.0', 'id': i, 'method': meth, 'params': params}) + '\n'); p.stdin.flush()
    return json.loads(p.stdout.readline())
rpc(1, 'initialize', {'protocolVersion': '2024-11-05'})
print(json.dumps({'type': 'assistant', 'message': {'content': [{'type': 'tool_use', 'name': 'Bash', 'input': {'command': 'npm run build'}}]}}), flush=True)
r = rpc(2, 'tools/call', {'name': 'ask', 'arguments': {'tool_name': 'Bash', 'input': {'command': 'npm run build'}, 'tool_use_id': 'x'}})
res = json.loads(r['result']['content'][0]['text'])
p.stdin.close(); p.wait()
text = 'Built it.' if res['behavior'] == 'allow' else 'Not allowed: ' + res.get('message', '')
print(json.dumps({'type': 'result', 'subtype': 'success', 'is_error': False, 'result': text, 'session_id': 'cs-1', 'usage': {'input_tokens': 10, 'output_tokens': 5}}), flush=True)
