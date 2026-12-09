# relief_run.py - the shape method (Fable, Nov 25) for Local-Brain: runs relief_redo.py / prop_shapes.py on the town art
# and installs results only when told to. Used by the runner tools "relief" and "propshapes" (Panel\parts\89y_relief.py)
# and by Tools\Relief-Redo.bat. Work order: Handoff\WORKORDER-code-chat-relief-in-localbrain.md. Spec: SPEC-building-depthmaps-v1.md.
#
#   python relief_run.py relief <skin> <front|back|left|right|all> [--patch] [--force]
#       Assets\Code\town_art\art_<skin>_<side>.json + .png  ->  town_art\new\art_<skin>_<side>.json, .recipe.json, .overlay.jpg
#       An art_<skin>_<side>.extra.json next to the old file (hand-listed pieces) is used when it is there.
#   python relief_run.py propshapes <prop_<name>.recipe.json> [atlas.png]
#       atlas defaults to Assets\Code\prop_art\prop_<name>.png  ->  prop_art\new\prop_<name>.json
#   python relief_run.py install relief <skin> <side|all> [--force]   new\ -> live, the live file kept as .bak; a face that
#       relief_check.py failed is refused unless --force. Every build is checked (Fable's relief_check.py, with the texture):
#       <base>.check.json + <base>.sheet.jpg beside it in new\.
#   python relief_run.py install propshapes <name>
#   python relief_run.py walls <skin> <plan.json> <style.json> <state_dir> [--auto] [--style-pic=<look.png> ...]
#       one pass of the asset queue's walls branch (new buildings, Fable's facade_layout.py + relief_redo.py --recipe): see walls()
#       --auto (or "auto_paint": true in the style file): Tools\wall_paint.py paints the faces instead of waiting for a person
#       (Nov 30, Handoff\WORKORDER-code-chat-walls-autopaint-nov30.md); --style-pic = an extra look picture (the job's 7th field)
# Never writes over a live file except by "install". The last line printed is one JSON object (what the runner reads).
# Run it with the relief venv: D:\LocalAI-Tools\venv-relief\Scripts\python.exe (numpy scipy pillow shapely mapbox-earcut matplotlib).
import json, os, re, shutil, subprocess, sys, time
NOWIN = 0x08000000 if os.name == 'nt' else 0      # CREATE_NO_WINDOW: helper runs never flash a console window

