# t_vision_pc.py - Dec 8: the vision checker moved off the hub's small card (GTX 1660) to the vision PC (LM Studio on the MSI Thin).
# Pulls the vision functions out of Panel\parts\10_hardware_services.py and runs them with stubs:
#   - the small card is refused (vision_cmd, vision_local_role, card_blocked), also when vision_card says 'small' / '1660'
#   - a one-card PC is not blocked (small = chat = pictures)
#   - vision_ask goes to the vision PC first; vision PC off -> plain error, no local load when vision_card is 'off'
#   - a chat holding <pc>:lmstudio makes it wait (plain error), never pushes in
#   - --live: one real question to the vision PC (default THIN-LAPTOP:1234, qwen/qwen3-vl-8b)
# python t_vision_pc.py [--live] [--pc NAME] [--url http://host:1234/v1/chat/completions]
import ast, base64, json, os, re, sys, tempfile, time, urllib.request, urllib.error
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
PART = os.path.join(HERE, '..', '..', '..', 'Panel', 'parts', '10_hardware_services.py')
WANT = {'vision_local_role', 'vision_available', 'vision_files', 'vision_pc_res', 'vision_pc_node',
        '_vision_img', 'vision_pc_ask', 'vision_ask', 'vision_cmd', 'gpu_1660', 'vision_free_mb', 'vision_need_mb'}
src = open(PART, encoding='utf-8').read(); tree = ast.parse(src)
funcs = [ast.get_source_segment(src, n) for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in WANT]
arg = lambda k, d: sys.argv[sys.argv.index(k) + 1] if k in sys.argv else d
PC = arg('--pc', 'THIN-LAPTOP'); URL = arg('--url', 'http://%s:1234/v1/chat/completions' % PC)
ok = bad = 0
def check(name, cond, more=''):
    global ok, bad
    ok, bad = (ok + 1, bad) if cond else (ok, bad + 1)
    print(('  ok   ' if cond else '  FAIL ') + name + ('' if cond else '  ' + str(more)))
def env(roles, cfg, nodes=None, holder=None, blocked=('1660',)):
    import threading
    g = {'re': re, 'os': os, 'json': json, 'time': time, 'base64': base64, 'urllib': urllib, 'J': os.path.join, 'ROOT': ROOT,
         'CFG': dict(cfg), 'DEMO': False, 'ROLE_OF_TOKEN': {'P40': 'pictures', 'M40': 'chat', '1660': 'small'},
         'VISION': {'state': 'off', 'note': '', 'hold': False, 'dev': None, 'checks': 0, 'last': '', 'pc_busy': 0, 'pc_error': '', 'pc_last_ok': 0.0},
         'VISION_DIR': tempfile.mkdtemp(), 'VISION_PACK': [{'name': 'm.gguf'}, {'name': 'mm.gguf'}], 'VISION_PORT': 8081, 'VISION_PC_SIDE': 2048,
         'LLAMA_DIR': tempfile.mkdtemp(), 'NODE_LOCK': threading.Lock(), 'NODES': nodes or {}, 'NODE_BUSY': {}, 'NODE_GIVEN': {},
         'node_online': lambda live: True, 'node_chat_role': lambda live: live.get('role'), 'node_probe': lambda nid, role: None,
         'node_url': lambda nid, role: URL, 'NODE_OPENER': urllib.request.build_opener(urllib.request.ProxyHandler({})),
         'node_done': lambda *a, **k: None, 'node_conn_failed': lambda e: isinstance(e, urllib.error.URLError), 'node_unreach': lambda *a: None,
         'clean_err': lambda e: str(e)[:200], 'role_label': lambda r: {'pictures': 'P40', 'chat': 'M40', 'small': 'GTX 1660 SUPER'}.get(r, str(r)),
         'inside': lambda p, r: os.path.abspath(p).lower().startswith(os.path.abspath(r).lower()),
         'usage_add': lambda *a: None, 'svc_running': lambda n: False, 'PROCS': {}, 'swap_why': lambda *a: None,
         'svc_start': lambda n: (_ for _ in ()).throw(AssertionError('svc_start must not be called')), 'gpu_role': lambda r: None,
         'http_json': lambda *a, **k: (_ for _ in ()).throw(AssertionError('no local server call expected')),
         'llama_devices': lambda exe: {'CUDA0': 'Tesla P40', 'CUDA1': 'NVIDIA GeForce GTX 1660 SUPER', 'CUDA2': 'Tesla M40'},
         'cb_pc': lambda pc: 'thin' if pc.upper() == 'THIN-LAPTOP' else pc.lower(), 'cb_chat_holder': lambda res: holder if holder and holder['res'] == res else None}
    g['_role_entry'] = lambda r: roles.get(r)
    g['blocked_tokens'] = lambda: list(blocked)
    g['card_blocked'] = lambda name, toks=None: any(t in str(name or '').lower() for t in blocked)
    g['cuda_env'] = lambda env=None, want=None: {}
    def card_is(name, role):
        e = roles.get(g['ROLE_OF_TOKEN'].get(role, role))
        return bool(e) and e['name'].split()[-1].lower() in str(name).lower()
    g['card_is'] = card_is

    for f in funcs: exec(f, g)
    return g
