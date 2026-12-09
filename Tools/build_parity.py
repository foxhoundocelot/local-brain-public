# build_parity.py - finds files the shipped code needs that Tools\Build-Setup-Folder.ps1 leaves out of the setup folder.
#
#   python Tools\build_parity.py [repo root] [--json] [--all] [--build FILE] [--private FILE]
#
# The build copies every Panel\parts\*.py and Panel\ui\*.js, but only a hand-picked list of Tools\ files. So a part can call
# a helper that the public build does not have. This check reads the build script and the shipped code and lists the gaps.
# 1. reads Build-Setup-Folder.ps1: every Copy-List (one folder, not its subfolders), robocopy (/E = with subfolders) and
#    Copy-Item whose source is under $Root, and works out which repo files the build ships
# 2. reads the shipped code (.py .ps1 .bat .js .html under Panel\, Tools\ and Neuron\) for names of repo files:
#    J(ROOT, 'Tools', 'x.py'), "Tools\\x.py", "$tools\x.py", 'ui/xterm/xterm.js', a bare 'x.py', `import x`
# 3. a name counts only when that file is really in the repo (so a random string is never a finding) and is not shipped
# 4. prints MISSING, PRIVATE? (matches a line of Tools\build-private.txt: left out on purpose), the names that only a
#    comment mentions, and the Copy-List lines that would fix it
# Nothing is changed: it only reads. Exit code 0 = nothing missing, 1 = something missing, 2 = the build script was not read.
# Uses only Python's standard library.
import fnmatch, io, json, os, re, sys, tokenize

HERE = os.path.dirname(os.path.abspath(__file__))
TOPS = ('tools', 'panel', 'queue', 'neuron')                    # only files under these folders count as references
CODE_EXT = ('.py', '.ps1', '.psm1', '.bat', '.cmd', '.js', '.mjs', '.html', '.htm')       # shipped files that are read
RUN_EXT = CODE_EXT + ('.css', '.wasm', '.woff', '.woff2', '.ttf', '.exe', '.dll')          # a folder with these is a code folder
MAX_BYTES = 5 * 1024 * 1024                                     # bigger files are not read (bundles, not our code)


def opt(name, default):
    if name in sys.argv:
        i = sys.argv.index(name)
        if i + 1 < len(sys.argv): return sys.argv[i + 1]
    return default


def norm(p):
    """'a\\\\b/./c\\..\\d' -> 'a/b/d'; None when it climbs above the start"""
    out = []
    for s in re.split(r'[\\/]+', p):
        if s in ('', '.'): continue
        if s == '..':
            if not out: return None
            out.pop(); continue
        out.append(s)
    return '/'.join(out)


def win(p): return p.replace('/', '\\')


def read_text(path):
    with open(path, 'rb') as f: return f.read().decode('utf-8-sig', errors='replace')


class Repo:
    """the repo's files, looked up the way Windows does (upper and lower case are the same). Folders are listed only when
    asked for, so a huge Queue\\ or Logs\\ folder is never walked."""
    def __init__(self, root): self.root, self.ls = root, {}

    def listing(self, rel):
        """{lower name: (real name, is a folder)} of one folder ('' = the repo root); {} when it is not there"""
        key = rel.lower()
        if key not in self.ls:
            d = {}
            try:
                with os.scandir(os.path.join(self.root, *rel.split('/')) if rel else self.root) as it:
                    for e in it: d[e.name.lower()] = (e.name, e.is_dir())
            except OSError: pass
            self.ls[key] = d
        return self.ls[key]

    def find(self, rel):
        """(real repo-relative path, is a folder) or None"""
        real, isdir = [], True
        for s in [x for x in rel.split('/') if x]:
            if not isdir: return None
            hit = self.listing('/'.join(real)).get(s.lower())
            if not hit: return None
            real.append(hit[0]); isdir = hit[1]
        return ('/'.join(real), isdir) if real else None

    def walk(self, rel, skip_dirs=(), limit=200000):
        """every file under a folder, repo-relative; skip_dirs are folder-name patterns (robocopy /XD)"""
        out, todo = [], [rel]
        while todo and len(out) < limit:
            d = todo.pop()
            for low, (name, isdir) in sorted(self.listing(d).items()):
                p = (d + '/' + name) if d else name
                if isdir:
                    if not any(fnmatch.fnmatchcase(low, x.lower()) for x in skip_dirs): todo.append(p)
                else: out.append(p)
        return out


