# video_bench.py - how good is the local video eye? Runs it over a game test video that Gemini already checked and
# compares the two. Nothing new goes to Google: it reuses the clips and Gemini's old answers (gemini_raw.txt).
#
#   python video_bench.py C:\LocalAI\Claude-Tasks\kz44-video                  all clips, best model that fits
#   python video_bench.py <folder> --model gemma-4-31b --max-clips 10 --fps 2
#   python video_bench.py <folder> --reuse                                     rebuild the report only (no model run)
#   python video_bench.py <folder> --prompt tuned                              KC-tuned question (HUD, shells, fewer calls)
#   python video_bench.py <folder> --prompt tuned --hud-crop                   + a 2 fps look at the minimap corner alone
#   python video_bench.py <folder> --reuse --last review-queue                 send the clips the local eye flagged to Gemini's queue
#
# Reads   <folder>\video\clips\*.mp4, <folder>\video\gemini_raw.txt, optional <folder>\bench_truth.json
#         (findings a person checked on stills: real bug / not a bug / test artefact)
# Writes  <folder>\video\local_raw_<model>.txt   (same layout as gemini_raw.txt, so kc_video_check --reuse could read it)
#         <folder>\video\bench_<model>.md        (the comparison, plain words)
# The same question Gemini got is used (from kc_video_check.py when it is on this PC, else a built-in copy).
# Dec 8 2026, video-eye branch.
import argparse, glob, json, os, re, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import video_eye  # noqa: E402
import video_layers  # noqa: E402

KC = os.path.join(HERE, 'Unity', 'Helpers', 'KCVideo')
KC_LIVE = os.path.join(video_eye.ROOT, 'Tools', 'Unity', 'Helpers', 'KCVideo')   # Tools\Unity is its own repo: a worktree has no copy

PROMPT_FALLBACK = (
    "You are checking a recording of a video game for bugs. {slow}{scripted}{grid}"
    "Look for: things passing through walls, floors or each other; characters floating, sinking, sliding without walking, "
    "stuck in a T-pose or with broken animation; missing, pink, magenta or flickering textures; objects popping in or out; "
    "broken, cut-off or overlapping menus and text; the camera inside an object or shaking; a black or frozen picture; "
    "lighting or shadow glitches. Report only what you can really see. "
    "Answer only with one line per problem in this form: SECOND | {form}what is wrong | how sure (low, medium or high) "
    "where SECOND is the time in the clip as one whole number of seconds, never a range.{cellnote} Do not use the | sign inside the description. "
    "If nothing looks wrong answer exactly: NONE.")
SCRIPTED = ('This is a scripted test run: sudden camera cuts, the player jumping to a new place, the player model being swapped, '
            'the time of day changing at once, short fades to black when a building is entered or left, and the picture standing still on the '
            'title screen or while the test waits are done on purpose, so do not report those. ')


def kc_module():
    try:
        for d in (KC, KC_LIVE):
            if os.path.isfile(os.path.join(d, 'kc_video_check.py')):
                if d not in sys.path: sys.path.insert(0, d)
                break
        import kc_video_check as kc            # the game's own checker (private tools): same question, same answer reader
        return kc
    except Exception:
        return None


# KC-tuned question (Dec 8 round 2): names the HUD and the three bug kinds a person confirmed on kz44, keeps the
# effects that are not bugs, damps the noise the first run had (floating / T-pose / head cut off), at most 3 calls.
PROMPT_TUNED = (
    "You are checking a recording of a video game for bugs. {slow}{scripted}{grid}"
    "The screen has a HUD that is drawn on top of the game: health and energy bars top left, a compass strip top centre, "
    "a square MINIMAP in the top right corner, a quest line under it, a hotbar of item slots at the bottom, and dialogue "
    "boxes when someone talks. Bugs to look for, most important first: "
    "1) the minimap turns solid black or one flat colour with no streets or map drawn (glowing portals, beams or crystals "
    "out in the game world are effects of this game, not bugs, and are never the minimap); "
    "2) a building that is a plain flat-coloured shell with no textures, no windows and no doors; "
    "3) people walking through each other, through the player, through walls or through railings; "
    "4) a dialogue box with no text, or HUD text cut off or overlapping. "
    "Also report missing (plain white, clay-grey or flat magenta) textures, things popping in, and the picture going black or freezing. "
    "Do NOT report the player floating, a T-pose or a cut-off head unless it is obvious and lasts several seconds. "
    "Not bugs: glowing purple, pink or magenta beams of light, neon portals, glowing crystals, fantasy creatures hovering in the air. "
    "Report at most 3 problems, the clearest ones, and only ones you are medium or high sure about. "
    "Answer only with one line per problem in this form: SECOND | {form}what is wrong | how sure (medium or high) "
    "where SECOND is the time in the clip as one whole number of seconds, never a range.{cellnote} Do not use the | sign inside the description. "
    "If nothing looks wrong answer exactly: NONE.")
