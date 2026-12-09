# 90w_room_pull.py - Board Rooms: the playtest doorway and the Eyes seat (Dec 4 2026, board-pull chat).
# Builds on parts\90s_room.py (the room, seats, turns) and parts\90u_board.py (presets, pictures, Dispatch).
#
#   - Eyes (@eyes, also @thin / @vision): Gemma 4 12B (Q4_K_M, spills into RAM) in LM Studio on the MSI Thin (a Neuron, CFG room_eyes_pc / room_eyes_model).
#     Dec 8: answers a defect checklist per picture first (CFG room_eyes_check): free text flagged every clean shot as broken.
#     A free seat that SEES: it gets the newest room pictures (up to 4, made smaller) with a short slice of the talk. When it is
#     online it also writes the picture descriptions every seat reads (the Dell's own vision checker is the fallback).
#     Measured Dec 4 (thinking off; with it on E4B spent all its tokens thinking): E4B ~80 s a picture but weak; Qwen3-VL 8B ~150 s,
#     best on single shots; Gemma 4 12B ~150 s, best on contact sheets (found the empty RV park lot). Sheets go at full size.
#   - the doorway: any seat (Minerva too) or the owner writes a command ALONE on a line and the room fetches it for everyone:
#       LIST SHOTS [word]                    the newest test shot sets (Claude-Tasks\*-shots, *-video, out\<job>-unity-*, N:\KC Screenshots)
#       PULL SHOTS <set|newest> [word]       a contact sheet (up to 16 shots, numbered) + up to 3 shots whose names hold the word
#       PULL SHOT <set> <word|number>        up to 4 single shots at full size
#       LIST VIDEO                           the newest video tours (Claude-Tasks\*-video)
#       PULL VIDEO <set|newest> [m:ss]       8 frames around that time of full.mp4 (or 16 across the tour) + its bug_report.md
#       LIST NOTES [word]                    the newest notes files (Handoff, the video bug reports, his shots.txt files)
#       PULL NOTES <word|newest>             the newest notes file(s) that match, whole (a big file: its top part + its sections)
#       PULL FILE <path> [#section]          one text file (.md .txt .yaml .json .log .csv), or one section of it
#     Read only. Pictures are COPIED into the room's attachments folder; the playtest folders stay where they are. The plan seats
#     (agy, claude) may open that folder. Private files (Keys, settings, anything the plans inbox may not read) are refused.
#     Up to 3 commands per answer; then the seat that asked gets one more turn to look (an AI-to-AI turn: it counts toward the cap).
#     Pulled notes go to every seat of the room, online seats too (his ask: "any model in the board room"); CFG room_pull_share
#     False keeps them to Minerva / Thoth / Eyes like the library passages.
#   - auto notes (the Bug Fix preset, meta key auto_notes): each of his messages first brings the newest file whose name holds each
#     pattern (KC-open-list, KC-ISSUES, bug_report), when the room does not have that version yet.
import shutil as _pull_shutil, io as _pull_io, math as _pull_math, urllib.request as _pull_url
CFG.setdefault('room_eyes_pc', site('cluster.eyes_pc', '') or '')   # the PC with LM Studio for Eyes (site.json cluster.eyes_pc; Dec 4 modular-core)
CFG.setdefault('room_eyes_model', 'google/gemma-4-12b')         # Dec 4 test on the Thin: best of E4B / Qwen3-VL 8B / 12B on contact sheets.
                                                                 # Dec 8 defect bench (Tools	ests\eyes-bench): with the checklist below Gemma 4 12B 4/6 defects,
                                                                 # 0/9 false alarms, ~100 s; Qwen3-VL 8B ('qwen/qwen3-vl-8b') 3/6, 0/9, ~80 s. Free text: 9/9 false alarms.
CFG.setdefault('room_eyes_check', True)                          # Dec 8: Eyes answers the defect checklist for each picture first (off = the old free-text look)
EYES_CHECK = ('For EACH picture, first write one checklist line: "Picture <name>: world_black=true/false, minimap_broken=true/false, '
              'camera_blocked=true/false, people_inside_each_other=true/false, big_plain_surface=true/false". world_black = the whole game '
              'view (not the HUD) is black or empty; minimap_broken = the minimap in the top right is black, dark red or empty instead of a map; '
              'camera_blocked = a wall or object right in front of the camera cuts across or blocks much of the view; people_inside_each_other = '
              'two or more characters overlap or stand inside each other; big_plain_surface = a big untextured single-colour surface fills most '
              'of the view. The game has a cartoon style with simple flat colours: plain grass or walls are normal, not a bug. People walking past '
              'the camera are not a bug. After the checklist lines, say in plain short sentences only the problems you marked true (or that '
              'nothing looks broken), then answer what the room asked.')
