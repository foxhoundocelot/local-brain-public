# 94sa_staff_looks.py - Dec 8: a face for every employee, and (optional) a voice.
# The faces are drawn here, as small SVG pictures, in Local-Brain's own flat office-comic style: round head, thick outline, dot eyes,
# shirt and tie. Nothing is downloaded and no AI makes them, so they work offline and in the public .exe. Each look is picked at
# random when someone is hired, steered by what the owner chose: the job (an artist may get a beret, someone in Operations a hard hat
# or a headset, a code reviewer glasses and pens), the skills, and the look style (any / feminine / masculine). "New look" rerolls it.
# The look is saved in employee.json as numbers and picks from fixed lists, never as free text, so the SVG holds nothing anyone typed.
#
# Voice (off by default): each employee also gets a voice: a Kokoro voice blend for Tools\lb_voice.py when this PC has it, plus a pitch
# and speed for the browser's own voice when it does not. Only spoken when the owner presses "Read aloud" or turns their voice on.
#
#   GET  /api/x/staff/avatar?id=<employee>        the face as SVG (owner only)
#   POST /api/x/staff {"action": "look", "id", "style"?, "reroll"?}       a new look for someone on staff
#   POST /api/x/staff {"action": "voice", "id", "on"}                       their voice on / off
#   POST /api/x/staff {"action": "speak", "id", "text"}                     -> {type, data} (a wav) or {browser: {pitch, rate, voice_hint}}
import random as _look_random, base64 as _look_b64, hashlib as _look_hash

STAFF_LOOK_STYLES = ('any', 'feminine', 'masculine')
STAFF_LOOK_SKIN = ('#f6d7bf', '#eec3a0', '#d9a37c', '#b97f57', '#8d5a3b', '#5f3b28')
STAFF_LOOK_HAIRC = ('#2a2220', '#4a3326', '#7a4b2a', '#b3773e', '#d9b46a', '#9a9aa4', '#c2462e', '#3b3f6b')
STAFF_LOOK_SHIRT = ('#ffffff', '#cfe0f5', '#f2e3c6', '#d5ecd6', '#e8d3ef', '#f4d1d1', '#dfe2e6', '#2f3a4e')
STAFF_LOOK_TIE = ('#c0392b', '#2e5aa8', '#1f7a5a', '#8e44ad', '#d68910', '#1d1d27')
STAFF_LOOK_HAIR = {'feminine': ('long', 'bob', 'bun', 'ponytail', 'curly_long', 'pixie'),
                   'masculine': ('short', 'side_part', 'buzz', 'curly_short', 'ring', 'quiff')}
STAFF_LOOK_NECK = ('tie', 'bowtie', 'lanyard', 'open', 'necklace', 'turtleneck', 'vest')
STAFF_LOOK_HAT = ('none', 'hardhat', 'beret', 'headset', 'cap')
STAFF_LOOK_MOUTH = ('smile', 'grin', 'flat', 'smirk')
STAFF_LOOK_EXTRA = ('none', 'pens', 'pencil', 'smudge', 'badge', 'magnifier')
STAFF_LOOK_FACE = ('none', 'beard', 'mustache', 'stubble')
STAFF_VOICES = {'feminine': ('af_heart', 'af_bella', 'af_nicole', 'af_sarah', 'bf_emma', 'bf_isabella'),
                'masculine': ('am_michael', 'am_onyx', 'am_adam', 'am_eric', 'bm_george', 'bm_lewis')}


def staff_look_pick(rng, items, weights=None):
    return rng.choices(items, weights=weights)[0] if weights else rng.choice(items)


