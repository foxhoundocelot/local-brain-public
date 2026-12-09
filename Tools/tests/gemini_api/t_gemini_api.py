# Gemini API brain (Dec 8, branch gemini-api): parts\94k_gemini_api.py + the gemini_api preset, on the real panel functions,
# a temp folder and a fake HTTP layer (no real key, nothing leaves this PC).
# Checks: paid + Hybrid-only, next to Claude in the orders, never a judge or the free picture checker, budget math (prices,
# prefix names, unknown = dearest, guessed tokens, thinking tokens), refusal at the cap on every path (Auto list, one-shot
# calls, streamed chat), the month reset, the same-key guard (free brain refused everywhere + card warning), the key never in
# the page JSON, Test key with the model fallback, budget / model saving.
# Run: python Tools\tests\gemini_api\t_gemini_api.py
import os, sys, json, io, time, datetime, urllib.request, urllib.error
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'stack-fixes'))
from lbtest import load
R = []
def ok(name, cond, extra=''): R.append(bool(cond)); print(('PASS ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra else ''))
def raises(fn, *a, **k):
    try: fn(*a, **k); return ''
    except RuntimeError as e: return str(e) or 'raised'

ns = load()
CFG = ns['CFG']
CFG['online'] = True; CFG['mode'] = 'online'
for k in ('providers',): CFG.setdefault(k, {})
ns['save_json'](ns['CFG_FILE'], CFG)
KEY = 'AIzaFAKE-paid-key-0123456789-abcd'
FREE = 'AIzaFAKE-free-key-zzzzzzzzzz-wxyz'

# ---- fake HTTP: records requests, answers /models and /chat/completions
CALLS = []
MODELS = {'data': [{'id': 'models/gemini-3.8-flash'}, {'id': 'models/gemini-3.5-flash-lite'}, {'id': 'models/gemini-4-carbon'}]}
USAGE = {'prompt_tokens': 1000, 'completion_tokens': 100, 'total_tokens': 1600}
class Resp(io.BytesIO):
    def __enter__(self): return self
    def __exit__(self, *a): return False
def fake_urlopen(req, timeout=None):
    url = req.full_url if hasattr(req, 'full_url') else str(req)
    CALLS.append((url, dict(req.headers) if hasattr(req, 'headers') else {}, req.data if hasattr(req, 'data') else None))
    if url.endswith('/models'): return Resp(json.dumps(MODELS).encode())
    if url.endswith('/chat/completions'):
        body = json.loads(req.data.decode())
        if body.get('stream'):
            lines = ['data: ' + json.dumps({'model': body['model'], 'choices': [{'delta': {'content': 'hi '}}]}),
                     'data: ' + json.dumps({'model': body['model'], 'choices': [{'delta': {'content': 'there'}}], 'usage': USAGE}), 'data: [DONE]']
            return Resp(('\n'.join(lines) + '\n').encode())
        return Resp(json.dumps({'model': body['model'], 'choices': [{'message': {'content': 'worked'}}], 'usage': USAGE}).encode())
    raise urllib.error.URLError('no such fake url ' + url)
urllib.request.urlopen = fake_urlopen

# ---- 1. the preset and where it sits
pr = next(x for x in ns['presets']()['chat'] if x['id'] == 'gemini_api')
ok('preset: paid, OpenAI-style, Gemini base, Flash default', pr.get('paid') is True and pr['kind'] == 'openai' and 'generativelanguage.googleapis.com' in pr['base']
   and pr['default_model'] == 'gemini-3.8-flash', pr)
ok('the free google preset is still free', not next(x for x in ns['presets']()['chat'] if x['id'] == 'google').get('paid'))
PO = ns['PROVIDER_ORDER']
ok('PROVIDER_ORDER: right after claude', PO.index('gemini_api') == PO.index('claude') + 1, PO)
ok('every route has it right after claude', all(r['order'].index('gemini_api') == r['order'].index('claude') + 1 for r in ns['ROUTES'].values()))
ok('never a judge (ESC_JUDGES)', 'gemini_api' not in ns['ESC_JUDGES'])
ok('the free picture checker stays google', CFG.get('vision_provider', 'google') == 'google')
ok('on the Paid services list (UNLOCKS)', 'gemini_api' in ns['UNLOCKS'])

# ---- 2. Hybrid only
CFG['providers']['gemini_api'] = {'key': KEY, 'model': 'gemini-3.8-flash'}
ids = lambda: [p['id'] for p, c in ns['hosted_ready']()]
ok('not Hybrid: left out of the Auto list', 'gemini_api' not in ids(), ids())
CFG['mode'] = 'hybrid'
ok('Hybrid: in the Auto list', 'gemini_api' in ids(), ids())
free, paid = ns['tier_chains']([{'role': 'user', 'content': 'hello'}], 'medium')
ok('Local first: in the paid tier only', 'gemini_api' in [p['id'] for p, c in paid] and 'gemini_api' not in [p['id'] for p, c in free])

# ---- 3. budget math
gp = ns['gem_price']
ok('price: exact name', gp('gemini-3.8-flash')[:2] == (0.75, 3.75))
ok('price: models/ prefix and a dated suffix use the base name', gp('models/gemini-3.5-flash-lite-001')[:2] == (0.30, 2.50))
ok('price: unknown model = the dearest (Carbon)', gp('gemini-9-mystery') == (4.00, 20.00, False))
month = time.strftime('%Y-%m'); today = time.strftime('%Y-%m-%d')
d0 = datetime.date.today().replace(day=1); last = (d0 - datetime.timedelta(days=1))
MU = ns['MODEL_USE_FILE']
def put(rows): ns['save_json'](MU, rows); ns['_GEM']['spent'] = None
put({today: {'gemini_api|gemini-3.8-flash': {'n': 1, 'in': 1000000, 'out': 200000},       # 0.75 + 0.75 = 1.50
             'gemini_api|gemini-4-neon': {'n': 1, 'in': 100000, 'out': 100000},           # 0.30 + 1.50 = 1.80
             'claude|claude-sonnet-5-5': {'n': 1, 'in': 9000000, 'out': 9000000}},          # not counted
     last.strftime('%Y-%m-%d'): {'gemini_api|gemini-4-carbon': {'n': 1, 'in': 9000000, 'out': 9000000}}})   # last month: not counted
s = ns['gem_spent']()
ok('spent this month = $3.30 (Flash + Neon), other services and last month left out', abs(s - 3.30) < 1e-6, s)
ok('month reset: last month is counted only under last month', abs(ns['gem_spent'](last.strftime('%Y-%m'), fresh=True) - (36 + 180)) < 1e-6)
put({today: {'gemini_api|gemini-3.8-flash': {'n': 1, 'in': 1000000, 'out': 0, 'guessed': 1000000}}})
ok('guessed input tokens are priced as they are (no output, no margin)', abs(ns['gem_spent'](fresh=True) - 0.75) < 1e-6, ns['gem_spent'](fresh=True))
put({today: {'gemini_api|gemini-3.8-flash': {'n': 1, 'in': 1000000, 'out': 1000000, 'guessed': 2000000}}})
ok('guessed output counts 3x (no thinking in a text guess): 0.75 + 3.75 x 3', abs(ns['gem_spent'](fresh=True) - (0.75 + 3.75 * 3)) < 1e-6, ns['gem_spent'](fresh=True))
put({today: {'gemini_api|gemini-3.8-flash': {'n': 1, 'in': 1000000, 'out': 0, 'guessed': 1000000}}})
CFG['gemini_api_prices'] = {'gemini-3.8-flash': [1.0, 1.0]}
ok('prices editable in CFG', abs(ns['gem_spent'](fresh=True) - 1.0) < 1e-6)
del CFG['gemini_api_prices']; ns['_GEM']['spent'] = None
st = ns['gem_state']()
ok('card text: "spent this month ~$X of $Y", default budget $9.50', st['spent_text'] == 'spent this month ~$0.75 of $9.50' and st['budget'] == 9.5, st['spent_text'])

# ---- 4. thinking tokens are booked as output; a real call books spend
put({}); CALLS.clear()
ans = ns['chat_once']([{'role': 'user', 'content': 'hi'}], *ns['provider']('gemini_api'))
u = ns['load_json'](MU, {})
row = u.get(today, {}).get('gemini_api|gemini-3.8-flash', {})
ok('one call: answer back, thinking tokens (total - prompt = 600) booked as output', ans == 'worked' and row.get('in') == 1000 and row.get('out') == 600, row)
ok('the call went to the Gemini base with the key as a Bearer header', CALLS and CALLS[-1][0].startswith(pr['base']) and any(v == 'Bearer ' + KEY for v in CALLS[-1][1].values()))
USAGE2 = dict(USAGE); USAGE.clear(); USAGE.update({'prompt_tokens': 10, 'completion_tokens': 5, 'completion_tokens_details': {'reasoning_tokens': 40}})
put({}); ns['chat_once']([{'role': 'user', 'content': 'hi'}], *ns['provider']('gemini_api'))
row = ns['load_json'](MU, {}).get(today, {}).get('gemini_api|gemini-3.8-flash', {})
ok('no total_tokens: reasoning_tokens are added to output', row.get('out') == 45, row)
USAGE.clear(); USAGE.update({'prompt_tokens': 10, 'total_tokens': 70})
put({}); ns['chat_once']([{'role': 'user', 'content': 'hi'}], *ns['provider']('gemini_api'))
row = ns['load_json'](MU, {}).get(today, {}).get('gemini_api|gemini-3.8-flash', {})
ok('total_tokens without completion_tokens: output = total - prompt, not a guess', row.get('out') == 60 and not row.get('guessed'), row)
USAGE.clear(); USAGE.update(USAGE2)

# ---- 5. refusal at the cap, on every path
put({today: {'gemini_api|gemini-3.8-flash': {'n': 1, 'in': 13000000, 'out': 0}}})      # $9.75 >= $9.50
ok('over budget: gem_over says so in plain words', 'budget is used up' in (ns['gem_over']() or ''), ns['gem_over']())
ok('over budget: left out of the Auto / Local first list (the chain moves on)', 'gemini_api' not in ids(), ids())
n = len(CALLS)
why = raises(ns['chat_once'], [{'role': 'user', 'content': 'x'}], *ns['provider']('gemini_api'))
ok('over budget: a one-shot call is refused before any request', 'budget is used up' in why and len(CALLS) == n, why)
H = ns['Handler'].__new__(ns['Handler'])
why = raises(ns['Handler'].stream_hosted, H, *ns['provider']('gemini_api'), [{'role': 'user', 'content': 'x'}], lambda t: None)
ok('over budget: a streamed chat answer is refused before any request', 'budget is used up' in why and len(CALLS) == n, why)
ok('over budget: the card says so', ns['gem_state']()['over'] is True)
r = ns['gem_post']({'action': 'budget', 'usd': '12'})
ok('raising the budget lets it run again', CFG['gemini_api_budget'] == 12 and 'gemini_api' in ids() and not ns['gem_over'](), r['message'])
ok('a bad budget is refused', 'between' in raises(ns['gem_post'], {'action': 'budget', 'usd': '5000'}) and 'number' in raises(ns['gem_post'], {'action': 'budget', 'usd': 'lots'}))
ns['Handler'].stream_hosted(H, *ns['provider']('gemini_api'), [{'role': 'user', 'content': 'x'}], lambda t: None)
ok('under budget: a streamed answer goes through and is booked', len(CALLS) == n + 1)
CFG['gemini_api_budget'] = 9.5

# ---- 6. same key in the free brain
put({})
CFG['providers']['google'] = {'key': KEY, 'model': 'gemini-3.5-flash-lite'}
ok('same key: detected', ns['gem_same_key']() is True)
ok('same key: the free google brain is out of the Auto list (the paid one stays)', 'google' not in ids() and 'gemini_api' in ids(), ids())
ok('same key: picture check / checker find no free google brain', ns['hosted_with_key'](('google',)) == (None, None) and ns['vision_provider']() == (None, None))
why = raises(ns['chat_once'], [{'role': 'user', 'content': 'x'}], *ns['provider']('google'))
ok('same key: a call to the free brain is refused', 'NOT free' in why, why)
ok('same key: the Board Room Gemini key seat is off', ns['room_prov']('gemini') == (None, {}))
st = ns['gem_state']()
ok('same key: the card warns in plain words', st['same_key'] and 'quietly spend your credits' in st['same_key_text'])
ok('same key: Test key refuses', 'NOT free' in raises(ns['gem_test']))
ns['DEMO'] = False; ns['port_open'] = lambda p: False
CFG['room_gemini_agy'] = False                 # the key seat, not the agy route (agy needs no key)
ss = ns['room_seat_state']('gemini')
CFG['room_gemini_agy'] = True
ok('same key: the Board Room seat says why', ss[0] is False and 'NOT free' in ss[1], ss)
ns['DEMO'] = True
SYD = os.path.join(ns['_ROOT'], 'sy'); ns['SY_DIR'] = SYD
path, env, strong = ns['sy_config']()
ok('same key: Switchyard gets no google key and no google route', 'SY_KEY_GOOGLE' not in env and 'generativelanguage' not in open(path, encoding='utf-8').read())
ok('Switchyard: the google base is put back afterwards', 'google' in ns['SY_BASES'])
ok('the setup steps say: the billed key, not the free one', 'not your free' in ns['GEM_STEPS'][3]['text'])
CFG['providers']['google'] = {'key': FREE, 'model': 'gemini-3.5-flash-lite'}
path, env, strong = ns['sy_config']()
ok('different keys: Switchyard gets the free google key again', env.get('SY_KEY_GOOGLE') == FREE)
ok('different keys: the free brain is back', 'google' in ids() and not ns['gem_same_key']() and ns['room_prov']('gemini')[0] is not None)

# ---- 7. the key never reaches the page
page = json.dumps(ns['paid_state']()) + json.dumps(ns['gem_state']()) + json.dumps(ns['providers_state']())
ok('the key is never in the page JSON (masked to the last 4)', KEY not in page and FREE not in page and KEY[:-4] not in page)
row = next(x for x in ns['paid_state']()['services'] if x['id'] == 'gemini_api')
ok('Paid services row carries the setup card (4 steps, budget, model list with Pro-class price notes)', len(row['gem']['steps']) == 4 and row['gem']['budget'] == 9.5
   and any('costs ~' in m['label'] for m in row['gem']['models']) and not any('costs ~' in m['label'] for m in row['gem']['models'] if m['id'] == 'gemini-3.8-flash'))
ok('the steps link to AI Studio keys and the spend cap', any('aistudio.google.com/apikey' in x['link'] for x in row['gem']['steps']) and any('/spend' in x['link'] for x in row['gem']['steps']))
ok('the routes are registered', ('GET', '/api/e/gemini') in ns['EXT']['routes'] and ('POST', '/api/e/gemini') in ns['EXT']['routes'])

# ---- 8. Test key and the model fallback
CFG['providers']['gemini_api']['model'] = 'gemini-3.8-flash'
r = ns['gem_test']()
ok('Test key: one tiny call, says it worked and with which model', r['message'].startswith('Worked: gemini-3.8-flash') and 'worked' in r['gem']['last_test'], r['message'])
MODELS['data'] = [{'id': 'models/gemini-3.6-flash'}, {'id': 'models/gemini-3.7-flash-lite'}, {'id': 'models/gemini-3.9-flash-preview'}, {'id': 'models/gemini-4-neon'}]
r = ns['gem_test']()
ok('model missing on the key: falls back to the newest non-lite, non-preview Flash', CFG['providers']['gemini_api']['model'] == 'gemini-3.6-flash' and 'now uses gemini-3.6-flash' in r['message'], r['message'])
ok('gem_pick_model: only lite flashes -> newest lite', ns['gem_pick_model'](['models/gemini-3.1-flash-lite', 'models/gemini-3.5-flash-lite'], 'gemini-3.8-flash') == 'gemini-3.5-flash-lite')
CFG['online'] = False
ok('Test key offline: plain refusal', 'Online mode is off' in raises(ns['gem_test']))
CFG['online'] = True
r = ns['gem_post']({'action': 'model', 'model': 'gemini-4-neon'})
ok('model picker saves', CFG['providers']['gemini_api']['model'] == 'gemini-4-neon' and 'Model saved' in r['message'])
r = ns['gem_post']({'action': 'model', 'model': 'gemini-9-new'})
ok('a model not in the table: saved with a warning that the dearest price is used', 'dearest price' in r['message'])
ok('a bad model name is refused', 'not a model name' in raises(ns['gem_post'], {'action': 'model', 'model': '../x y'}))

# ---- 9. the key is not in presets / site.json on disk
pj = open(ns['PRESET_FILE'], encoding='utf-8').read() if os.path.isfile(ns['PRESET_FILE']) else ''
ok('the key is not in presets.json', KEY not in pj)

print('\n%d/%d passed' % (sum(R), len(R)))
sys.exit(0 if all(R) else 1)
