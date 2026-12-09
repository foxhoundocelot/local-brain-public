# ----------------------------------------------------------------------------- Block F5: job skills (BUILD-TASKS-F.md)
# A job skill = reusable instructions for one kind of job, plus (optional) a finished example to copy the shape of.
#   C:\LocalAI\Skills\<id>\skill.md   (first lines "name: ..." and "when: <one sentence>", a blank line, then the instructions)
#                         example.md (optional: "a finished one looks like this")
# The chat picks the best-matching skill for each message by word overlap with its name and "when" line (no extra model
# call); the page shows it as a chip with an x, and a picker can force one. Agents use "skill: <id>" in their file.
# (user_skills() is something else: what the person already knows. Everything here is jobskill_*.)
JOBSKILL_DIR = J(ROOT, 'Skills')
JOBSKILL_CAP = 6000
JOBSKILL_MIN = 2.0          # the overlap score a skill needs before it is used without being picked
JOBSKILL_SEED = {
    'unity-prop': ('''name: Unity prop for the asset queue
when: making, describing or queueing a 3D prop, item, building or character asset for Unity or the asset queue

Write the asset the way the asset queue wants it, one asset per line:
- short_name: lowercase, underscores, no spaces (e.g. wooden_crate_small).
- height in metres, measured on the real thing (a door is 2.1, a crate 0.6, a person 1.75).
- what it looks like in one sentence: shape, material, colour, wear. Front view unless it only reads from the side.
- the set it belongs to and the style (HD voxel unless he says otherwise).
Never add text, logos or brand names to the look. If something is unclear (size, era, set), ask one short question.
If he asks to queue it, use the queue tool; otherwise give the lines so he can paste them.''',
                   '''short_name: wooden_crate_small | height: 0.6 | look: square pine crate, dark iron corner brackets, scuffed edges, one plank cracked | set: warehouse_props | style: HD voxel
short_name: street_lamp_1950s | height: 4.2 | look: tall cast-iron lamp post, single glass lantern head, flaking green paint | set: city_1950s | style: HD voxel'''),
    'esp32-flash': ('''name: ESP32 build and flash (PlatformIO)
when: building, flashing, uploading or debugging firmware on an ESP32, ESP32-S3 or RP2040 board with PlatformIO

He knows electronics and C++; skip the basics. Give the exact steps:
1. The platformio.ini lines that matter (board, framework, upload_speed, monitor_speed, build_flags), only what changes.
2. The commands: pio run, pio run -t upload --upload-port COMx, pio device monitor -b 115200.
3. If it will not connect: hold BOOT, tap EN/RESET, release BOOT (S3: USB-CDC on boot flag if using native USB).
4. Name the one most likely cause of the error he shows, then the next one. Quote the error line you are reading.
Keep it short: commands in code blocks, one line of why each.''',
                    '''**Change in platformio.ini**
```ini
board = esp32-s3-devkitc-1
build_flags = -DARDUINO_USB_CDC_ON_BOOT=1
monitor_speed = 115200
```
**Build and flash**
```
pio run -t upload --upload-port COM7
pio device monitor -b 115200
```
Most likely cause of "Failed to connect": the board is not in download mode. Hold BOOT, tap RESET, let go of BOOT, run upload again.'''),
    'explain-like-teacher': ('''name: Explain like a patient teacher
when: he asks how something works, wants to learn, asks to be taught or walked through a concept or tool step by step

He learns hands-on: he wants to do it himself and understand why.
- Start with the one-sentence idea, then a small thing he can try right now.
- Give him the steps or the command to run himself, not a finished black box. Explain each step in one plain line.
- Use his world for examples (electronics repair, ESP32, Unity, his PCs) when they fit.
- End with one thing to check that proves it worked, and one next step to try.
No walls of theory; no talking down. If he already knows a part, skip it.''',
                             '''**The idea:** a pull-up resistor keeps an input pin at a known HIGH until the button pulls it LOW.

**Try it now:** wire a button from GPIO 4 to GND, then:
```cpp
pinMode(4, INPUT_PULLUP);   // the chip's own ~45k pull-up
Serial.println(digitalRead(4));
```
Press and release: you should see 1, then 0, then 1.

**Why:** without the pull-up the pin floats and reads noise.

**Check it worked:** the value only changes when you press. **Next:** add a 10 ms debounce and count presses.'''),
}


