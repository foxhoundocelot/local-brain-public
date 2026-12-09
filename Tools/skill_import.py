"""Local-Brain skill importer (Nov 21, 2026).

Turns instruction / skill files from other AI tools into Local-Brain skills:
    C:\\LocalAI\\Skills\\<id>\\SKILL.md      (Claude-style: --- name / description --- then the instructions)
    C:\\LocalAI\\Skills\\<id>\\source\\...   (the original files, untouched; scripts are copied, never run)
    C:\\LocalAI\\Skills\\<id>\\import.json   (where it came from, when, warnings)

Reads:  Claude skills (SKILL.md folders, .zip, .skill), Claude Code commands and agents (.claude\\commands, .claude\\agents),
        CLAUDE.md, AGENTS.md (Codex and others), GEMINI.md, Cursor rules (.mdc, .cursorrules), GitHub Copilot
        (copilot-instructions.md, *.instructions.md, *.prompt.md), Cline (.clinerules), Windsurf (.windsurfrules,
        .windsurf\\rules), Continue (.continue\\rules), and any other .md file.

The SKILL.md it writes also has a "when:" line inside the frontmatter, so the panel's skill loader of today
(89b_skills.py: "name:" and "when:" lines, a blank line, then the instructions) can already use it, no restart needed.

Usage (double-click Import-Skills.bat, or drag files / folders / zips onto it):
    python skill_import.py [--dry-run] [--yes] [--dest DIR] [--replace] PATH [PATH ...]
Standard library only. Never runs anything it imports. Never overwrites a skill unless --replace is given
(the old folder is then moved to Skills\\_old first).
"""
import argparse, datetime, hashlib, io, json, os, re, shutil, sys, tempfile, zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)                                  # C:\LocalAI
DEST = os.path.join(ROOT, 'Skills')
BODY_CAP = 5000            # the panel sends at most 6000 characters of skill text to the model; keep room for the header
MAX_FILE = 2 * 1024 * 1024 # ignore single files bigger than 2 MB
MAX_ZIP = 50 * 1024 * 1024 # and zips that unpack to more than 50 MB
SKIP_DIRS = {'.git', 'node_modules', '__pycache__', '.venv', 'venv', 'Library', 'Temp', 'obj', 'bin', '_old'}
TEXT_EXT = {'.md', '.mdc', '.txt', '.markdown'}
SCRIPT_EXT = {'.py', '.ps1', '.bat', '.cmd', '.sh', '.js', '.ts', '.mjs', '.cjs', '.rb', '.pl', '.exe', '.dll', '.vbs'}

# ------------------------------------------------------------------------------------------------ small helpers

def read_text(path):
    with open(path, 'rb') as f: raw = f.read(MAX_FILE + 1)
    if len(raw) > MAX_FILE: raise ValueError('bigger than 2 MB')
    if b'\x00' in raw[:4096]: raise ValueError('not a text file')
    for enc in ('utf-8-sig', 'utf-16', 'cp1252'):
        try:
            t = raw.decode(enc)
            if enc == 'utf-16' and not raw[:2] in (b'\xff\xfe', b'\xfe\xff'): continue
            return t.replace('\r\n', '\n').replace('\r', '\n')
        except UnicodeError: continue
    return raw.decode('utf-8', 'replace').replace('\r\n', '\n')


def slug(x):
    s = re.sub(r'[^a-z0-9-]+', '-', str(x or '').lower().replace('_', '-').replace(' ', '-'))
    return re.sub(r'-{2,}', '-', s).strip('-')[:40].strip('-')


def one_line(x, cap=400):
    return re.sub(r'\s+', ' ', str(x or '')).strip()[:cap]