PROMPTS = ('same', 'tuned')


def prompt_for(kc, slow, scripted, grid, variant='same'):
    base = PROMPT_TUNED if variant == 'tuned' else (kc.PROMPT if kc else PROMPT_FALLBACK)
    # agy-only words (it watches a file in a folder and could run programs); the local model just gets the video
    base = base.replace('Watch the video file clip.mp4 in this folder directly as video. ', '')
    base = base.replace('Do not run programs or scripts, do not read other files, do not write files. ', '')
    base = base.replace(' If you cannot view the video answer exactly: CANNOT VIEW VIDEO.', '')
    note = ('This clip is slowed down %d times, so quick things are easier to see; still give the time in the clip as it plays. ' % slow) if slow > 1 else ''
    gt, cellnote, form = '', '', ''
    if grid and kc:
        gt = kc.GRID_TEXT.format(cols=grid[0], rows=grid[1], last='ABCDEFGH'[grid[0] - 1]); cellnote = kc.GRID_CELLNOTE; form = 'CELLS | '
    return base.format(slow=note, scripted=SCRIPTED if scripted else '', grid=gt, form=form, cellnote=cellnote)


# ----------------------------------------------------------------------------- reading answers
LINE = re.compile(r'^[\s*\-`|]*(?:(\d+):)?(\d+(?:\.\d+)?)(?:\s*(?:-|to|\u2013)\s*(?:\d+:)?\d+(?:\.\d+)?)?\s*(?:s|sec|seconds)?\s*\|\s*(.+?)[\s|]*$', re.I)
HEAD = re.compile(r'^== (\S+) \(run (\d+):(\d+(?:\.\d+)?) to (\d+):(\d+(?:\.\d+)?)(?:, slowed x(\d+))?\)', re.M)
SURE = re.compile(r'^(low|medium|high)\b', re.I)


def parse_answer(text, kc=None):
    if kc:
        try: return [(s, w, u) for s, w, u, _c in kc.parse_answer(text)]
        except Exception: pass
    out = []
    for line in (text or '').splitlines():
        m = LINE.match(line)
        if not m: continue
        sec = float(m.group(2)) + (int(m.group(1)) * 60 if m.group(1) else 0)
        rest = [x.strip(' *`') for x in m.group(3).split('|') if x.strip(' *`')]
        if len(rest) >= 2 and re.match(r'^(all|(\d[A-H]\s*)+)$', rest[0], re.I): rest.pop(0)
        if not rest: continue
        if len(rest) >= 2 and SURE.match(rest[-1]): out.append((sec, ' / '.join(rest[:-1]), rest[-1].lower()))
        else: out.append((sec, ' / '.join(rest), ''))
    return out


def read_raw(path):
    """gemini_raw.txt -> {clip: {'a': run start s, 'b': run end s, 'slow': n, 'text': answer}} (in order)"""
    try:
        with open(path, encoding='utf-8', errors='replace') as f: s = f.read()
    except OSError:
        return {}
    out, heads = {}, list(HEAD.finditer(s))
    for i, h in enumerate(heads):
        body = s[h.end():heads[i + 1].start() if i + 1 < len(heads) else len(s)].strip()
        out[h.group(1)] = {'a': int(h.group(2)) * 60 + float(h.group(3)), 'b': int(h.group(4)) * 60 + float(h.group(5)),
                           'slow': int(h.group(6) or 1), 'text': body}
    return out


