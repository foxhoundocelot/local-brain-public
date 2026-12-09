# eyes_turn.py - Dec 8: one Eyes-style room turn (the seat's instructions + EYES_CHECK from 90w_room_pull.py, pictures at 896 px)
# to the Eyes PC's LM Studio. python eyes_turn.py <90w_room_pull.py> <model> <bench picture> [...]
import ast, base64, io, json, sys, time, urllib.request
from PIL import Image
src = open(sys.argv[1], encoding='utf-8').read()
EC = next(ast.literal_eval(n.value) for n in ast.parse(src).body if isinstance(n, ast.Assign) and getattr(n.targets[0], 'id', '') == 'EYES_CHECK')
sysm = ('You are Eyes, the seat that can SEE pictures in a group chat room inside Local-Brain, the owner\'s home AI cluster. Lines look like '
        '"[Name] text". Answer as yourself only, in plain short sentences, without a "[Eyes]" prefix. Say what you actually see and anything '
        'that looks wrong or broken (missing, grey or untextured parts, holes, things floating or sunk, wrong size, things blocking the '
        'view, text you can read). If the pictures do not show what was asked, say so; never guess. ' + EC)
B = 'C:/LocalAI/Staged/schedule-eyes/bench/'
def img(p):
    im = Image.open(p).convert('RGB'); im.thumbnail((896, 896)); b = io.BytesIO(); im.save(b, 'JPEG', quality=85)
    return {'type': 'image_url', 'image_url': {'url': 'data:image/jpeg;base64,' + base64.b64encode(b.getvalue()).decode()}}
content = [{'type': 'text', 'text': '[Owner] PULL SHOTS kz44\n[Room] 3 shots pulled.\n[Owner] eyes, anything broken in these?'}]
for f in sys.argv[3:]: content += [{'type': 'text', 'text': 'Picture %s:' % f}, img(B + f)]
content.append({'type': 'text', 'text': 'Your turn, Eyes.'})
body = {'model': sys.argv[2], 'messages': [{'role': 'system', 'content': sysm}, {'role': 'user', 'content': content}], 'max_tokens': 700, 'temperature': 0.3,
        'stream': False, 'reasoning_effort': 'none', 'chat_template_kwargs': {'enable_thinking': False}}
t0 = time.time()
with urllib.request.urlopen(urllib.request.Request('http://THIN-LAPTOP:1234/v1/chat/completions', json.dumps(body).encode(), {'Content-Type': 'application/json'}), timeout=1500) as r:
    d = json.loads(r.read())
print(round(time.time() - t0), 's\n', d['choices'][0]['message']['content'])