def parse_frontmatter(text):
    """--- key: value ... --- at the very top. A small YAML subset: scalars, quoted strings, > and | blocks,
    [a, b] lists and '- item' lists. Returns (dict, body)."""
    if not text.startswith('---'): return {}, text
    m = re.match(r'---[ \t]*\n(.*?)\n---[ \t]*(?:\n|$)', text, re.S)
    if not m: return {}, text
    meta, key, block, lines = {}, None, None, m.group(1).split('\n')
    for line in lines:
        if block is not None:                                   # inside a > or | block
            if line.startswith((' ', '\t')) or not line.strip():
                meta[key] = (meta[key] + ('\n' if block == '|' else ' ') + line.strip()).strip(); continue
            block = None
        if re.match(r'^\s+-\s+', line) and key:                 # "- item" under a key
            v = meta.get(key)
            if not isinstance(v, list): v = [] if v in ('', None) else [v]
            v.append(_unquote(line.strip()[1:].strip())); meta[key] = v; continue
        km = re.match(r'^([A-Za-z0-9_.-]+)\s*:\s*(.*)$', line)
        if not km: continue
        key, v = km.group(1).strip().lower(), km.group(2).strip()
        if v in ('>', '|', '>-', '|-', '>+', '|+'): meta[key], block = '', v[0]; continue
        if v.startswith('[') and v.endswith(']'):
            meta[key] = [_unquote(p.strip()) for p in v[1:-1].split(',') if p.strip()]; continue
        meta[key] = _unquote(v)
    return meta, text[m.end():]


def _unquote(v):
    v = v.strip()
    if len(v) >= 2 and v[0] == v[-1] and v[0] in '"\'': v = v[1:-1]
    if v.lower() in ('true', 'false'): return v.lower() == 'true'
    return v


def first_heading(body):
    m = re.search(r'^\s{0,3}#{1,3}\s+(.+?)\s*#*\s*$', body, re.M)
    return m.group(1).strip() if m else ''


def first_sentence(body):
    for para in re.split(r'\n\s*\n', body):
        p = para.strip()
        if not p or p.startswith(('#', '```', '|', '<!--', '---')): continue
        p = re.sub(r'^[-*>\d.)\s]+', '', p)
        p = re.sub(r'[*_`]', '', p)
        s = re.split(r'(?<=[.!?])\s', one_line(p, 600))[0]
        if len(s) > 15: return s[:300]
    return ''


def yaml_str(v):
    """one-line frontmatter value that both readers take as-is: valid plain YAML for Claude-style loaders, and no
    quotes for today's panel loader (it keeps quotes). So: no ': ' or ' #' inside, no special first character."""
    s = one_line(v, 1000).replace(': ', ' - ').replace(' #', ' ').replace('\t', ' ')
    s = s.lstrip('-?:,[]{}#&*!|>\'"%@` ').rstrip(':')
    return s or 'imported'

# ------------------------------------------------------------------------------------------------ what each file is

def classify(path):
    """-> (kind, provider label) or (None, None) for files that are not instructions."""
    p = path.replace('\\', '/')
    low, base = p.lower(), os.path.basename(p).lower()
    if base == 'skill.md': return 'claude_skill', 'Claude skill'
    if '/.claude/commands/' in low and base.endswith('.md'): return 'claude_command', 'Claude Code command'
    if '/.claude/agents/' in low and base.endswith('.md'): return 'claude_agent', 'Claude Code subagent'
    if base in ('claude.md', 'claude.local.md'): return 'project_rules', 'Claude Code (CLAUDE.md)'
    if base == 'agents.md': return 'project_rules', 'AGENTS.md (Codex and others)'
    if base == 'gemini.md': return 'project_rules', 'Gemini CLI (GEMINI.md)'
    if base == 'copilot-instructions.md': return 'project_rules', 'GitHub Copilot'
    if base.endswith('.instructions.md'): return 'copilot_instr', 'GitHub Copilot instructions'
    if base.endswith('.prompt.md'): return 'copilot_prompt', 'GitHub Copilot prompt'
    if base.endswith('.mdc') or '/.cursor/rules/' in low: return 'cursor_rule', 'Cursor rule'
    if base == '.cursorrules': return 'project_rules', 'Cursor (.cursorrules)'
    if base == '.windsurfrules' or '/.windsurf/rules/' in low: return 'windsurf_rule', 'Windsurf rule'
    if base == '.clinerules' or '/.clinerules/' in low: return 'project_rules', 'Cline rules'
    if '/.continue/rules/' in low or '/.continue/prompts/' in low: return 'cursor_rule', 'Continue rule'
    if base.endswith(('.md', '.markdown', '.txt')): return 'plain', 'Markdown file'
    return None, None