def jobskill_seed():
    os.makedirs(JOBSKILL_DIR, exist_ok=True)
    if load_json(J(JOBSKILL_DIR, '_seeded.json'), None): return
    for sid, (text, ex) in JOBSKILL_SEED.items():
        d = J(JOBSKILL_DIR, sid)
        if os.path.isdir(d): continue
        os.makedirs(d, exist_ok=True)
        with open(J(d, 'skill.md'), 'w', encoding='utf-8') as f: f.write(text + '\n')
        if ex:
            with open(J(d, 'example.md'), 'w', encoding='utf-8') as f: f.write(ex + '\n')
    save_json(J(JOBSKILL_DIR, '_seeded.json'), {'at': time.strftime('%Y-%m-%d %H:%M'), 'ids': list(JOBSKILL_SEED)})


def jobskill_id(x): return re.sub(r'[^a-z0-9-]', '', str(x or '').lower().replace(' ', '-'))[:40].strip('-')


def jobskill_load(sid):
    sid = jobskill_id(sid)
    if not sid: return None
    d = J(JOBSKILL_DIR, sid)
    try:
        with open(J(d, 'skill.md'), encoding='utf-8') as f: text = f.read()
    except OSError: return None
    head, _, body = text.partition('\n\n')
    s = {'id': sid, 'name': sid, 'when': '', 'body': body.strip(), 'text': text, 'example': '', 'enabled': True}
    for line in head.splitlines():
        k, _, v = line.partition(':'); k = k.strip().lower()
        if k == 'name': s['name'] = v.strip()[:80]
        elif k == 'when': s['when'] = v.strip()[:400]
        elif k == 'enabled' and v.strip().strip('"').strip("'").lower() in ('false', 'no', 'off', '0'): s['enabled'] = False   # audit A84
    if not s['body'] and not s['when']: s['body'] = text.strip()
    try:
        with open(J(d, 'example.md'), encoding='utf-8') as f: s['example'] = f.read().strip()
    except OSError: pass
    return s


def jobskill_list(include_off=False):
    # audit A84: a skill with "enabled: false" in its header (the importer writes that when it warned about the file) is not
    # picked for chats or agents; the Skills page still lists it (include_off) so the owner can read it and take the line out.
    jobskill_seed()
    out = []
    for d in sorted(os.listdir(JOBSKILL_DIR)):
        if d.startswith(('_', '.')) or not os.path.isdir(J(JOBSKILL_DIR, d)): continue
        s = jobskill_load(d)
        if s and (include_off or s.get('enabled', True)): out.append(s)
    return out


def jobskill_score(s, text):
    """word overlap between a message and a skill's name + when line (idf-ish: rarer words count more)"""
    want = set(lib_words(s['name'] + ' ' + s['when'] + ' ' + s['id'].replace('-', ' ')))
    got = lib_words(text or '')
    if not want or not got: return 0.0
    hits = [w for w in set(got) if w in want or (len(w) > 4 and any(x.startswith(w[:5]) for x in want))]
    return round(sum(1.0 + min(len(w), 10) / 10.0 for w in hits), 2)


def jobskill_pick(text):
    best, bs = None, 0.0
    for s in jobskill_list():
        sc = jobskill_score(s, text)
        if sc > bs: best, bs = s, sc
    return (best, bs) if best and bs >= JOBSKILL_MIN else (None, bs)


def jobskill_prompt(s):
    t = 'Job skill "%s" (instructions for this kind of job; follow them):\n%s' % (s['name'], s['body'])
    if s.get('example'): t += '\n\nA finished one looks like this (copy its shape and level of detail, not its content):\n' + s['example']
    return t[:JOBSKILL_CAP]