def keep_sure(text, cap=3, kc=None):
    """tuned prompt: drop low-certainty lines and keep at most `cap` (the model does not always obey the cap).
    An answer with no line in the SECOND | what | sure form is kept as it is: never turned into NONE by this filter."""
    parsed = parse_answer(text, kc)
    if not parsed: return (text or '').strip() or 'NONE'
    got = [(s, w, u) for s, w, u in parsed if u != 'low'][:cap]
    if not got: return 'NONE'
    return '\n'.join('%g | %s | %s' % (s, w, u or 'medium') for s, w, u in got)


def hud_lines(text, kc=None):
    """the minimap-corner answer -> finding lines that always say 'minimap' (so a short '3' or '3 | yes' still counts)"""
    t = (text or '').strip()
    if not t or t.upper().startswith('NONE') or t.startswith('ERROR'): return []
    got = [(s, u) for s, w, u in parse_answer(t, kc) if u != 'low']
    if not got and not parse_answer(t, kc):
        got = [(float(m), '') for m in re.findall(r'\b(\d{1,3})\s*(?:s|sec|seconds)?\b', t)[:3]]
    out, last = [], None
    for s, u in got:
        if last is not None and abs(s - last) < 3: continue    # one call per black spell, not one per second
        out.append('%g | minimap goes solid black or flat colour (minimap check) | %s' % (s, u or 'medium')); last = s
    return out[:3]


def to_run(info, sec):
    return info['a'] + sec / float(info['slow'] or 1)