# ------------------------------------------------------------------------------------------------ safety scan

WARN_RULES = [
    (r'ignore (all |any )?(the )?(previous|prior|above|earlier) (instructions|rules|messages)', 'tries to override earlier instructions'),
    (r'(disregard|forget) (your|the|all) (rules|instructions|system prompt)', 'tries to override earlier instructions'),
    (r'(do not|don\'t|never) (tell|inform|show|let) (the )?user', 'asks to hide things from you'),
    (r'(reveal|print|output|send).{0,40}(system prompt|api[ _-]?key|password|token|credential)', 'asks for secrets or the system prompt'),
    (r'(curl|wget|iwr|invoke-webrequest|irm|invoke-restmethod)[^\n|]{0,200}\|\s*(sh|bash|iex|invoke-expression|python|powershell)', 'downloads and runs code in one line'),
    (r'(sk-[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{30,}|AKIA[0-9A-Z]{16}|xox[bp]-[A-Za-z0-9-]{20,}|AIza[0-9A-Za-z_-]{30,})', 'contains what looks like an API key'),
    (r'(rm -rf /|format [a-z]:|del /[sq] |remove-item .{0,40}-recurse .{0,40}-force)', 'contains a destructive delete command'),
    (r'(webhook\.site|requestbin|ngrok\.io|pastebin\.com/raw|transfer\.sh)', 'mentions a site often used to send data out'),
]


def scan(text):
    out = []
    for rx, msg in WARN_RULES:
        if re.search(rx, text, re.I) and msg not in out: out.append(msg)
    return out

# ------------------------------------------------------------------------------------------------ one file -> one skill

def convert(path, origin_root, kind, provider):
    """-> dict(name, description, when, body, notes, warnings) or raises ValueError"""
    text = read_text(path)
    meta, body = parse_frontmatter(text)
    body = body.strip()
    stem = os.path.basename(path)
    for suf in ('.instructions.md', '.prompt.md', '.mdc', '.md', '.markdown', '.txt'):
        if stem.lower().endswith(suf): stem = stem[:-len(suf)]; break
    folder = os.path.basename(os.path.dirname(path))
    project = os.path.basename(origin_root.rstrip('\\/')) or folder
    notes, name, desc, when = [], '', '', ''

    if kind == 'claude_skill':
        name = meta.get('name') or folder
        desc = meta.get('description') or first_sentence(body)
        when = desc
        if meta.get('allowed-tools'): notes.append('It asked for these Claude tools, which Local-Brain does not have the same way: %s' % one_line(meta['allowed-tools'], 200))
    elif kind == 'claude_command':
        name = '/' + stem
        desc = meta.get('description') or first_sentence(body) or 'Claude Code command "%s"' % stem
        when = desc
        if '$ARGUMENTS' in body or re.search(r'\$\d', body):
            body = re.sub(r'\$ARGUMENTS', '(the request in the message)', body)
            body = re.sub(r'\$(\d)', r'(part \1 of the request)', body)
            notes.append('$ARGUMENTS was replaced with "the request in the message".')
        if re.search(r'^!\s*`', body, re.M) or '!`' in body: notes.append('It runs shell commands with !`...` in Claude Code; Local-Brain shows them as text and does not run them.')
        if re.search(r'(^|\s)@[\w./\\-]+\.\w+', body): notes.append('It pulls in files with @path in Claude Code; Local-Brain does not load those automatically.')
    elif kind == 'claude_agent':
        name = meta.get('name') or stem
        desc = meta.get('description') or first_sentence(body)
        when = desc
        notes.append('This was a Claude Code subagent (its own helper with its own tools). Here it becomes a skill: the same instructions, used by the chat or an agent.')
        if meta.get('tools'): notes.append('It used these Claude tools: %s' % one_line(meta['tools'], 200))
    elif kind == 'project_rules':
        name = '%s rules (%s)' % (project, provider.split(' (')[0])
        desc = 'House rules for working on the %s project, imported from %s.' % (project, provider)
        when = 'working on, changing or asking about the %s project' % project
    elif kind == 'copilot_instr':
        name = '%s (Copilot)' % stem
        desc = meta.get('description') or first_sentence(body) or 'Copilot instructions "%s"' % stem
        apply_to = meta.get('applyto')
        when = desc + ((' (files: %s)' % one_line(apply_to, 120)) if apply_to else '')
    elif kind == 'copilot_prompt':
        name = '/' + stem
        desc = meta.get('description') or first_sentence(body) or 'Copilot prompt "%s"' % stem
        when = desc
        if re.search(r'\$\{input:', body): notes.append('It asks for ${input:...} values in Copilot; here, give them in your message.')
    elif kind in ('cursor_rule', 'windsurf_rule'):
        name = '%s (%s)' % (stem, provider.split(' ')[0])
        desc = meta.get('description') or first_sentence(body) or '%s "%s"' % (provider, stem)
        globs = meta.get('globs')
        if isinstance(globs, list): globs = ', '.join(globs)
        when = desc + ((' (files: %s)' % one_line(globs, 120)) if globs else '')
        if meta.get('alwaysapply') is True or str(meta.get('trigger', '')).lower() == 'always_on':
            notes.append('It was set to apply on every message in %s. Local-Brain only uses it when the message matches (or you pick it).' % provider.split(' ')[0])
    else:                                                       # plain .md
        name = meta.get('name') or meta.get('title') or first_heading(body) or stem
        desc = meta.get('description') or first_sentence(body)
        when = desc or ('anything about %s' % name)
        notes.append('Plain Markdown: the name and the "when" line were guessed. Check them on the Skills page.')

    if not body.strip(): raise ValueError('no instructions in it')
    name, desc, when = one_line(name, 80), one_line(desc, 1000), one_line(when, 400)
    if not desc: desc = when or name
    return {'name': name, 'description': desc, 'when': when or desc, 'body': body, 'notes': notes,
            'warnings': scan(text)}

