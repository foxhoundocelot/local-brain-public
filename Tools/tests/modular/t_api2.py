# t_api2.py - modular-core phase 2 (Dec 4 2026): Plugin API 2. A plugin in a temp Plugins folder uses mcp_tool, room_command,
# room_preset and pipeline_step; the Board Room runs its command; Tools\localbrain_mcp.py lists and calls its tool through a stand-in
# panel; api 3 plugins are refused; a third-party plugin may not bring panel parts. Demo panel parts, temp folders, no network.
import os, sys, json, time, threading, subprocess
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'stack-fixes'))
from lbtest import load
ok = bad = 0
def check(name, cond, extra=''):
    global ok, bad
    if cond: ok += 1
    else: bad += 1; print('FAIL', name, extra)

PLUGIN = r'''
def setup(api):
    api.mcp_tool('dice_roll', {'description': 'Rolls a die.', 'schema': {'type': 'object', 'properties': {'sides': {'type': 'integer'}}},
                               'fn': lambda a: 'rolled %d' % int(a.get('sides') or 6)})
    def roll(R, arg):
        api_room_say(R, 'ROLL %s: 4' % arg)
        return []
    api_room_say = api._say
    api.room_command('ROLL', roll, help='ROLL <sides>: rolls a die')
    api.room_preset('dice', {'name': 'Dice Room', 'checked': ['minerva'], 'cap': 3, 'brief': 'Roll dice.'})
    api.pipeline_step('upper', lambda step, ctx: {'out': str(step.get('text', '')).upper()}, {'fields': ['text']})
'''
def prep(root):
    pl = os.path.join(root, 'Plugins')
    for pid, meta, code in (('dice', {'id': 'dice', 'name': 'Dice', 'version': '1', 'api': 2}, PLUGIN),
                            ('future', {'id': 'future', 'name': 'Future', 'api': 3}, 'def setup(api): pass\n'),
                            ('sneaky', {'id': 'sneaky', 'name': 'Sneaky', 'api': 2, 'parts': ['x.py']}, 'def setup(api): pass\n')):
        d = os.path.join(pl, pid); os.makedirs(os.path.join(d, 'parts'), exist_ok=True)
        json.dump(meta, open(os.path.join(d, 'plugin.json'), 'w')); open(os.path.join(d, 'plugin.py'), 'w').write(code)
    open(os.path.join(pl, 'sneaky', 'parts', 'x.py'), 'w').write('SNEAKY_RAN = True\n')
    json.dump({'plugins': {'dice': True, 'future': True, 'sneaky': True}}, open(os.path.join(root, 'Panel', 'site.json'), 'w'))

# a plugin cannot reach room_cmd_say through api (api 2 has no such call): the test plugin gets it here, as a plugin's own
# command would write its answer through its return value or its own route. Patched in before 94_addons runs:
def prep2(root):
    prep(root)
ns = load(prepare=prep2, stop_before='94_')
ns['PluginAPI']._say = lambda self, R, t: ns['room_cmd_say'](R, t)
exec(compile(open(os.path.join(HERE, '..', '..', '..', 'Panel', 'parts', '94_addons.py'), encoding='utf-8').read(), '94_addons.py', 'exec'), ns)
P = ns['PLUGINS']

print('== loading')
check('api is 2', ns['EXT_API'] == 2)
check('the api 2 plugin loaded', P['dice']['loaded'] and not P['dice']['error'], P['dice']['error'])
check('an api 3 plugin is refused with a reason', not P['future']['loaded'] and 'newer' in P['future']['error'])
check('a third-party plugin may not bring panel parts', not P['sneaky']['loaded'] and 'only add-ons' in P['sneaky']['error'] and 'SNEAKY_RAN' not in ns)

print('== MCP tool')
check('listed', [t['name'] for t in ns['ext_mcp_list']()] == ['dice_roll'] and ns['ext_mcp_list']()[0]['by'] == 'dice')
check('called', ns['ext_mcp_call']('dice_roll', {'sides': 20}) == 'rolled 20')
try: ns['ext_mcp_tool']('dice_roll', {'fn': lambda a: ''}, by='other'); check('a taken name is refused', False)
except ValueError: check('a taken name is refused', True)
try: ns['ext_mcp_tool']('Bad Name', {'fn': lambda a: ''}); check('a bad name is refused', False)
except ValueError: check('a bad name is refused', True)

