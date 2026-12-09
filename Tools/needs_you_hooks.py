"""needs_you_hooks.py - puts Local-Brain's Needs You hooks into Claude Code's user settings (%USERPROFILE%\\.claude\\settings.json),
or takes them out again (--off). Backs the file up first (settings.json.needs-you-<date>.bak next to it). Run twice = no change.
Only touches hook entries whose command mentions needs_you_post.py; everything else in the file stays as it is.
Double-click Tools\\Needs-You-Hooks.bat (on) or Tools\\Needs-You-Hooks-Off.bat (off)."""
import json, os, shutil, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, 'needs_you_post.py').replace('\\', '/')
SETTINGS = os.environ.get('NY_SETTINGS') or os.path.join(os.path.expanduser('~'), '.claude', 'settings.json')
MINE = 'needs_you_post.py'


def cmd(mode): return 'python -S "%s" %s' % (SCRIPT, mode)


WANT = [('PermissionRequest', '', 'ask'), ('Notification', 'permission_prompt|elicitation_dialog', 'ask'),
        ('PreToolUse', 'AskUserQuestion|ExitPlanMode', 'ask'), ('PostToolUse', '', 'clear'),
        ('UserPromptSubmit', '', 'clear'), ('Stop', '', 'clear'), ('SessionEnd', '', 'clear')]


def strip(hooks):
    """hooks without any of ours"""
    out = {}
    for ev, groups in (hooks or {}).items():
        keep = []
        for g in groups or []:
            hs = [h for h in (g.get('hooks') or []) if MINE not in str(h.get('command') or '')]
            if hs: keep.append(dict(g, hooks=hs))
        if keep: out[ev] = keep
    return out


def main():
    off = '--off' in sys.argv
    raw = open(SETTINGS, 'rb').read() if os.path.isfile(SETTINGS) else b'{}'
    bom = raw.startswith(b'\xef\xbb\xbf')
    d = json.loads(raw.decode('utf-8-sig') or '{}')
    hooks = strip(d.get('hooks'))
    if not off:
        for ev, matcher, mode in WANT:
            g = {'hooks': [{'type': 'command', 'command': cmd(mode), 'timeout': 5}]}
            if matcher: g = {'matcher': matcher, **g}
            hooks.setdefault(ev, []).append(g)
    new = dict(d)
    if hooks: new['hooks'] = hooks
    else: new.pop('hooks', None)
    if new == d: print('No change: the Needs You hooks are already %s.' % ('off' if off else 'on')); return
    if os.path.isfile(SETTINGS):
        bak = SETTINGS + '.needs-you-%s.bak' % time.strftime('%Y%m%d-%H%M%S')
        shutil.copy2(SETTINGS, bak); print('Backup: ' + bak)
    text = json.dumps(new, indent=2, ensure_ascii=False) + '\n'
    with open(SETTINGS + '.tmp', 'w', encoding='utf-8-sig' if bom else 'utf-8', newline='\n') as f: f.write(text)
    json.loads(open(SETTINGS + '.tmp', encoding='utf-8-sig').read())          # still valid JSON before it replaces the real file
    os.replace(SETTINGS + '.tmp', SETTINGS)
    print('Needs You hooks %s in %s. Open Claude windows pick it up by themselves.' % ('removed' if off else 'added', SETTINGS))


if __name__ == '__main__':
    main()