def staff_look_make(style='any', seed=None, job='', dept='', skills=(), kind=''):
    """a new look: plain picks from the fixed lists above. job / dept / skills / kind (what they are in charge of) steer the odds."""
    style = style if style in STAFF_LOOK_STYLES else 'any'
    seed = int(seed) if str(seed or '').isdigit() else _look_random.randint(1, 10 ** 9)
    rng = _look_random.Random('%d|%s|%s|%s|%s|%s' % (seed, style, job, dept, ','.join(skills or ()), kind))
    sty = style if style != 'any' else rng.choice(('feminine', 'masculine'))
    low = ' '.join([str(job), str(dept), str(kind)] + list(skills or ())).lower()
    hat = {'none': 70, 'hardhat': 0, 'beret': 0, 'headset': 4, 'cap': 3}
    neck = {'tie': 30, 'bowtie': 6, 'lanyard': 14, 'open': 18, 'necklace': 8 if sty == 'feminine' else 0, 'turtleneck': 8, 'vest': 0}
    extra = {'none': 50, 'pens': 6, 'pencil': 4, 'smudge': 0, 'badge': 8, 'magnifier': 0}
    glasses = 25
    if re.search(r'code|engineer|dev|firmware|review', low): glasses += 35; extra['pens'] += 30; neck['open'] += 15
    if re.search(r'qc|quality|inspect|check', low): extra['magnifier'] += 40; glasses += 10
    if re.search(r'art|asset|picture|paint|3d|sprite', low): hat['beret'] += 45; extra['smudge'] += 35; neck['turtleneck'] += 25
    if re.search(r'writ|lore|story|teacher', low): extra['pencil'] += 45; neck['turtleneck'] += 10
    if re.search(r'research|librar|study', low): glasses += 40; neck['bowtie'] += 20
    if re.search(r'plan|manag|lead|head', low): neck['tie'] += 30
    if re.search(r'office|assistant|helper', low): hat['headset'] += 35; neck['lanyard'] += 20
    if re.search(r'operation|workload|render|build|transcode|backup|drive|server|farm|unity|ci', low):
        hat['hardhat'] += 45; hat['headset'] += 25; neck['vest'] += 50; extra['badge'] += 20
    p = lambda d: staff_look_pick(rng, list(d.keys()), list(d.values()))
    look = {'v': 1, 'seed': seed, 'style': style, 'sty': sty,
            'skin': rng.randrange(len(STAFF_LOOK_SKIN)), 'hairc': rng.randrange(len(STAFF_LOOK_HAIRC)), 'shirt': rng.randrange(len(STAFF_LOOK_SHIRT)),
            'tie': rng.randrange(len(STAFF_LOOK_TIE)), 'hair': rng.choice(STAFF_LOOK_HAIR[sty]), 'neck': p(neck), 'hat': p(hat), 'extra': p(extra),
            'glasses': rng.randrange(100) < min(glasses, 90), 'mouth': rng.choice(STAFF_LOOK_MOUTH), 'lashes': sty == 'feminine' and rng.randrange(100) < 70,
            'face': staff_look_pick(rng, list(STAFF_LOOK_FACE), [55, 18, 12, 15]) if sty == 'masculine' else 'none',
            'eye': rng.randrange(3), 'brow': rng.randrange(3), 'earring': sty == 'feminine' and rng.randrange(100) < 40}
    return look


def staff_look_clean(d):
    """a look read back from a file: anything not on the fixed lists is replaced, so the picture never holds free text"""
    if not isinstance(d, dict) or d.get('v') != 1: return None
    ok = lambda k, items, dflt: d.get(k) if d.get(k) in items else dflt
    num = lambda k, n: d.get(k) if isinstance(d.get(k), int) and 0 <= d.get(k) < n else 0
    sty = ok('sty', ('feminine', 'masculine'), 'masculine')
    return {'v': 1, 'seed': d.get('seed') if isinstance(d.get('seed'), int) else 1, 'style': ok('style', STAFF_LOOK_STYLES, 'any'), 'sty': sty,
            'skin': num('skin', len(STAFF_LOOK_SKIN)), 'hairc': num('hairc', len(STAFF_LOOK_HAIRC)), 'shirt': num('shirt', len(STAFF_LOOK_SHIRT)), 'tie': num('tie', len(STAFF_LOOK_TIE)),
            'hair': ok('hair', STAFF_LOOK_HAIR['feminine'] + STAFF_LOOK_HAIR['masculine'], 'short'), 'neck': ok('neck', STAFF_LOOK_NECK, 'tie'), 'hat': ok('hat', STAFF_LOOK_HAT, 'none'),
            'extra': ok('extra', STAFF_LOOK_EXTRA, 'none'), 'glasses': d.get('glasses') is True, 'mouth': ok('mouth', STAFF_LOOK_MOUTH, 'smile'), 'lashes': d.get('lashes') is True,
            'face': ok('face', STAFF_LOOK_FACE, 'none'), 'eye': num('eye', 3), 'brow': num('brow', 3), 'earring': d.get('earring') is True}


STAFF_INK = '#1d1d27'


