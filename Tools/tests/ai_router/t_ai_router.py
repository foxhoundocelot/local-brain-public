"""t_ai_router.py - tests for Tools\\ai_router (no real AI service, no GPU, no real keys: fake servers on 127.0.0.1).
    python Tools\\tests\\ai_router\\t_ai_router.py
"""
import base64, http.server, json, os, shutil, sys, tempfile, threading, time

TOOLS = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TMP = tempfile.mkdtemp(prefix='t-ai-router-')
os.environ['LOCALAI_ROOT'] = TMP
os.makedirs(os.path.join(TMP, 'Keys')); os.makedirs(os.path.join(TMP, 'Logs'))
FAKE_KEY = 'TESTKEY-not-real-123456'
with open(os.path.join(TMP, 'Keys', 'fake-gem.txt'), 'w') as f: f.write(FAKE_KEY + '\n')
with open(os.path.join(TMP, 'Keys', 'fake-groq.txt'), 'w') as f: f.write(FAKE_KEY + '\n')

MODE = {'gem': 'ok', 'local': 'ok', 'groq': 'ok'}
SEEN = []


class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def _send(self, code, obj, headers=None):
        b = json.dumps(obj).encode()
        self.send_response(code)
        for k, v in (headers or {}).items(): self.send_header(k, v)
        self.send_header('Content-Type', 'application/json'); self.send_header('Content-Length', str(len(b))); self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        if self.path in ('/health', '/local/health') and MODE['local'] != 'down': return self._send(200, {'status': 'ok'})
        self._send(404, {})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])) or b'{}')
        SEEN.append((self.path, dict(self.headers), body))
        if self.path.startswith('/gem/models/'):
            m = MODE['gem']
            if m == 'daily': return self._send(429, {'error': {'status': 'RESOURCE_EXHAUSTED', 'message': 'Quota exceeded for GenerateRequestsPerDay'}})
            if m == 'minute': return self._send(429, {'error': {'status': 'RESOURCE_EXHAUSTED', 'message': 'per minute, retry in 40s'}})
            if m == 'badkey': return self._send(403, {'error': 'nope'})
            if m == 'badkey400': return self._send(400, {'error': {'code': 400, 'message': 'API key not valid. Please pass a valid API key.', 'status': 'INVALID_ARGUMENT'}})
            if m == 'dayhdr': return self._send(429, {'error': 'slow down'}, {'x-ratelimit-limit-requests': '1000', 'x-ratelimit-remaining-requests': '0'})
            if m == 'oddjson':
                b = b'{not json'
                self.send_response(200); self.send_header('Content-Length', str(len(b))); self.end_headers(); self.wfile.write(b); return
            return self._send(200, {'candidates': [{'content': {'parts': [{'text': 'thinking', 'thought': True}, {'text': '3 | centre | hero floats | high'}]}}],
                                    'usageMetadata': {'promptTokenCount': 1000, 'candidatesTokenCount': 20, 'thoughtsTokenCount': 5}})
        if self.path.startswith('/local/'):
            if MODE['local'] == 'err': return self._send(500, {'error': 'boom'})
            return self._send(200, {'choices': [{'message': {'content': '<think>hmm</think>NONE'}}], 'usage': {'prompt_tokens': 7, 'completion_tokens': 1}})
        if self.path.startswith('/groq/'):
            return self._send(200, {'choices': [{'message': {'content': 'yes'}}], 'usage': {'prompt_tokens': 5, 'completion_tokens': 1}},
                              {'x-ratelimit-limit-requests': '1000', 'x-ratelimit-remaining-requests': '100'})
        self._send(404, {})


srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), H)
PORT = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()
B = 'http://127.0.0.1:%d' % PORT
os.environ['T_LOCAL_URL'] = B + '/local/v1/chat/completions'