CFG.setdefault('room_pull_share', True)
CFG.setdefault('room_pull_shots', [J(ROOT, 'Claude-Tasks'), 'N:\\KC Screenshots', 'N:\\KC Screenshots\\_claude-tests'])
CFG.setdefault('room_pull_notes', [J(ROOT, 'Handoff')])
PULL_TEXT_EXT = ('.md', '.txt', '.yaml', '.yml', '.json', '.log', '.csv')
PULL_NOTE_EXT = ('.md', '.txt', '.yaml', '.yml')
PULL_DOC_MAX, PULL_DOC_ONLINE = 12000, 4000      # characters of a pulled file sent to a local seat / an online seat
PULL_SHEET_N, PULL_PICK_N, PULL_PER_ANSWER = 16, 3, 3
PULL_CACHE = {'sets': (0, []), 'notes': (0, [])}
PULL_RE = re.compile(r'^[ \t>*`_-]*(PULL|LIST)[ \t]+(SHOTS|SHOT|VIDEOS|VIDEO|NOTES|NOTE|FILE)\b[ \t:]*(.*?)[ \t*`_]*$', re.M)

ROOM_SEATS['eyes'] = {'name': 'Eyes', 'alias': ('thin', 'vision'), 'paid': False,
                      'what': 'sees pictures: Gemma 4 12B on the MSI Thin, free, slow (2 to 3 minutes a picture)'}
if 'eyes' not in ROOM_ORDER: ROOM_ORDER = ROOM_ORDER[:2] + ('eyes',) + ROOM_ORDER[2:]
for _ra in ('eyes',) + ROOM_SEATS['eyes']['alias']: ROOM_HANDLE[_ra] = 'eyes'
ROOM_PRESETS['bugfix'] = {
    'name': 'Bug Fix', 'checked': ['minerva', 'eyes', 'agy-opus'], 'cap': 5, 'libs': ['Project-Notes', 'Archive'],
    'auto_notes': ['KC-open-list', 'KC-ISSUES', 'bug_report'],
    'roles': {'minerva': 'notes keeper: pull the newest notes, shots and videos with PULL lines and pass the facts along',
              'eyes': 'eyes: say what the pulled shots and video frames show and what looks wrong',
              'agy-opus': 'fixer: work out the cause of each bug and the smallest fix, with file names'},
    'brief': 'Playtest bug fixing for the KC game. Pull the newest test shots, video frames and notes (PULL lines), find what is broken, '
             'agree the fix. Nothing is built or changed from here.'}


# ----------------------------------------------------------------------------- the commands
def room_pull_help_playtest(R, seat):
    """the doorway as the seats are told it (added to the core room commands help, 90v_room_cmds.py)"""
    t = (' The room has a read-only doorway to the playtest files. Write a command ALONE on its own line and the room fetches it for '
         'everyone, then you get one more turn to look: LIST SHOTS [word] | PULL SHOTS <set or newest> [word] (a numbered contact sheet) | '
         'PULL SHOT <set> <word or number> | LIST VIDEO | PULL VIDEO <set or newest> [m:ss] (frames, and the video\'s bug report) | '
         'LIST NOTES [word] | PULL NOTES <word or newest> | PULL FILE <full path> [#section]. At most 3 per answer. Fetch what you need '
         'instead of guessing, and do not fetch what is already in the room.')
    if seat != 'eyes' and 'eyes' in (R.get('checked') or []):
        t += ' Pictures come with a description from Eyes; to ask about a picture, tag @eyes.'
    return t


def room_pull_ok(path):
    """may the doorway read this file? Inside C:\\LocalAI by the plans inbox rule, or inside one of the playtest folders; never
    the Keys folder or the private settings files"""
    full = os.path.realpath(path); low = full.lower().replace('/', '\\')
    if '\\keys\\' in low or os.path.basename(low) in ROOM_PRIVATE: return False
    if inside(full, ROOT): return room_attach_ok(full)
    b = os.path.basename(low)                                            # outside C:\LocalAI: the same name rules as plan_read_ok
    if re.search(r'(^|[^a-z])key([^a-z]|$)', b) or any(w in b for w in ('secret', 'token', '.env', 'password', 'apikey', 'api_key')): return False
    roots = list(CFG.get('room_pull_shots') or []) + list(CFG.get('room_pull_notes') or [])
    try: return os.path.isfile(full) and any(inside(full, os.path.realpath(r)) for r in roots)
    except Exception: return False