def staff_look_svg(look, bg='#b79cf0'):
    """the face as an SVG string. Only numbers and colours from the fixed lists go in."""
    L = staff_look_clean(look) or staff_look_make('any', 1)
    bg = bg if re.match(r'^#[0-9a-fA-F]{6}$', str(bg or '')) else '#b79cf0'
    skin, hc = STAFF_LOOK_SKIN[L['skin']], STAFF_LOOK_HAIRC[L['hairc']]
    shirt, tie = STAFF_LOOK_SHIRT[L['shirt']], STAFF_LOOK_TIE[L['tie']]
    if L['neck'] == 'vest': shirt = '#f39c34'
    st = 'stroke="%s" stroke-width="2.6" stroke-linejoin="round" stroke-linecap="round"' % STAFF_INK
    o = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 120" width="120" height="120">',
         '<defs><clipPath id="c"><circle cx="60" cy="60" r="60"/></clipPath></defs><g clip-path="url(#c)">',
         '<rect width="120" height="120" fill="%s"/>' % bg]
    # hair that hangs behind the head
    if L['hair'] in ('long', 'curly_long'):
        o.append('<path d="M33 52 Q30 96 40 104 L80 104 Q90 96 87 52 Z" fill="%s" %s/>' % (hc, st))
    if L['hair'] == 'ponytail': o.append('<path d="M80 40 Q100 52 92 82 Q86 70 82 56 Z" fill="%s" %s/>' % (hc, st))
    # body: shirt, collar, neck
    o.append('<path d="M8 124 Q12 94 60 90 Q108 94 112 124 Z" fill="%s" %s/>' % (shirt, st))
    if L['neck'] == 'turtleneck':
        o.append('<rect x="47" y="76" width="26" height="18" rx="6" fill="%s" %s/>' % (shirt, st))
    else:
        o.append('<rect x="52" y="74" width="16" height="18" fill="%s" %s/>' % (skin, st))
        if L['neck'] != 'necklace': o.append('<path d="M47 90 L60 100 L52 106 Z M73 90 L60 100 L68 106 Z" fill="#ffffff" %s/>' % st)
    if L['neck'] == 'tie': o.append('<path d="M57 98 L63 98 L65 118 L60 124 L55 118 Z" fill="%s" %s/>' % (tie, st))
    elif L['neck'] == 'bowtie': o.append('<path d="M60 99 L49 94 L49 105 Z M60 99 L71 94 L71 105 Z" fill="%s" %s/><circle cx="60" cy="99" r="2.6" fill="%s"/>' % (tie, st, STAFF_INK))
    elif L['neck'] == 'lanyard': o.append('<path d="M50 92 L58 114 M70 92 L62 114" fill="none" stroke="%s" stroke-width="2.4"/><rect x="53" y="112" width="14" height="10" rx="2" fill="#ffffff" %s/>' % (tie, st))
    elif L['neck'] == 'necklace': o.append('<path d="M50 90 Q60 102 70 90" fill="none" stroke="#e5c35a" stroke-width="2.2"/><circle cx="60" cy="98" r="2.6" fill="#e5c35a" %s/>' % st)
    elif L['neck'] == 'vest': o.append('<path d="M22 108 L98 108 M18 116 L102 116" stroke="#f7f3c0" stroke-width="3.2"/>')
    if L['extra'] == 'pens': o.append('<rect x="78" y="100" width="12" height="9" fill="%s" %s/><path d="M81 100 L81 94 M84.5 100 L84.5 93 M88 100 L88 95" stroke="#2e5aa8" stroke-width="2.2"/>' % (shirt, st))
    elif L['extra'] == 'badge': o.append('<rect x="76" y="100" width="16" height="11" rx="2" fill="#ffffff" %s/><path d="M79 104 L89 104 M79 107.5 L86 107.5" stroke="%s" stroke-width="1.6"/>' % (st, STAFF_INK))
    elif L['extra'] == 'magnifier': o.append('<circle cx="84" cy="104" r="6" fill="#dff1ff" %s/><path d="M88 108 L94 114" %s/>' % (st, st))
    # ears, head
    o.append('<circle cx="36" cy="58" r="6" fill="%s" %s/><circle cx="84" cy="58" r="6" fill="%s" %s/>' % (skin, st, skin, st))
    if L['earring']: o.append('<circle cx="36" cy="66" r="2.2" fill="#e5c35a"/><circle cx="84" cy="66" r="2.2" fill="#e5c35a"/>')
    o.append('<ellipse cx="60" cy="54" rx="24" ry="27" fill="%s" %s/>' % (skin, st))
    if L['face'] == 'stubble': o.append('<path d="M41 64 Q60 86 79 64 Q74 80 60 82 Q46 80 41 64 Z" fill="%s" opacity=".25"/>' % hc)
    elif L['face'] == 'beard': o.append('<path d="M38 58 Q40 90 60 90 Q80 90 82 58 Q78 74 70 72 Q60 70 50 72 Q42 74 38 58 Z" fill="%s" %s/>' % (hc, st))
    # hair on top
    hair = {'short': 'M36 48 Q38 22 60 24 Q84 22 84 48 Q78 34 60 34 Q44 34 36 48 Z',
            'side_part': 'M35 50 Q34 22 62 23 Q86 24 85 50 Q82 36 72 32 Q58 36 42 36 Q38 40 35 50 Z',
            'buzz': 'M38 44 Q42 26 60 26 Q78 26 82 44 Q72 34 60 34 Q48 34 38 44 Z',
            'curly_short': 'M35 48 Q30 36 40 30 Q42 20 54 22 Q60 16 68 22 Q80 20 82 32 Q90 38 85 48 Q80 38 60 36 Q42 38 35 48 Z',
            'ring': 'M36 56 Q34 44 40 40 L42 50 Z M84 56 Q86 44 80 40 L78 50 Z',
            'quiff': 'M36 48 Q36 26 54 24 Q58 12 74 16 Q70 22 76 24 Q86 30 84 48 Q78 34 60 34 Q44 34 36 48 Z',
            'long': 'M34 58 Q30 22 60 23 Q90 22 86 58 Q82 36 70 32 Q62 40 46 38 Q38 44 34 58 Z',
            'curly_long': 'M33 60 Q26 40 36 30 Q40 18 56 21 Q66 14 76 22 Q90 26 88 42 Q94 52 87 60 Q84 38 60 36 Q38 38 33 60 Z',
            'bob': 'M33 64 Q28 24 60 23 Q92 24 87 64 L80 64 Q82 40 66 34 Q52 42 40 40 Q38 52 40 64 Z',
            'bun': 'M36 50 Q36 24 60 24 Q84 24 84 50 Q78 34 60 34 Q42 34 36 50 Z',
            'ponytail': 'M36 50 Q36 24 60 24 Q84 24 84 50 Q78 34 60 34 Q42 34 36 50 Z',
            'pixie': 'M35 52 Q32 24 60 24 Q86 24 85 46 Q76 30 64 38 Q60 30 50 38 Q42 36 35 52 Z'}[L['hair']]
    if L['hat'] not in ('hardhat', 'beret', 'cap') or L['hair'] in ('long', 'curly_long', 'bob'): o.append('<path d="%s" fill="%s" %s/>' % (hair, hc, st))
    if L['hair'] == 'bun' and L['hat'] == 'none': o.append('<circle cx="60" cy="20" r="9" fill="%s" %s/>' % (hc, st))
    # eyes, brows, nose, mouth
    ey = (55, 54, 56)[L['eye']]
    o.append('<ellipse cx="51" cy="%d" rx="5" ry="6" fill="#ffffff" %s/><ellipse cx="69" cy="%d" rx="5" ry="6" fill="#ffffff" %s/>' % (ey, st, ey, st))
    o.append('<circle cx="%d" cy="%d" r="2.3" fill="%s"/><circle cx="%d" cy="%d" r="2.3" fill="%s"/>' % (51 + (L['seed'] % 3 - 1), ey + 1, STAFF_INK, 69 + (L['seed'] % 3 - 1), ey + 1, STAFF_INK))
    if L['lashes']: o.append('<path d="M45 %d L43 %d M57 %d L59 %d M63 %d L61 %d M75 %d L77 %d" stroke="%s" stroke-width="2"/>' % (ey - 4, ey - 7, ey - 4, ey - 7, ey - 4, ey - 7, ey - 4, ey - 7, STAFF_INK))
    by = ey - 10
    brow = ('M45 %d L56 %d M64 %d L75 %d' % (by, by, by, by), 'M45 %d Q50 %d 56 %d M64 %d Q70 %d 75 %d' % (by + 1, by - 3, by + 1, by + 1, by - 3, by + 1),
            'M45 %d L56 %d M64 %d L75 %d' % (by + 2, by - 1, by - 1, by + 2))[L['brow']]
    o.append('<path d="%s" fill="none" stroke="%s" stroke-width="2.6" stroke-linecap="round"/>' % (brow, hc if L['hairc'] < 2 else STAFF_INK))
    if L['glasses']: o.append('<circle cx="51" cy="%d" r="8.5" fill="none" %s/><circle cx="69" cy="%d" r="8.5" fill="none" %s/><path d="M59.5 %d L60.5 %d" %s/>' % (ey, st, ey, st, ey, ey, st))
    o.append('<path d="M60 60 Q56 68 61 68" fill="none" %s/>' % st)
    if L['face'] == 'mustache': o.append('<path d="M50 72 Q60 66 70 72 Q60 70 50 72 Z" fill="%s" %s/>' % (hc, st))
    mouth = {'smile': 'M51 73 Q60 80 69 73', 'grin': 'M50 72 Q60 84 70 72 Z', 'flat': 'M53 75 L67 75', 'smirk': 'M52 75 Q62 78 69 71'}[L['mouth']]
    o.append('<path d="%s" fill="%s" %s/>' % (mouth, '#ffffff' if L['mouth'] == 'grin' else 'none', st))
    if L['extra'] == 'smudge': o.append('<circle cx="73" cy="68" r="3" fill="#4fa3e0" opacity=".8"/><circle cx="76" cy="71" r="1.8" fill="#e05f4f" opacity=".8"/>')
    if L['extra'] == 'pencil': o.append('<path d="M84 40 L98 26" stroke="#f2c14e" stroke-width="5" stroke-linecap="round"/><path d="M84 40 L98 26" %s fill="none"/>' % st)
    # hats
    if L['hat'] == 'hardhat': o.append('<path d="M34 42 Q36 16 60 16 Q84 16 86 42 Z" fill="#f2c230" %s/><path d="M28 43 L92 43" %s/><path d="M60 16 L60 42" stroke="%s" stroke-width="2"/>' % (st, st, STAFF_INK))
    elif L['hat'] == 'beret': o.append('<path d="M32 38 Q36 18 64 20 Q92 22 86 36 Q60 30 32 38 Z" fill="#c0392b" %s/><path d="M66 20 L68 14" %s/>' % (st, st))
    elif L['hat'] == 'cap': o.append('<path d="M36 40 Q38 18 60 18 Q82 18 84 40 Z" fill="%s" %s/><path d="M36 40 Q24 42 22 46 L48 44" fill="%s" %s/>' % (tie, st, tie, st))
    elif L['hat'] == 'headset': o.append('<path d="M34 56 Q34 18 60 18 Q86 18 86 56" fill="none" stroke="%s" stroke-width="4"/><rect x="30" y="50" width="8" height="14" rx="3" fill="#3a3f4d" %s/><path d="M34 64 Q38 78 50 78" fill="none" %s/><circle cx="51" cy="78" r="2.6" fill="%s"/>' % (STAFF_INK, st, st, STAFF_INK))
    o.append('</g><circle cx="60" cy="60" r="58.5" fill="none" stroke="%s" stroke-width="3"/></svg>' % STAFF_INK)
    return ''.join(o)