LANES = {
    'alert_levels': [75, 90], 'reserve_pct': 3,
    'lanes': [
        {'id': 'gem', 'name': 'Fake Gemma', 'kind': 'api', 'style': 'gemini', 'model': 'gemma-x', 'base': B + '/gem',
         'key': {'env': 'T_NO_SUCH_ENV', 'file': 'fake-gem.txt'}, 'caps': {'rpm': 100, 'rpd': 3}, 'reset': 'pacific', 'vision': True, 'leaves_house': True},
        {'id': 'nokey', 'name': 'No key lane', 'kind': 'api', 'style': 'openai', 'base': B + '/x', 'key': {'file': 'missing.txt'}, 'vision': True},
        {'id': 'eye', 'name': 'Fake video eye', 'kind': 'local', 'style': 'video-eye', 'base': B + '/local', 'gpu': 'dell:p40', 'vision': True, 'video': True},
        {'id': 'vloc', 'name': 'Fake local vision', 'kind': 'local', 'style': 'openai', 'base_env': 'T_LOCAL_URL', 'vision': True},
        {'id': 'groq', 'name': 'Fake Groq', 'kind': 'api', 'style': 'openai', 'model': 'm', 'base': B + '/groq',
         'key': {'file': 'fake-groq.txt'}, 'caps': {'rpm': 30}, 'reset': 'utc'},
        {'id': 'paid', 'name': 'Paid watch', 'kind': 'watch', 'style': 'none', 'watch': 'gemini_api_spend', 'budget_usd': 9.5},
    ],
    'jobs': {
        'vision-stills': {'order': ['gem', 'nokey', 'eye', 'vloc'], 'needs': 'vision'},
        'quick': {'order': ['groq', 'vloc']},
        'video-clip': {'order': ['eye'], 'needs': 'video'},
    }}
LF = os.path.join(TMP, 'lanes.json')
with open(LF, 'w') as f: json.dump(LANES, f)
os.environ['AI_ROUTER_LANES'] = LF

sys.path.insert(0, os.path.join(TOOLS, 'ai_router'))
import ai_router as R  # noqa: E402

JPG = os.path.join(TMP, 'sheet.jpg')
with open(JPG, 'wb') as f: f.write(base64.b64decode('/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/wAALCAABAAEBAREA/8QAFAABAAAAAAAAAAAAAAAAAAAACf/EABQQAQAAAAAAAAAAAAAAAAAAAAD/2gAIAQEAAD8AKp//2Q=='))

FAILS = []


def check(name, cond, extra=''):
    print(('ok    ' if cond else 'FAIL  ') + name + (('  [%s]' % extra) if extra and not cond else ''))
    if not cond: FAILS.append(name)


def reset_state():
    shutil.rmtree(R.STATE_DIR, ignore_errors=True); R._HEALTH.clear()
    for k in MODE: MODE[k] = 'ok'


# 1 best lane answers, thinking parts dropped, tokens counted
reset_state()
r = R.ask('vision-stills', 'look', images=[JPG])
check('best lane (gem) answers', r['lane'] == 'gem' and r['text'] == '3 | centre | hero floats | high', r)
st = R.load_json(R.STATE_FILE, {})
check('tokens counted (thoughts as output)', st['lanes']['gem']['tin'] == 1000 and st['lanes']['gem']['tout'] == 25, st['lanes'].get('gem'))
hdr = {k.lower(): v for k, v in SEEN[-1][1].items()}
check('key sent in header, not in URL', hdr.get('x-goog-api-key') == FAKE_KEY and FAKE_KEY not in SEEN[-1][0], list(hdr))

# 2 daily 429 -> rest until reset, the job moves on (no key and gpu lanes skipped), next call skips gem at once
MODE['gem'] = 'daily'
r = R.ask('vision-stills', 'look', images=[JPG])
tried = dict(r['tried'])
check('daily limit fails over to local vision', r['lane'] == 'vloc' and r['text'] == 'NONE', r)
check('no-key lane skipped with a reason', 'no key' in tried.get('nokey', ''), tried)
check('gpu lane skipped without allow_gpu', 'allow-gpu' in tried.get('eye', ''), tried)
st = R.load_json(R.STATE_FILE, {})
check('gem rests until the next reset (hours)', st['lanes']['gem'].get('cool_until', 0) - time.time() > 600, st['lanes']['gem'])
n_before = len(SEEN)
r = R.ask('vision-stills', 'look', images=[JPG])
check('resting lane not asked again', r['lane'] == 'vloc' and not any(p.startswith('/gem') for p, _, _ in SEEN[n_before:]))
s = R.build_status(no_agy=True)
g = next(l for l in s['lanes'] if l['id'] == 'gem')
check('status shows gem resting + alert', g['state'] == 'cooling' and any(a['lane'] == 'gem' for a in s['alerts']), g)
check('status tip names the switch', any('Fake local vision' in t and 'vision-stills' in t for t in s['tips']), s['tips'])
check('status best lane for vision-stills = vloc', s['jobs']['vision-stills']['best'] == 'vloc', s['jobs'])

# 3 unblock, then per-minute 429 -> short rest
R.unblock('gem'); MODE['gem'] = 'minute'
r = R.ask('vision-stills', 'look', images=[JPG])
st = R.load_json(R.STATE_FILE, {})
rest = st['lanes']['gem'].get('cool_until', 0) - time.time()
check('per-minute 429 rests ~40 s (retry hint read)', 30 < rest < 60, rest)