def _pull_pics(d):
    try: return sorted(n for n in os.listdir(d) if n.lower().endswith(ROOM_PIC_EXT) and os.path.isfile(J(d, n)))
    except OSError: return []


def pull_sets(force=False):
    """the test shot sets, newest first: [{name, kind ('shots' | 'video' | 'unity'), dir, files (names in dir), t, where}]. 60 s cache."""
    at, sets = PULL_CACHE['sets']
    if not force and time.time() - at < 60: return sets
    out = []
    for root in CFG.get('room_pull_shots') or []:
        if not os.path.isdir(root): continue
        try: names = os.listdir(root)
        except OSError: continue
        if os.path.basename(os.path.normpath(root)).lower() == 'claude-tasks':
            for n in names:
                d = J(root, n)
                if not os.path.isdir(d): continue
                low = n.lower()
                if low.endswith('-shots'): kind, name = 'shots', n[:-6]
                elif low.endswith('-video'): kind, name = 'video', n[:-6]
                else: continue
                files = _pull_pics(d)
                if kind == 'video' and not files: files = ['frames\\' + f for f in _pull_pics(J(d, 'video', 'frames'))]
                if files: out.append({'name': name, 'kind': kind, 'dir': d, 'files': files, 't': os.path.getmtime(d), 'where': d})
            od = J(root, 'out'); tags = {}
            for f in glob.glob(J(od, '*-unity-*.png')):
                b = os.path.basename(f); tags.setdefault(b.split('-unity-')[0], []).append(b)
            for tag, fs in tags.items():
                t = max(os.path.getmtime(J(od, x)) for x in fs[-3:])
                out.append({'name': tag, 'kind': 'unity', 'dir': od, 'files': sorted(fs), 't': t, 'where': J(od, tag + '-unity-*.png')})
        else:
            for n in names:
                d = J(root, n)
                if n.startswith('_') or not os.path.isdir(d): continue
                files = _pull_pics(d)
                if files: out.append({'name': n, 'kind': 'shots', 'dir': d, 'files': files, 't': os.path.getmtime(d), 'where': d})
    out.sort(key=lambda s: -s['t'])
    PULL_CACHE['sets'] = (time.time(), out)
    return out


def pull_find_set(q, kinds):
    q = str(q or '').strip().lower()
    S = [s for s in pull_sets() if s['kind'] in kinds]
    if not S: return None
    if q in ('', 'newest', 'latest', 'last', 'new'): return S[0]
    return next((s for s in S if s['name'].lower() == q), None) or next((s for s in S if q in s['name'].lower()), None)


def _pull_words(t): return [w for w in re.findall(r'[a-z0-9]+', str(t or '').lower()) if w not in ('the', 'a', 'and', 'of', 'in', 'for')]


def _pull_spread(items, n):
    """n items spread evenly over the list, in order"""
    if len(items) <= n: return list(items)
    return [items[int(i * (len(items) - 1) / (n - 1))] for i in range(n)]