def staff_look_data_url(look, bg):
    return 'data:image/svg+xml;base64,' + _look_b64.b64encode(staff_look_svg(look, bg).encode('utf-8')).decode()


def staff_look_url(emp):
    """the address the page uses for this employee's face (the version changes when the look does, so a reroll shows at once)"""
    L = emp.get('look')
    if not L: return ''
    v = _look_hash.sha1(json.dumps([L, emp.get('colour')], sort_keys=True).encode()).hexdigest()[:8]
    return '/api/x/staff/avatar?id=%s&v=%s' % (emp['id'], v)


def staff_look_for(emp_or_body, kind=''):
    b = emp_or_body
    return staff_look_make(b.get('look_style') or b.get('style') or 'any', b.get('look_seed'), b.get('job') or '', b.get('dept') or '', b.get('skills') or (), kind)


# ---- the voice
def staff_voice_make(look):
    L = staff_look_clean(look) or staff_look_make()
    rng = _look_random.Random(L['seed'])
    v = list(STAFF_VOICES[L['sty']]); a = rng.choice(v); v.remove(a); b = rng.choice(v); w = rng.choice((0.5, 0.6, 0.7, 0.8))
    return {'on': False, 'blend': '%s:%.1f,%s:%.1f' % (a, w, b, 1 - w), 'pitch': round(rng.uniform(0.85, 1.15) * (1.08 if L['sty'] == 'feminine' else 0.94), 2),
            'rate': round(rng.uniform(0.92, 1.08), 2), 'hint': L['sty']}


