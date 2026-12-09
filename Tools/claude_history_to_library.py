# claude_history_to_library.py - past Claude Code sessions -> the Local-Brain library "Claude-History" (Nov 24, code chat)
# Keeps only what was said: Owner's messages and Claude's answers (no tool calls, tool output, thinking or system reminders),
# one Markdown file per session per day, so ask_brain.py can find past decisions without anyone re-reading whole transcripts.
# Re-run any time: files are rewritten from the transcripts (C:\Users\user\.claude\projects\*\*.jsonl).
import glob, json, os, re, sys

SRC = os.path.join(os.path.expanduser('~'), '.claude', 'projects')
OUT = r'C:\LocalAI\Library\Claude-History'
REMIND = re.compile(r'<system-reminder>.*?</system-reminder>', re.S)


def project_name(folder):
    f = os.path.basename(folder)
    if 'scratch' in f: return 'scratch'
    f = re.sub(r'^C--', '', f).replace('--claude-worktrees-', ' worktree ').replace('-', ' ')
    return f.strip()[:40] or 'project'


def texts(content):
    if isinstance(content, str): return [content]
    out = []
    for c in content or []:
        if isinstance(c, dict) and c.get('type') == 'text': out.append(c.get('text') or '')
    return out


def main():
    os.makedirs(OUT, exist_ok=True); files = 0
    for path in glob.glob(os.path.join(SRC, '*', '*.jsonl')):
        proj = project_name(os.path.dirname(path)); sid = os.path.basename(path)[:8]
        days = {}
        with open(path, encoding='utf-8', errors='replace') as f:
            for line in f:
                try: e = json.loads(line)
                except ValueError: continue
                if e.get('type') not in ('user', 'assistant') or e.get('isSidechain'): continue
                m = e.get('message') or {}
                body = '\n'.join(t for t in texts(m.get('content')) if t).strip()
                body = REMIND.sub('', body).strip()
                if not body or body.startswith('<task-notification>') or body.startswith('[Request interrupted'): continue
                if e['type'] == 'user' and (body.startswith('<command-') or body.startswith('Caveat:')): continue
                day = str(e.get('timestamp') or '')[:10] or 'undated'
                who = 'Owner' if e['type'] == 'user' else 'Claude'
                days.setdefault(day, []).append('## %s (%s)\n\n%s\n' % (who, str(e.get('timestamp') or '')[11:16], body))
        for day, parts in days.items():
            first = next((p for p in parts if p.startswith('## Owner')), parts[0])
            topic = re.sub(r'[^A-Za-z0-9 ]', '', first.split('\n', 2)[-1])[:50].strip().replace(' ', '_') or 'session'
            fn = os.path.join(OUT, '%s %s %s %s.md' % (day, proj.replace(' ', '_')[:30], sid, topic))
            with open(fn, 'w', encoding='utf-8') as f:
                f.write('# Claude Code session %s, %s (%s)\n\n' % (sid, day, proj) + '\n'.join(parts))
            files += 1
    lj = os.path.join(OUT, 'library.json')
    if not os.path.exists(lj):
        with open(lj, 'w', encoding='utf-8') as f: json.dump({'links': [], 'title': 'Claude history', 'about': 'What Owner and Claude said in past Claude Code sessions (no tool output).'}, f, indent=1)
    print('%d day file(s) in %s' % (files, OUT))


if __name__ == '__main__':
    main()
