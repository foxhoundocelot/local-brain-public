# Tests for Local-Brain Code (vscode-coder chat, Dec 1 2026): the context-memory estimate in 10_hardware_services.py and the
# pin-library MCP server Tools\LocalBrain-Code\pins_mcp.py. Run: python Tools\tests\lb-code\t_lb_code.py
import json, math, os, re, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
MODELS = r'C:\LocalAI\models'
ok = fail = 0
def check(name, cond, info=''):
    global ok, fail
    if cond: ok += 1; print('ok  ', name)
    else: fail += 1; print('FAIL', name, info)

src = open(os.path.join(REPO, 'Panel', 'parts', '10_hardware_services.py'), encoding='utf-8').read()
g = {'os': os, 'math': math, 'J': os.path.join}
for name in ('gguf_info', 'kv_gb_per_16k', 'fit_args'):
    exec(re.search(r'^def %s\(.*?(?=^\S)' % name, src, re.S | re.M).group(0), g)
m = re.search(r'^CTX_CHOICES = (\(.*?\))', src, re.M); choices = eval(m.group(1))
check('262k is a context choice', 262144 in choices and 131072 in choices)
check('no header info -> old 1.5 GB per 16k', g['kv_gb_per_16k']({'layers': None}) == 1.5)
check('Qwen3-30B-like header -> 1.5 GB per 16k', abs(g['kv_gb_per_16k']({'layers': 48, 'kv_heads': 4, 'k_len': 128, 'v_len': 128}) - 1.5) < 0.01)
hyb = {'layers': 40, 'kv_heads': 2, 'k_len': 256, 'v_len': 256, 'attn_every': 4}
check('hybrid (every 4th layer) -> ~0.31 GB per 16k', abs(g['kv_gb_per_16k'](hyb) - 0.3125) < 0.01)
new = os.path.join(MODELS, 'Qwen3.6-35B-A3B-UD-Q4_K_M.gguf')
if os.path.isfile(new):
    i = g['gguf_info'](new)
    check('Qwen3.6 header read', i.get('kv_heads') == 2 and i.get('attn_every') == 4, i)
    a16, a131, a262 = (int(g['fit_args'](new, 12, c)[1]) for c in (16384, 131072, 262144))
    check('16k unchanged (26 expert layers in RAM)', a16 == 26, a16)
    check('131k keeps experts on the card (< 40)', a131 < 40, a131)
    check('262k fits with fewer experts on the card', a131 <= a262 <= 40, a262)
old = [f for f in os.listdir(MODELS) if 'Qwen3-30B' in f] if os.path.isdir(MODELS) else []
if old: check('old Qwen3-30B estimate unchanged', g['kv_gb_per_16k'](g['gguf_info'](os.path.join(MODELS, old[0]))) == 1.5)

mcp = os.path.join(REPO, 'Tools', 'LocalBrain-Code', 'pins_mcp.py')
msgs = [{'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {'protocolVersion': '2025-06-18'}},
        {'jsonrpc': '2.0', 'method': 'notifications/initialized'},
        {'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list'},
        {'jsonrpc': '2.0', 'id': 3, 'method': 'tools/call', 'params': {'name': 'pin_search', 'arguments': {'query': 'ESP32-S3-DevKitC-1 default SDA SCL'}}},
        {'jsonrpc': '2.0', 'id': 4, 'method': 'tools/call', 'params': {'name': 'pin_page', 'arguments': {'page': '..\..\..\Panel\panel-config.json'}}},
        {'jsonrpc': '2.0', 'id': 5, 'method': 'tools/call', 'params': {'name': 'pin_page', 'arguments': {'page': 'Drivers\Driver - ssd1306.md'}}}]
r = subprocess.run([sys.executable, '-I', mcp], input='\n'.join(json.dumps(x) for x in msgs) + '\n', capture_output=True, text=True, timeout=120)
out = {d['id']: d for d in (json.loads(l) for l in r.stdout.splitlines() if l.strip())}
check('mcp answers initialize', out.get(1, {}).get('result', {}).get('serverInfo', {}).get('name') == 'localbrain-pins')
check('mcp lists 2 tools', [t['name'] for t in out.get(2, {}).get('result', {}).get('tools', [])] == ['pin_search', 'pin_page'])
t3 = out.get(3, {}).get('result', {}).get('content', [{}])[0].get('text', '')
check('DevKitC search puts the ESP32S3 Dev Module page first', t3.startswith('- page: Arduino-ESP32') and '(esp32s3).md' in t3.splitlines()[0], t3[:200])
t4 = out.get(4, {}).get('result', {}).get('content', [{}])[0].get('text', '')
check('pin_page refuses paths outside the library', t4.startswith('No such page'), t4[:100])
t5 = out.get(5, {}).get('result', {}).get('content', [{}])[0].get('text', '')
check('pin_page reads a page (SSD1306 0x3c)', '0x3c' in t5.lower() and 'Name words:' not in t5)
print('\n%d ok, %d failed' % (ok, fail)); sys.exit(1 if fail else 0)