def staff_voice_clean(d, look=None):
    if not isinstance(d, dict): return staff_voice_make(look) if look else None
    blend = str(d.get('blend') or '')
    if not re.match(r'^[a-z]{2}_[a-z]+:[01]\.\d(,[a-z]{2}_[a-z]+:[01]\.\d)?$', blend): blend = (staff_voice_make(look) if look else {'blend': 'am_michael:1.0'})['blend']
    f = lambda k, lo, hi, dflt: max(lo, min(hi, float(d.get(k)))) if isinstance(d.get(k), (int, float)) else dflt
    return {'on': d.get('on') is True, 'blend': blend, 'pitch': f('pitch', 0.5, 1.5, 1.0), 'rate': f('rate', 0.6, 1.4, 1.0), 'hint': d.get('hint') if d.get('hint') in ('feminine', 'masculine') else ''}


def staff_voice_kokoro_ok():
    """can Tools\\lb_voice.py speak in a chosen voice? (it needs the venv, the script, and a --voice switch in the script)"""
    script = J(ROOT, 'Tools', 'lb_voice.py')
    try:
        if not (os.path.isfile(globals().get('VOICE_PY') or '') and os.path.isfile(script)): return False
        return '--voice' in open(script, encoding='utf-8', errors='replace').read()
    except OSError: return False


