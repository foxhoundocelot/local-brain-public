# spec_test.py - does speculative decoding make the gpt-oss-120b big brain faster on the hub's P40? Dec 1 2026 (spec-test branch).
# Loads the 120B on a spare port (8089) once per setting, asks the same three questions (chat, code, an edit that repeats a
# lot of text), greedy so every setting writes the same answer, and writes a table: words per second and how many guesses
# were kept. Settings: none (today), and llama.cpp's n-gram guessing (ngram-simple, ngram-map-k, ngram-mod: no extra model,
# no extra memory). A draft model is tried too when BIGBRAIN_DRAFT points at one (e.g. a gpt-oss-20b .gguf).
#   python spec_test.py            the full test (about 30-60 min, holds the P40, the queue stays paused)
#   python spec_test.py --quick    only none + ngram-mod
#   python spec_test.py --smoke    checks the settings start and answer, with a small model on the CPU (no GPU, no claim)
# Results: C:\LocalAI\Logs\bigbrain-spec-test-<date>.txt (+ .json). It never touches the running big brain (refuses if it runs).
import json, os, subprocess, sys, time, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bigbrain as bb

CHAT = 'spec-test'
HOLDS = bb.HOLDS                                   # Dec 8: this hub's board names (bigbrain.py)
PORT = int(os.environ.get('SPEC_TEST_PORT', '8089'))
SMOKE_MODEL = os.environ.get('SPEC_SMOKE_MODEL', os.path.join(bb.ROOT, 'Models', 'vision', 'Qwen3VL-4B-Instruct-Q4_K_M.gguf'))
DRAFT = os.environ.get('BIGBRAIN_DRAFT', '')
MAX_TOKENS = int(os.environ.get('SPEC_TEST_TOKENS', '300'))

SETTINGS = [('none (today)', []),
            ('ngram-simple', ['--spec-type', 'ngram-simple']),
            ('ngram-map-k', ['--spec-type', 'ngram-map-k']),
            ('ngram-mod', ['--spec-type', 'ngram-mod'])]
if DRAFT:
    SETTINGS.append(('draft model', ['--spec-type', 'draft-simple', '-md', DRAFT, '--device-draft', 'CUDA0', '-ngld', '99',
                                      '--spec-draft-n-cpu-moe', os.environ.get('BIGBRAIN_DRAFT_CPU_MOE', '99')]))

EDIT_TEXT = ('def load_jobs(path):\n    jobs = []\n    with open(path, encoding="utf-8") as f:\n        for line in f:\n'
             '            line = line.strip()\n            if not line or line.startswith("#"):\n                continue\n'
             '            name, kind, size = line.split(",")\n            jobs.append({"name": name, "kind": kind, "size": int(size)})\n'
             '    return jobs\n\n\ndef total_size(jobs):\n    total = 0\n    for j in jobs:\n        total += j["size"]\n    return total\n')
PROMPTS = [('chat', 'In about 150 words, explain why a mixture-of-experts model can run on a GPU that is smaller than the model.'),
           ('code', 'Write a Python function that reads a CSV file of orders (id, customer, amount) and returns the top 5 customers '
                    'by total amount. Code only, with short comments.'),
           ('edit', 'Repeat this code exactly, but rename "jobs" to "tasks" everywhere and add a one-line docstring to each '
                    'function. Code only.\n\n' + EDIT_TEXT)]


def say(*a): print(*a, flush=True)


def ask(prompt):
    body = {'messages': [{'role': 'user', 'content': prompt}], 'max_tokens': MAX_TOKENS, 'temperature': 0, 'top_k': 1, 'seed': 1,
            'stream': False}
    req = urllib.request.Request('http://127.0.0.1:%d/v1/chat/completions' % PORT, data=json.dumps(body).encode(),
                                 headers={'Content-Type': 'application/json'})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=1800) as r: d = json.loads(r.read())
    tm = d.get('timings') or {}
    n = tm.get('predicted_n') or (d.get('usage') or {}).get('completion_tokens') or 0
    tps = tm.get('predicted_per_second') or (n / max(0.001, time.time() - t0))
    return {'tokens': n, 'tps': round(float(tps), 2), 'draft_n': tm.get('draft_n'), 'draft_accepted': tm.get('draft_n_accepted'),
            'wall_s': round(time.time() - t0, 1)}


