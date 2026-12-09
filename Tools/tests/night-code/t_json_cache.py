# Night tidy (Dec 2 2026): load_json_cached() in 00_core.py (presets() and usage_summary() read through it) and the dead-code trim.
# Run: python Tools\tests\night-code\t_json_cache.py   (demo mode, temp root; no GPU, no live panel)
import os, sys, time, json, statistics
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'stack-fixes'))
import lbtest
ok = bad = 0
def check(name, cond, info=''):
    global ok, bad
    if cond: ok += 1; print('PASS', name)
    else: bad += 1; print('FAIL', name, info)

ns = lbtest.load()
lj, ljc, save = ns['load_json'], ns['load_json_cached'], ns['save_json']
PF = ns['PRESET_FILE']; D = ns['DEFAULT_PRESETS']

def presets_uncached():                       # the code presets() had before the cache
    p = lj(PF, D)
    for k in ('image', 'chat'):
        p.setdefault(k, D[k]); have = {x.get('id') for x in p[k]}
        p[k] += [d for d in D[k] if d['id'] not in have]
    return p

print('== same answers as before')
check('presets() == the uncached code', ns['presets']() == presets_uncached())
check('usage_summary() works on no usage file', isinstance(ns['usage_summary'](), dict))

print('== every caller gets its own copy')
a = ns['presets'](); a['chat'].append({'id': 'junk'}); a['image'] = []
b = ns['presets']()
check('changing one answer does not change the next', not any(x.get('id') == 'junk' for x in b['chat']) and b['image'])

print('== a save is seen at once')
f = os.path.join(ns['_ROOT'], 'Panel', 'cache-test.json')
save(f, {'v': 'aaaa'}); check('first read', ljc(f, None) == {'v': 'aaaa'})
save(f, {'v': 'bbbb'}); check('save_json with the same size, at once', ljc(f, None) == {'v': 'bbbb'})
with open(f, 'w', encoding='utf-8') as fh: fh.write('{"v": "a longer value"}')
check('written in place (other size), at once', ljc(f, None) == {'v': 'a longer value'})
p = ns['presets'](); p['chat'][0]['name'] = 'Renamed for the test'; save(PF, p)
check('presets() sees a saved presets.json at once', ns['presets']()['chat'][0]['name'] == 'Renamed for the test')

print('== broken or missing files')
with open(f, 'w', encoding='utf-8') as fh: fh.write('{"v": ')
check('half-written file -> default', ljc(f, 'DEF') == 'DEF')
with open(f, 'w', encoding='utf-8') as fh: fh.write('{"v": "fixed again"}')
check('... and the next good write is read (failures are not cached)', ljc(f, None) == {'v': 'fixed again'})
os.remove(f); check('missing file -> default', ljc(f, 'DEF') == 'DEF')
with open(f, 'w', encoding='utf-8-sig') as fh: fh.write('{"bom": 1}')
check('a file with a BOM reads like load_json', ljc(f, None) == lj(f, None) == {'bom': 1})

print('== the trimmed names are gone and their replacements are the live ones')
for n in ('ADMIN_DIR', 'CHAT_KEEP_CHARS', 'TSG_DIR', 'gpu_index'): check('%s no longer defined' % n, n not in ns)
for n, part in (('read_cpu_sensors', '90b_speed'), ('lhm_newest', '90b_speed'), ('lhm_tidy', '90b_speed'), ('pch_call', '90c_pchelp_grants'),
                ('archive_classify', '90n_archive_topics')):
    check('%s comes from %s' % (n, part), part in ns[n].__code__.co_filename, ns[n].__code__.co_filename)

print('== timing (median of 5 runs, this PC)')
def timeit(fn, n=2000):
    fn(); runs = []
    for _ in range(5):
        t = time.perf_counter()
        for _ in range(n): fn()
        runs.append((time.perf_counter() - t) / n * 1e6)
    return statistics.median(runs)
t1, t2 = timeit(lambda: lj(PF, D)), timeit(lambda: ljc(PF, D))
print('  presets.json: load_json %.0f us, load_json_cached %.0f us' % (t1, t2))
check('the cached read is not slower', t2 <= t1 * 1.1, (t1, t2))
print('\n%d ok, %d failed' % (ok, bad))
sys.exit(1 if bad else 0)
