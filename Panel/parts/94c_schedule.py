# 94c_schedule.py - Dec 6: work schedule from a photo, and the sleep plan that follows from it.
# The phone app (Shifts tab) takes a photo of a printed work schedule; the hub reads it with its own vision checker (Qwen3-VL on the
# vision_ask in 10_hardware_services: the vision PC since Dec 8, never the 1660), keeps only the rows of the name set below, and the owner checks/fixes the shifts on
# the phone before they are saved. Status panels get the next 8 days of shifts and tonight's sleep plan inside their own 15 s poll
# (panel_poll), so nothing new listens anywhere and nothing leaves the house.
# Sleep plan: wake = shift start - wake_before_min, bedtime = wake - sleep_h. The panel warns warn_min before bedtime and rings at wake.
# The hub keeps its OWN calendar (Dec 6, owner's call): work shifts from photos or typed in, and his own events. Google is only a
# plug-in on the panel side (the board merges its synced Google calendar in when it has one); nothing here needs Google.
# Everything personal (the name, the shifts, the photos) lives in Panel\schedule\ (not in git). The code ships with no name.
import base64, datetime as _dt, json as _json, os, re, threading, time, uuid
SCHED_DIR = J(PANEL_DIR, 'schedule'); SCHED_FILE = J(SCHED_DIR, 'schedule.json'); SCHED_SCANS = J(SCHED_DIR, 'scans')
SCHED_LOCK = threading.Lock(); SCHED_READ = threading.Lock()
SCHED_JOBS = {}                                    # job id -> {state: reading|done|failed, t, shifts, off, note, error}
SCHED_DEFAULTS = {'name': '', 'sleep_h': 9.0, 'wake_before_min': 90, 'warn_min': 30, 'alarm': True, 'label': 'Work'}
SCHED_KEEP_SCANS = 10

def sched_data():
    d = load_json(SCHED_FILE, None)
    if not isinstance(d, dict): d = {}
    cfg = dict(SCHED_DEFAULTS); cfg.update({k: v for k, v in (d.get('cfg') or {}).items() if k in SCHED_DEFAULTS})
    d['cfg'] = cfg; d['shifts'] = [s for s in (d.get('shifts') or []) if isinstance(s, dict) and s.get('date')]
    return d
def sched_store(d):
    os.makedirs(SCHED_DIR, exist_ok=True); save_json(SCHED_FILE, d)

# ----------------------------------------------------------------------------- reading times and dates the way schedules write them
def sched_time(s):
    """'7', '7a', '7:30 AM', '0730', '19:00', '3:30p' -> 'HH:MM' (24 h), or '' when it is not a time"""
    s = str(s or '').strip().lower().replace('.', '').replace(' ', '')
    m = re.match(r'^(\d{1,2})(?::?(\d{2}))?(a|am|p|pm)?$', s)
    if not m: return ''
    h, mi, ap = int(m.group(1)), int(m.group(2) or 0), m.group(3) or ''
    if s.isdigit() and len(s) in (3, 4): h, mi = int(s[:-2]), int(s[-2:])
    if ap and not 1 <= h <= 12: return ''                     # Codex review Dec 8: "24:30AM" / "0PM" are not times
    if h > 23 and not (h == 24 and mi == 0): return ''
    if ap.startswith('p') and h < 12: h += 12
    if ap.startswith('a') and h == 12: h = 0
    if h > 24 or mi > 59: return ''
    return '%02d:%02d' % (h % 24, mi)
def sched_date(s, today=None):
    """'2026-12-08', '12/8', '12/8/26', 'Dec 8', 'Mon 12/8' -> 'YYYY-MM-DD' (the year nearest today when it is missing or odd)"""
    today = today or _dt.date.today(); s = str(s or '').strip()
    y = mo = d = None
    m = re.search(r'(\d{4})-(\d{1,2})-(\d{1,2})', s)
    if m: y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    else:
        m = re.search(r'(\d{1,2})[/.-](\d{1,2})(?:[/.-](\d{2,4}))?', s)
        if m:
            mo, d = int(m.group(1)), int(m.group(2))
            if m.group(3): y = int(m.group(3)); y = y + 2000 if y < 100 else y
        else:
            mons = ['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec']
            m = re.search(r'([a-z]{3})[a-z]*\.?\s+(\d{1,2})', s.lower())
            if m and m.group(1) in mons: mo, d = mons.index(m.group(1)) + 1, int(m.group(2))
    if not mo or not d: return ''
    if y and abs(y - today.year) <= 1:
        try: return _dt.date(y, mo, d).isoformat()
        except ValueError: return ''
    best = None
    for yy in (today.year - 1, today.year, today.year + 1):
        try: c = _dt.date(yy, mo, d)
        except ValueError: continue
        if best is None or abs((c - today).days) < abs((best - today).days): best = c
    return best.isoformat() if best else ''