# ----------------------------------------------------------------------------- 1. what the build ships
ARG = r'("[^"\n]*"|\'[^\'\n]*\'|\$\{?[\w:]+\}?(?:\\[\w\\.$-]+)?)'       # one PowerShell argument: "..." '...' or $name


def ps_expand(tok, vars_):
    """a PowerShell path argument with its $variables filled in. '<R>/...' = under the repo, '<O>/...' = in the setup folder.
    None when a variable is not known."""
    s = tok.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in '"\'': s = s[1:-1]
    bad = []
    def sub(m):
        v = vars_.get(m.group(1).lower())
        if v is None: bad.append(m.group(1)); return ''
        return v
    s = re.sub(r'\$\{?(\w+)\}?', sub, s)
    return None if bad else s


def parse_build(text, build_rel_dir):
    """the copy rules of Build-Setup-Folder.ps1: [{kind, src, dest, names, deep, xd, xf, line, raw_src, raw_dest}], notes"""
    lines = text.split('\n')
    text = '\n'.join('' if l.lstrip().startswith('#') else l for l in lines)          # comment lines out, line numbers kept
    vars_ = {'root': '<R>', 'out': '<O>', 'psscriptroot': '<R>/' + build_rel_dir if build_rel_dir else '<R>'}
    asg = re.compile(r'\$(\w+)\s*=\s*(?:\(?\s*Join-Path\s+' + ARG + r'\s+' + ARG + r'|' + ARG + r')', re.I)
    for m in asg.finditer(text):
        name = m.group(1).lower()
        if name in ('root', 'out', 'psscriptroot'): continue
        if m.group(2): a, b = ps_expand(m.group(2), vars_), ps_expand(m.group(3), vars_); v = None if a is None or b is None else a + '/' + b
        else: v = ps_expand(m.group(4), vars_)
        if v is not None and name not in vars_: vars_[name] = v
    rules, notes = [], []
    def where(m): return text.count('\n', 0, m.start()) + 1
    def place(tok, line, what):
        """-> ('repo' | 'payload' | 'setup', relative path) or None (with a note)"""
        v = ps_expand(tok, vars_)
        if v is None: return None
        v = v.replace('\\', '/')
        for mark, kind in (('<O>/payload', 'payload'), ('<R>', 'repo'), ('<O>', 'setup')):
            if v == mark or v.startswith(mark + '/'):
                n = norm(v[len(mark):])
                return None if n is None else (kind, n)
        notes.append('line %d: %s %s is outside the repo: not counted' % (line, what, tok))
        return None
    def add(kind, m, src_tok, dest_tok, **kw):
        line = where(m); s = place(src_tok, line, kind + ' source'); d = place(dest_tok, line, kind + ' target') if dest_tok else None
        if not s or s[0] != 'repo': return
        r = {'kind': kind, 'src': s[1], 'dest': d[1] if d and d[0] == 'payload' else None, 'line': line, 'names': ['*'],
             'deep': False, 'xd': [], 'xf': [], 'raw_src': src_tok, 'raw_dest': dest_tok or ''}
        r.update(kw); rules.append(r)
    for m in re.finditer(r'(?<![\w-])Copy-List\s+' + ARG + r'\s+' + ARG + r'\s+@\(([^)]*)\)', text, re.I | re.S):
        add('Copy-List', m, m.group(1), m.group(2), names=[a or b for a, b in re.findall(r"'([^']*)'|\"([^\"]*)\"", m.group(3))])
    for m in re.finditer(r'(?<![\w-])robocopy\s+' + ARG + r'\s+' + ARG + r'([^|\n}]*)', text, re.I):
        names, xd, xf, deep, mode = [], [], [], False, 'names'
        for t in m.group(3).split():
            t = t.strip('"\'')
            if t.startswith('/'):
                u = t.upper(); mode = 'xd' if u == '/XD' else 'xf' if u == '/XF' else 'opt'
                if u in ('/E', '/S', '/MIR'): deep = True
            elif mode == 'xd': xd.append(t)
            elif mode == 'xf': xf.append(t)
            elif mode == 'names': names.append(t)
        add('robocopy', m, m.group(1), m.group(2), names=names or ['*'], deep=deep, xd=xd, xf=xf)
    for m in re.finditer(r'(?<![\w-])Copy-Item\s+(?:-(?:Literal)?Path\s+)?' + ARG + r'\s+(?:-Destination\s+)?(\(\s*Join-Path\s+' + ARG + r'\s+' + ARG + r'\s*\)|' + ARG + r')([^\n;}]*)', text, re.I):
        dest = m.group(2)
        if m.group(3): a, b = ps_expand(m.group(3), vars_), ps_expand(m.group(4), vars_); dest = None if a is None or b is None else '"%s/%s"' % (a.replace('<R>', '$Root').replace('<O>', '$Out'), b)
        add('Copy-Item', m, m.group(1), dest, deep=bool(re.search(r'-Recurse', m.group(6) or '', re.I)))
    return rules, notes


