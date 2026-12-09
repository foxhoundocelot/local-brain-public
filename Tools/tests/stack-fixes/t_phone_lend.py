# Nov 24: hub side of "send a model to a lent phone" + phones as night lanes (88p_phone_lend.py), on the real functions.
import os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lbtest import load
ns = load()
ns['rlog_remote'] = lambda *a, **k: None
ns['CFG']['nodes_on'] = True; ns['CFG']['nodes_ask'] = False; ns['CFG']['night_nodes'] = True
ok = 0
def check(name, cond):
    global ok
    print(('PASS ' if cond else 'FAIL ') + name); ok += bool(cond)

def beat(model, extra=True):
    b = {'id': 'phone-test1', 'name': 'SM-TEST (phone)', 'neuron': 'phone-2.7.3', 'tags': ['phone'], 'hw': {'ram_total': 11.0},
         'roles': [{'role': 'chat', 'engine': 'llama.cpp (phone)', 'port': 18181, 'path': '/v1', 'models': [model], 'state': 'ready', 'busy': False, 'max_jobs': 1}]}
    if extra: b['extra'] = {'phone': {'model': model, 'models': [model], 'threads': 4}}
    return ns['node_beat']('192.168.1.26', b)

r = beat('Qwen3-4B.gguf')
check('first beat accepted, no order yet', r.get('accepted') and 'get_model' not in r)
lent = ns['phone_lent']()
check('phone listed as lent with its model and threads', len(lent) == 1 and lent[0]['model'] == 'Qwen3-4B.gguf' and lent[0]['threads'] == 4)
try: ns['phone_push_set']('SM-TEST (phone)', 'https://evil.example.com/x.gguf'); check('non-HF link refused', False)
except RuntimeError: check('non-HF link refused', True)
try: ns['phone_push_set']('NOPE', 'https://huggingface.co/a/b/resolve/main/x.gguf'); check('unknown phone refused', False)
except RuntimeError: check('unknown phone refused', True)
p = ns['phone_push_set']('SM-TEST (phone)', 'https://huggingface.co/LiquidAI/LFM3-1.7B-GGUF/blob/main/LFM3-1.7B-QAD-Q4_0.gguf?download=true')
check('blob link cleaned to resolve, file name taken', p['url'] == 'https://huggingface.co/LiquidAI/LFM3-1.7B-GGUF/resolve/main/LFM3-1.7B-QAD-Q4_0.gguf' and p['file'] == 'LFM3-1.7B-QAD-Q4_0.gguf')
r = beat('Qwen3-4B.gguf')
check('next beat carries get_model', (r.get('get_model') or {}).get('url') == p['url'] and r['get_model'].get('use') is True)
r = beat('LFM3-1.7B-QAD-Q4_0.gguf')
check('order dropped once the phone runs it', 'get_model' not in r and not ns['PHONE_PUSH'])
st = ns['phone_state']()
check('phone_state has the lent list', isinstance(st.get('lent'), list) and st['lent'][0]['name'] == 'SM-TEST (phone)')
r = ns['_phone_api'](None, {'action': 'send_model', 'id': 'phone-test1', 'url': 'https://huggingface.co/a/b/resolve/main/y.gguf'})
check('API send_model works and says so', 'Sent' in (r.get('message') or '') and ns['PHONE_PUSH'].get('phone-test1'))
r = ns['_phone_api'](None, {'action': 'cancel_model', 'id': 'phone-test1'})
check('API cancel_model clears it', not ns['PHONE_PUSH'])
lanes = ns['night_lanes_free']()
check('phone is a night lane, slow (small jobs only)', any(l == 'phone-test1' and s < ns['NIGHT_SLOW_TPS'] for l, s in lanes))
check('night_fits: phone lane takes small, not big jobs', ns['night_fits']({'size': 'small'}, 1.0) and not ns['night_fits']({'size': ''}, 1.0))
check('a lent phone counts as a small-jobs PC', ns['night_is_small_pc']('phone-test1', 0.0))
check('phone still not a main-chat node', all(x[0] != 'phone-test1' for x in ns['chat_nodes_ready']()))
r = ns['_phone_model_runner']({'action': 'state'})
check('runner tool state', r['lent'][0]['id'] == 'phone-test1')
print('%d of 15 passed' % ok)