def pull_store(R, src=None, data=None, name='picture.jpg'):
    """a copy of a picture in the room's attachments folder -> its name there. Too big: saved again smaller as a JPEG."""
    if data is None:
        with open(src, 'rb') as f: data = f.read()
    if len(data) > ROOM_PIC_MAX:
        try:
            from PIL import Image
            im = Image.open(_pull_io.BytesIO(data)).convert('RGB'); im.thumbnail((1920, 1920))
            b = _pull_io.BytesIO(); im.save(b, 'JPEG', quality=85); data = b.getvalue(); name = os.path.splitext(name)[0] + '.jpg'
        except Exception: raise ValueError('%s is larger than %d MB.' % (name, ROOM_PIC_MAX // 1048576))
    d = room_att_dir(R['id']); os.makedirs(d, exist_ok=True)
    safe = re.sub(r'[^A-Za-z0-9._-]', '_', name)[-60:]
    rel = '%s-%s' % (time.strftime('%m%d-%H%M%S'), safe); n = 1
    while os.path.exists(J(d, rel)): n += 1; rel = '%s-%d-%s' % (time.strftime('%m%d-%H%M%S'), n, safe)
    with open(J(d, rel), 'wb') as f: f.write(data)
    return rel


def pull_sheet(paths, labels, cols=4, tw=384, th=216):
    """one contact sheet (JPEG bytes): the pictures in a grid, each with its number and name in the corner"""
    from PIL import Image, ImageDraw
    rows = max(1, int(_pull_math.ceil(len(paths) / float(cols))))
    sheet = Image.new('RGB', (cols * tw, rows * th), (18, 18, 22)); dr = ImageDraw.Draw(sheet)
    for i, (p, lab) in enumerate(zip(paths, labels)):
        x, y = (i % cols) * tw, (i // cols) * th
        try:
            im = Image.open(p).convert('RGB'); im.thumbnail((tw - 4, th - 4))
            sheet.paste(im, (x + (tw - im.width) // 2, y + (th - im.height) // 2))
        except Exception: dr.text((x + 8, y + th // 2), 'could not open', fill=(255, 90, 90))
        lab = lab[:46]
        dr.rectangle([x + 2, y + 2, x + 10 + 6 * len(lab), y + 16], fill=(0, 0, 0)); dr.text((x + 6, y + 3), lab, fill=(255, 220, 60))
    b = _pull_io.BytesIO(); sheet.save(b, 'JPEG', quality=85)
    return b.getvalue()


def pull_add(R, text, files=None, doc='pull'):
    """a doorway line: a room line every seat is sent (doc), with its pictures (files)"""
    return room_add(R, 'room', text, files=files, doc=doc)


# ----------------------------------------------------------------------------- shots and video
def pull_list_shots(R, arg, kinds=('shots', 'unity', 'video')):
    w = _pull_words(arg)
    S = [s for s in pull_sets(True) if s['kind'] in kinds and all(x in (s['name'] + ' ' + s['where']).lower() for x in w)][:14]
    if not S: pull_add(R, 'LIST %s: no test shot sets%s.' % ('VIDEO' if kinds == ('video',) else 'SHOTS', (' matching "%s"' % arg) if arg else '')); return []
    pull_add(R, 'Test %s, newest first (name: when, how many, where):\n%s' % ('video tours' if kinds == ('video',) else 'shot sets', '\n'.join(
        '%s%s: %s, %d pictures, %s' % (s['name'], ' (video)' if s['kind'] == 'video' else '', time.strftime('%m-%d %H:%M', time.localtime(s['t'])),
                                       len(s['files']), s['where']) for s in S)))
    return []


def pull_shots(R, arg, single=False):
    parts = str(arg or '').split(None, 1)
    q = parts[0] if parts else ''
    s = pull_find_set(q, ('shots', 'unity')) or pull_find_set(q, ('video',))      # kz45f-shots before kz45f-video
    if not s: raise ValueError('no shot set called "%s" (LIST SHOTS shows them)' % (parts[0] if parts else ''))
    word = parts[1] if len(parts) > 1 else ''
    files = s['files']; w = _pull_words(word)
    hit = [f for f in files if all(x in f.lower() for x in w)] if w else []
    if single:
        if word.strip().isdigit() and 1 <= int(word) <= len(files): hit = [files[int(word) - 1]]
        if not hit: raise ValueError('no shot in %s matches "%s"' % (s['name'], word))
        got = [pull_store(R, J(s['dir'], f), name='%s-%s' % (s['name'], os.path.basename(f))) for f in hit[:ROOM_PIC_N]]
        pull_add(R, 'Pulled %d shot(s) from %s (%s): %s%s' % (len(got), s['name'], s['where'], ', '.join(os.path.basename(f) for f in hit[:ROOM_PIC_N]),
                                                            ' (%d more match)' % (len(hit) - ROOM_PIC_N) if len(hit) > ROOM_PIC_N else ''), files=got, doc='shots ' + s['name'])
        return got
    pick = _pull_spread(hit or files, PULL_SHEET_N)
    labels = ['#%d %s' % (files.index(f) + 1, os.path.splitext(os.path.basename(f))[0]) for f in pick]
    got = []
    try: got.append(pull_store(R, data=pull_sheet([J(s['dir'], f) for f in pick], labels), name='%s-sheet.jpg' % s['name']))
    except ImportError: pass                                              # no Pillow: the single shots only
    got += [pull_store(R, J(s['dir'], f), name='%s-%s' % (s['name'], os.path.basename(f))) for f in (hit or ([] if got else pick))[:PULL_PICK_N]]
    txt = 'Pulled from %s (%s, %d pictures, %s)%s: a contact sheet of %d, numbered as in the set:\n%s' % (
        s['name'], s['kind'], len(files), s['where'], (' matching "%s"' % word) if hit else (' (nothing matched "%s", so spread over the set)' % word) if w else '',
        len(pick), '; '.join(labels))
    if hit[:PULL_PICK_N]: txt += '\nAnd at full size: ' + ', '.join(os.path.basename(f) for f in hit[:PULL_PICK_N])
    txt += '\n(PULL SHOT %s <number or word> brings one at full size.)' % s['name']
    shots_txt = J(s['dir'], 'shots.txt')                                 # his own playtest folders carry a shots.txt
    if os.path.isfile(shots_txt):
        try:
            with open(shots_txt, encoding='utf-8', errors='replace') as f: st = f.read(3000).strip()
            if st: txt += '\n\nshots.txt of that set:\n' + st
        except OSError: pass
    pull_add(R, txt, files=got, doc='shots ' + s['name'])
    return got


def _pull_secs(t):
    m = re.match(r'^(?:(\d+):)?(\d+)(?::(\d+))?(?:\.(\d+))?$', str(t or '').strip())
    if not m: return None
    a, b, c = m.group(1), m.group(2), m.group(3)
    secs = (int(a) * 3600 + int(b) * 60 + int(c)) if (a and c) else (int(a) * 60 + int(b)) if a else (int(b) * 60 + int(c)) if c else int(b)
    return secs + (float('0.' + m.group(4)) if m.group(4) else 0)


def pull_video(R, arg):
    parts = str(arg or '').split()
    at = _pull_secs(parts[-1]) if parts and ':' in parts[-1] else None
    name = ' '.join(parts[:-1] if at is not None else parts)
    s = pull_find_set(name, ('video',))
    if not s: raise ValueError('no video tour called "%s" (LIST VIDEO shows them)' % name)
    mp4 = J(s['dir'], 'video', 'full.mp4'); got = []
    if at is not None:
        exe = ffmpeg_exe()
        if not exe or not os.path.isfile(mp4): raise ValueError('%s has no full.mp4 (or ffmpeg is missing): PULL VIDEO %s without a time gives frames across the tour' % (s['name'], s['name']))
        tmp = tempfile.mkdtemp(prefix='lb-pull-')
        try:
            start = max(0.0, at - 2.0)
            subprocess.run([exe, '-v', 'error', '-ss', '%.2f' % start, '-i', mp4, '-t', '4', '-vf', 'fps=2,scale=640:-2', J(tmp, 'f%02d.jpg')],
                           capture_output=True, timeout=180, creationflags=NOWIN, stdin=subprocess.DEVNULL)
            fr = sorted(glob.glob(J(tmp, 'f*.jpg')))[:8]
            if not fr: raise ValueError('no frames came out of %s at %s' % (os.path.basename(mp4), parts[-1]))
            fmt = lambda x: '%d:%04.1f' % (int(x // 60), x % 60)
            labels = [fmt(start + i * 0.5) for i in range(len(fr))]
            got.append(pull_store(R, data=pull_sheet(fr, labels, cols=4, tw=480, th=270), name='%s-video-%s.jpg' % (s['name'], parts[-1].replace(':', 'm'))))
        finally: _pull_shutil.rmtree(tmp, ignore_errors=True)
        txt = 'Pulled 8 frames of the %s video tour, %s to %s (half a second apart, run time of full.mp4).' % (s['name'], labels[0], labels[-1])
    else:
        pick = _pull_spread(s['files'], PULL_SHEET_N)
        labels = ['#%d %s' % (s['files'].index(f) + 1, os.path.splitext(os.path.basename(f))[0]) for f in pick]
        got.append(pull_store(R, data=pull_sheet([J(s['dir'], f) for f in pick], labels), name='%s-video-sheet.jpg' % s['name']))
        txt = 'Pulled %d pictures spread across the %s video tour (%d in all): %s' % (len(pick), s['name'], len(s['files']), '; '.join(labels))
    txt += '\n(PULL VIDEO %s m:ss gives 8 frames around one moment of full.mp4.)' % s['name']
    pull_add(R, txt, files=got, doc='video ' + s['name'])
    rep = J(s['dir'], 'video', 'bug_report.md')
    if os.path.isfile(rep) and not room_pull_had(R, rep, os.path.getmtime(rep)): pull_doc(R, rep)
    return got


# ----------------------------------------------------------------------------- notes and files
def pull_notes_files(force=False):
    """[(path, mtime)] newest first: Handoff (3 folders deep), the video bug reports, the shots.txt files of his playtest folders"""
    at, fs = PULL_CACHE['notes']
    if not force and time.time() - at < 60: return fs
    out = []
    for root in CFG.get('room_pull_notes') or []:
        base = root.rstrip('\\/').count(os.sep)
        for d, dirs, files in os.walk(root):
            if d.count(os.sep) - base >= 3: dirs[:] = []
            for n in files:
                if n.lower().endswith(PULL_NOTE_EXT): out.append(J(d, n))
    for s in pull_sets():
        if s['kind'] == 'video': out.append(J(s['dir'], 'video', 'bug_report.md'))
        out.append(J(s['dir'], 'shots.txt'))
    seen, fs = set(), []
    for p in out:
        if p in seen: continue
        seen.add(p)
        try: fs.append((p, os.path.getmtime(p)))
        except OSError: pass
    fs.sort(key=lambda x: -x[1])
    PULL_CACHE['notes'] = (time.time(), fs)
    return fs


def pull_find_notes(q, n=2):
    """the newest notes files for a few words: the words in the file's name (or its folder's) first, then in its first lines"""
    fs = pull_notes_files(True); w = _pull_words(q)
    if not w or w in (['newest'], ['latest'], ['last']): return [p for p, _ in fs[:1]]
    named = [p for p, _ in fs if all(x in (os.path.basename(os.path.dirname(p)) + ' ' + os.path.basename(p)).lower() for x in w)]
    if named: return named[:n]
    hits = []
    for p, _ in fs[:600]:
        try:
            with open(p, encoding='utf-8', errors='replace') as f: head = f.read(3000).lower()
        except OSError: continue
        if all(x in head for x in w): hits.append(p)
        if len(hits) >= n: break
    return hits


def pull_list_notes(R, arg):
    fs = pull_notes_files(True); w = _pull_words(arg)
    if w: fs = [(p, t) for p, t in fs if all(x in p.lower() for x in w)]
    if not fs: pull_add(R, 'LIST NOTES: no notes files%s.' % ((' with "%s" in the name' % arg) if arg else '')); return []
    pull_add(R, 'Notes files, newest first (when, about how many tokens, path):\n' + '\n'.join(
        '%s, ~%d tok, %s' % (time.strftime('%m-%d %H:%M', time.localtime(t)), max(1, os.path.getsize(p) // 4), p) for p, t in fs[:14]))
    return []


def pull_doc(R, path, section=''):
    """one text file into the room, whole up to PULL_DOC_MAX characters; a bigger one: its top part and the list of its sections.
    section: just the part under the heading that holds those words"""
    full = os.path.realpath(str(path or '').strip().strip('"'))
    if not os.path.isfile(full): raise ValueError('no such file: %s' % path)
    if not full.lower().endswith(PULL_TEXT_EXT): raise ValueError('text files only (%s)' % ' '.join(PULL_TEXT_EXT))
    if not room_pull_ok(full): raise PermissionError('that file is private or outside the playtest folders: it cannot be pulled')
    with open(full, encoding='utf-8', errors='replace') as f: text = f.read(800000)
    heads = [(m.start(), len(m.group(1)), m.group(2).strip()) for m in re.finditer(r'(?m)^(#{1,6})[ \t]+(.+)$', text)]
    what = full
    if section:
        w = _pull_words(section)
        h = next((x for x in heads if all(y in x[2].lower() for y in w)), None)
        if not h: raise ValueError('no section "%s" in %s' % (section, os.path.basename(full)))
        end = next((x[0] for x in heads if x[0] > h[0] and x[1] <= h[1]), len(text))
        text, what = text[h[0]:end], '%s, section "%s"' % (full, h[2][:80])
    more = ''
    if len(text) > PULL_DOC_MAX:
        cut = text.rfind('\n', 0, PULL_DOC_MAX); cut = cut if cut > PULL_DOC_MAX // 2 else PULL_DOC_MAX
        rest = [x[2][:70] for x in heads if x[0] >= cut][:30]
        more = '\n[... %d more characters.%s Write PULL FILE %s #<words of a section> for one section.]' % (
            len(text) - cut, (' Sections after this: ' + '; '.join(rest) + '.') if rest else '', full)
        text = text[:cut]
    pull_add(R, 'File %s (changed %s):\n%s%s' % (what, time.strftime('%m-%d %H:%M', time.localtime(os.path.getmtime(full))), text.strip(), more), doc=full)
    return []


def room_pull_had(R, path, mtime):
    """does the room already have this version of the file (a doorway line for it, written after the file last changed)?"""
    with ROOM_LOCK: L = [x for x in R['lines'] if x.get('doc') == path]
    for x in L:
        try:
            if time.mktime(time.strptime(x['ts'], '%Y-%m-%d %H:%M:%S')) >= mtime - 1: return True
        except (ValueError, KeyError): pass
    return False


def room_auto_notes(R):
    """the files the room's auto_notes patterns point to that it does not have yet (newest file per pattern)"""
    pats = R.get('auto_notes') or []
    if not pats: return []
    fs = pull_notes_files(True); out = []
    for pat in pats:
        p = next((p for p, t in fs if str(pat).lower() in os.path.basename(p).lower()), None)
        if p and p not in out and not room_pull_had(R, p, os.path.getmtime(p)): out.append(p)
    return out


def pull_one(R, verb, what, arg):
    if verb == 'LIST':
        if what in ('SHOTS', 'SHOT'): return pull_list_shots(R, arg)
        if what == 'VIDEO': return pull_list_shots(R, arg, kinds=('video',))
        if what == 'NOTES': return pull_list_notes(R, arg)
        raise ValueError('LIST works for SHOTS, VIDEO and NOTES')
    if what == 'SHOTS': return pull_shots(R, arg)
    if what == 'SHOT': return pull_shots(R, arg, single=True)
    if what == 'VIDEO': return pull_video(R, arg)
    if what == 'NOTES':
        ps = pull_find_notes(arg)
        if not ps: raise ValueError('no notes file matches "%s" (LIST NOTES shows the newest)' % arg)
        for p in ps: pull_doc(R, p)
        return []
    if what == 'FILE':
        path, _, sec = str(arg).partition('#')
        return pull_doc(R, path.strip(), sec.strip())
    raise ValueError('unknown command')



# ----------------------------------------------------------------------------- PULL / LIST as room commands (Dec 4, modular-core)
# The doorway's machinery (parse, run, the turn to look) is the core's (90v_room_cmds.py); this registers PULL and LIST with it.
_PW_WHAT = {'SHOT': 'SHOT', 'SHOTS': 'SHOTS', 'VIDEO': 'VIDEO', 'VIDEOS': 'VIDEO', 'NOTE': 'NOTES', 'NOTES': 'NOTES', 'FILE': 'FILE'}
_PW_ARG = re.compile(r'^(SHOTS|SHOT|VIDEOS|VIDEO|NOTES|NOTE|FILE)\b[ \t:]*(.*)$')


def _pw_parse(arg):
    """'NOTE kc' -> 'NOTES kc'; None when the line is not a doorway command (PULL needs SHOTS / SHOT / VIDEO / NOTES / FILE)"""
    m = _PW_ARG.match(str(arg or ''))
    if not m: return None
    rest = m.group(2).strip().strip('"\'`')
    return _PW_WHAT[m.group(1)] + (' ' + rest if rest else '')


def _pw_cmd(verb):
    def run(R, arg):
        what, _, rest = str(arg).partition(' ')
        return pull_one(R, verb, what, rest.strip())
    return run


def room_cmd_auto(R, path): pull_doc(R, path)


room_command_add('PULL', _pw_cmd('PULL'), parse=_pw_parse, by='game-playtest')
room_command_add('LIST', _pw_cmd('LIST'), parse=_pw_parse, by='game-playtest')
room_cmd_help_add(room_pull_help_playtest)

# ----------------------------------------------------------------------------- Eyes: the seat that sees (LM Studio on the MSI Thin)
def room_eyes_node():
    """(node id, chat role, PC name) of the Eyes PC when it is online and its LM Studio is ready, else None"""
    want = str(CFG.get('room_eyes_pc') or '').lower()
    with NODE_LOCK:
        for nid, live in NODES.items():
            b = (live or {}).get('beat') or {}
            if str(b.get('name', '')).lower() == want and node_online(live):
                role = node_chat_role(live)
                if role: return nid, role, b.get('name', '')
    return None


def room_eyes_state():
    if DEMO: return True, ''
    if room_eyes_node(): return True, ''
    return False, 'Eyes runs on %s (LM Studio, %s): that PC is offline or its LM Studio is not ready (Neurons page).' % (CFG.get('room_eyes_pc'), CFG.get('room_eyes_model'))


def room_eyes_img(p, side=896):
    if '-sheet' in os.path.basename(p) or '-video-' in os.path.basename(p): side = 1920      # Dec 4: a contact sheet shrunk to 896 px was unreadable
    try:
        from PIL import Image
        im = Image.open(p).convert('RGB'); im.thumbnail((side, side)); b = _pull_io.BytesIO(); im.save(b, 'JPEG', quality=85)
        data, mt = b.getvalue(), 'image/jpeg'
    except Exception:
        with open(p, 'rb') as f: data = f.read()
        mt = 'image/jpeg' if p.lower().endswith(('.jpg', '.jpeg')) else 'image/png'
    return {'type': 'image_url', 'image_url': {'url': 'data:%s;base64,%s' % (mt, _room_b64.b64encode(data).decode())}}


def room_eyes_call(msgs, max_tokens=700):
    """one answer from Eyes -> (text, total tokens). Thinking off: with it on, Gemma spent all its tokens thinking (Dec 4)."""
    n = room_eyes_node()
    if not n: raise RuntimeError(room_eyes_state()[1])
    nid, role, name = n
    model = str(CFG.get('room_eyes_model') or '')
    with NODE_LOCK: NODE_BUSY[nid] = NODE_BUSY.get(nid, 0) + 1; NODE_GIVEN[nid] = time.time()
    t0 = time.time()
    try:
        node_probe(nid, role)
        body = {'model': model, 'messages': msgs, 'max_tokens': int(max_tokens), 'temperature': 0.3, 'stream': False,
                'reasoning_effort': 'none', 'chat_template_kwargs': {'enable_thinking': False}}
        req = _pull_url.Request(node_url(nid, role), headers={'Content-Type': 'application/json', 'User-Agent': 'Local-Brain'}, data=json.dumps(body).encode())
        with NODE_OPENER.open(req, timeout=600) as r: d = json.loads(r.read().decode('utf-8', 'replace'))
        ans = ((d.get('choices') or [{}])[0].get('message') or {}).get('content') or ''
        if not isinstance(ans, str) or not ans.strip(): raise ValueError('empty answer')
    except Exception as e:
        node_done(nid, False)
        if node_conn_failed(e): node_unreach(nid, e); raise RuntimeError('%s could not be reached: %s' % (name, clean_err(e)))
        raise RuntimeError('%s could not answer: %s' % (name, clean_err(e)))
    u = d.get('usage') or {}
    node_done(nid, True, u.get('completion_tokens') or len(ans) // 4, time.time() - t0, u.get('prompt_tokens') or 0, model)
    return ans.strip(), int(u.get('total_tokens') or 0)


def room_eyes_describe(p, question):
    """one picture described by Eyes (for room_see) -> text"""
    return room_eyes_call([{'role': 'user', 'content': [room_eyes_img(p), {'type': 'text', 'text': question}]}], 400)[0]


def room_eyes_prompt(R):
    """Eyes' turn: a short slice of the talk, then the newest room pictures (up to 4), each with its name"""
    with ROOM_LOCK: last = [x for x in R['lines'] if x['from'] != 'room' or x.get('pic') or x.get('doc')][-8:]
    nm = lambda w: owner_name() if w == OWNER_ID else 'Room' if w == 'room' else ROOM_SEATS.get(w, {}).get('name', w)
    talk = '\n'.join('[%s] %s' % (nm(x['from']), x['text'] if len(x['text']) <= 700 else x['text'][:700] + ' [... cut]') for x in last)
    sysm = ('You are Eyes, the seat that can SEE pictures in a group chat room inside Local-Brain, ' + owner_name() + '\'s home AI cluster. Lines look like '
            '"[Name] text". Answer as yourself only, in plain short sentences, without a "[Eyes]" prefix. Say what you actually see and anything '
            'that looks wrong or broken (missing, grey or untextured parts, holes, things floating or sunk, wrong size, things blocking the '
            'view, text you can read). If the pictures do not show what was asked, say so; never guess.')
    if CFG.get('room_eyes_check', True) and room_pics(R): sysm += ' ' + EYES_CHECK
    if R.get('brief'): sysm += ' This room is "%s": %s' % (R.get('name') or R['id'], R['brief'])
    if (R.get('roles') or {}).get('eyes'): sysm += ' Your role in this room: %s.' % R['roles']['eyes'].rstrip('.')
    pics = room_pics(R)[-ROOM_PIC_N:]
    content = [{'type': 'text', 'text': talk}]
    if pics:
        for p in pics: content += [{'type': 'text', 'text': 'Picture %s:' % os.path.basename(p)}, room_eyes_img(p)]
    else: content.append({'type': 'text', 'text': '(There are no pictures in the room yet: say so, and that a PULL SHOTS line or an attached picture would give you one.)'})
    content.append({'type': 'text', 'text': 'Your turn, Eyes.'})
    return [{'role': 'system', 'content': sysm}, {'role': 'user', 'content': content}]