def health():
    try:
        with urllib.request.urlopen('http://127.0.0.1:%d/health' % PORT, timeout=3) as r: return json.loads(r.read()).get('status') == 'ok'
    except Exception: return False


def server(extra, smoke):
    if smoke: base = [bb.EXE, '-m', SMOKE_MODEL, '--device', 'none', '-ngl', '0', '-c', '4096', '-t', '8']
    else: base = [bb.EXE, '-m', bb.MODEL, '--device', 'CUDA0', '-ngl', '99', '--n-cpu-moe', bb.CPU_MOE, '-c', bb.CTX, '-t', '20']
    cmd = base + ['--host', '127.0.0.1', '--port', str(PORT), '--jinja', '--metrics', '--no-webui'] + extra
    env = dict(os.environ)
    if smoke: env['CUDA_VISIBLE_DEVICES'] = '-1'
    else: env.pop('CUDA_VISIBLE_DEVICES', None)
    log = open(os.path.join(bb.LOGS, 'bigbrain-spec-test-server.log'), 'w')
    return subprocess.Popen(cmd, stdout=log, stderr=log, env=env, cwd=bb.LOGS, creationflags=bb.NOWIN), cmd


def stop_server(p):
    try: p.terminate(); p.wait(60)
    except Exception:
        try: p.kill()
        except Exception: pass


def run_setting(name, extra, smoke):
    p, cmd = server(extra, smoke)
    say('\n== %s\n   %s' % (name, ' '.join(cmd[3:] if len(cmd) > 3 else cmd)))
    t0 = time.time()
    while not health():
        if p.poll() is not None:
            tail = open(os.path.join(bb.LOGS, 'bigbrain-spec-test-server.log'), errors='replace').read()[-600:]
            say('   it stopped while loading:\n' + tail); return {'setting': name, 'error': 'did not start: ' + tail[-200:]}
        if time.time() - t0 > 1500: stop_server(p); return {'setting': name, 'error': 'still loading after 25 min'}
        time.sleep(5)
    say('   loaded in %d s' % (time.time() - t0))
    res = {'setting': name, 'load_s': round(time.time() - t0), 'runs': {}}
    try:
        ask('Say hi.')                                                     # warm-up (first answer is always slower)
        for key, prompt in PROMPTS:
            r = ask(prompt); res['runs'][key] = r
            acc = '' if not r['draft_n'] else ', guesses kept %s of %s' % (r['draft_accepted'], r['draft_n'])
            say('   %-5s %6.2f tok/s  (%s tokens%s)' % (key, r['tps'], r['tokens'], acc))
    except Exception as e:
        res['error'] = str(e)[:300]; say('   failed: %s' % e)
    finally:
        stop_server(p)
    return res