def shipped_files(repo, rules):
    """-> {lower repo path: real repo path} of every file the rules copy, {lower payload path} of where they land,
    and the names on a list that match nothing in the repo"""
    src, dest, lost = {}, set(), []
    def ship(p, r, sub=None):
        src[p.lower()] = p
        if r['dest'] is not None: dest.add(((r['dest'] + '/' if r['dest'] else '') + (sub or p.split('/')[-1])).lower())
    def match(name, pats): return any(fnmatch.fnmatchcase(name.lower(), x.lower()) for x in pats)
    for r in rules:
        hit = repo.find(r['src']) if r['src'] else ('', True)
        if r['kind'] == 'Copy-Item':
            if not hit and re.search(r'[*?]', r['src'].split('/')[-1]):             # Copy-Item "$Root\X\*.md"
                par = repo.find('/'.join(r['src'].split('/')[:-1])); n = 0
                for low, (name, isdir) in sorted(repo.listing(par[0]).items()) if par and par[1] else []:
                    if not isdir and match(name, [r['src'].split('/')[-1]]): ship(par[0] + '/' + name, r); n += 1
                if not n: lost.append((r, r['src'].split('/')[-1]))
            elif not hit: lost.append((r, ''))
            elif hit[1]:
                for p in (repo.walk(hit[0]) if r['deep'] else []): ship(p, r, hit[0].split('/')[-1] + '/' + p[len(hit[0]) + 1:])
            else:
                d = r['dest']                                    # a target with a dot in its last name is a file name (GUIDE.md)
                if d and '.' in d.split('/')[-1]: src[hit[0].lower()] = hit[0]; dest.add(d.lower())
                else: ship(hit[0], r)
            continue
        if not hit or not hit[1]: lost.append((r, '')); continue
        if r['kind'] == 'Copy-List':                             # Get-ChildItem -Filter name -File: this folder only
            for pat in r['names']:
                n = 0
                for low, (name, isdir) in sorted(repo.listing(hit[0]).items()):
                    if not isdir and match(name, [pat]): ship((hit[0] + '/' + name) if hit[0] else name, r); n += 1
                if not n: lost.append((r, pat))
        else:                                                    # robocopy
            files = repo.walk(hit[0], r['xd']) if r['deep'] else [(hit[0] + '/' + n) if hit[0] else n for l, (n, isd) in sorted(repo.listing(hit[0]).items()) if not isd]
            for p in files:
                name = p.split('/')[-1]
                if match(name, r['names']) and not match(name, r['xf']): ship(p, r, p[len(hit[0]) + 1:] if hit[0] else p)
    return src, dest, lost