def jobskill_save(sid, text, example=None, new=False):
    sid = jobskill_id(sid)
    if not sid: raise RuntimeError('Give the skill a short id (letters, numbers, dashes).')
    if len(str(text or '').strip()) < 20: raise RuntimeError('A skill needs instructions (at least a sentence).')
    d = J(JOBSKILL_DIR, sid)
    if new and os.path.isdir(d): raise RuntimeError('A skill called %s already exists.' % sid)
    os.makedirs(d, exist_ok=True)
    for fn in ('skill.md', 'example.md'):
        fp = J(d, fn)
        if os.path.isfile(fp):
            od = J(JOBSKILL_DIR, '_old'); os.makedirs(od, exist_ok=True)
            shutil.copy2(fp, J(od, '%s-%s-%s' % (sid, time.strftime('%Y%m%d-%H%M%S'), fn)))
    with open(J(d, 'skill.md'), 'w', encoding='utf-8') as f: f.write(str(text).strip() + '\n')
    if example is not None:
        if str(example).strip():
            with open(J(d, 'example.md'), 'w', encoding='utf-8') as f: f.write(str(example).strip() + '\n')
        elif os.path.isfile(J(d, 'example.md')): os.remove(J(d, 'example.md'))
    return {'message': 'Saved.', 'id': sid}


def jobskill_delete(sid):
    sid = jobskill_id(sid); d = J(JOBSKILL_DIR, sid)
    if not sid or not os.path.isdir(d): raise RuntimeError('No such skill.')
    od = J(JOBSKILL_DIR, '_old'); os.makedirs(od, exist_ok=True)
    shutil.move(d, J(od, '%s-%s' % (sid, time.strftime('%Y%m%d-%H%M%S'))))
    return {'message': 'Moved to Skills\\_old (nothing deleted).'}


def _fx_skill(b, q, last, parts, st):
    """b['skill']: an id = use that one; '' or 'off' = none; missing = pick by the message"""
    if not is_owner() and cur_user() == GUEST_ID: return
    want = b.get('skill')
    if want in ('', 'off', None) and 'skill' in b: return
    s = jobskill_load(want) if want else jobskill_pick(last)[0]
    if s:
        st('Using the job skill: %s' % s['name'])
        parts.append(jobskill_prompt(s))
FX_PARTS.append(('skill', _fx_skill))


# agents: a "skill: <id>" line in the agent file adds that skill to its playbook
_agent_load_before_f5 = agent_load
def agent_load(aid):
    a = _agent_load_before_f5(aid)
    if not a: return a
    head = a.get('text', '').partition('\n\n')[0]
    for line in head.splitlines():
        k, _, v = line.partition(':'); k = k.strip().lower(); v = v.strip()
        if k == 'skill' and v:
            s = jobskill_load(v)
            if s: a['skill'] = s['id']; a['playbook'] = a['playbook'] + '\n\n' + jobskill_prompt(s)
        elif k == 'model' and v: a['model'] = v[:160]            # F10: hub:<file> or node:<id>:<model>
        elif k == 'project' and v: a['project'] = jobskill_id(v)  # F9
    return a


def _r_skills(h, q):
    g = lambda k: (q.get(k) or [''])[0]
    if g('pick') or 'q' in q:
        s, sc = jobskill_pick(g('q'))
        return {'skill': {'id': s['id'], 'name': s['name']} if s else None, 'score': sc}
    return {'skills': [dict({k: s[k] for k in ('id', 'when', 'text', 'example', 'enabled')}, name=s['name'] + ('' if s.get('enabled', True) else ' (OFF: enabled: false)'))
                       for s in jobskill_list(include_off=True)], 'folder': JOBSKILL_DIR, 'min': JOBSKILL_MIN}


def _r_skills_post(h, b):
    a = b.get('action')
    if a in ('save', 'new'): return jobskill_save(b.get('id'), b.get('text'), b.get('example'), new=a == 'new')
    if a == 'delete': return jobskill_delete(b.get('id'))
    raise RuntimeError('Unknown action.')

ext_route('GET', '/api/f/skills', _r_skills)
ext_route('POST', '/api/f/skills', _r_skills_post)
ext_route('GET', '/f/skills.js', lambda h, q: ('FILE', J(HERE, 'ui', 'f_skills.js')))
ext_page_script('/f/skills.js')