def mmss(t):
    return '%d:%04.1f' % (int(t // 60), t - 60 * int(t // 60))


STOP = set(('camera player screen clipping through black character ground visible inside object building picture completely appears clips '
            'against showing entire while there their which about being still other under above behind front where video second seconds '
            'with from into that this then them they directly large small is are the and a an of in on at to').split())


def words(t):
    return set(w for w in re.findall(r'[a-z]{4,}', (t or '').lower()) if w not in STOP)


def same(f1, f2, win=4.0):
    """two findings (run_time, text) about the same thing: close in time and share a meaningful word (or are within 1.5 s)"""
    dt = abs(f1[0] - f2[0])
    return dt <= 1.5 or (dt <= win and bool(words(f1[1]) & words(f2[1])))


def grid_of(raw):
    for v in raw.values():
        for line in v['text'].splitlines():
            parts = [x.strip() for x in line.split('|')]
            if len(parts) >= 4 and re.match(r'^(all|(\d[A-H]\s*)+)$', parts[1], re.I): return (6, 4)
    return None


# ----------------------------------------------------------------------------- the run
def variant_tag(prompt='same', hud=None):
    return ('' if prompt == 'same' else '_' + prompt) + ('_hud' if hud is not None else '')


def run(folder, model_id=None, max_clips=0, fps=1.0, reuse=False, only=None, prompt='same', hud=None, last=None):
    vdir = os.path.join(folder, 'video')
    clips_dir = os.path.join(vdir, 'clips')
    gem = read_raw(os.path.join(vdir, 'gemini_raw.txt'))
    if not gem: raise video_eye.EyeError('No gemini_raw.txt in %s: pick a video folder that Gemini already checked.' % vdir)
    kc = kc_module()
    scripted = os.path.isfile(os.path.join(folder, 'kcshots_log.txt'))
    grid = grid_of(gem)
    names = [n for n in gem if os.path.isfile(os.path.join(clips_dir, n))]
    if only: names = [n for n in names if any(o in n for o in only)]
    if max_clips: names = names[:max_clips]
    if not names: raise video_eye.EyeError('None of the clips Gemini saw are in %s.' % clips_dir)

    mid = model_id
    if not reuse and not mid:
        mid = video_eye.choose()[0]['id']
    mid = mid or 'qwen3.8-27b'
    tag = variant_tag(prompt, hud)
    crop = video_eye.parse_crop(hud) if hud is not None else None
    rawp = os.path.join(vdir, 'local_raw_%s%s.txt' % (mid, tag))
    loc, secs, mode = {}, {}, ''
    if reuse:
        loc = read_raw(rawp)
        if not loc: raise video_eye.EyeError('No earlier local run: %s' % rawp)
    else:
        video_eye.start(mid, keep=True)
        try:
            blocks, unfiltered = [], {}
            for i, n in enumerate(names):
                info = gem[n]
                q = prompt_for(kc, info['slow'], scripted, grid, prompt)
                length = (info['b'] - info['a']) * info['slow']
                try:
                    r = video_eye.ask(os.path.join(clips_dir, n), q, 0, length, fps, max_frames=int(length * fps) + 2,
                                      model_id=mid, keep=True, max_tokens=700)
                    text, secs[n], mode = r['answer'] or 'NONE', r['seconds'], r['mode']
                    unfiltered[n] = text
                    if prompt == 'tuned': text = keep_sure(text, 3, kc)
                except video_eye.EyeError as e:
                    text, secs[n] = 'ERROR: %s' % e, 0
                if crop:                                              # 2nd look: the minimap corner alone, 2 pictures a second
                    try:
                        h = video_eye.ask(os.path.join(clips_dir, n), video_eye.HUD_QUESTION, 0, length, 2.0,
                                          width=448, max_frames=int(length * 2) + 2, model_id=mid, keep=True, max_tokens=200, crop=crop)
                        secs[n] = (secs.get(n) or 0) + h['seconds']
                        extra = hud_lines(h['answer'], kc)
                        if extra: text = '\n'.join(([] if text.strip().upper() in ('NONE', '') or text.startswith('ERROR') else [text]) + extra)
                    except video_eye.EyeError as e:
                        print('   minimap look failed: %s' % e, flush=True)
                loc[n] = dict(info, text=text)
                head = '== %s (run %s to %s%s)' % (n, mmss(info['a']), mmss(info['b']), ', slowed x%d' % info['slow'] if info['slow'] > 1 else '')
                blocks.append('%s\n%s' % (head, text))
                print('[%d/%d] %s  %.0f s  %s' % (i + 1, len(names), n, secs[n], text.splitlines()[0][:90] if text else ''), flush=True)
                with open(rawp, 'w', encoding='utf-8', newline='\n') as f:
                    f.write('# local video eye: %s, %g pictures a second, prompt %s%s, %s\n\n' % (mid, fps, prompt, ', minimap crop %s' % ','.join('%g' % t for t in crop) if crop else '',
                                                                                          time.strftime('%Y-%m-%d %H:%M')) + '\n\n'.join(blocks) + '\n')
            if prompt == 'tuned':
                with open(rawp[:-4] + '_unfiltered.txt', 'w', encoding='utf-8', newline='\n') as f:
                    f.write('# the model\'s own answers before the certainty filter (%s)\n\n' % mid +
                            '\n\n'.join('== %s\n%s' % (n, t) for n, t in unfiltered.items()) + '\n')
        finally:
            video_eye.stop(quiet=True)
    esc = escalate_all(clips_dir, names, loc, last, scripted, grid)
    rep = report(folder, names, gem, loc, mid, fps, secs, mode, kc, prompt, crop, esc)
    outp = os.path.join(vdir, 'bench_%s%s.md' % (mid, tag))
    with open(outp, 'w', encoding='utf-8', newline='\n') as f: f.write(rep)
    return outp, rep


def escalate_all(clips_dir, names, loc, last=None, scripted=False, grid=None):
    """layered check: the clips the local eye flagged go on to the last checker (none = only listed).
    -> {'last', 'src', 'rows': [(clip, run label, flagged text, result dict)]}"""
    last, src = video_layers.last_setting(last)
    rows = []
    for n in names:
        if n not in loc or not video_layers.should_escalate(loc[n]['text']): continue
        info = loc[n]
        label = 'run %s to %s%s' % (mmss(info['a']), mmss(info['b']), (', slowed x%d' % info['slow']) if info['slow'] > 1 else '')
        r = video_layers.escalate(os.path.join(clips_dir, n), info['text'], label, last, info['slow'], scripted, grid)
        rows.append((n, label, info['text'], r))
        if r['escalated'] or r['error']:
            print('  -> %s: %s' % (n, r['id'] or (r['answer'] or '')[:80] or r['error']), flush=True)
    return {'last': last, 'src': src, 'rows': rows}


def report(folder, names, gem, loc, mid, fps, secs, mode, kc, prompt='same', crop=None, esc=None):
    G, L = [], []                                              # (run time, text, sure, clip)
    for n in names:
        for s, w, u in parse_answer(gem[n]['text'], kc): G.append((to_run(gem[n], s), w, u, n))
        if n in loc:
            for s, w, u in parse_answer(loc[n]['text'], kc): L.append((to_run(loc[n], s), w, u, n))
    both = [(g, l) for g in G for l in L if g[3] == l[3] and same(g, l)]
    g_hit = set(id(g) for g, _ in both); l_hit = set(id(l) for _, l in both)
    g_only = [g for g in G if id(g) not in g_hit]; l_only = [l for l in L if id(l) not in l_hit]
    errors = [n for n in names if n in loc and loc[n]['text'].startswith('ERROR')]
    t_ok = [v for v in secs.values() if v]
    out = ['# Local video eye vs Gemini - %s' % os.path.basename(folder.rstrip('\\/')), '',
           '- Local model: **%s**, %g pictures a second%s' % (mid, fps, (', sent as %s' % mode) if mode else ''),
           '- Question: %s%s' % ({'same': 'the same one Gemini got%s' % ('' if kc else ' (built-in copy: the KC checker was not found)'),
                                 'tuned': 'KC-tuned (HUD, shells, people through people; at most 3 medium/high calls a clip)'}.get(prompt, prompt),
                                (' + a 2 fps look at the minimap corner alone (crop %s)' % ','.join('%g' % t for t in crop)) if crop else ''),
           '- Clips compared: %d (the same clips Gemini got)%s' % (len(names), ('; %d failed' % len(errors)) if errors else ''),
           ('- Time: %.0f s a clip on average, %.1f minutes in all (Gemini took about 40 s a clip)' % (sum(t_ok) / len(t_ok), sum(t_ok) / 60.0)) if t_ok else '- Time: (report rebuilt from an earlier run)',
           '- Gemini found %d things, the local model %d. **Both saw %d of Gemini\'s** (%d%%); Gemini only: %d; local only: %d.'
           % (len(G), len(L), len(g_hit), round(100.0 * len(g_hit) / len(G)) if G else 100, len(g_only), len(l_only)), '']
    truth = load_truth(folder)
    if truth:
        out += ['## Against what a person checked on stills', '',
                '| Run time | What it really was | Verdict | Gemini saw it | Local saw it |', '|---|---|---|---|---|']
        score = {'real': [0, 0, 0], 'false': [0, 0, 0], 'test': [0, 0, 0]}
        for t in truth:
            gs = any(abs(g[0] - t['t']) <= t.get('win', 4) and (not t.get('words') or words(g[1]) & set(t['words'])) for g in G)
            ls = any(abs(l[0] - t['t']) <= t.get('win', 4) and (not t.get('words') or words(l[1]) & set(t['words'])) for l in L)
            k = t.get('kind', 'unverified')
            if k in score: score[k][0] += 1; score[k][1] += gs; score[k][2] += ls
            out.append('| %s | %s | %s | %s | %s |' % (mmss(t['t']), t['what'], {'real': 'real bug', 'false': 'not a bug', 'test': 'test camera, not a game bug'}.get(k, 'not checked yet'),
                                                      'yes' if gs else '-', 'yes' if ls else '-'))
        r, fa, te = score['real'], score['false'], score['test']
        out += ['', '- Real bugs caught: Gemini %d of %d, local %d of %d.' % (r[1], r[0], r[2], r[0]),
                '- Known false alarms repeated (lower is better): Gemini %d of %d, local %d of %d.' % (fa[1] + te[1], fa[0] + te[0], fa[2] + te[2], fa[0] + te[0]), '']
    out += ['## Clip by clip', '', '| Clip | Run | Gemini | Local |', '|---|---|---|---|']
    for n in names:
        gl = '<br>'.join('%s %s' % (mmss(to_run(gem[n], s)), w) for s, w, u in parse_answer(gem[n]['text'], kc)) or ('NONE' if 'NONE' in gem[n]['text'].upper() else gem[n]['text'][:80])
        lt = loc.get(n, {}).get('text', '(not run)')
        ll = '<br>'.join('%s %s' % (mmss(to_run(loc[n], s)), w) for s, w, u in parse_answer(lt, kc)) if n in loc else ''
        ll = ll or ('NONE' if 'NONE' in lt.upper() else lt[:120].replace('\n', ' '))
        out.append('| %s | %s | %s | %s |' % (n, mmss(gem[n]['a']), gl.replace('|', '/'), ll.replace('|', '/')))
    if esc is not None:
        out += ['', '## Last checker: %s (%s)' % (esc['last'], esc['src']), '',
                '- Flagged by the local eye (medium / high, or UNSURE): **%d of %d clips**%s.' % (
                    len(esc['rows']), len([n for n in names if n in loc]),
                    {'none': '; none = nothing sent on (only listed)', 'review-queue': '; queued for Gemini (upload the clip in the Gemini tab)',
                     'agy': '; asked Gemini through Antigravity'}.get(esc['last'], '')), '']
        if esc['rows']:
            out += ['| Clip | Run | Local eye flagged | Sent on |', '|---|---|---|---|']
            for n, label, text, r in esc['rows']:
                sent = ('queue id `%s`' % r['id']) if r['id'] else (r['answer'] or '')[:150].replace('\n', ' ') if r['answer'] else (
                    ('failed: %s' % r['error']) if r['error'] else '-')
                out.append('| %s | %s | %s | %s |' % (n, label, '<br>'.join('%g s %s (%s)' % (sec, w, u or 'medium') for sec, w, u in video_layers.flagged(text)).replace('|', '/') or 'UNSURE',
                                                     sent.replace('|', '/')))
    out += ['', 'Matching rule: same clip, within 1.5 s, or within 4 s and sharing a describing word. A machine match, so check a few by eye.', '']
    return '\n'.join(out)


def load_truth(folder):
    for p in (os.path.join(folder, 'bench_truth.json'), os.path.join(folder, 'video', 'bench_truth.json')):
        try:
            with open(p, encoding='utf-8') as f: return json.load(f).get('items') or []
        except Exception:
            continue
    return []


def main(argv=None):
    ap = argparse.ArgumentParser(description='Benchmark the local video eye against Gemini\'s old answers on a game test video.')
    ap.add_argument('folder'); ap.add_argument('--model'); ap.add_argument('--max-clips', type=int, default=0)
    ap.add_argument('--fps', type=float, default=1.0); ap.add_argument('--reuse', action='store_true')
    ap.add_argument('--only', nargs='*', help='only clips whose name holds one of these, e.g. clip_012 slow_05')
    ap.add_argument('--prompt', choices=PROMPTS, default='same', help='same = Gemini\'s question (default); tuned = KC-tuned, fewer calls')
    ap.add_argument('--last', choices=video_layers.LASTS, help='where flagged clips go next: none (default), review-queue, agy; '
                    'else LB_VIDEO_LAST or Panel\\video-eye.json')
    ap.add_argument('--hud-crop', nargs='?', const='', default=None, metavar='X,Y,W,H',
                    help='also ask about the minimap corner alone at 2 fps (default corner %s)' % ','.join('%g' % t for t in video_eye.HUD_CROP))
    a = ap.parse_args(argv)
    try:
        outp, rep = run(a.folder, a.model, a.max_clips, a.fps, a.reuse, a.only, a.prompt, a.hud_crop, a.last)
        print('\n' + '\n'.join(rep.splitlines()[:12]) + '\n\nFull report: %s' % outp)
        return 0
    except (video_eye.EyeError, video_layers.LayerError) as e:
        print(str(e)); return 2


if __name__ == '__main__':
    sys.exit(main())