def report(results, smoke):
    stamp = time.strftime('%Y%m%d-%H%M')
    base = next((r for r in results if r['setting'].startswith('none') and r.get('runs')), None)
    lines = ['Big brain speed test (speculative decoding) %s%s' % (time.strftime('%Y-%m-%d %H:%M'), ' - SMOKE (small model, CPU)' if smoke else ''),
             ('Model: %s   %s   %d tokens per answer, greedy' % (os.path.basename(SMOKE_MODEL if smoke else bb.MODEL), 'CPU only' if smoke else 'P40, n-cpu-moe %s, ctx %s' % (bb.CPU_MOE, bb.CTX), MAX_TOKENS)), '',
             '%-14s %10s %10s %10s %10s   %s' % ('setting', 'chat', 'code', 'edit', 'average', 'vs today')]
    best = None
    for r in results:
        if not r.get('runs'):
            lines.append('%-14s %s' % (r['setting'], r.get('error', 'no result'))); continue
        tps = [r['runs'][k]['tps'] for k, _ in PROMPTS if k in r['runs']]
        avg = sum(tps) / len(tps) if tps else 0
        vs = ''
        if base and r is not base:
            b = [base['runs'][k]['tps'] for k, _ in PROMPTS if k in base['runs']]
            bavg = sum(b) / len(b) if b else 0
            vs = '%+.0f%%' % ((avg / bavg - 1) * 100) if bavg else ''
            if avg > bavg * 1.05 and (best is None or avg > best[1]): best = (r['setting'], avg)
        cells = ['%10.2f' % r['runs'][k]['tps'] if k in r['runs'] else '%10s' % '-' for k, _ in PROMPTS]
        lines.append('%-14s %s %10.2f   %s' % (r['setting'], ' '.join(cells), avg, vs))
    lines.append('')
    lines.append(('Best: %s (%.1f tok/s average). To use it, add its --spec-type to the big brain start (bigbrain.py).' % best) if best
                 else 'No setting was clearly (5%+) faster than today: keep the big brain as it is.')
    out = os.path.join(bb.LOGS, 'bigbrain-spec-test-%s%s' % (stamp, '-smoke' if smoke else ''))
    with open(out + '.txt', 'w', encoding='utf-8', newline='') as f: f.write('\n'.join(lines) + '\n')
    with open(out + '.json', 'w', encoding='utf-8', newline='') as f: json.dump(results, f, indent=1)
    say('\n' + '\n'.join(lines) + '\n\nSaved: %s.txt' % out)


def main(argv):
    smoke, quick = '--smoke' in argv, '--quick' in argv
    settings = [s for s in SETTINGS if not quick or s[0] in ('none (today)', 'ngram-mod')]
    os.makedirs(bb.LOGS, exist_ok=True)
    if smoke:
        if not os.path.isfile(SMOKE_MODEL): say('No small model for the smoke test: %s' % SMOKE_MODEL); return 1
        report([run_setting(n, x, True) for n, x in settings if not x or 'draft-simple' not in x], True); return 0
    if bb.pids(): say('The big brain is running. Stop it first (BigBrain-Stop.bat): the test loads its own copy.'); return 1
    r = bb.callosum('check', '--me', CHAT, *HOLDS)
    if r.returncode != 0: say('Not starting - someone holds the card:\n' + r.stdout + r.stderr); return 1
    bb.callosum('claim', CHAT, *HOLDS, '--doing', 'big brain speed test (speculative decoding), port %d' % PORT, '--mins', str(20 * len(settings)),
                '--note', 'Loads gpt-oss-120b on the P40 once per setting. Results in Logs\\bigbrain-spec-test-*.txt')
    paused_by_me = not os.path.exists(bb.PAUSED)
    if paused_by_me:
        with open(bb.PAUSED, 'w', encoding='utf-8', newline='') as f:
            f.write('paused %s by %s: big brain speed test holds the P40. It resumes by itself when done.\n' % (time.strftime('%Y-%m-%d %H:%M'), CHAT))
    try:
        ok, why = bb.p40_ready()
        if not ok: say('Not starting - ' + why); return 1
        results = []
        for n, x in settings:
            results.append(run_setting(n, x, False))
            bb.p40_ready(wait=120)                                         # let the card empty before the next load
        report(results, False)
        return 0
    finally:
        if paused_by_me:
            try: os.remove(bb.PAUSED)
            except OSError: pass
        bb.callosum('release', CHAT)
        say('P40 released%s.' % (', asset queue resumed' if paused_by_me else ' (the queue was already paused before the test; left paused)'))


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