def sched_clean(items, today=None):
    """the model's list -> [{date, start, end}] sorted, one per date+start, with obvious junk dropped"""
    out, seen = [], set()
    for it in items or []:
        if not isinstance(it, dict): continue
        dt = sched_date(it.get('date'), today); st = sched_time(it.get('start')); en = sched_time(it.get('end'))
        if not dt or not st or (dt, st) in seen: continue
        seen.add((dt, st)); out.append({'date': dt, 'start': st, 'end': en})
    return sorted(out, key=lambda x: (x['date'], x['start']))

# ----------------------------------------------------------------------------- the reading itself (one at a time)
# Dec 8 (report card row 30): the whole photo read at once got 1 of 7 shifts right (the model made times up). Now "crop the row":
#   1. the vision model points at the name (a box around "<name>" on every page of the photo)
#   2. the hub finds that page's header band (the blue / grey bar with the dates) above the name, straightens the page by the
#      header's bottom edge, finds the row's grid lines, and cuts header + row out of the FULL photo into one strip, blown up 2x
#   3. the strip is read with a tight prompt (each day column: date and shift), then checked: the name on the row is the set name,
#      the weekday matches the date, times parse, end after start, all dates in one week. A strip that fails a check is read again
#      and only shifts both reads agree on are kept.
#   4. nothing found this way -> the old whole-photo read, as before.
# The vision model is the vision checker (vision_ask: the vision PC, Qwen3-VL 8B on the MSI Thin, since Dec 8; never the 1660).
SCHED_PROMPT = """This is a photo of a work schedule. Find the row (or the entries) for the person named "{name}". Ignore everyone else.
Today is {today} ({wd}). For every day that {name} works, give the date and the start and end time.
If the schedule shows weekdays with no dates, work out the dates from the column headers or the week shown, nearest to today.
A cell that is empty or says OFF, X, RDO, PTO, VAC or similar is a day off.
Answer with ONLY this JSON and nothing else:
{{"found_name": true, "week": "the dates the schedule covers", "shifts": [{{"date": "YYYY-MM-DD", "start": "HH:MM", "end": "HH:MM"}}], "off": ["YYYY-MM-DD"]}}
Use 24-hour times. If you cannot find {name} on the schedule, answer {{"found_name": false, "shifts": [], "off": []}}."""
SCHED_FIND_PROMPT = """This photo shows a printed work schedule table (maybe several pages). Locate every table row whose employee name contains "{name}" (there can be one per page). Output the bbox of the name text in JSON format: [{{"bbox_2d": [x1, y1, x2, y2], "label": "the full name as printed"}}]. If the name is not in the photo, output []."""
SCHED_STRIP_PROMPT = """This strip is cut from a printed weekly work schedule: the top part is the table header (each day with its date, and under each day a "Shift" and an "Hours" column), the bottom part is ONE employee's row.
For each day in the header, from left to right, copy exactly what the bottom row shows in that day's Shift column (or "" when that cell is empty). Ignore the Hours columns.
Answer with ONLY this JSON:
{"name": "the name at the left of the row", "days": [{"day": "Sun 12/6/2026", "shift": "9:30AM - 6:30PM"}]}"""
SCHED_FIND_SIDE = 1600          # the photo is shrunk to this for finding the name (the strips come from the full photo)
def _sched_json(txt):
    t = re.sub(r'^```(?:json)?|```$', '', (txt or '').strip(), flags=re.M).strip()
    a, b = t.find('{'), t.rfind('}')
    if a < 0 or b <= a: raise ValueError('no JSON in the answer')
    return _json.loads(t[a:b + 1])
def _sched_one(path, name, today):
    """the old way: the whole photo in one question"""
    q = SCHED_PROMPT.format(name=name, today=today.isoformat(), wd=today.strftime('%A'))
    last = ''
    for attempt in range(2):
        r = vision_ask(path, q if not attempt else q + '\nYour last answer was not valid JSON. Reply with the JSON only.', max_tokens=900, wait=180)
        last = r.get('answer') or ''
        try: j = _sched_json(last)
        except ValueError: continue
        return {'shifts': sched_clean(j.get('shifts'), today), 'off': sorted({x for x in (sched_date(o, today) for o in (j.get('off') or [])) if x}),
                'found_name': bool(j.get('found_name', True)), 'week': str(j.get('week') or '')[:80], 'raw': last[:1500], 'seconds': r.get('seconds'), 'how': 'whole photo'}
    raise RuntimeError('The vision model did not give a usable answer: %s' % last[:200])

