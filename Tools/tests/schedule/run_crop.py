# run_crop.py - Dec 8: Owner's two schedule photos through the hub's schedule reader (Panel\parts\94c_schedule.py), with the
# vision questions going straight to the vision PC's LM Studio (as vision_ask does since the vision checker left the 1660).
# Scores each approach against the shifts read by eye. The photos and the name stay out of git (C:\LocalAI\Staged\schedule\run).
#   python run_crop.py [--whole] [--model qwen/qwen3-vl-8b] [--url http://THIN-LAPTOP:1234/v1/chat/completions] [--photos DIR] [--name NAME]
import base64, json, os, sys, time, urllib.request, io as _io
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
arg = lambda k, d: sys.argv[sys.argv.index(k) + 1] if k in sys.argv else d
URL = arg('--url', 'http://THIN-LAPTOP:1234/v1/chat/completions'); MODEL = arg('--model', 'qwen/qwen3-vl-8b')
PHOTOS = arg('--photos', r'C:\LocalAI\Staged\schedule\run'); NAME = arg('--name', 'Owner')
TRUTH = {  # read by eye (row "Owner")
    'IMG_0143-phone.jpg': [('2026-01-05', '09:00', '17:00'), ('2026-01-06', '09:00', '17:00')],
    'IMG_0144-phone.jpg': [('2026-01-12', '12:00', '20:00')]}
CALLS = []
def vision_ask(path, question, max_tokens=500, wait=150, extra=None):
    from PIL import Image
    im = Image.open(path).convert('RGB'); im.thumbnail((2048, 2048)); b = _io.BytesIO(); im.save(b, 'JPEG', quality=92)
    body = {'model': MODEL, 'temperature': 0.1, 'max_tokens': int(max_tokens), 'stream': False, 'messages': [{'role': 'user', 'content': [
        {'type': 'image_url', 'image_url': {'url': 'data:image/jpeg;base64,' + base64.b64encode(b.getvalue()).decode()}}, {'type': 'text', 'text': question}]}]}
    t0 = time.time()
    req = urllib.request.Request(URL, json.dumps(body).encode(), {'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=900) as r: d = json.loads(r.read())
    CALLS.append(round(time.time() - t0, 1))
    return {'answer': (d['choices'][0]['message']['content'] or '').strip(), 'seconds': CALLS[-1]}
work = os.path.join(os.environ.get('TEMP', HERE), 'lb-sched-run'); os.makedirs(work, exist_ok=True)
g = dict(J=os.path.join, PANEL_DIR=work, plog=print, load_json=lambda p, d: d, save_json=lambda p, d: None, vision_files=lambda: True,
         vision_available=lambda: True, vision_ask=vision_ask, phone_count=lambda did: True, phone_op=lambda did, op, a: {}, panel_poll=lambda did, a: {},
         PHONE_CHANGES=(), CFG={})
part = os.path.join(ROOT, 'Panel', 'parts', '94c_schedule.py')
exec(compile(open(part, encoding='utf-8').read(), part, 'exec'), g)
g['SCHED_SCANS'] = work
today = g['_dt'].date(2026, 12, 7); right = wrong = total = 0; secs = []
for fn, truth in TRUTH.items():
    p = os.path.join(PHOTOS, fn); CALLS.clear(); t0 = time.time()
    print('\n== %s (%s, %s) ==' % (fn, MODEL, 'whole photo' if '--whole' in sys.argv else 'crop the row'))
    res = g['_sched_one'](p, NAME, today) if '--whole' in sys.argv else g['sched_read'](p, NAME, today, log=lambda m: print('   ' + m))
    got = sorted((s['date'], s['start'], s['end']) for s in res['shifts']); took = round(time.time() - t0, 1); secs.append(took)
    r_ = len(set(got) & set(truth)); w_ = len(set(got) - set(truth)); right += r_; wrong += w_; total += len(truth)
    print('   got   %s\n   truth %s\n   %d of %d right, %d wrong, %s s (%d vision calls: %s), problems: %s' % (got, truth, r_, len(truth), w_, took, len(CALLS), CALLS, res.get('problems') or 'none'))
print('\nSCORE %s %s: %d/%d right, %d wrong, %.0f s per photo' % (MODEL, 'whole' if '--whole' in sys.argv else 'crop', right, total, wrong, sum(secs) / len(secs)))
sys.exit(0 if right == total and not wrong else 1)
