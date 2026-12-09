# Writers' Room (Dec 8 2026): a Board Room set up for story and world writing, built from the lore room two AIs ran one night:
# one seat WRITES (a story arc, lines, a backstory), one CONDENSES and CHALLENGES it against your canon in fixed parts (A-E below),
# and the librarian seat keeps the facts. Your canon is any .md / .txt file (tags Locked / In game / Open help); the room command
#   CANON              lists the canon files       CANON <name words> [#section words]   brings one into the room for every seat
# Canon files come from: this add-on's canon\ (a sample), Plugins\<any pack>\canon\ (your own packs, e.g. a game's lore bible) and
# the folders you add in the tab. Nothing here knows any one game: the game's canon comes in a personal pack.
import os, re, glob, json

PID = 'lore-room'
TEXT_EXT = ('.md', '.txt')
DOC_MAX = 12000
BRIEF = ('Writers\' room. The writer drafts; the critic answers in five parts: A the arc in 8 lines; B the worst contradictions with '
         'the canon, each with a one-line fix; C the hardest challenges, each with a better idea; D per place or faction one rule '
         'and one reward; E 8 sample lines in voice. Canon tagged Locked never changes. Bring canon in with CANON <name>.')
PRESETS = {
    'writers-free': {'name': "Writers' Room (free seats)", 'checked': ['thoth', 'groq', 'minerva'], 'cap': 3, 'libs': ['Project-Notes', 'Archive'],
                     'roles': {'thoth': 'writer: draft the story, arc and lines', 'groq': 'critic: condense the draft and challenge it in parts A to E',
                               'minerva': 'canon keeper: say what is already written and what is Locked'}, 'brief': BRIEF},
    'writers': {'name': "Writers' Room", 'checked': ['fable', 'gemini', 'minerva'], 'cap': 3, 'libs': ['Project-Notes', 'Archive'],
                'roles': {'fable': 'writer: draft the story, arc and lines', 'gemini': 'critic: condense the draft and challenge it in parts A to E',
                          'minerva': 'canon keeper: say what is already written and what is Locked'}, 'brief': BRIEF},
}


def _words(s): return [w for w in re.split(r'[^a-z0-9]+', str(s or '').lower()) if w]