# ----------------------------------------------------------------------------- 2. the names the shipped code uses
def py_comments(text):
    """for a .py file: {line: column where its comment starts} and the lines that are inside a docstring"""
    cols, doc = {}, set()
    try:
        prev = None; toks = list(tokenize.generate_tokens(io.StringIO(text).readline))
        for i, t in enumerate(toks):
            if t.type == tokenize.COMMENT: cols[t.start[0]] = t.start[1]
            if t.type in (tokenize.COMMENT, tokenize.NL): continue
            if t.type == tokenize.STRING and (prev is None or prev in (tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT)):
                nxt = next((x for x in toks[i + 1:] if x.type not in (tokenize.COMMENT, tokenize.NL)), None)
                if nxt is None or nxt.type in (tokenize.NEWLINE, tokenize.ENDMARKER): doc.update(range(t.start[0], t.end[0] + 1))
            prev = t.type
    except (tokenize.TokenError, SyntaxError, IndentationError, ValueError): pass
    return cols, doc


def comment_col(line, ext, state):
    """for the other languages: the column where this line's comment starts (0 = the whole line, None = no comment).
    A plain reading: quotes are followed, block comments (/* */, <# #>, <!-- -->) are tracked in state['block']."""
    ends = {'/*': '*/', '<#': '#>', '<!--': '-->'}
    if state.get('block'):
        if state['block'] in line: state['block'] = ''
        return 0
    if ext in ('.bat', '.cmd'):
        return 0 if re.match(r'\s*@?(rem\b|::)', line, re.I) else None
    marks = ('#', '<#') if ext in ('.ps1', '.psm1') else ('//', '/*', '<!--')
    q, i = '', 0
    while i < len(line):
        c = line[i]
        if q:
            if c == '\\' and ext not in ('.ps1', '.psm1'): i += 2; continue
            if c == q: q = ''
        elif c in '"\'`' and not (c == "'" and i and line[i - 1].isalnum()): q = c      # not the ' in don't
        else:
            for mk in sorted(marks, key=len, reverse=True):
                if line.startswith(mk, i):
                    if mk == '//' and i and line[i - 1] == ':': break               # http://
                    if mk in ends and ends[mk] not in line[i:]: state['block'] = ends[mk]
                    return i
        i += 1
    return None


PATH_RE = re.compile(r'[\w.$%{}~-]+(?:(?:\\\\|\\|/)+[\w.$%{}~-]+)+')                 # a\b, a\\b, a/b, $tools\x.py
BARE_RE = re.compile(r'(?<![\w\\/$.%{}~-])[\w-]+(?:\.[\w-]+)+(?![\w\\/-])')         # x.py standing alone
STR_RE = re.compile(r"'((?:[^'\\\n]|\\.)*)'|\"((?:[^\"\\\n]|\\.)*)\"")
IMPORT_RE = re.compile(r'^\s*(?:from\s+([\w.]+)\s+import\b|import\s+([\w., ]+))')


def own_bases(rel):
    """the folders a shipped file means by 'my own folder': its folder, and Panel for a part (parts run inside panel.py)"""
    d = '/'.join(rel.split('/')[:-1]); out = [d]
    if d.lower().startswith('panel/'): out.append('Panel')
    return out


def var_bases(name, rel):
    """the folder a variable name most likely holds ($tools, TOOLS, UI_DIR, $PSScriptRoot, HERE ...); None = not known"""
    n = re.sub(r'[^a-z0-9]', '', name.lower())
    if n in ('here', 'psscriptroot', 'dp0', 'scriptdir', 'mydir', 'file', 'dirname'): return own_bases(rel)
    if 'tool' in n: return ['Tools']
    if 'queue' in n: return ['Queue']
    if 'neuron' in n: return ['Neuron/Neuron', 'Neuron']
    if n.startswith('ui') or n.endswith('uidir'): return ['Panel/ui']
    if 'panel' in n: return ['Panel']
    if 'root' in n or 'localai' in n: return ['']
    return None