def staff_speak(eid, text):
    emp = staff_need(eid)
    text = ' '.join(re.sub(r'```.*?```', ' (code left out) ', str(text or ''), flags=re.S).split())[:600]
    if not text: raise ValueError('Nothing to read.')
    V = emp.get('voice') or staff_voice_make(emp.get('look'))
    browser = {'browser': {'pitch': V['pitch'], 'rate': V['rate'], 'hint': V['hint']}}
    if DEMO or not staff_voice_kokoro_ok(): return browser
    os.makedirs(VOICE_DIR, exist_ok=True)
    f = J(VOICE_DIR, 'staff-' + _look_hash.sha1((V['blend'] + '|' + text).encode('utf-8')).hexdigest()[:20] + '.wav')
    with VOICE_LOCK:
        if not os.path.isfile(f):
            try:
                r = subprocess.run([VOICE_PY, J(ROOT, 'Tools', 'lb_voice.py'), '--text', text, '--voice', V['blend'], '--out', f + '.tmp.wav'], capture_output=True, text=True, timeout=90,
                                   creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
                if r.returncode != 0 or not os.path.isfile(f + '.tmp.wav'):
                    plog('Staff voice: could not make a clip (%s)' % (r.stderr or r.stdout or '').strip()[-200:]); return browser
                os.replace(f + '.tmp.wav', f)
            except Exception as e:
                plog('Staff voice: %r' % e); return browser
    with open(f, 'rb') as fh: return {'type': 'audio/wav', 'data': _look_b64.b64encode(fh.read()).decode()}


# ---- wiring into the Staff part (wrappers, like the other layers)
_looks_load_before = staff_load
def staff_load(eid, alumni=False):
    emp = _looks_load_before(eid, alumni)
    if not emp: return emp
    emp['look'] = staff_look_clean(emp.get('look'))
    emp['voice'] = staff_voice_clean(emp.get('voice'), emp['look']) if emp['look'] or emp.get('voice') else None
    return emp


_looks_save_before = staff_save
def staff_save(emp):
    e = dict(emp)
    if e.get('look'): e['look'] = staff_look_clean(e['look'])
    if e.get('voice'): e['voice'] = staff_voice_clean(e['voice'], e.get('look'))
    for k in ('look', 'voice'):
        if not e.get(k): e.pop(k, None)
    return _looks_save_before(e)


_looks_check_before = staff_hire_check
def staff_hire_check(b):
    rec, errs, summ, job, nd = _looks_check_before(b)
    try:
        b2 = dict(b or {}); b2['job'] = rec.get('job') or ''; b2['dept'] = rec.get('dept') or ''; b2['skills'] = rec.get('skills') or []
        if not str(b2.get('look_seed') or '').isdigit(): b2['look_seed'] = int(_look_hash.sha1(str(rec.get('id') or 'x').encode()).hexdigest()[:7], 16)
        rec['look'] = staff_look_for(b2, (rec.get('charge') or {}).get('kind', '') + ' ' + ' '.join(rec.get('workloads') or []))
        rec['voice'] = staff_voice_make(rec['look'])
    except Exception as e: plog('Staff: no look made: %r' % e)
    return rec, errs, summ, job, nd


_looks_who_before = staff_who
def staff_who(emp=None, name='', seat=''):
    d = _looks_who_before(emp, name, seat)
    if emp: d['pic'] = staff_look_url(emp)
    return d


_looks_card_before = staff_card
def staff_card(emp, C):
    d = _looks_card_before(emp, C)
    V = emp.get('voice') or {}
    d['pic'] = staff_look_url(emp); d['voice'] = {'on': bool(V.get('on')), 'kokoro': staff_voice_kokoro_ok()}
    d['look_style'] = (emp.get('look') or {}).get('style', 'any')
    return d


def staff_avatar_get(h, q):
    if not is_owner(): raise PermissionError('Only the owner can see staff faces.')
    g = lambda k: (q.get(k) or [''])[0] if isinstance(q.get(k), list) else (q.get(k) or '')
    emp = staff_load(g('id')) or staff_load(g('id'), alumni=True)
    if not emp: raise ValueError('No such employee.')
    look = emp.get('look') or staff_look_make('any', int(_look_hash.sha1(emp['id'].encode()).hexdigest()[:7], 16), emp.get('job'), emp.get('dept'), emp.get('skills'))
    return ('RAW', staff_look_svg(look, emp['colour']).encode('utf-8'), 'image/svg+xml')


_looks_post_before = staff_api_post
def staff_api_post(h, b):
    b = b if isinstance(b, dict) else {}; act = b.get('action')
    if act == 'hire_check':
        if not is_owner(): raise PermissionError('The Staff tab is for the owner of this Local-Brain.')
        rec, errs, summ, job, nd = staff_hire_check(b)
        r = {'ok': not errs, 'errors': errs, 'summary': summ, 'id': rec['id']}
        if rec.get('look'): r['avatar'] = staff_look_data_url(rec['look'], rec.get('colour')); r['look_seed'] = rec['look']['seed']
        return r
    if act in ('look', 'voice', 'speak'):
        if not is_owner(): raise PermissionError('The Staff tab is for the owner of this Local-Brain.')
        if act == 'speak': return staff_speak(b.get('id'), b.get('text'))
        emp = staff_need(b.get('id'))
        if act == 'look':
            style = b.get('style') if b.get('style') in STAFF_LOOK_STYLES else (emp.get('look') or {}).get('style', 'any')
            seed = _look_random.randint(1, 10 ** 9) if b.get('reroll') or not emp.get('look') else emp['look']['seed']
            emp['look'] = staff_look_make(style, seed, emp.get('job'), emp.get('dept'), emp.get('skills'), (emp.get('charge') or {}).get('kind', ''))
            if not emp.get('voice') or b.get('style'): emp['voice'] = dict(staff_voice_make(emp['look']), on=bool((emp.get('voice') or {}).get('on')))
            staff_save(emp); return {'message': '%s has a new look.' % emp['name'], 'pic': staff_look_url(emp)}
        V = emp.get('voice') or staff_voice_make(emp.get('look')); V['on'] = b.get('on') is True; emp['voice'] = V
        if not emp.get('look'): emp['look'] = staff_look_make('any', None, emp.get('job'), emp.get('dept'), emp.get('skills'))
        staff_save(emp)
        return {'message': '%s %s.' % (emp['name'], 'reads their messages aloud when you open them' if V['on'] else 'stays quiet unless you press Read aloud')}
    return _looks_post_before(h, b)


ext_route('GET', '/api/x/staff/avatar', staff_avatar_get)
ext_route('POST', '/api/x/staff', staff_api_post)       # the wrapped one (look, voice, speak, and the face in the hire preview)