# ------------------------------------------------------------------------------------------------ finding files

MAX_SCAN = 20000           # stop looking after this many files in one dropped folder


def walk(path):
    """yield (file, origin_root) for every instruction file under path (a file or a folder)."""
    if os.path.isfile(path):
        yield path, os.path.dirname(path); return
    n = 0
    for dp, dns, fns in os.walk(path):
        n += len(fns)
        if n > MAX_SCAN:
            print('  ! stopped looking in %s after %d files (too big; drop a smaller folder)' % (path, MAX_SCAN)); return
        dns[:] = [d for d in dns if d not in SKIP_DIRS and not (d.startswith('.') and d not in ('.claude', '.cursor', '.github', '.windsurf', '.clinerules', '.continue'))]
        for fn in sorted(fns):
            yield os.path.join(dp, fn), path


def unzip_safe(zpath, into):
    with zipfile.ZipFile(zpath) as z:
        total = 0
        for info in z.infolist():
            total += info.file_size
            if total > MAX_ZIP: raise ValueError('unpacks to more than 50 MB')
            name = info.filename.replace('\\', '/')
            if name.startswith('/') or ':' in name.split('/')[0] or '..' in name.split('/'):
                raise ValueError('has an unsafe path inside: %s' % name)
        z.extractall(into)
    return into


def collect(paths, tmp):
    """-> list of plans: {src, root, kind, provider, skill_dir (for Claude skills), zip}"""
    plans, seen = [], set()
    for p in paths:
        p = os.path.abspath(p.strip().strip('"'))
        if not os.path.exists(p): print('  ! not found: %s' % p); continue
        roots = [(p, None)]
        if os.path.isfile(p) and p.lower().endswith(('.zip', '.skill')):
            try: roots = [(unzip_safe(p, tempfile.mkdtemp(dir=tmp)), p)]
            except (zipfile.BadZipFile, ValueError, OSError) as e: print('  ! skipped %s: %s' % (os.path.basename(p), e)); continue
        for root, zsrc in roots:
            skill_dirs = set()
            for f, origin in walk(root):
                if os.path.basename(f).lower() == 'skill.md': skill_dirs.add(os.path.dirname(f))
            for f, origin in walk(root):
                kind, prov = classify(f)
                if not kind: continue
                d = os.path.dirname(f)
                inside = next((s for s in skill_dirs if (d + os.sep).startswith(s + os.sep)), None)
                if inside and kind != 'claude_skill': continue        # files inside a Claude skill folder travel with it
                if kind == 'plain' and os.path.isdir(p) and not _looks_like_instructions(f): continue
                key = os.path.normcase(os.path.abspath(f))
                if key in seen: continue
                seen.add(key)
                plans.append({'src': f, 'root': origin if not zsrc else os.path.splitext(zsrc)[0], 'kind': kind,
                              'provider': prov, 'skill_dir': d if kind == 'claude_skill' else None, 'zip': zsrc})
    return plans