# 4 daily cap from lanes.json: 3 requests a day -> out
reset_state()
for i in range(3): R.ask('vision-stills', 'look', images=[JPG])
s = R.build_status(no_agy=True)
g = next(l for l in s['lanes'] if l['id'] == 'gem')
check('daily cap reached -> out', g['state'] == 'out' and g['pct'] == 0, g)
r = R.ask('vision-stills', 'look', images=[JPG])
check('out lane skipped', r['lane'] == 'vloc')
check('low/out alert raised', any(a['level'] == 'bad' and a['lane'] == 'gem' for a in s['alerts']), s['alerts'])

# 5 key refused -> long rest
reset_state(); MODE['gem'] = 'badkey'
r = R.ask('vision-stills', 'look', images=[JPG])
st = R.load_json(R.STATE_FILE, {})
check('key refused rests hours', st['lanes']['gem'].get('cool_until', 0) - time.time() > 3 * 3600 and 'key refused' in st['lanes']['gem'].get('cool_why', ''))

# 6 nothing works -> NoLane with every reason
reset_state(); MODE['gem'] = 'daily'; MODE['local'] = 'err'
try:
    R.ask('vision-stills', 'look', images=[JPG]); check('NoLane raised', False)
except R.NoLane as e:
    check('NoLane raised with reasons', len(e.tried) == 4 and 'server error 500' in str(e), e.tried)

# 7 local server down -> 'down', skipped
reset_state(); MODE['local'] = 'down'; MODE['gem'] = 'daily'
try: R.ask('vision-stills', 'look', images=[JPG])
except R.NoLane as e: check('down local lane says not answering', 'not answering' in dict(e.tried).get('vloc', ''), e.tried)

# 8 gpu lane with allow_gpu: board missing = busy (review fix), board held by another chat = busy, board free = used
reset_state(); MODE['gem'] = 'daily'
r = R.ask('vision-stills', 'look', images=[JPG], allow_gpu=True)
check('no Callosum board -> GPU lane counts as busy', r['lane'] == 'vloc' and 'Callosum' in dict(r['tried']).get('eye', ''), r)
os.makedirs(os.path.join(TMP, 'Tools'), exist_ok=True)
BOARD = os.path.join(TMP, 'board.txt')
with open(os.path.join(TMP, 'Tools', 'callosum.py'), 'w') as f:
    f.write('import os\nprint("CORPUS CALLOSUM BOARD  test")\np=os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),"board.txt")\n'
            'print(open(p).read() if os.path.isfile(p) else "")\n')
with open(BOARD, 'w') as f: f.write('  LIVE   kc-mega            dell:p40                     until 15:50 (in 29 min)  - test\n')
reset_state(); MODE['gem'] = 'daily'
r = R.ask('vision-stills', 'look', images=[JPG], allow_gpu=True)
check('P40 held by another chat -> GPU lane skipped', r['lane'] == 'vloc' and 'kc-mega' in dict(r['tried']).get('eye', ''), r)
with open(BOARD, 'w') as f: f.write('  idle: a, b\n')
reset_state(); MODE['gem'] = 'daily'
r = R.ask('vision-stills', 'look', images=[JPG], allow_gpu=True)
check('video eye used with allow_gpu and a free board', r['lane'] == 'eye', r)
check('video eye asked on its /v1 chat URL', any(p == '/local/v1/chat/completions' for p, _, _ in SEEN[-2:]))

# 8b review fixes: odd answers fail over, Gemini 400 bad key rests, daily cap in headers, lock ownership, DST-safe reset
reset_state(); MODE['gem'] = 'oddjson'
r = R.ask('vision-stills', 'look', images=[JPG])
check('odd JSON answer fails over (no crash)', r['lane'] == 'vloc' and 'odd answer' in dict(r['tried']).get('gem', ''), r)
reset_state(); MODE['gem'] = 'badkey400'
R.ask('vision-stills', 'look', images=[JPG])
st = R.load_json(R.STATE_FILE, {})
check('Gemini 400 invalid key -> key refused rest', 'key refused (400)' in st['lanes']['gem'].get('cool_why', ''), st['lanes']['gem'])
reset_state(); MODE['gem'] = 'dayhdr'
R.ask('vision-stills', 'look', images=[JPG])
st = R.load_json(R.STATE_FILE, {})
check('429 with day limit in headers rests until reset', 'daily limit' in st['lanes']['gem'].get('cool_why', ''), st['lanes']['gem'])
lk = R.Locked(); lk.__enter__(); other = R.Locked(); other.owned = False; other.__exit__()
check('a caller that did not get the lock does not delete it', os.path.isfile(lk.path)); lk.__exit__()
nr = R.next_reset({'reset': 'pacific'})
check('next Pacific reset is within a day', 0 < nr - time.time() <= 25 * 3600, nr - time.time())