class Scan:
    def __init__(self, repo, src, dest):
        self.repo, self.src, self.dest = repo, src, dest
        self.refs = {}                                           # real repo path -> {'dir': bool, 'refs': [(by, line, kind)]}
        self.src_dirs = set()                                    # every folder with a shipped file somewhere under it
        for p in list(src) + list(dest):
            parts = p.split('/')
            for i in range(1, len(parts)): self.src_dirs.add('/'.join(parts[:i]))

    def is_shipped(self, real, isdir):
        low = real.lower()
        return (low in self.src_dirs) if isdir else (low in self.src or low in self.dest)

    def has_code(self, real):
        return any(p.lower().endswith(RUN_EXT) for p in self.repo.walk(real, ('__pycache__', 'node_modules', '.git'), 3000))

    def look(self, segs, rel, bases=None, dirs_ok=False):
        """one possible reference (path pieces) seen in the shipped file rel -> the missing repo path it names, or None"""
        segs = [s for s in segs if s not in ('', '.')]
        if not segs or any(re.search(r'[*?<>|"]', s) for s in segs): return None
        if segs[0][:1] in '$%{':                                 # "$tools\x.py", "$root\Tools\x.ps1", ${root}\...
            bases = var_bases(segs[0], rel) or bases; segs = segs[1:]
        if not segs or any(re.search(r'[$%{}~]', s) for s in segs): return None
        tries = []
        for i, s in enumerate(segs[:-1]):                        # ...\Tools\x.py: from the first Tools / Panel / Queue / Neuron on
            if s.lower() in TOPS: tries.append('/'.join(segs[i:])); break
        for b in (bases if bases is not None else own_bases(rel) + ['Tools', 'Panel', 'Panel/ui', 'Queue', 'Neuron/Neuron', 'Neuron', '']):
            tries.append((b + '/' if b else '') + '/'.join(segs))
        found = []
        for t in tries:
            t = norm(t); hit = self.repo.find(t) if t else None
            if not hit or hit[0].split('/')[0].lower() not in TOPS or '/' not in hit[0]: continue
            if hit[0].lower() == rel.lower(): return None                           # the file naming itself
            if self.is_shipped(*hit): return None                                   # one reading of the name is shipped: fine
            if hit not in found: found.append(hit)
        for real, isdir in found:
            if not isdir: return real, False
            if dirs_ok and self.has_code(real): return real, True                   # a code folder with nothing shipped from it
        return None

    def note(self, hit, rel, line, kind):
        if not hit: return
        e = self.refs.setdefault(hit[0], {'dir': hit[1], 'refs': []})
        if (rel, line, kind) not in e['refs'] and (rel, line, 'code') not in e['refs']: e['refs'].append((rel, line, kind))

    def file(self, rel):
        text = read_text(os.path.join(self.repo.root, *rel.split('/')))
        ext = os.path.splitext(rel)[1].lower(); state = {}
        cols, doc = py_comments(text) if ext == '.py' else ({}, set())
        for no, raw in enumerate(text.split('\n'), 1):
            if len(raw) > 20000: raw = raw[:20000]                                  # a minified line: its start is enough
            if ext == '.py': cc = 0 if no in doc else cols.get(no)
            else: cc = comment_col(raw, ext, state)
            line = raw.replace('%~dp0', '$dp0\\')                                   # a .bat's own folder (same length: columns stay)
            line = re.sub(r'\\[nrt](?=(?:Tools|Panel|Queue|Neuron)[\\/])', '  ', line)     # "\nTools\\x.py": the \n is not a folder
            def kind(col): return 'comment' if cc is not None and col >= cc else 'code'
            for m in PATH_RE.finditer(line):                                        # a path with \ or / in it
                segs = re.split(r'[\\/]+', m.group(0).rstrip('.'))
                self.note(self.look(segs, rel, dirs_ok=len(segs) > 1), rel, no, kind(m.start()))
            for m in BARE_RE.finditer(line):                                        # a bare file name
                if re.search(r'[A-Za-z]', m.group(0).rsplit('.', 1)[1]): self.note(self.look([m.group(0)], rel), rel, no, kind(m.start()))
            lits = [(m.start(), m.end(), (m.group(1) if m.group(1) is not None else m.group(2)) or '') for m in STR_RE.finditer(line)]
            i = 0
            while i < len(lits):                                                    # J(ROOT, 'Tools', 'x.py'): strings with only commas between
                j = i
                while j + 1 < len(lits) and re.fullmatch(r'\s*,\s*', line[lits[j][1]:lits[j + 1][0]]): j += 1
                run = lits[i:j + 1]
                for a in range(len(run)):
                    for b in range(a + 2, min(len(run), a + 6) + 1):
                        segs = [s for x in run[a:b] for s in re.split(r'[\\/]+', x[2])]
                        self.note(self.look(segs, rel, dirs_ok=True), rel, no, kind(run[a][0]))
                h = re.search(r'([$\w][\w.]*)\s*,?\s*$', line[:run[0][0]])           # J(UI_DIR, 'xterm') / Join-Path $tools 'sub'
                hb = var_bases(h.group(1).split('.')[-1], rel) if h else None
                if hb and re.fullmatch(r'[\w .-]+', run[0][2]): self.note(self.look([run[0][2]], rel, bases=hb, dirs_ok=True), rel, no, kind(run[0][0]))
                i = j + 1
            m = IMPORT_RE.match(line) if ext == '.py' and cc != 0 else None         # import callosum -> callosum.py beside it or in Tools
            for name in re.split(r'\s*,\s*', (m.group(1) or m.group(2)).strip()) if m else []:
                name = name.split(' as ')[0].strip().split('.')[0]
                if name: self.note(self.look([name + '.py'], rel, bases=own_bases(rel) + ['Tools']), rel, no, 'code')