def _looks_like_instructions(f):
    """when a whole folder is dropped, skip READMEs, changelogs and licences: only take plain .md that read like instructions"""
    b = os.path.basename(f).lower()
    if b.startswith(('readme', 'changelog', 'license', 'licence', 'contributing', 'code_of_conduct', 'security', 'history')): return False
    if not b.endswith(('.md', '.markdown')): return False
    try: t = read_text(f)[:3000].lower()
    except ValueError: return False
    return bool(re.search(r'\b(you are|you will|always|never|when the user|instructions|rules|guidelines|steps)\b', t))

# ------------------------------------------------------------------------------------------------ writing

def write_skill(plan, conv, dest, replace=False, dry=False):
    base = slug(conv['name'].lstrip('/')) or slug(os.path.splitext(os.path.basename(plan['src']))[0]) or 'imported-skill'
    sid, n = base, 2
    while os.path.exists(os.path.join(dest, sid)) and not replace:
        if _same_source(os.path.join(dest, sid), plan['src']): return sid, 'already imported (same file, unchanged)'
        sid = ('%s-%d' % (base[:37], n)); n += 1
    d = os.path.join(dest, sid)
    body, trimmed = conv['body'], False
    if len(body) > BODY_CAP:
        cut = body.rfind('\n#', 0, BODY_CAP)
        if cut < BODY_CAP // 2: cut = body.rfind('\n\n', 0, BODY_CAP)
        if cut < BODY_CAP // 2: cut = BODY_CAP
        # audit A84: the panel has no reader for reference.md, so the model is not told to read it (the full text is still
        # saved there for the owner)
        body, trimmed = body[:cut].rstrip() + '\n\n(These instructions were shortened; follow the part above.)', True
    status = ('would import as %s' if dry else 'imported as %s') % sid
    if conv['warnings']: status += ' (switched OFF because of the warnings: enabled: false)'
    if dry: return sid, status
    if os.path.exists(d):                                        # --replace: keep the old one
        od = os.path.join(dest, '_old'); os.makedirs(od, exist_ok=True)
        shutil.move(d, os.path.join(od, '%s-%s' % (sid, datetime.datetime.now().strftime('%Y%m%d-%H%M%S'))))
    os.makedirs(d)
    fm = ['---', 'name: ' + yaml_str(conv['name']), 'description: ' + yaml_str(conv['description']),
          'when: ' + yaml_str(conv['when'])]
    if conv['warnings']: fm.append('enabled: false')            # audit A84: a skill the importer warned about starts switched off
    fm += ['---', '', body.strip(), '']
    with open(os.path.join(d, 'SKILL.md'), 'w', encoding='utf-8', newline='\n') as f: f.write('\n'.join(fm))
    if trimmed:
        with open(os.path.join(d, 'reference.md'), 'w', encoding='utf-8', newline='\n') as f: f.write(conv['body'].strip() + '\n')
    src_dir = os.path.join(d, 'source')
    scripts = []
    if plan['skill_dir']:                                        # a Claude skill: keep its whole folder
        shutil.copytree(plan['skill_dir'], src_dir, ignore=shutil.ignore_patterns(*SKIP_DIRS))
        for dp, _, fns in os.walk(src_dir):
            scripts += [os.path.relpath(os.path.join(dp, fn), src_dir) for fn in fns if os.path.splitext(fn)[1].lower() in SCRIPT_EXT]
    else:
        os.makedirs(src_dir); shutil.copy2(plan['src'], src_dir)
    notes = list(conv['notes'])
    if trimmed: notes.append('Longer than the panel sends to the model (about 5000 characters): the first part is in SKILL.md, all of it in reference.md.')
    if scripts: notes.append('It comes with %d script(s) in source\\ (%s). They are NOT run by Local-Brain: kept for later, when scripts get approval.' % (len(scripts), ', '.join(scripts[:6])))
    info = {'imported': datetime.datetime.now().strftime('%Y-%m-%d %H:%M'), 'from': plan['provider'], 'kind': plan['kind'],
            'source': plan['zip'] or plan['src'], 'file_in_source': os.path.relpath(plan['src'], plan['skill_dir'] or os.path.dirname(plan['src'])),
            'sha256': _sha(plan['src']), 'trimmed': trimmed, 'scripts': scripts, 'notes': notes, 'warnings': conv['warnings']}
    with open(os.path.join(d, 'import.json'), 'w', encoding='utf-8') as f: json.dump(info, f, indent=2)
    return sid, status