def setup(api):
    def root():
        c = api.cfg()
        if c.get('root'): return c['root']
        d = os.path.dirname(api.file('plugin.json'))
        for _ in range(4):
            d = os.path.dirname(d)
            if os.path.isdir(os.path.join(d, 'Panel')): return d
        return d

    def dirs():
        """every canon folder: the sample, each pack's canon\\, the ones added in the tab"""
        out = [api.file('canon')] + sorted(glob.glob(os.path.join(root(), 'Plugins', '*', 'canon')))
        out += [d for d in api.cfg().get('canon_dirs') or [] if os.path.isdir(d)]
        seen, res = set(), []
        for d in out:
            k = os.path.realpath(d).lower()
            if k not in seen and os.path.isdir(d): seen.add(k); res.append(os.path.realpath(d))
        return res

    def files():
        out = []
        for d in dirs():
            for f in sorted(os.listdir(d)):
                p = os.path.join(d, f)
                if f.lower().endswith(TEXT_EXT) and os.path.isfile(p):
                    try: tx = open(p, encoding='utf-8', errors='replace').read(400000)
                    except OSError: continue
                    out.append({'name': os.path.splitext(f)[0], 'path': p, 'kb': round(os.path.getsize(p) / 1024, 1),
                                'from': os.path.basename(os.path.dirname(d)) if os.path.basename(d).lower() == 'canon' else d,
                                'locked': len(re.findall(r'\bLocked\b', tx)), 'open': len(re.findall(r'\bOpen\b', tx))})
        return out

    def find(arg):
        w = _words(arg)
        if not w: return None
        fs = files()
        exact = [f for f in fs if f['name'].lower() == str(arg).strip().lower()]
        hit = exact or [f for f in fs if all(x in f['name'].lower() for x in w)]
        return hit[0] if hit else None

    def doc_text(p, section=''):
        text = open(p, encoding='utf-8', errors='replace').read(800000)
        heads = [(m.start(), len(m.group(1)), m.group(2).strip()) for m in re.finditer(r'(?m)^(#{1,6})[ \t]+(.+)$', text)]
        what = os.path.basename(p)
        if section:
            w = _words(section)
            h = next((x for x in heads if all(y in x[2].lower() for y in w)), None)
            if not h: raise ValueError('no section "%s" in %s' % (section, what))
            end = next((x[0] for x in heads if x[0] > h[0] and x[1] <= h[1]), len(text))
            text, what = text[h[0]:end], '%s, section "%s"' % (what, h[2][:80])
        more = ''
        if len(text) > DOC_MAX:
            cut = text.rfind('\n', 0, DOC_MAX); cut = cut if cut > DOC_MAX // 2 else DOC_MAX
            rest = [x[2][:70] for x in heads if x[0] >= cut][:30]
            more = '\n[... %d more characters. Sections after this: %s. Write CANON %s #<words of a section> for one section.]' % (
                len(text) - cut, '; '.join(rest) or '-', os.path.splitext(os.path.basename(p))[0])
            text = text[:cut]
        return 'Canon %s:\n%s%s' % (what, text.strip(), more)

    def say(R, text, doc=''):
        fn = getattr(api, 'room_say', None)
        if not fn: raise ValueError(text[:230])            # an older Local-Brain without api.room_say: the short form at least
        fn(R, text, doc=doc)

    def had(R, doc, mtime):
        """the room already has this file (a line for it written after the file last changed): a seat repeating CANON costs nothing"""
        import time as _t
        for x in list((R or {}).get('lines') or [])[-60:]:
            if x.get('doc') != doc: continue
            try:
                if _t.mktime(_t.strptime(x['ts'], '%Y-%m-%d %H:%M:%S')) >= mtime - 1: return True
            except (ValueError, KeyError, TypeError): pass
        return False

    def cmd(R, arg):
        arg = str(arg or '').strip()
        name, _, section = arg.partition('#')
        if not name.strip():
            fs = files()
            say(R, 'Canon files (write CANON <name> to bring one in):\n' + '\n'.join(
                '- %s (%s KB, from %s, %d Locked / %d Open)' % (f['name'], f['kb'], f['from'], f['locked'], f['open']) for f in fs) if fs else 'No canon files yet.')
            return []
        f = find(name)
        if not f: raise ValueError('no canon file called "%s" (CANON alone lists them)' % name.strip())
        doc = f['path'] + ('#' + section.strip().lower() if section.strip() else '')
        if had(R, doc, os.path.getmtime(f['path'])): raise ValueError('%s is already in the room, unchanged (scroll up)' % f['name'])
        say(R, doc_text(f['path'], section.strip()), doc=doc)
        return []

    def state():
        c = api.cfg()
        return {'files': files(), 'dirs': dirs(), 'presets': [{'id': k, 'name': v['name'], 'seats': v['checked']} for k, v in PRESETS.items()],
                'default': c.get('default_canon', ''), 'brief': BRIEF, 'say': bool(getattr(api, 'room_say', None))}

    def r_post(h, b):
        b = b or {}; a = str(b.get('action') or '')
        c = api.cfg()
        if a == 'add_dir':
            d = os.path.realpath(str(b.get('dir') or '').strip().strip('"'))
            if not os.path.isdir(d): raise ValueError('That folder does not exist.')
            low = d.lower().rstrip(os.sep)
            if os.sep + 'keys' in low + os.sep or low.endswith(os.sep + 'panel') or os.path.dirname(d) == d or len(low) <= 3                     or low == os.path.realpath(root()).lower().rstrip(os.sep) or low.endswith(os.sep + 'drives'):
                raise PermissionError('Pick a folder that holds only canon files (not a whole drive, the LocalAI folder or Keys).')
            c['canon_dirs'] = [x for x in c.get('canon_dirs') or [] if x.lower() != low] + [d]; api.save_cfg()
            return {'message': 'Added. %d canon files now.' % len(files())}
        if a == 'drop_dir':
            d = os.path.realpath(str(b.get('dir') or '').strip().strip('"')).lower()
            c['canon_dirs'] = [x for x in c.get('canon_dirs') or [] if os.path.realpath(x).lower() != d]; api.save_cfg()
            return {'message': 'Removed from the list (the folder itself is not touched).'}
        if a == 'default':
            c['default_canon'] = str(b.get('name') or '')[:80]; api.save_cfg(); return {'message': 'Saved.'}
        if a == 'opening':          # the first message the tab sends into a new room
            f = find(b.get('canon') or '')
            idea = str(b.get('idea') or '').strip()[:4000]
            if not idea: raise ValueError('Write what the room should work on first.')
            # paid seats only answer when named: the paid room names its writer and critic in the first message
            who = '@fable @gemini @minerva ' if b.get('preset') == 'writers' else ''
            return {'text': ('CANON %s\n\n' % f['name'] if f else '') + who + idea}
        raise ValueError('unknown action')

    def r_file(h, q):
        p = os.path.realpath(str(q.get('p') or ''))
        if not any(p.startswith(d + os.sep) for d in dirs()) or not p.lower().endswith(TEXT_EXT) or not os.path.isfile(p): raise PermissionError('not a canon file')
        return ('FILE', p)

    for k, v in PRESETS.items():
        try: api.room_preset(k, v)
        except ValueError as e: api.log('preset %s not added: %s' % (k, e))     # a seat this Local-Brain does not have
    api.room_command('CANON', cmd, help='CANON: list the canon files | CANON <name> [#section]: bring one into the room')
    api.route('GET', '/api/p/%s/state' % PID, lambda h, q: state())
    api.route('GET', '/api/p/%s/file' % PID, r_file)
    api.route('POST', '/api/p/%s/do' % PID, r_post)
    api.agent_tool('canon', {'fn': lambda a, t: (doc_text(find(a.get('name'))['path'], a.get('section') or '') if find(a.get('name')) else {'files': [f['name'] for f in files()]}),
                             'desc': "Writers' Room: read a canon file (story bible) by name, or list them when the name is empty.",
                             'args': {'name': 'canon file name (empty = list)', 'section': 'optional words of a heading'}})
    api.page_script('/p/%s/page.js' % PID)
    api.nav_page('writers', "Writers' room")
    api._lr = {'files': files, 'find': find, 'cmd': cmd, 'doc_text': doc_text}