# ----------------------------------------------------------------------------- 3. the report
def load_private(path):
    """Tools\\build-private.txt: one name or pattern a line (plan_usage.py, Panel\\*-log.json); # starts a comment"""
    try: lines = read_text(path).split('\n')
    except OSError: return []
    return [l.split('#')[0].strip().replace('\\', '/').lower() for l in lines if l.split('#')[0].strip()]


def is_private(real, pats):
    low = real.lower(); name = low.split('/')[-1]
    for p in pats:
        p = p.strip('/')
        if fnmatch.fnmatchcase(name, p) or fnmatch.fnmatchcase(low, p) or low.startswith(p + '/'): return True
    return False


def fix_lines(missing, rules):
    """the lines to paste into Build-Setup-Folder.ps1, one per source folder"""
    by_dir, out = {}, []
    for e in missing:
        if e['folder']: out.append(('robocopy "$Root\\%s" "$P\\%s" /E /XD __pycache__ /NFL /NDL /NJH /NJS /NP | Out-Null' % (win(e['file']), win(e['file'])), ''))
        else: by_dir.setdefault('/'.join(e['file'].split('/')[:-1]), []).append(e['file'].split('/')[-1])
    whole = [e['file'].lower() + '/' for e in missing if e['folder']]
    for d in sorted(by_dir, key=str.lower):
        if any((d.lower() + '/').startswith(w) for w in whole): continue             # the robocopy line above already brings it
        old = next((r for r in rules if r['kind'] == 'Copy-List' and r['src'].lower() == d.lower() and r['dest'] is not None and r['dest'].lower() == d.lower()), None)
        why = 'or add the names to the Copy-List on line %d' % old['line'] if old else 'no Copy-List for this folder yet'
        for data in (False, True):                               # data files on their own line, switched off: they may be settings
            names = ', '.join("'%s'" % n for n in sorted(by_dir[d], key=str.lower) if (not n.lower().endswith(RUN_EXT)) == data)
            if names: out.append((('# data, look first:  ' if data else '') + 'Copy-List "$Root\\%s" "$P\\%s" @(%s)' % (win(d), win(d), names), why))
    return out