DELL = {'pictures': {'name': 'Tesla P40', 'index': 1}, 'chat': {'name': 'Tesla M40', 'index': 2}, 'small': {'name': 'GTX 1660', 'index': 0}}
ONE = {r: {'name': 'RTX 3060', 'index': 0} for r in ('pictures', 'chat', 'small')}
print('blocked card (no-1660 branch: card_blocked / Block-1660.bat)')
g = env(DELL, {'vision_card': 'small'})
check("vision_card 'small' on a blocked 1660 gives no local card", g['vision_local_role']() is None)
g['CFG']['vision_card'] = '1660'; check("vision_card '1660' gives no local card", g['vision_local_role']() is None)
cmd, why = g['vision_cmd'](); check('vision_cmd refuses the blocked card', cmd is None and 'off' in why, why)
g = env(DELL, {}); check("vision_card default is off -> no local vision server", g['vision_local_role']() is None)
g = env(DELL, {'vision_card': 'small'}, blocked=()); check('nothing blocked, no opt-in -> still no small card', g['vision_local_role']() is None)
g = env(DELL, {'vision_card': 'small', 'vision_small_ok': True}, blocked=()); check('nothing blocked + vision_small_ok -> small card (other PCs)', g['vision_local_role']() == 'small')
g = env(DELL, {'vision_card': 'pictures'})
open(os.path.join(g['LLAMA_DIR'], 'llama-server.exe'), 'w').close()
for f in g['VISION_PACK']: open(os.path.join(g['VISION_DIR'], f['name']), 'w').close()
cmd, why = g['vision_cmd'](); check('vision_card pictures -> llama on the P40 (CUDA0)', cmd and 'CUDA0' in cmd[0], why)
print('vision_ask routing')
pic = os.path.join(ROOT, 'Panel', 'ui', '_t_vision_pc.png')
from PIL import Image
Image.new('RGB', (64, 48), (200, 30, 30)).save(pic)
try:
    g = env(DELL, {'vision_pc': 'THIN-LAPTOP', 'vision_card': 'off'})
    try: g['vision_ask'](pic, 'x'); check('vision PC off -> error', False)
    except RuntimeError as e: check('vision PC off -> plain error, no local load', 'off, asleep' in str(e), e)
    g = env(DELL, {'vision_pc': 'THIN-LAPTOP', 'vision_card': 'off'}, nodes={'n1': {'beat': {'name': 'THIN-LAPTOP'}, 'role': {'models': ['qwen/qwen3-vl-8b']}}},
            holder={'res': 'thin:lmstudio', 'chat': 'kc-chat', 'doing': 'test', 'done_by': '18:00'})
    try: g['vision_ask'](pic, 'x'); check('held -> error', False)
    except RuntimeError as e: check('a chat holds thin:lmstudio -> waits (plain error)', 'kc-chat holds thin:lmstudio' in str(e), e)
    g = env(DELL, {'vision_pc': 'THIN-LAPTOP', 'vision_pc_model': 'qwen/nope'}, nodes={'n1': {'beat': {'name': 'THIN-LAPTOP'}, 'role': {'models': ['qwen/qwen3-vl-8b']}}})
    try: g['vision_ask'](pic, 'x'); check('missing model -> error', False)
    except RuntimeError as e: check('model not on the vision PC -> plain error', 'does not have the vision model' in str(e), e)
    g = env(DELL, {}); check('nothing set -> no vision checker', not g['vision_available']())
    if '--live' in sys.argv:
        print('live question to %s' % URL)
        g = env(DELL, {'vision_pc': PC, 'vision_pc_model': arg('--model', 'qwen/qwen3-vl-8b')}, nodes={'n1': {'beat': {'name': PC}, 'role': {'models': []}}})
        t0 = time.time(); r = g['vision_ask'](pic, 'What colour is this picture? One word.', 20)
        check('vision PC answers (%s, %.0f s): %r' % (r.get('by'), time.time() - t0, r['answer']), 'red' in r['answer'].lower(), r)
        check('pc_busy back to 0 after the call', g['VISION']['pc_busy'] == 0)
finally: os.remove(pic)
print('%d ok, %d failed' % (ok, bad)); sys.exit(1 if bad else 0)