# --- finding the header band and the row (Pillow only)
def _sc_mask(im):
    """header colour: saturated blue, or dark grey (both print styles seen on the board)"""
    from PIL import ImageChops
    r, g, b = im.convert('RGB').split()
    blue = ImageChops.multiply(ImageChops.subtract(b, r).point(lambda v: 255 if v > 40 else 0), b.point(lambda v: 255 if v > 60 else 0))
    sat = ImageChops.subtract(ImageChops.lighter(ImageChops.lighter(r, g), b), ImageChops.darker(ImageChops.darker(r, g), b))
    gray = ImageChops.multiply(im.convert('L').point(lambda v: 255 if v < 120 else 0), sat.point(lambda v: 255 if v < 40 else 0))
    return ImageChops.lighter(blue, gray)
def _sc_rows(m):
    from PIL import Image
    return [v / 255 for v in m.resize((1, m.size[1]), Image.BOX).getdata()]
def _sc_cols(m):
    from PIL import Image
    return [v / 255 for v in m.resize((m.size[0], 1), Image.BOX).getdata()]
def sched_headers(im, m=None):
    """header bands of every page in the photo: [{y0, y1, x0, x1}] top to bottom"""
    m = m or _sc_mask(im); W, H = m.size; frac = _sc_rows(m); bands = []; y = 0
    while y < H:
        if frac[y] > 0.35:
            s0 = y
            while y < H and frac[y] > 0.35: y += 1
            if bands and s0 - bands[-1][1] <= max(6, H // 250): bands[-1][1] = y
            else: bands.append([s0, y])
        y += 1
    out = []
    for y0, y1 in bands:
        if y1 - y0 < max(8, H // 80): continue
        runs = []
        for x, v in enumerate(_sc_cols(m.crop((0, y0, W, y1)))):        # the longest stretch of header colour (a neighbouring page is another)
            if v <= 0.5: continue
            if runs and x - runs[-1][1] <= max(12, W // 100): runs[-1][1] = x
            else: runs.append([x, x])
        if not runs: continue
        x0, x1 = max(runs, key=lambda r: r[1] - r[0])
        if x1 - x0 >= W * 0.3: out.append({'y0': y0, 'y1': y1, 'x0': x0, 'x1': x1})
    return out, m
def _sc_skew(m, h):
    """angle in degrees of the header band's bottom edge (the photo is rarely straight)"""
    import math
    px = m.load(); xs, ys = [], []
    step = max(2, (h['x1'] - h['x0']) // 250)
    for x in range(h['x0'] + 5, h['x1'] - 5, step):
        last = None
        for y in range(h['y0'], min(m.size[1], h['y1'] + max(15, (h['y1'] - h['y0']) // 5))):
            if px[x, y]: last = y
        if last is not None: xs.append(x); ys.append(last)
    def fit(xs, ys):
        n = len(xs); mx = sum(xs) / n; my = sum(ys) / n; sxx = sum((x - mx) ** 2 for x in xs) or 1
        k = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx; return k, my - k * mx
    if len(xs) < 10: return 0.0
    k, c = fit(xs, ys)
    keep = [(x, y) for x, y in zip(xs, ys) if abs(y - (k * x + c)) < max(4, (h['y1'] - h['y0']) / 20)]
    if len(keep) > 10: k, c = fit([a for a, _ in keep], [b for _, b in keep])
    ang = math.degrees(math.atan(k))
    return ang if abs(ang) < 8 else 0.0
def sched_strip(im, cx, cy, scale=2.0):
    """(cx, cy) = centre of the name in the photo -> (strip picture, info): the page's header band with the name's row under it,
    straightened, cut from the full photo and blown up. (None, {'error'}) when there is no header above the name."""
    from PIL import Image
    pick = lambda hs: [h for h in hs if h['y0'] + 0.5 * (h['y1'] - h['y0']) <= cy]     # the name box can be a little high
    hs, m = sched_headers(im); above = pick(hs)
    if not above: return None, {'error': 'no header above the name'}
    h = above[-1]; ang = _sc_skew(m, h)
    if abs(ang) > 0.15:
        im = im.rotate(ang, resample=Image.BICUBIC, center=(cx, cy), fillcolor=(255, 255, 255))
        hs, m = sched_headers(im); above = pick(hs)
        if not above: return None, {'error': 'no header after straightening'}
        h = above[-1]
    x0, x1 = h['x0'], h['x1']
    rh = max(12, (h['y1'] - h['y0']) // 2)                   # a row is about half the (two-line) header high
    cy = max(cy, h['y1'] + rh * 0.45)                        # a name box that overlaps the header: its row is the first one under it
    frac = _sc_rows(im.convert('L').crop((x0, 0, x1 + 1, im.size[1])).point(lambda v: 255 if v < 165 else 0))
    up = [y for y in range(int(cy) - 3, max(h['y1'], int(cy) - 2 * rh), -1) if frac[y] > 0.35]     # grid lines across the table
    dn = [y for y in range(int(cy) + 3, min(im.size[1], int(cy) + 2 * rh)) if frac[y] > 0.35]
    top = up[0] if up else int(cy - rh * 0.5)
    bot = dn[0] if dn else int(cy + rh * 0.9)
    if bot - top < 0.5 * rh: bot = top + rh
    pad = max(3, rh // 12)
    hdr = im.crop((x0, max(0, h['y0'] - pad), x1 + 1, h['y1'] + pad)); row = im.crop((x0, max(0, top - pad), x1 + 1, min(im.size[1], bot + pad)))
    out = Image.new('RGB', (hdr.size[0], hdr.size[1] + row.size[1] + 6), (255, 255, 255))
    out.paste(hdr, (0, 0)); out.paste(row, (0, hdr.size[1] + 6))
    if out.size[0] * scale > 3000: scale = max(1.0, 3000 / out.size[0])
    out = out.resize((int(out.size[0] * scale), int(out.size[1] * scale)), Image.LANCZOS)
    return out, {'angle': round(ang, 2), 'header': h, 'row': [top, bot]}

# --- the reading
def _sc_boxes(txt, w, h, sent_w, sent_h):
    """the model's boxes -> [(cx, cy)] in photo pixels. Qwen3-VL gives 0-1000; a model that gives pixels of the picture it saw also works."""
    t = re.sub(r'^```(?:json)?|```$', '', (txt or '').strip(), flags=re.M).strip()
    a, b = t.find('['), t.rfind(']')
    try: items = _json.loads(t[a:b + 1]) if a >= 0 and b > a else []
    except ValueError: items = [{'bbox_2d': [float(x) for x in m]} for m in re.findall(r'\[\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)\s*\]', t)]
    out = []
    for it in items if isinstance(items, list) else []:
        bb = it.get('bbox_2d') if isinstance(it, dict) else it
        if not isinstance(bb, (list, tuple)) or len(bb) != 4: continue
        try: x1, y1, x2, y2 = (float(v) for v in bb)
        except (TypeError, ValueError): continue
        if max(x1, y1, x2, y2) <= 1000: sx, sy = w / 1000.0, h / 1000.0
        else: sx, sy = w / float(sent_w), h / float(sent_h)
        cx, cy = (x1 + x2) / 2 * sx, (y1 + y2) / 2 * sy
        if 0 <= cx < w and 0 <= cy < h and not any(abs(cy - c[1]) < h * 0.02 for c in out): out.append((cx, cy))
    return sorted(out, key=lambda c: c[1])
SHIFT_RE = re.compile(r'(\d{1,2}(?::\d{2})?\s*[ap]\.?\s*m?\.?)\s*(?:-|–|—|to)\s*(\d{1,2}(?::\d{2})?\s*[ap]\.?\s*m?\.?)', re.I)
def sched_check_strip(j, name, today):
    """one strip answer -> (shifts, off, problems). problems = what failed the checks (empty = clean)"""
    probs, shifts, off, dates = [], [], [], []
    got = set(re.findall(r'[^\W\d_]+', str(j.get('name') or '').lower()))          # Codex review Dec 8: whole words, every word of the set name
    want = re.findall(r'[^\W\d_]+', name.lower())
    if want and not all(w in got for w in want): probs.append('the row says %r, not %r' % (j.get('name'), name))
    wds = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun']
    for d in j.get('days') or []:
        if not isinstance(d, dict): continue
        day = str(d.get('day') or ''); dt = sched_date(day, today); cell = str(d.get('shift') or '').strip()
        if not dt: probs.append('no date in %r' % day); continue
        dates.append(dt)
        m = re.match(r'\s*([a-z]{3})', day.lower())
        if m and m.group(1) in wds and wds.index(m.group(1)) != _dt.date.fromisoformat(dt).weekday(): probs.append('%s is not a %s' % (dt, m.group(1)))
        if not cell or cell.upper() in ('OFF', 'X', 'RDO', 'PTO', 'VAC', '-'): off.append(dt); continue
        sm = SHIFT_RE.search(cell)
        st, en = (sched_time(sm.group(1)), sched_time(sm.group(2))) if sm else ('', '')
        if not st or not en: probs.append('%s: %r is not a shift' % (dt, cell)); continue
        if en <= st and en > '06:00': probs.append('%s: ends %s before it starts %s' % (dt, en, st)); continue
        shifts.append({'date': dt, 'start': st, 'end': en})
    if dates:
        ds = sorted(_dt.date.fromisoformat(x) for x in dates)
        if (ds[-1] - ds[0]).days > 6: probs.append('dates span more than a week (%s to %s)' % (ds[0], ds[-1]))
        if len(set(dates)) != len(dates): probs.append('a date shows twice')
    else: probs.append('no days read')
    return shifts, sorted(set(off)), probs
SCHED_READS = 2                           # reads of a strip that failed a check (2 = read once more and keep what both agree on)
def sched_read(path, name, today=None, log=None):
    """reads one schedule photo -> {shifts, off, found_name, week, raw, seconds, how, pages, problems}"""
    from PIL import Image, ImageOps
    today = today or _dt.date.today(); t0 = time.time(); log = log or (lambda m: None)
    im = ImageOps.exif_transpose(Image.open(path)).convert('RGB'); W, H = im.size
    small = im.copy(); small.thumbnail((SCHED_FIND_SIDE, SCHED_FIND_SIDE), Image.LANCZOS)
    work = J(SCHED_SCANS, 'strips'); os.makedirs(work, exist_ok=True)
    base = os.path.splitext(os.path.basename(path))[0]
    for x in os.listdir(work):                             # strips older than a day go
        try:
            if os.path.getmtime(J(work, x)) < time.time() - 86400: os.remove(J(work, x))
        except OSError: pass
    fp = J(work, base + '-find.jpg'); small.save(fp, quality=92)
    found = vision_ask(fp, SCHED_FIND_PROMPT.format(name=name), max_tokens=300, wait=180)
    spots = _sc_boxes(found.get('answer'), W, H, small.size[0], small.size[1])
    log('name found at %s (%ss)' % ([(int(x), int(y)) for x, y in spots], found.get('seconds')))
    shifts, off, pages, probs, raws = [], set(), [], [], [found.get('answer', '')[:300]]
    for i, (cx, cy) in enumerate(spots):
        strip, info = sched_strip(im, cx, cy)
        if strip is None: probs.append('page %d: %s' % (i + 1, info['error'])); continue
        sp = J(work, '%s-strip%d.jpg' % (base, i + 1)); strip.save(sp, quality=92)
        reads = []
        for n in range(SCHED_READS):
            r = vision_ask(sp, SCHED_STRIP_PROMPT, max_tokens=600, wait=180); raws.append(r.get('answer', '')[:600])
            try: j = _sched_json(r.get('answer'))
            except ValueError: reads.append(([], [], ['not JSON'])); log('page %d read %d: not JSON' % (i + 1, n + 1)); continue
            reads.append(sched_check_strip(j, name, today))
            log('page %d read %d (%ss): %d shifts, problems: %s' % (i + 1, n + 1, r.get('seconds'), len(reads[-1][0]), reads[-1][2] or 'none'))
            if not reads[-1][2]: break                    # a clean read is kept as it is
        clean = [x for x in reads if not x[2]]
        if clean: got, gotoff = clean[0][0], clean[0][1]
        elif len(reads) >= 2:                             # no clean read: only what two reads agree on
            key = lambda s: (s['date'], s['start'], s['end'])
            both = set(map(key, reads[0][0])) & set(map(key, reads[1][0]))
            got = [s for s in reads[0][0] if key(s) in both]; gotoff = sorted(set(reads[0][1]) & set(reads[1][1]))
            probs.append('page %d: %s (kept only what two reads agree on)' % (i + 1, '; '.join(reads[0][2])[:200]))
        else:
            got, gotoff = [], []; probs.append('page %d: %s' % (i + 1, '; '.join(reads[0][2] if reads else ['no answer'])[:200]))
        shifts += got; off |= set(gotoff); pages.append({'strip': os.path.basename(sp), 'angle': info['angle'], 'shifts': len(got)})
    if not pages:                                           # the name was not found (or no table header): the old whole-photo read
        log('crop reader found no row (%s): whole photo instead' % ('; '.join(probs) or 'name not found'))
        res = _sched_one(path, name, today); res['seconds'] = round(time.time() - t0, 1); res['problems'] = probs
        return res
    shifts = sched_clean(shifts, today); off = sorted(off - {s['date'] for s in shifts})
    week = '%s to %s' % (min(x['date'] for x in shifts), max(x['date'] for x in shifts)) if shifts else ''
    return {'shifts': shifts, 'off': off, 'found_name': True, 'week': week, 'raw': '\n'.join(raws)[:1500], 'seconds': round(time.time() - t0, 1),
            'how': 'crop the row (%d page%s)' % (len(pages), '' if len(pages) == 1 else 's'), 'pages': pages, 'problems': probs}
def _sched_job(jid, path, name):
    try:
        with SCHED_READ:
            SCHED_JOBS[jid]['state'] = 'reading'
            res = sched_read(path, name, log=lambda m: plog('schedule: ' + m))
        SCHED_JOBS[jid].update(state='done', **res)
        plog('schedule: read %s, %d shifts for %s, %s in %ss%s' % (os.path.basename(path), len(res['shifts']), 'the set name' if res['found_name'] else 'NO name match', res.get('how'), res.get('seconds'), ('; ' + '; '.join(res['problems'])) if res.get('problems') else ''))
    except Exception as e:
        SCHED_JOBS[jid].update(state='failed', error=str(e)[:300]); plog('schedule: reading failed: %r' % e)
def _sched_prune():
    try:
        f = sorted((x for x in os.listdir(SCHED_SCANS) if x.endswith('.jpg')), reverse=True)      # (strips live in scans\strips, cleared after a day)
        for x in f[SCHED_KEEP_SCANS:]: os.remove(J(SCHED_SCANS, x))
    except OSError: pass
    for k in [k for k, v in SCHED_JOBS.items() if v['t'] < time.time() - 3600]: SCHED_JOBS.pop(k, None)

# ----------------------------------------------------------------------------- shifts and the sleep plan
def _sched_ts(date, hhmm):
    y, mo, d = (int(x) for x in date.split('-')); h, mi = (int(x) for x in hhmm.split(':'))
    return time.mktime((y, mo, d, h, mi, 0, 0, 0, -1))
def sched_upcoming(days=8, kind=None):
    """hub calendar entries from now (or still running) to days ahead: work shifts and the owner's own events"""
    d = sched_data(); now = time.time(); out = []
    for s in d['shifts']:
        k = s.get('kind') or 'work'
        if kind and k != kind: continue
        try:
            if s.get('start'):
                b = _sched_ts(s['date'], s['start'])
                e = _sched_ts(s['date'], s['end']) if s.get('end') else b + (8 * 3600 if k == 'work' else 900 if k == 'alarm' else 3600)
                if e <= b: e += 86400                                 # overnight shift
            else: b = _sched_ts(s['date'], '00:00'); e = b + 86400   # all day
        except (ValueError, KeyError): continue
        if e < now or b > now + days * 86400: continue
        out.append({'id': s.get('id', ''), 'kind': k, 'title': s.get('title') or (d['cfg']['label'] if k == 'work' else '(no title)'),
                    'date': s['date'], 'start': s.get('start', ''), 'end': s.get('end', ''), 'all_day': not s.get('start'),
                    'begin_ms': int(b * 1000), 'end_ms': int(e * 1000), 'set': s.get('set', 0), 'night': bool(s.get('night'))})
    return sorted(out, key=lambda x: x['begin_ms'])
def sched_windows(days=3):
    """[{bed_ms, wake_ms, shift}] for the next shifts: the sleep windows (night mode and quiet hours on the panels)"""
    cfg = sched_data()['cfg']; out = []
    for s in sched_upcoming(days, 'work'):
        if s['all_day']: continue
        wake = s['begin_ms'] / 1000 - float(cfg['wake_before_min']) * 60; bed = wake - float(cfg['sleep_h']) * 3600
        out.append({'shift': s['date'] + ' ' + s['start'], 'bed_ms': int(bed * 1000), 'wake_ms': int(wake * 1000), 'id': '%s-%s' % (s['date'], s['start'])})
    for s in sched_upcoming(days, 'alarm'):                 # Dec 8: one-off alarms (kind "alarm"): ring at their own time, same trill + spoken time
        if s['all_day']: continue
        wake = s['begin_ms'] / 1000
        bed = (max(wake - float(cfg['sleep_h']) * 3600, float(s.get('set') or 0)) if s.get('night')   # a sleep alarm: night from when it was set
               else min(wake, float(s.get('set') or wake)) - 3600)    # a daytime one: no night, and a bedtime already an hour past so the board says nothing
        out.append({'shift': s['date'] + ' ' + s['start'], 'bed_ms': int(bed * 1000), 'wake_ms': int(wake * 1000), 'id': 'al-' + str(s['id']), 'kind': 'alarm', 'title': s['title'], 'night': bool(s.get('night'))})
    return sorted(out, key=lambda w: w['wake_ms'])
def sched_sleep():
    """the next wake alarm and the bedtime before it (only for a shift whose wake time is still ahead, or rang under 15 min ago)"""
    cfg = sched_data()['cfg']; now = time.time()
    live = [w for w in sched_windows(3) if w['wake_ms'] / 1000 > now - 900]
    due = [w for w in live if w['wake_ms'] / 1000 <= now]
    w = due[-1] if due else (live[0] if live else None)         # agy review: a newly due alarm beats one that rang a few minutes ago
    if not w: return None
    return dict(w, warn_min=int(cfg['warn_min']), alarm=True if w.get('kind') == 'alarm' else bool(cfg['alarm']))   # a one-off alarm always rings
def sched_asleep(now=None):
    """True while now is inside a sleep window (bedtime to wake)"""
    now = (now or time.time()) * 1000
    return any(w['bed_ms'] <= now < w['wake_ms'] for w in sched_windows(2) if w.get('kind') != 'alarm' or w.get('night'))
def sched_panel():
    cfg = sched_data()['cfg']
    sl = sched_sleep()
    return {'label': 'Alarm' if sl and sl.get('kind') == 'alarm' else cfg['label'], 'shifts': sched_upcoming(8), 'sleep': sl, 'windows': sched_windows(3), 'asleep': sched_asleep()}

# ----------------------------------------------------------------------------- phone ops
SCHED_CHANGES = ('sched_scan', 'sched_save', 'sched_add', 'sched_del', 'sched_cfg')
def sched_op(did, op, a):
    if op == 'sched_list':
        d = sched_data()
        return {'cfg': d['cfg'], 'shifts': sched_upcoming(60), 'sleep': sched_sleep(), 'vision': bool(vision_available())}
    if op == 'sched_cfg':
        with SCHED_LOCK:
            d = sched_data(); c = d['cfg']
            if 'name' in a: c['name'] = re.sub(r'[^\w .,\'-]', '', str(a.get('name') or ''))[:40].strip()
            for k, lo, hi in (('sleep_h', 4, 12), ('wake_before_min', 0, 240), ('warn_min', 0, 120)):
                if k in a:
                    try: c[k] = max(lo, min(hi, float(a[k]) if k == 'sleep_h' else int(a[k])))
                    except (TypeError, ValueError): pass
            if 'alarm' in a: c['alarm'] = bool(a['alarm'])
            sched_store(d)
        return {'cfg': c, 'sleep': sched_sleep(), 'message': 'Saved.'}
    if op == 'sched_scan':
        name = sched_data()['cfg']['name']
        if not name: return {'error': 'Set the name to look for on the schedule first.'}
        if not vision_available(): return {'error': 'No vision checker: set the vision PC on the hub (Services page).'}
        if not phone_count(did): return {'error': 'Daily limit for this phone reached.'}
        try: raw = base64.b64decode(str(a.get('img') or ''), validate=True)
        except Exception: return {'error': 'That picture did not arrive in one piece.'}
        if len(raw) < 2000 or raw[:3] != b'\xff\xd8\xff': return {'error': 'That is not a JPEG photo.'}
        os.makedirs(SCHED_SCANS, exist_ok=True)
        jid = uuid.uuid4().hex[:12]; path = J(SCHED_SCANS, time.strftime('%Y%m%d-%H%M%S-') + jid + '.jpg')
        with open(path, 'wb') as f: f.write(raw)
        _sched_prune()
        SCHED_JOBS[jid] = {'state': 'waiting', 't': time.time(), 'shifts': [], 'off': []}
        threading.Thread(target=_sched_job, args=(jid, path, name), daemon=True).start()
        return {'job': jid, 'message': 'Reading the schedule (a few minutes: it finds your row on every page, then reads it).'}
    if op == 'sched_job':
        j = SCHED_JOBS.get(str(a.get('job') or ''))
        if not j: return {'error': 'That reading is gone (the hub restarted?). Take the photo again.'}
        return {k: v for k, v in j.items() if k != 't'}
    if op == 'sched_save':                 # replaces the shifts on the dates the photo covers (the reviewed list + its days off)
        today = _dt.date.today(); new = sched_clean(a.get('shifts'), today)
        dates = {s['date'] for s in new} | {x for x in (sched_date(o, today) for o in (a.get('cover') or [])) if x}
        with SCHED_LOCK:
            d = sched_data()
            keep = [s for s in d['shifts'] if ((s.get('kind') or 'work') != 'work' or s['date'] not in dates) and s['date'] >= (today - _dt.timedelta(days=14)).isoformat()]
            for s in new: s['id'] = uuid.uuid4().hex[:8]; s['src'] = 'photo'; s['kind'] = 'work'
            d['shifts'] = sorted(keep + new, key=lambda x: (x['date'], x.get('start', ''))); sched_store(d)
        return {'message': 'Saved %d shift%s.' % (len(new), '' if len(new) == 1 else 's'), 'shifts': sched_upcoming(60), 'sleep': sched_sleep()}
    if op == 'sched_add':                  # a manual entry: a work shift or an event of his own (all day when it has no start time)
        today = _dt.date.today(); dt = sched_date(a.get('date'), today); st = sched_time(a.get('start')); en = sched_time(a.get('end'))
        kind = a.get('kind') if a.get('kind') in ('work', 'alarm') else 'event'; title = re.sub(r'[\x00-\x1f]', '', str(a.get('title') or ''))[:80].strip()
        if not dt: return {'error': 'Pick a date.'}
        if kind == 'work' and not st: return {'error': 'A work shift needs a start time.'}
        if kind == 'alarm' and not st: return {'error': 'An alarm needs a time.'}
        if kind == 'alarm':
            title = title or 'Alarm'; en = ''; e_set = int(time.time())
            if not dt or not st or _sched_ts(dt, st) <= e_set: return {'error': 'That time has already passed. Pick a later time (or tomorrow).'}
        if kind == 'event' and not title: return {'error': 'Give the event a name.'}
        e = {'id': uuid.uuid4().hex[:8], 'date': dt, 'kind': kind, 'src': 'manual'}
        if st: e['start'] = st
        if st and en: e['end'] = en
        if title: e['title'] = title
        if kind == 'alarm':        # a sleep alarm (night mode until it rings): said so, or set in the evening / night for 2-14 h later
            gap = _sched_ts(dt, st) - e_set; hr = time.localtime(e_set).tm_hour
            e['set'] = e_set; e['night'] = bool(a['night']) if 'night' in a else ((hr >= 19 or hr < 7) and 2 * 3600 <= gap <= 14 * 3600)
        with SCHED_LOCK:
            d = sched_data(); d['shifts'] = sorted(d['shifts'] + [e], key=lambda x: (x['date'], x.get('start', ''))); sched_store(d)
        return {'message': 'Added.', 'shifts': sched_upcoming(60), 'sleep': sched_sleep()}
    if op == 'sched_del':
        sid = str(a.get('id') or '')
        with SCHED_LOCK:
            d = sched_data(); n = len(d['shifts']); d['shifts'] = [s for s in d['shifts'] if s.get('id') != sid]; sched_store(d)
        return {'message': 'Removed.' if len(d['shifts']) < n else 'Not found.', 'shifts': sched_upcoming(60), 'sleep': sched_sleep()}
    return {'error': 'unknown request'}

# ----------------------------------------------------------------------------- hook into the phone door (88_phone.py) without editing it
_SCHED_PREV_OP = phone_op
def phone_op(did, op, a):
    if op.startswith('sched_'): return sched_op(did, op, a)
    return _SCHED_PREV_OP(did, op, a)
_SCHED_PREV_POLL = panel_poll
def panel_poll(did, a):
    r = _SCHED_PREV_POLL(did, a)
    try: r['sched'] = sched_panel()
    except Exception as e: plog('schedule: panel data failed: %r' % e)
    return r
PHONE_CHANGES = tuple(PHONE_CHANGES) + SCHED_CHANGES          # look-only phones away from home can read the shifts, not change them