# 9 lanes that cannot see pictures are skipped for images; rate-limit header hint read
reset_state()
r = R.ask('quick', 'yes or no?')
st = R.load_json(R.STATE_FILE, {})
check('quick job -> groq', r['lane'] == 'groq')
check('provider rate-limit hint stored', (st['lanes']['groq'].get('hint') or {}).get('remaining') == 100, st['lanes']['groq'])
s = R.build_status(no_agy=True)
q = next(l for l in s['lanes'] if l['id'] == 'groq')
check('hint gives 10% left -> very-low', q['pct'] == 10 and q['state'] == 'very-low', q)
r = R.ask('quick', 'look', images=[JPG])
check('lane without eyes skipped for a picture', r['lane'] == 'vloc' and 'cannot see' in dict(r['tried']).get('groq', ''), r)

# 10 no key text in any file the router writes
R.write_status(no_agy=True)
leak = []
for root, _, files in os.walk(os.path.join(TMP, 'Logs')):
    for fn in files:
        if FAKE_KEY in open(os.path.join(root, fn), encoding='utf-8', errors='replace').read(): leak.append(fn)
check('no key in state, ledger or status', not leak, leak)
led = R.load_json(R.LEDGER_FILE, {})
check('ledger in Panel usage.json shape', any('requests' in v and 'seconds' in v for d in led.values() for v in d.values()), led)

# 11 agy usage parse (wall board reading)
v = R.parse_agy_usage({'status': 'SUCCESS', 'command': {'data': {'groups': [
    {'name': 'Gemini models', 'buckets': [{'window': '5h', 'remaining_fraction': 0.4, 'reset_time': '2026-12-08T22:00:00Z'},
                                          {'window': 'weekly', 'remaining_fraction': 0.0, 'reset_time': '2026-12-12T10:00:00Z'}]},
    {'name': 'Claude', 'buckets': [{'window': '5h', 'remaining_fraction': 1.0}]}]}}})
check('agy usage: lowest Gemini bucket wins', v and v['pct'] == 0 and v['buckets']['5h']['pct'] == 40, v)
check('agy usage: junk -> None', R.parse_agy_usage({'status': 'ERROR'}) is None)
lane_agy = {'id': 'agy', 'style': 'agy', 'kind': 'plan', 'caps': {}}
check('agy lane out when the plan is 0%', R.pct_left(lane_agy, {}, v)[0] == 0)

# 12 paid watch lane from usage-models.json
os.makedirs(os.path.join(TMP, 'Panel'), exist_ok=True)
with open(os.path.join(TMP, 'Panel', 'usage-models.json'), 'w') as f:
    json.dump({time.strftime('%Y-%m-01'): {'gemini_api|gemini-3.8-flash': {'n': 3, 'in': 1000000, 'out': 1000000}}}, f)
s = R.build_status(no_agy=True)
p = next(l for l in s['lanes'] if l['id'] == 'paid')
check('paid lane shows month spend ($4.50 of $9.50)', '$4.50' in p['words'] and p['usable'] is False, p)

# 13 kc_video_check wiring: the routed ask_sheet keeps kc_vision's (text, problem) shape
kc_dir = os.environ.get('KC_VIDEO_DIR') or r'C:\LocalAI\Tools\Unity\Helpers\KCVideo'
os.environ['KC_VIDEO_DIR'] = kc_dir
if os.path.isfile(os.path.join(kc_dir, 'kc_vision.py')):
    sys.path.insert(0, kc_dir)
    import kc_video_auto as K
    reset_state(); MODE['gem'] = 'daily'
    fn = K.routed_ask_sheet(False, ())
    text, problem = fn('gemma', JPG, 1, scripted=True)
    check('kc sheet routed: answer + lane tag', problem is None and text.startswith('NONE') and 'answered by Fake local vision' in text, (text, problem))
    import kc_vision
    check('kc prompt sent (sheet prompt text)', 'checking a video game' in json.dumps(SEEN[-1][2]))
    MODE['local'] = 'err'
    text, problem = fn('gemma', JPG, 1)
    check('kc sheet with no lane -> problem, no crash', text == '' and problem and 'No AI tool' in problem, (text, problem))
else:
    print('skip  kc_video_check wiring (KCVideo folder not found)')

srv.shutdown()
shutil.rmtree(TMP, ignore_errors=True)
print('\n%s' % ('ALL PASS' if not FAILS else '%d FAILED: %s' % (len(FAILS), ', '.join(FAILS))))
sys.exit(1 if FAILS else 0)
