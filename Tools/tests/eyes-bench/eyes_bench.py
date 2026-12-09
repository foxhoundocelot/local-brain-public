# eyes_bench.py - Dec 8: which LM Studio vision model makes the better Eyes seat (spots defects in game screenshots)?
# Sends each still of a bench folder (truth.json beside the pictures) to the Eyes PC's LM Studio the way the Eyes seat does
# (picture shrunk to 896 px, thinking off) with the Eyes instructions, and scores: defects caught (the answer names it: one of the
# item's words, and it is not "NONE"), false alarms on clean pictures, seconds per picture. Writes <folder>\bench_<model>.md.
#   python eyes_bench.py <folder> --model qwen/qwen3-vl-8b [--model google/gemma-4-12b ...] [--url http://THIN-LAPTOP:1234/v1/chat/completions] [--side 896]
import base64, io, json, os, sys, time, urllib.request, urllib.error
args = [a for a in sys.argv[1:] if not a.startswith('--')]
opt = lambda k, d: sys.argv[sys.argv.index(k) + 1] if k in sys.argv else d
FOLDER = args[0]; URL = opt('--url', 'http://THIN-LAPTOP:1234/v1/chat/completions'); SIDE = int(opt('--side', '896'))
MODELS = [sys.argv[i + 1] for i, a in enumerate(sys.argv) if a == '--model'] or ['qwen/qwen3-vl-8b']
SYS = ('You are Eyes, the seat that can SEE pictures in a group chat room inside Local-Brain. Answer as yourself only, in plain short sentences. '
       'Say what you actually see and anything that looks wrong or broken (missing, grey or untextured parts, holes, things floating or sunk, '
       'wrong size, things blocking the view, text you can read). If the pictures do not show what was asked, say so; never guess.')
Q = ('This is a screenshot from a 3D game being playtested; your job is to catch visual bugs. First write SEEN: and describe the '
     'picture in two short sentences (the scene, the HUD: health bars, compass, minimap top right, buttons at the bottom). Then write '
     'PROBLEMS: and list every visible bug, one per line, saying where it is: black or missing parts of the screen or HUD, a minimap '
     'that is black or empty, untextured or plain single-colour surfaces, the camera inside a wall or blocked, characters inside each '
     'other or inside walls, floating or sunk objects. People walking past the camera are not a bug. If nothing is broken write PROBLEMS: none')
QC = ('This is a screenshot from a 3D game being playtested (a cartoon style with simple flat colours: plain grass or walls are normal). '
      'Look carefully and answer each question about THIS picture with true or false. Answer with ONLY this JSON: '
      '{"world_black": the whole game view (not the HUD) is black or empty, '
      '"minimap_broken": the minimap in the top right corner is black, dark red or empty instead of showing a map, '
      '"camera_blocked": a wall or object right in front of the camera cuts across or blocks much of the view, '
      '"people_inside_each_other": two or more characters overlap or stand inside each other, '
      '"big_plain_surface": a big untextured single-colour surface (a dark wall with no detail) fills most of the view, '
      '"other": "any other clear bug in a few words, or empty"}')
FLAGS = ('world_black', 'minimap_broken', 'camera_blocked', 'people_inside_each_other', 'big_plain_surface')
CHECK = '--checklist' in sys.argv
def flags(a):
    t = a[a.find('{'):a.rfind('}') + 1]
    try: j = json.loads(t)
    except ValueError: return None
    return [k for k in FLAGS if j.get(k) is True or str(j.get(k)).lower() == 'true']
def problems(a):
    """the part after PROBLEMS:, '' when it says none"""
    i = a.upper().rfind('PROBLEMS')
    t = a[i + 8:].strip(' :*' + chr(10)) if i >= 0 else a
    return '' if t.strip(' .*').lower() in ('none', 'no problems', 'nothing') or t.lower().startswith('none') else t
truth = json.load(open(os.path.join(FOLDER, 'truth.json'), encoding='utf-8'))['items']
def img(p):
    from PIL import Image
    im = Image.open(p).convert('RGB'); im.thumbnail((SIDE, SIDE)); b = io.BytesIO(); im.save(b, 'JPEG', quality=85)
    return {'type': 'image_url', 'image_url': {'url': 'data:image/jpeg;base64,' + base64.b64encode(b.getvalue()).decode()}}
def ask(model, p):
    body = {'model': model, 'max_tokens': 400, 'temperature': 0.3, 'stream': False, 'reasoning_effort': 'none', 'chat_template_kwargs': {'enable_thinking': False},
            'messages': [{'role': 'system', 'content': SYS}, {'role': 'user', 'content': [img(p), {'type': 'text', 'text': QC if CHECK else Q}]}]}
    t0 = time.time()
    for n in range(3):                                   # a model swap in LM Studio can answer 400 for a moment
        try:
            with urllib.request.urlopen(urllib.request.Request(URL, json.dumps(body).encode(), {'Content-Type': 'application/json'}), timeout=900) as r: d = json.loads(r.read()); break
        except urllib.error.HTTPError:
            if n == 2: raise
            time.sleep(30); t0 = time.time()
    return (d['choices'][0]['message'].get('content') or '').strip(), time.time() - t0
summary = []
for model in MODELS:
    rows, caught, alarms, secs = [], 0, 0, []
    print('== %s' % model); ask(model, os.path.join(FOLDER, sorted(truth)[0]))       # loads the model first: the load time is not counted
    for fn, t in sorted(truth.items()):
        a, s = ask(model, os.path.join(FOLDER, fn)); secs.append(s)
        if CHECK:
            fs = flags(a) or []; said = bool(fs)
            hit = t.get('flag') in fs if t['kind'] == 'defect' else False
        else: pr = problems(a); said = bool(pr); hit = said and any(w in pr.lower() for w in t['words'])
        if t['kind'] == 'defect':
            caught += hit; v = 'caught' if hit else ('missed' if not said else 'said something else')
        else:
            v = 'false alarm' if said else 'ok (NONE)'; alarms += said
        rows.append((fn, t['kind'], t.get('what', ''), v, round(s), a.replace('\n', ' / ')[:300])); print('  %-24s %-7s %-20s %4.0fs  %s' % (fn, t['kind'], v, s, a.replace('\n', ' / ')[:140]))
    nd = sum(1 for t in truth.values() if t['kind'] == 'defect'); nc = len(truth) - nd
    summary.append((model, caught, nd, alarms, nc, sum(secs) / len(secs)))
    with open(os.path.join(FOLDER, 'bench_%s%s.md' % (model.replace('/', '_'), '_checklist' if CHECK else '')), 'w', encoding='utf-8') as f:
        f.write('# Eyes bench: %s\n\nDefects caught %d of %d, false alarms %d of %d clean, %.0f s a picture (side %d px).\n\n| Still | Kind | What | Verdict | s | Answer |\n|---|---|---|---|---|---|\n' % (model, caught, nd, alarms, nc, sum(secs) / len(secs), SIDE))
        for r in rows: f.write('| %s | %s | %s | %s | %s | %s |\n' % tuple(str(x).replace('|', '/') for x in r))
print('\nSUMMARY')
for m, c, nd, fa, nc, s in summary: print('  %-22s defects caught %d/%d, false alarms %d/%d, %.0f s a picture' % (m, c, nd, fa, nc, s))