def main():
    args, skip = [], False
    for a in sys.argv[1:]:
        if skip: skip = False
        elif a in ('--build', '--private'): skip = True
        elif not a.startswith('--'): args.append(a)
    root = os.path.abspath(args[0] if args else os.path.join(HERE, '..'))
    build = os.path.abspath(opt('--build', os.path.join(root, 'Tools', 'Build-Setup-Folder.ps1')))
    private_file = opt('--private', os.path.join(root, 'Tools', 'build-private.txt'))
    as_json, show_all = '--json' in sys.argv, '--all' in sys.argv
    try: text = read_text(build)
    except OSError as e:
        print('build_parity: cannot read the build script %s (%s)' % (build, e.strerror or e)); return 2
    repo = Repo(root)
    try: brel = norm(os.path.relpath(os.path.dirname(build), root).replace('\\', '/')) or ''
    except ValueError: brel = 'Tools'
    rules, notes = parse_build(text, brel if not brel.startswith('..') else 'Tools')
    if not rules:
        print('build_parity: no Copy-List / robocopy / Copy-Item with a $Root source found in %s' % build); return 2
    src, dest, lost = shipped_files(repo, rules)
    scan = Scan(repo, src, dest); me = os.path.basename(__file__).lower(); read = 0
    for low in sorted(src):
        rel = src[low]
        if rel.split('/')[0].lower() not in ('panel', 'tools', 'neuron') or not low.endswith(CODE_EXT) or low.split('/')[-1] == me: continue
        try:
            if os.path.getsize(os.path.join(root, *rel.split('/'))) > MAX_BYTES: notes.append('%s is over 5 MB: not read' % win(rel)); continue
            scan.file(rel); read += 1
        except OSError as e: notes.append('%s could not be read: %s' % (win(rel), e.strerror or e))
    pats = load_private(private_file)
    missing, private, comment = [], [], []
    for real in sorted(scan.refs, key=str.lower):
        e = scan.refs[real]; refs = sorted(e['refs'], key=lambda r: (r[2] != 'code', r[0].lower(), r[1]))
        row = {'file': real, 'folder': e['dir'], 'data': not e['dir'] and not real.lower().endswith(RUN_EXT),
               'refs': [{'by': r[0], 'line': r[1], 'kind': r[2]} for r in refs]}
        (private if is_private(real, pats) else comment if all(r[2] == 'comment' for r in refs) else missing).append(row)
    fixes = fix_lines(missing, rules)
    not_found = sorted(({'line': r['line'], 'source': r['src'], 'name': n} for r, n in lost), key=lambda x: x['line'])
    if as_json:
        print(json.dumps({'root': root, 'build': build, 'rules': len(rules), 'shipped': len(src), 'scanned': read, 'missing': missing,
                          'private': private, 'comment_only': comment, 'listed_not_found': not_found, 'notes': notes,
                          'fix': [f[0] for f in fixes], 'n_missing': len(missing)}, indent=1))
        return 1 if missing else 0
    print('build_parity: %s' % root)
    print('the build ships %d files (%d copy rules); %d shipped code files read' % (len(src), len(rules), read))
    def block(title, rows, cap):
        print(''); print(title)
        if not rows: print('  (none)')
        for row in rows:
            tag = '\\  (whole folder)' if row['folder'] else '  (data file)' if row['data'] else ''
            refs = row['refs'] if show_all or not cap else row['refs'][:cap]
            for r in refs: print('  %s%s  <-  %s:%d%s' % (win(row['file']), tag, win(r['by']), r['line'], '  (comment)' if r['kind'] == 'comment' else ''))
            if len(row['refs']) > len(refs): print('  %s%s  <-  (+%d more places; --all shows them)' % (win(row['file']), tag, len(row['refs']) - len(refs)))
    block('MISSING (shipped code names it, the build does not copy it)', missing, 6)
    block('PRIVATE? (matches %s: left out on purpose, not counted)' % os.path.basename(private_file), private, 2)
    block('COMMENT ONLY (only a comment or docstring names it: not counted)', comment, 2)
    if not_found:
        print(''); print('LISTED BUT NOT FOUND (the build names it, this repo does not have it)')
        for x in not_found: print('  line %d: %s%s' % (x['line'], win(x['source']) or '(repo root)', ('\\' + x['name']) if x['name'] else '  (no such folder or file)'))
    if notes:
        print(''); print('NOTES')
        for n in notes: print('  ' + n)
    if fixes:
        print(''); print('FIX (lines for Build-Setup-Folder.ps1; a (data file) may be the owner\'s own settings: look before it ships,')
        print('     and put what must stay home in %s instead)' % os.path.basename(private_file))
        for line, why in fixes:
            print(line + ('      # ' + why if why else ''))
    print(''); print('%d missing' % len(missing))
    return 1 if missing else 0


if __name__ == '__main__':
    sys.exit(main())
