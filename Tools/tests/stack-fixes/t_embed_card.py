# Nov 24: meaning search off the GTX 1660 (riser crashes). embed_cmd on the real function with a faked device list.
import os, sys, subprocess, types
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lbtest import load
R = []
def ok(name, cond, extra=''): R.append(bool(cond)); print(('PASS ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra else ''))
ns = load()
LIST = 'Available devices:\n  CUDA0: Tesla P40 (24473 MiB, 24026 MiB free)\n  CUDA1: NVIDIA GeForce GTX 1660 SUPER (6143 MiB, 5134 MiB free)\n  CUDA2: Tesla M40 (12211 MiB, %d MiB free)\n'
state = {'m40': 1717}
real_run = subprocess.run
ns['subprocess'] = types.SimpleNamespace(run=lambda *a, **k: types.SimpleNamespace(stdout='', stderr=LIST % state['m40']), SubprocessError=subprocess.SubprocessError)
ns['os'] = os
for f in ('llama-server.exe',): open(os.path.join(ns['LLAMA_DIR'], f), 'w').close() if os.path.isdir(ns['LLAMA_DIR']) else (os.makedirs(ns['LLAMA_DIR']), open(os.path.join(ns['LLAMA_DIR'], f), 'w').close())
os.makedirs(ns['EMBED_DIR'], exist_ok=True); open(os.path.join(ns['EMBED_DIR'], 'Qwen3-Embedding-0.6B-Q8_0.gguf'), 'w').close()
ns['card_is'] = lambda nm, role: {'chat': 'M40', 'small': '1660', 'pictures': 'P40'}.get(role, '?') in nm
def dev():
    (args, _cwd, _env), err = ns['embed_cmd']()
    return args[args.index('--device') + 1] if '--device' in args else 'cpu', args
d, a = dev()
ok('default: the M40 (CUDA2), never the 1660', d == 'CUDA2', d)
ok('smaller batches (fit beside the chat model)', a[a.index('-ub') + 1] == '1024' and a[a.index('--parallel') + 1] == '2' and a[a.index('-c') + 1] == '4096')
state['m40'] = 900
ok('M40 short of room -> the CPU, not the 1660', dev()[0] == 'cpu')
state['m40'] = 1717; ns['CFG']['embed_card'] = 'cpu'
ok('embed_card cpu -> the CPU', dev()[0] == 'cpu')
ns['CFG']['embed_card'] = 'small'
ok('embed_card small -> the 1660 (only when asked)', dev()[0] == 'CUDA1')
print('\n%d/%d passed' % (sum(R), len(R)))