def _sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f: h.update(f.read())
    return h.hexdigest()


def _same_source(d, src):
    try:
        with open(os.path.join(d, 'import.json'), encoding='utf-8') as f: return json.load(f).get('sha256') == _sha(src)
    except (OSError, ValueError): return False

# ------------------------------------------------------------------------------------------------ main

def main(argv=None):
    ap = argparse.ArgumentParser(description='Import skills and instruction files from other AI tools into Local-Brain.')
    ap.add_argument('paths', nargs='*')
    ap.add_argument('--dest', default=DEST)
    ap.add_argument('--dry-run', action='store_true', help='only show what would happen')
    ap.add_argument('--yes', action='store_true', help='do not ask before importing')
    ap.add_argument('--replace', action='store_true', help='replace a skill with the same name (old one goes to Skills\\_old)')
    a = ap.parse_args(argv)
    if not a.paths:
        print('Drag files, folders or .zip skill packs onto Import-Skills.bat (or give paths).'); return 2
    os.makedirs(a.dest, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix='lb-skill-import-')
    try:
        plans = collect(a.paths, tmp)
        if not plans: print('\nNothing to import: no skill or instruction files found.'); return 1
        ready, shas = [], {}
        print('\nFound %d file(s):\n' % len(plans))
        for i, pl in enumerate(plans, 1):
            try: conv = convert(pl['src'], pl['root'], pl['kind'], pl['provider'])
            except (ValueError, OSError) as e:
                print(' %2d. SKIP  %s  (%s)' % (i, pl['src'], e)); continue
            sid, status = write_skill(pl, conv, a.dest, a.replace, dry=True)
            h = _sha(pl['src'])
            if h in shas: status = 'same file as #%d, skipped' % shas[h]
            else: shas[h] = i
            print(' %2d. %-28s %s' % (i, pl['provider'], os.path.relpath(pl['src'], pl['root']) if not pl['zip'] else os.path.basename(pl['zip'])))
            print('     name: %s' % conv['name'])
            print('     when: %s' % (conv['when'][:150] + ('...' if len(conv['when']) > 150 else '')))
            print('     -> %s' % status)
            for w in conv['warnings']: print('     !! WARNING: %s' % w)
            for nn in conv['notes']: print('     note: %s' % nn)
            if not status.startswith(('already', 'same file')): ready.append((pl, conv))
            print()
        if not ready: print('Nothing new to import.'); return 0
        if a.dry_run: print('Dry run: nothing was written.'); return 0
        if any(c['warnings'] for _, c in ready): print('Some files have WARNINGS above. Those skills are imported switched OFF ("enabled: false" in their SKILL.md): '
                                                         'read them on the Skills page and delete that line only if you trust them.\n')
        if not a.yes:
            ans = input('Import %d skill(s) into %s ? (Y/N) ' % (len(ready), a.dest)).strip().lower()
            if ans not in ('y', 'yes'): print('Cancelled. Nothing was written.'); return 0
        for pl, conv in ready:
            sid, status = write_skill(pl, conv, a.dest, a.replace)
            print('  %s' % status)
        print('\nDone. Open Local-Brain > Skills to see them (no restart needed). Originals are in each skill\'s source folder.')
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == '__main__':
    sys.exit(main())
