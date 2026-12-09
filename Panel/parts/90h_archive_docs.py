# 90h_archive_docs.py - the docs lookup table inside /archive (Nov 25, side session; the owner: "a look up table that Claude can
# ask the local AI 'where were we on KC Battle Buddies' and it can point it at files that cost the least tokens").
# Every /archive also rebuilds Library\Archive\DOCS-INDEX.md (all hand-offs, plans, briefs, notes, talk files by project, with
# their size in tokens) through Tools\docs_index.py, which stays the one place the scan lives (also run by hand / ask_brain).
#   /archive scan        rebuilds the table now and says how many files per project.
# And a chat question like "where were we on <project>" gets that project's cheapest useful files (newest hand-off first)
# beside the archived-chat lines, so the answer can name the file to open instead of guessing.
# Builds on 90g_archive.py (the code chat's): wraps archive_index, archive_topic_lines and Handler.chat, never edits them.
import importlib.util as _ilu

DOCS_TOOL = J(ROOT, 'Tools', 'docs_index.py')
DOCS_WHERE_RE = re.compile(r'(?i)\bwhere (were|did|are) we\b|\bleft off\b|\bpick (it |this |that )?(back )?up\b|\bstatus (of|on)\b|\bcatch me up\b')
DOCS_SCAN_RE = re.compile(r'^\s*/archive\s+scan\s*$', re.I)


def docs_tool():
    """loads Tools\\docs_index.py fresh each time, so an edit to it needs no panel restart"""
    spec = _ilu.spec_from_file_location('docs_index', DOCS_TOOL)
    m = _ilu.module_from_spec(spec); spec.loader.exec_module(m)
    return m


def docs_rebuild():
    try:
        rows = (d := docs_tool()).scan(); d.write(rows)
        by = {}
        for r in rows: by[r['project']] = by.get(r['project'], 0) + 1
        return rows, by
    except Exception as e:
        plog('docs index failed: %r' % e); return [], {}


_archive_index_before_docs = archive_index
def archive_index():
    n = _archive_index_before_docs()
    docs_rebuild()
    return n


_archive_topic_lines_before_docs = archive_topic_lines
def archive_topic_lines(msg):
    lines = _archive_topic_lines_before_docs(msg) or ''
    if not DOCS_WHERE_RE.search(msg or '') and not lines: return lines
    try:
        d = docs_tool(); proj = d.resolve(msg or '')
        if not proj: return lines
        mine = sorted((r for r in d.scan() if r['project'] == proj), key=d.sort_key)[:6]
        if not mine: return lines
        docs = ['Files about %s, cheapest useful first (newest hand-off first; ~tokens = cost to read it):' % proj]
        docs += ['- %s | %s | ~%s tok | %s | C:\\LocalAI\\%s' % (r['date'], r['kind'], r['tokens'], r['title'], r['file']) for r in mine]
        return (lines + '\n\n' if lines else '') + '\n'.join(docs)
    except Exception as e:
        plog('docs lookup failed: %r' % e); return lines


_chat_before_docs = Handler.chat
def archive_docs_chat(self, b):
    msgs = b.get('messages') or []
    last = next((m.get('content', '') for m in reversed(msgs) if m.get('role') == 'user'), '') or ''
    if DOCS_SCAN_RE.match(last) and is_owner():
        rows, by = docs_rebuild()
        if not rows: return self.archive_reply('Could not build the docs table (see the panel log).')
        top = ', '.join('%s %d' % kv for kv in sorted(by.items(), key=lambda kv: -kv[1]))
        return self.archive_reply('Docs lookup table rebuilt: %d files (%s).\n\nSaved as `Archive\\DOCS-INDEX.md`. Ask "where were we on <project>" '
                                  'and I will point at the cheapest files. Wrong project on a file? Pin it in `Library\\Archive\\docs-projects.json`.' % (len(rows), top))
    return _chat_before_docs(self, b)


Handler.chat = archive_docs_chat
