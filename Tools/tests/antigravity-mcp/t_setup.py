# t_setup.py - Setup-Antigravity-MCP: BOM file is fixed, other servers kept, local-brain added/removed,
# and the server answers an MCP handshake the way Antigravity starts it.
import json, os, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); TOOLS = os.path.dirname(os.path.dirname(HERE))
SETUP = os.path.join(TOOLS, 'setup_antigravity_mcp.py')
d = tempfile.mkdtemp(); cfg = os.path.join(d, 'mcp_config.json')
open(cfg, 'wb').write(b'\xef\xbb\xbf' + json.dumps({'mcpServers': {'blender': {'command': 'uvx', 'args': ['blender-mcp']}}}).encode())
env = dict(os.environ, AG_MCP_CONFIG=cfg)
run = lambda *a: subprocess.run([sys.executable, SETUP, *a], env=env, capture_output=True, text=True)
r = run(); assert r.returncode == 0, r.stdout + r.stderr
raw = open(cfg, 'rb').read(); assert not raw.startswith(b'\xef\xbb\xbf'), 'BOM still there'
s = json.loads(raw)['mcpServers']; assert set(s) == {'blender', 'local-brain'}, s
assert s['local-brain']['args'][0].endswith('localbrain_mcp.py')
assert any(f.startswith('mcp_config.json.bak-') for f in os.listdir(d)), 'no backup'
r = run(); assert set(json.load(open(cfg))['mcpServers']) == {'blender', 'local-brain'}   # run twice = same
r = run('--remove'); assert set(json.load(open(cfg))['mcpServers']) == {'blender'}
print('config: ok')
# handshake: start the server exactly like the entry says, ask for its tools
e = s['local-brain']; msgs = [{'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {'protocolVersion': '2024-11-05', 'capabilities': {}, 'clientInfo': {'name': 'antigravity-test', 'version': '0'}}},
     {'jsonrpc': '2.0', 'method': 'notifications/initialized'}, {'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list'}]
p = subprocess.run([e['command']] + e['args'], input=''.join(json.dumps(m) + '\n' for m in msgs), capture_output=True, text=True,
                   env=dict(os.environ, **e['env']), timeout=30)
out = [json.loads(l) for l in p.stdout.splitlines() if l.strip()]
names = [t['name'] for o in out if o.get('id') == 2 for t in o['result']['tools']]
assert 'cluster_status' in names and 'glia_submit' in names, names
print('handshake: ok, %d tools' % len(names))