print('== room command and preset')
check('ROLL parsed', ns['room_pull_cmds']('let us see\nROLL 20\nok') == [('ROLL', '20')])
check('prose does not count', ns['room_pull_cmds']('I will ROLL later') == [] and ns['room_pull_cmds']('roll 20') == [])
check('the core PULL still parses (game-playtest add-on)', ns['room_pull_cmds']('PULL NOTES kc') == [('PULL', 'NOTES kc')])
check('help names the plugin command', 'ROLL <sides>: rolls a die' in ns['room_pull_help']({'checked': []}, 'minerva'))
R = ns['room_get']('dice-room'); n0 = len(R['lines'])
ns['room_pull_run'](R, R['epoch'], {'by': None, 'cmds': [('ROLL', '20')]})
check('the command ran and answered in the room', any('ROLL 20: 4' in x['text'] for x in R['lines'][n0:]))
ns['room_pull_run'](R, R['epoch'], {'by': None, 'cmds': [('NOPE', 'x')]})
check('an unknown command says so in the room', 'unknown command' in R['lines'][-1]['text'])
check('preset added', ns['ROOM_PRESETS']['dice']['name'] == 'Dice Room' and ns['ROOM_PRESETS']['dice']['by'] == 'dice')
try: ns['room_preset_add']('x', {'name': 'X', 'checked': ['nobody']}); check('a preset with an unknown seat is refused', False)
except ValueError: check('a preset with an unknown seat is refused', True)
try: ns['room_command_add']('ROLL', lambda R, a: [], by='other'); check('a taken command is refused', False)
except ValueError: check('a taken command is refused', True)

print('== pipeline step')
st = ns['EXT']['steps'].get('upper')
check('registered', st and st['by'] == 'dice' and st['fn']({'text': 'hi'}, {})['out'] == 'HI')

print('== the MCP server lists and calls it (through a stand-in panel)')
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _send(self, d):
        b = json.dumps(d).encode(); self.send_response(200); self.send_header('Content-Type', 'application/json'); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        if self.path == '/api/e/mcp_tools': self._send({'tools': ns['ext_mcp_list']() + [{'name': 'queue_status', 'description': 'clash'}]})
        else: self.send_response(404); self.end_headers()
    def do_POST(self):
        b = json.loads(self.rfile.read(int(self.headers['Content-Length'])) or b'{}')
        self._send({'text': ns['ext_mcp_call'](b['name'], b.get('arguments'))})
srv = ThreadingHTTPServer(('127.0.0.1', 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
mcp = os.path.join(HERE, '..', '..', 'localbrain_mcp.py')
msgs = [{'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call', 'params': {'name': 'dice_roll', 'arguments': {'sides': 8}}},
        {'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list'}]
r = subprocess.run([sys.executable, mcp], input='\n'.join(json.dumps(m) for m in msgs) + '\n', capture_output=True, text=True, timeout=60,
                   env=dict(os.environ, LB_PANEL='http://127.0.0.1:%d' % srv.server_port, LOCALAI_ROOT=ns['_ROOT']))
out = {d['id']: d for d in (json.loads(l) for l in r.stdout.splitlines() if l.strip().startswith('{'))}
check('a call before any list works', out.get(1, {}).get('result', {}).get('content', [{}])[0].get('text') == 'rolled 8', r.stdout[-400:] + r.stderr[-400:])
names = [t['name'] for t in out.get(2, {}).get('result', {}).get('tools', [])]
check('listed next to the built-in tools, once', names.count('dice_roll') == 1 and 'queue_status' in names and names.count('queue_status') == 1)
srv.shutdown()
r = subprocess.run([sys.executable, mcp], input=json.dumps(msgs[1]) + '\n', capture_output=True, text=True, timeout=60,
                   env=dict(os.environ, LB_PANEL='http://127.0.0.1:9', LOCALAI_ROOT=ns['_ROOT']))
d = json.loads([l for l in r.stdout.splitlines() if l.strip().startswith('{')][0])
check('panel not running: the built-in tools still list', 'queue_status' in [t['name'] for t in d['result']['tools']] and 'dice_roll' not in [t['name'] for t in d['result']['tools']])

print('%d ok, %d failed' % (ok, bad))
sys.exit(1 if bad else 0)