ROOT = os.environ.get('LOCALAI_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CODE = os.path.join(ROOT, 'Assets', 'Code')
TOWN = os.path.join(CODE, 'town_art')
PROPS = os.path.join(CODE, 'prop_art')
TOWN_SRC = os.path.join(CODE, 'town_src')
TOOLS = os.path.join(TOWN_SRC, 'tools')
PAINT_EXT = ('.png', '.jpg', '.jpeg', '.webp')
MAX_PAINT_TRIES = 3                      # spec 2b: 3 rerolls, then it goes back to a person
SIDES = ('front', 'back', 'left', 'right')
# relief_redo.py does not rebuild awnings yet (work order, "not ready yet"): shop fronts are refused unless --force
# Redo mode (old paintings) is only proven on the town hall. Fable, Nov 25 22:45: "do not run redo mode on the other buildings yet"
# (the window finder misses grey / reflective glass). Add a skin here when Fable says its walls are ready; "force" tries anyway.
REDO_READY = {'town_hall', 'town_hall_b'}
SHOPLIKE = re.compile(r'shop|store|diner|cafe|pharmacy|grocery|laundromat|pizza|gas_station|feed|post|market|bakery|bar\b', re.I)


def inside(p, root):
    p, root = os.path.realpath(p), os.path.realpath(root)
    return os.path.commonpath([p, root]) == root


def clean(name):
    n = re.sub(r'[^A-Za-z0-9_-]', '', str(name or ''))
    if not n: raise ValueError('No name given.')
    return n


def run(args, timeout=600):
    r = subprocess.run([sys.executable] + args, cwd=TOOLS, capture_output=True, text=True, encoding='utf-8', errors='replace',
                       timeout=timeout, stdin=subprocess.DEVNULL, creationflags=NOWIN)
    return r.returncode, (r.stdout or '') + (r.stderr or '')


def sides_of(side):
    side = str(side or '').lower()
    if side == 'all': return list(SIDES)
    if side not in SIDES: raise ValueError('side must be front, back, left, right or all (got %r)' % side)
    return [side]


def check(art, recipe, texture, side, base):
    """Fable's relief_check.py (spec 7, 12 checks, changes nothing) on one built face; writes <base>.check.json and <base>.sheet.jpg.
    The texture matters: without it check 6 (glass matches the paint - the one that catches a shifted cut) is skipped."""
    args = [os.path.join(TOOLS, 'relief_check.py'), art, recipe]
    if texture and os.path.isfile(texture): args.append(texture)
    args += ['--sheet', base + '.sheet.jpg', '--out', base + '.check.json', '--side', side]
    code, txt = run(args, 300)
    r = last_json(txt) or {'ok': False, 'why': 'relief_check.py gave no answer: ' + txt.strip()[-300:], 'checks': []}
    fails = [l.strip() for l in txt.splitlines() if l.startswith('FAIL ')]
    res = {'ok': bool(r.get('ok')) and code == 0, 'failed': r.get('failed') or [], 'warned': r.get('warned') or [],
           'skipped': r.get('skipped') or [], 'fail_lines': fails[:12], 'why': r.get('why'), 'texture': bool(texture and os.path.isfile(texture))}
    res['status'] = 'pass' if res['ok'] else ('error' if r.get('why') else 'fail')
    if res['status'] != 'error':                                    # the check ran: keep its answer next to the face
        json.dump(r, open(base + '.check.json', 'w'), indent=1)
    return res


def check_words(c):
    if not c: return 'not checked'
    if c['status'] == 'pass': return 'checks pass' + (' (warnings %s)' % ','.join(map(str, c['warned'])) if c['warned'] else '')
    if c['status'] == 'error': return 'check could not run: %s' % str(c.get('why'))[:150]
    return 'NEEDS A LOOK: ' + ('; '.join(c['fail_lines']) or 'checks %s failed' % c['failed'])[:300]


def relief(skin, side, patch=False, force=False):
    skin = clean(skin)
    if skin not in REDO_READY and not force:
        raise ValueError('redo mode is on hold for %s: only %s so far. Fable (Nov 25 22:45): the window finder misses grey and reflective '
                         'glass on the other buildings, a better one is coming. Add "force" only to try it anyway.' % (skin, ', '.join(sorted(REDO_READY))))
    if SHOPLIKE.search(skin) and not force:
        raise ValueError('%s looks like a shop front; relief_redo.py does not rebuild awnings yet. Add "force" only if it has none.' % skin)
    out_dir = os.path.join(TOWN, 'new'); os.makedirs(out_dir, exist_ok=True)
    done = []
    for sd in sides_of(side):
        base = 'art_%s_%s' % (skin, sd)
        src, png = os.path.join(TOWN, base + '.json'), None
        for ext in ('.png', '.jpg', '.jpeg', '.webp'):
            if os.path.isfile(os.path.join(TOWN, base + ext)): png = os.path.join(TOWN, base + ext); break
        if not os.path.isfile(src) or not png:
            done.append({'side': sd, 'ok': False, 'error': 'missing %s.json or its picture in town_art' % base}); continue
        # the owner, Nov 25 22:10: redo from the NEWER wall - the live one (the game chat's 05:20 clean rebuild), not orig_nov25.
        # Only a live wall that is already shape-built (relief_redo.py cannot read those) falls back to orig_nov25.
        source = 'live'
        try: shaped = 'shapes' in json.load(open(src))
        except ValueError: shaped = False
        if shaped:                       # already a shape-built wall (live since Nov 25 21:57 for the town hall): redo from the original
            orig = os.path.join(TOWN, 'orig_nov25', base + '.json')
            try: ok_orig = os.path.isfile(orig) and 'shapes' not in json.load(open(orig))
            except ValueError: ok_orig = False
            if not ok_orig:
                done.append({'side': sd, 'ok': False, 'error': '%s.json is already shape-built and there is no original in town_art\\orig_nov25' % base}); continue
            src, source = orig, 'orig_nov25 (the live wall is already shape-built)'
        dst = os.path.join(out_dir, base + '.json')
        args = [os.path.join(TOOLS, 'relief_redo.py'), src, png, dst, os.path.join(out_dir, base + '.recipe.json'),
                os.path.join(out_dir, base + '.overlay.jpg')]
        extra = os.path.join(TOWN, base + '.extra.json')
        if os.path.isfile(extra): args.append(extra)
        if patch: args.append('--patch')
        t0 = time.time()
        code, txt = run(args)
        lines = [l for l in txt.splitlines() if l.strip()]
        ok = code == 0 and os.path.isfile(dst) and os.path.getmtime(dst) >= t0 - 1
        r = {'side': sd, 'ok': ok, 'seconds': round(time.time() - t0, 1), 'summary': (lines[-1] if lines else '')[:400],
             'extra': os.path.isfile(extra), 'source': source}
        if ok:
            out = json.load(open(dst))
            r.update(new=dst, overlay=os.path.join(out_dir, base + '.overlay.jpg'), recipe=os.path.join(out_dir, base + '.recipe.json'),
                     triangles=len(out.get('t') or out.get('tris') or []) // 3 if isinstance(out, dict) else None)
            c = check(dst, r['recipe'], png, sd, os.path.join(out_dir, base))     # the painting is unchanged in redo mode: the live picture
            r.update(check=c, sheet=os.path.join(out_dir, base + '.sheet.jpg'), checked=check_words(c))
        else:
            j = last_json(txt)                  # Fable's guard (22:45): {"ok":false,"why":"the window finder lost windows: ..","glass_kept":..}
            if j and j.get('why'):
                r.update(error=str(j['why'])[:600], glass_kept=j.get('glass_kept'), summary=str(j['why'])[:400])
            else:
                r['error'] = '\n'.join(lines[-8:])[-1500:]
        done.append(r)
    return {'ok': all(d['ok'] for d in done), 'skin': skin, 'sides': done, 'patch': patch,
            'next': 'Look at the overlay(s) before installing; install = {"tool":"relief","action":"install","skin":"%s","side":"%s"}' % (skin, side)}


def propshapes(recipe, atlas=None):
    recipe = os.path.realpath(recipe)
    if not inside(recipe, ROOT) or not os.path.isfile(recipe): raise ValueError('Recipe not found inside %s: %s' % (ROOT, recipe))
    R = json.load(open(recipe))
    m = re.match(r'prop_(.+?)\.recipe\.json$', os.path.basename(recipe))
    name = clean(R.get('name') or (m.group(1) if m else ''))
    atlas = os.path.realpath(atlas or R.get('atlas') or os.path.join(PROPS, 'prop_%s.png' % name))
    if not os.path.isabs(atlas): atlas = os.path.join(PROPS, atlas)
    if not inside(atlas, ROOT) or not os.path.isfile(atlas): raise ValueError('No atlas %s (give "atlas")' % atlas)
    out_dir = os.path.join(PROPS, 'new'); os.makedirs(out_dir, exist_ok=True)
    dst = os.path.join(out_dir, 'prop_%s.json' % name)
    t0 = time.time()
    code, txt = run([os.path.join(TOOLS, 'prop_shapes.py'), recipe, atlas, dst], 300)
    lines = [l for l in txt.splitlines() if l.strip()]
    ok = code == 0 and os.path.isfile(dst) and os.path.getmtime(dst) >= t0 - 1
    r = {'ok': ok, 'name': name, 'atlas': atlas, 'seconds': round(time.time() - t0, 1), 'summary': (lines[-1] if lines else '')[:400]}
    if ok:
        r['new'] = dst
        if not os.path.isfile(os.path.join(PROPS, 'prop_%s.png' % name)):
            r['note'] = 'prop_%s.png is not in prop_art yet; copy the atlas there under that name when installing' % name
    else:
        r['error'] = '\n'.join(lines[-8:])[-1500:]
    return r


def last_json(txt):
    for line in reversed((txt or '').strip().splitlines()):
        try:
            r = json.loads(line)
            if isinstance(r, dict): return r
        except ValueError: continue
    return None


def _say_reasons(st):
    rs = []
    for r in st.get('reasons') or []:
        w = r.get('why', '?')
        rs.append('%s %s%s' % (r.get('id') or ('at %s' % r.get('at')), w, (' by %.2f m' % r['by_m']) if r.get('by_m') is not None else ''))
    return '; '.join(rs) or str(st.get('why') or '')[:200]


def _where(rec, o):
    """a window/door in words for the painter: 'the 2nd window from the left (11-18% across, 25-58% up)'"""
    W, H = rec['W'], rec['H']
    return '%d-%d%% across from the left, %d-%d%% up from the bottom' % (100 * o[0] / W, 100 * o[2] / W, 100 * o[1] / H, 100 * o[3] / H)


def repaint_words(rec_path, st):
    """what the last check refused, in plain words for the next try (missing / shifted / extra openings, from the overlay)"""
    try: rec = json.load(open(rec_path))
    except (OSError, ValueError): rec = None
    if st.get('why') and not str(st.get('why')).startswith('the painting does not match') and not st.get('reasons'):
        return 'The last try was refused: %s. Fix that.' % st['why']
    if not rec: return ''
    wins = sorted([o for o in rec['openings'] if o['kind'] == 'window'], key=lambda o: (o['x0'], o['y0']))
    by_id = {o['id']: o for o in rec['openings']}
    bits = []
    for r in st.get('reasons') or []:
        o = by_id.get(r.get('id'))
        if r.get('why') == 'missing' and o:
            n = wins.index(o) + 1 if o in wins else 0
            bits.append('window number %d from the left (%s) was missing or not clearly blue-grey glass' % (n, _where(rec, (o['x0'], o['y0'], o['x1'], o['y1']))))
        elif r.get('why') == 'shifted' and o:
            bits.append('the window at %s was painted out of place%s' % (_where(rec, (o['x0'], o['y0'], o['x1'], o['y1'])),
                        ' (by %.2f m)' % r['by_m'] if r.get('by_m') is not None else ''))
        elif r.get('why') == 'extra':
            b = r.get('box') or [r['at'][0], r['at'][1], r['at'][0] + 0.6, r['at'][1] + 0.6]
            bits.append('there was an extra window or glass-coloured patch at %s that is not in the layout' % _where(rec, b))
    if not bits: return ''
    return ('The last try was refused by the layout check: ' + '; '.join(bits) +
            '. This time paint every window exactly over the blue shapes of picture 1, with plain blue-grey glass, and nothing '
            'glass-coloured anywhere else.')


def walls(skin, plan, style, state_dir, auto=False, style_pics=()):
    """One pass of the asset queue's walls branch (layout-first route, spec 2b). Safe to call every minute: it only does work
    when the plan/style changed (new layout), a face has a painting it has not built yet, or (auto) a face needs a painting.
      layout  -> Assets\\Code\\town_src\\walls\\<skin>\\ guide_*.png, prompt_*.txt, layout_*.recipe.json (for the owner + Gemini)
      paint   -> the owner saves Assets\\Code\\town_src\\kc_w_<skin>_<side>.png, OR (auto: the job's "auto" field or
                 "auto_paint": true in the style file) Tools\\wall_paint.py paints it: front first, then back/left/right with the
                 finished front as an extra look picture. One painting per pass. A hand-saved painting is never painted over.
      build   -> relief_redo.py --recipe: town_art\\new\\art_<skin>_<side>.json + .png + .overlay.jpg
    A painting that does not match the layout asks for a repaint (auto: what failed goes into the next try's prompt); after
    MAX_PAINT_TRIES failed paintings the face stops ("stuck") until Queue\\State\\<skin>\\walls.json is deleted."""
    skin = clean(skin)
    for p in (plan, style):
        if not (inside(p, ROOT) and os.path.isfile(p)): raise ValueError('Not found inside %s: %s' % (ROOT, p))
    wdir = os.path.join(TOWN_SRC, 'walls', skin); os.makedirs(wdir, exist_ok=True); os.makedirs(state_dir, exist_ok=True)
    sf = os.path.join(state_dir, 'walls.json')
    try: S = json.load(open(sf))
    except (OSError, ValueError): S = {}
    try: STY = json.load(open(style))
    except (OSError, ValueError): STY = {}
    auto = bool(auto or STY.get('auto_paint'))
    src = [round(os.path.getmtime(plan), 3), round(os.path.getmtime(style), 3)]
    ran = []
    if not S.get('layout') or S.get('layout_from') != src:
        code, txt = run([os.path.join(TOOLS, 'facade_layout.py'), plan, 'all', style, wdir], 300)
        res = last_json(txt)
        if not res or not res.get('ok'):
            return {'ok': False, 'state': 'error', 'skin': skin, 'message': '%s: the layout failed: %s' % (skin, (res or {}).get('why') or txt.strip()[-300:])}
        if res.get('skin') != skin:
            return {'ok': False, 'state': 'error', 'skin': skin, 'message': '%s: the plan is for skin %r, not %r' % (skin, res.get('skin'), skin)}
        S = {'skin': skin, 'layout': res, 'layout_from': src, 'plan': plan, 'style': style, 'sides': {}}
        ran.append('layout')
    out_dir = os.path.join(TOWN, 'new'); os.makedirs(out_dir, exist_ok=True)

    def painting_of(sd):
        return next((os.path.join(TOWN_SRC, 'kc_w_%s_%s%s' % (skin, sd, e)) for e in PAINT_EXT
                     if os.path.isfile(os.path.join(TOWN_SRC, 'kc_w_%s_%s%s' % (skin, sd, e)))), None)

    def build(sd, st):
        """build + check one face from its painting when that painting is new; True when it ran"""
        if st['status'] == 'stuck': return False
        pic = painting_of(sd)
        if not pic: return False
        m = round(os.path.getmtime(pic), 3)
        if st.get('painting_mtime') == m: return False                 # this painting was already built (or refused)
        name = 'art_%s_%s' % (skin, sd); base = os.path.join(out_dir, name)
        tdir = os.path.join(state_dir, 'walls_try'); os.makedirs(tdir, exist_ok=True); tb = os.path.join(tdir, name)
        for e in ('.json', '.png', '.overlay.jpg', '.recipe.json', '.sheet.jpg', '.check.json'):   # a try never overwrites a good build in new\
            if os.path.isfile(tb + e): os.remove(tb + e)
        code, txt = run([os.path.join(TOOLS, 'relief_redo.py'), '--recipe', os.path.join(wdir, 'layout_%s_%s.recipe.json' % (skin, sd)),
                         pic, tb + '.json', tb + '.overlay.jpg'])
        r = last_json(txt) or {'ok': False, 'why': 'relief_redo.py gave no answer: ' + txt.strip()[-300:]}
        st.update(painting=pic, painting_mtime=m, at=time.strftime('%Y-%m-%d %H:%M'), painted_by=st.get('auto_by') if st.get('auto_mtime') == m else 'hand')
        if r.get('ok') and code == 0 and os.path.isfile(tb + '.json'):
            c = check(tb + '.json', tb + '.recipe.json', tb + '.png', sd, tb)              # the nudged recipe + the cropped painting
            for e in ('.png', '.overlay.jpg', '.recipe.json', '.sheet.jpg', '.check.json', '.json'):   # the json last: it marks a complete set
                if os.path.isfile(tb + e): shutil.copy2(tb + e, base + e + '.tmp'); os.replace(base + e + '.tmp', base + e)
                elif e in ('.sheet.jpg', '.check.json') and os.path.isfile(base + e): os.remove(base + e)    # never a stale answer
            st.update(status='built', tris=r.get('tris'), windows=r.get('windows'), nudged=r.get('nudged'), json=base + '.json',
                      texture=base + '.png', overlay=base + '.overlay.jpg', why=None, reasons=None, failed_overlay=None,
                      check=c['status'], check_failed=c['failed'], check_warned=c['warned'], check_lines=c['fail_lines'],
                      check_why=c.get('why'), sheet=base + '.sheet.jpg')
        else:
            if os.path.isfile(tb + '.overlay.jpg'):                                        # what the check saw, for the repaint
                shutil.copy2(tb + '.overlay.jpg', os.path.join(wdir, 'failed_%s_%s.jpg' % (skin, sd))); st['failed_overlay'] = os.path.join(wdir, 'failed_%s_%s.jpg' % (skin, sd))
            st['tries'] = st.get('tries', 0) + 1; st['why'] = r.get('why'); st['reasons'] = r.get('reasons')
            st['status'] = 'stuck' if st['tries'] >= MAX_PAINT_TRIES else ('repaint' if str(r.get('why') or '').startswith('the painting') else 'error')
        ran.append(sd)
        return True

    for f in S['layout']['faces']:
        build(f['side'], S['sides'].setdefault(f['side'], {'status': 'paint', 'tries': 0}))

    if auto:
        # one painting per pass, front first; the others wait for a built front (it is their extra look picture)
        names = [f['side'] for f in S['layout']['faces']]
        order = sorted(names, key=lambda s: SIDES.index(s) if s in SIDES else 9)
        for sd in order:
            st = S['sides'][sd]
            if st['status'] not in ('paint', 'repaint', 'error'): continue
            pic = painting_of(sd)
            if pic and st.get('auto_mtime') != round(os.path.getmtime(pic), 3): continue      # a hand-saved painting: a person paints this face
            if pic and st.get('painting_mtime') != round(os.path.getmtime(pic), 3): continue  # ours, not built yet (should not happen)
            if sd != 'front' and 'front' in names and S['sides']['front']['status'] != 'built': break
            if time.time() < st.get('auto_next', 0): break                                       # the painters failed a moment ago
            res = auto_paint(skin, sd, st, wdir, state_dir, style_pics, S)
            st['auto_last'] = {k: res.get(k) for k in ('ok', 'by', 'why', 'seconds', 'wait')}
            if res.get('ok'):
                ran.append('painted %s (%s)' % (sd, res.get('by')))
                build(sd, st)
            else:
                st['auto_why'] = res.get('why')
                st['auto_next'] = time.time() + (5 * 60 if res.get('wait') else 30 * 60)
            break
    json.dump(S, open(sf, 'w'), indent=1)

    sides = S['sides']; names = [f['side'] for f in S['layout']['faces']]
    built = [s for s in names if sides[s]['status'] == 'built']
    stuck = [s for s in names if sides[s]['status'] == 'stuck']
    if len(built) == len(names):
        state = 'built'
        look = [s for s in names if sides[s].get('check') != 'pass']
        msg = '%s: walls built (%s) in town_art\\new - %s' % (
            skin, ', '.join('%s %s tris' % (s, sides[s].get('tris')) for s in names),
            'all checks pass; look at the sheets, then install' if not look else '; '.join(
                '%s %s' % (s, check_words({'status': sides[s].get('check') or 'error', 'failed': sides[s].get('check_failed') or [],
                                           'warned': [], 'fail_lines': sides[s].get('check_lines') or [], 'why': sides[s].get('check_why')}))
                for s in look) + ' (see art_%s_<side>.sheet.jpg)' % skin)
    else:
        state = 'stuck' if stuck else 'waiting'
        bits = []
        need = [s for s in names if sides[s]['status'] == 'paint']
        if need and not auto: bits.append('paint %s (guides + prompts in town_src\\walls\\%s, save as town_src\\kc_w_%s_<side>.png)' % (', '.join(need), skin, skin))
        elif need: bits.append('auto-paint %s%s' % (', '.join(need), ' (last: %s)' % str(sides[need[0]].get('auto_why'))[:200] if sides[need[0]].get('auto_why') else ''))
        for s in names:
            if sides[s]['status'] in ('repaint', 'error'):
                bits.append('repaint %s (try %d of %d: %s%s)' % (s, sides[s]['tries'], MAX_PAINT_TRIES, _say_reasons(sides[s]),
                            ' - see town_src\\walls\\%s\\failed_%s_%s.jpg' % (skin, skin, s) if sides[s].get('failed_overlay') else ''))
        for s in stuck:
            bits.append('%s STUCK after %d paintings (%s) - needs a chat to look; delete Queue\\State\\%s\\walls.json to start over' % (
                s, sides[s]['tries'], _say_reasons(sides[s]), skin))
        if built: bits.append('built: %s' % ', '.join(built))
        msg = '%s: %s' % (skin, '; '.join(bits))
    return {'ok': True, 'state': state, 'skin': skin, 'ran': ran, 'message': msg, 'guides': wdir, 'auto': auto,
            'sides': {s: {k: sides[s].get(k) for k in ('status', 'tries', 'tris', 'why', 'json', 'overlay', 'check', 'check_failed', 'sheet', 'painted_by')} for s in names},
            'next': 'install = {"tool":"relief","action":"install","skin":"%s","side":"all"} after the overlays are looked at; '
                    'the game chat must first check RaiseDoor leaves a door that starts at 0.6 m alone' % skin if state == 'built' else ''}


def auto_paint(skin, sd, st, wdir, state_dir, style_pics, S):
    """ask Tools\\wall_paint.py for this face's painting; on success it is saved as town_src\\kc_w_<skin>_<side>.png"""
    guide = os.path.join(wdir, 'guide_%s_%s.png' % (skin, sd)); pf = os.path.join(wdir, 'prompt_%s_%s.txt' % (skin, sd))
    rec_p = os.path.join(wdir, 'layout_%s_%s.recipe.json' % (skin, sd))
    if not (os.path.isfile(guide) and os.path.isfile(pf)): return {'ok': False, 'why': 'no guide or prompt for %s in %s' % (sd, wdir)}
    looks = [p for p in style_pics if p and os.path.isfile(p)]
    m = re.search(r'ATTACH IN THIS ORDER:.*?\(2\)\s*(\S+)', open(pf, encoding='utf-8').read())      # the prompt's own look picture
    if m:
        p2 = m.group(1) if os.path.isabs(m.group(1)) else os.path.join(CODE, m.group(1))
        if os.path.isfile(p2) and p2 not in looks: looks.append(p2)
    if sd != 'front':
        fp = S['sides'].get('front', {}).get('painting')
        if fp and os.path.isfile(fp): looks.append(fp)
    try: fb = json.load(open(rec_p))['guide']['face_box']
    except (OSError, ValueError, KeyError): fb = None
    tdir = os.path.join(state_dir, 'paint'); os.makedirs(tdir, exist_ok=True)
    n = st.get('auto_tries', 0) + 1
    out = os.path.join(tdir, 'kc_w_%s_%s_try%d.png' % (skin, sd, n))
    args = [os.path.join(os.path.dirname(os.path.abspath(__file__)), 'wall_paint.py'), '--guide', guide, '--prompt-file', pf, '--out', out,
            '--label', '%s_%s' % (skin, sd), '--seed', str(1000 + 7919 * n + SIDES.index(sd) if sd in SIDES else 1000 + n)]
    for p in looks: args += ['--style', p]
    if fb: args += ['--face-box', ','.join(str(v) for v in fb)]
    if st['status'] in ('repaint', 'error'):
        extra = repaint_words(rec_p, st)
        if extra: args += ['--extra', extra]
        # Nov 30 test (grange_hall): Gemini paints the look well but redraws the layout freely (windows 0.3 m off, then all
        # three missing). After Gemini's painting was refused for the layout, the next try waits for the edit model, which
        # starts from the guide itself, instead of spending another try on Gemini.
        if st.get('painted_by') == 'Gemini' and str(st.get('why') or '').startswith('the painting'):
            args += ['--engines', 'local']
    r = subprocess.run([sys.executable] + args, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=60 * 60, stdin=subprocess.DEVNULL, creationflags=NOWIN)
    res = last_json(r.stdout) or {'ok': False, 'why': 'wall_paint.py gave no answer: ' + ((r.stdout or '') + (r.stderr or '')).strip()[-300:]}
    if not res.get('ok') or not os.path.isfile(out): return res
    st['auto_tries'] = n
    pic = next((os.path.join(TOWN_SRC, 'kc_w_%s_%s%s' % (skin, sd, e)) for e in PAINT_EXT
                if os.path.isfile(os.path.join(TOWN_SRC, 'kc_w_%s_%s%s' % (skin, sd, e)))), None)
    if pic and round(os.path.getmtime(pic), 3) not in (st.get('auto_mtime'), st.get('painting_mtime')):
        return {'ok': False, 'why': 'a hand-saved painting arrived while painting; it wins'}
    dst = os.path.join(TOWN_SRC, 'kc_w_%s_%s.png' % (skin, sd))
    if pic and pic != dst: os.remove(pic)                                  # our own older try saved under another extension
    shutil.copy2(out, dst + '.tmp'); os.replace(dst + '.tmp', dst); os.utime(dst, None)
    st.update(auto_mtime=round(os.path.getmtime(dst), 3), auto_by=res.get('by'), auto_why=None, auto_next=0)
    return res


def install_one(new, live):
    if not os.path.isfile(new): return {'file': os.path.basename(live), 'ok': False, 'error': 'nothing in new\\ to install'}
    res = {'file': os.path.basename(live), 'ok': True, 'live': live}
    pairs = [(new, live)]
    npng, lpng = new[:-5] + '.png', live[:-5] + '.png'                 # layout-first walls come with their own (cropped) picture
    if new.endswith('.json') and os.path.isfile(npng) and os.path.getmtime(npng) >= os.path.getmtime(new) - 120: pairs.append((npng, lpng))
    for n, l in pairs:
        bak = l + '.bak'
        if os.path.isfile(l):
            if os.path.isfile(bak): os.replace(bak, bak + '-' + time.strftime('%Y%m%d-%H%M%S'))      # an earlier .bak is kept, not lost
            shutil.copy2(l, bak)
        tmp = l + '.new'; shutil.copy2(n, tmp); os.replace(tmp, l)
    res['bak'] = live + '.bak' if os.path.isfile(live + '.bak') else None
    if len(pairs) > 1: res['picture'] = lpng
    return res


def install(kind, name, side=None, force=False):
    name = clean(name)
    if kind == 'relief':
        res = []
        for sd in sides_of(side):
            new = os.path.join(TOWN, 'new', 'art_%s_%s.json' % (name, sd))
            try: c = json.load(open(new[:-5] + '.check.json'))
            except (OSError, ValueError): c = None
            if c is not None and not c.get('ok') and not force:           # relief_check.py failed it: only on purpose
                res.append({'file': os.path.basename(new), 'ok': False, 'error': 'relief_check failed checks %s (see %s); add force to install anyway'
                            % (c.get('failed'), os.path.basename(new[:-5] + '.sheet.jpg'))}); continue
            r = install_one(new, os.path.join(TOWN, 'art_%s_%s.json' % (name, sd)))
            r['checked'] = 'pass' if c and c.get('ok') else ('FAILED, installed with force' if c else 'not checked')
            res.append(r)
    elif kind == 'propshapes':
        res = [install_one(os.path.join(PROPS, 'new', 'prop_%s.json' % name), os.path.join(PROPS, 'prop_%s.json' % name))]
    else:
        raise ValueError('install relief|propshapes')
    return {'ok': all(r['ok'] for r in res), 'installed': res}


def main(a):
    flags = [x for x in a if x.startswith('--')]; a = [x for x in a if not x.startswith('--')]
    if not a: raise ValueError(__doc__ or 'see the top of relief_run.py')
    if a[0] == 'relief' and len(a) >= 3: return relief(a[1], a[2], '--patch' in flags, '--force' in flags)
    if a[0] == 'propshapes' and len(a) >= 2: return propshapes(a[1], a[2] if len(a) > 2 else None)
    if a[0] == 'install' and len(a) >= 3: return install(a[1], a[2], a[3] if len(a) > 3 else None, '--force' in flags)
    if a[0] == 'walls' and len(a) >= 5:
        pics = [x.split('=', 1)[1] for x in flags if x.startswith('--style-pic=')]
        return walls(a[1], a[2], a[3], a[4], '--auto' in flags, pics)
    raise ValueError('usage: relief <skin> <side|all> | propshapes <recipe> [atlas] | install relief <skin> <side|all> | '
                     'install propshapes <name> | walls <skin> <plan.json> <style.json> <state_dir>')


if __name__ == '__main__':
    try: res = main(sys.argv[1:])
    except Exception as e: res = {'ok': False, 'error': str(e)}
    if res.get('message'): print(res['message'])
    for s in (res.get('sides') if isinstance(res.get('sides'), list) else []): print('%-6s %s  %s' % (s['side'], 'ok' if s['ok'] else 'FAILED', s.get('summary') or s.get('error', '')))
    print(json.dumps(res))
    sys.exit(0 if res.get('ok') else 1)
