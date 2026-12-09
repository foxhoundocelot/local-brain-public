# check_handoff.py - checks a session hand-off (C:\LocalAI\Handoff\HANDOFF-*.yaml) before it is handed over (session-handoff skill).
# It must load as YAML and have every field of the skill's template. Exit 0 = good; 1 = what to fix is printed.
#   python C:\LocalAI\Tools\check_handoff.py C:\LocalAI\Handoff\HANDOFF-<topic>-<yyyymmdd-hhmm>.yaml
#   python C:\LocalAI\Tools\check_handoff.py --all        (every hand-off in C:\LocalAI\Handoff, a report only)
# Needs PyYAML (installed for the main Python 3.11 on Nov 27: pip install --user pyyaml).
import glob, os, sys
FIELDS = ['topic', 'written', 'session', 'goal', 'status', 'branch', 'last_commit', 'done', 'running_now', 'next_steps',
          'files_touched', 'dont_touch', 'waiting_on_owner', 'open_questions', 'notes']
STATUS = ('in_progress', 'blocked', 'done')
HINT = ('Usual cause: a value or list item with ": " in it (e.g. "last_commit: abc Fix: thing"), or one starting with { [ * & ! | > % @ `.\n'
        '  Fix: put that value in double quotes, or write " - " instead of ": ".')


def check(path):
    try: import yaml
    except ImportError: return ['PyYAML is missing: "C:\\Program Files\\Python311\\python.exe" -m pip install --user pyyaml']
    try:
        with open(path, encoding='utf-8') as f: d = yaml.safe_load(f)
    except OSError as e: return ['cannot read it: %s' % e]
    except yaml.YAMLError as e:
        m = getattr(e, 'problem_mark', None)
        where = ' at line %d, column %d' % (m.line + 1, m.column + 1) if m else ''
        return ['not valid YAML%s: %s\n  %s' % (where, getattr(e, 'problem', None) or e, HINT)]
    if not isinstance(d, dict): return ['the file is not a list of "field: value" lines']
    # the owner field: waiting_on_owner (Board Room work orders); older hand-offs name it after the owner (waiting_on_<name>)
    if 'waiting_on_owner' not in d:
        for k in [k for k in d if isinstance(k, str) and k.startswith('waiting_on_')][:1]: d['waiting_on_owner'] = d.pop(k)
    out = ['missing field: %s' % k for k in FIELDS if k not in d]
    if 'status' in d and d['status'] not in STATUS: out.append('status must be one of %s (is %r)' % (', '.join(STATUS), d['status']))
    for k in ('done', 'running_now', 'next_steps', 'files_touched', 'dont_touch', 'waiting_on_owner', 'open_questions'):
        if k in d and d[k] is not None and not isinstance(d[k], list): out.append('%s should be a list ("- item" lines, or [] for none)' % k)
    if d.get('status') == 'in_progress' and not d.get('next_steps'): out.append('status is in_progress but next_steps is empty')
    return out


def main(argv):
    if not argv or argv[0] in ('-h', '--help'): print(__doc__ or open(__file__, encoding='utf-8').read().split('import')[0]); return 1
    if argv[0] == '--all':
        files = sorted(glob.glob(r'C:\LocalAI\Handoff\HANDOFF-*.yaml')); bad = 0
        for f in files:
            p = check(f); bad += bool(p)
            print('%s %s' % ('OK  ' if not p else 'FIX ', os.path.basename(f)) + ''.join('\n    ' + x.replace('\n', '\n    ') for x in p))
        print('%d hand-offs, %d need fixing' % (len(files), bad)); return 0
    p = check(argv[0])
    if p: print('FIX %s\n  ' % argv[0] + '\n  '.join(p)); return 1
    print('OK  %s' % argv[0]); return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
