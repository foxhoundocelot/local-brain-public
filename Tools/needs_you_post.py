"""needs_you_post.py - tells Local-Brain's "Needs You" list (wall panel tile + pop-up) that a Claude Code session waits on you, or
that it no longer does. Run by Claude Code hooks (user settings, see Tools\\Needs-You-Hooks.bat):

  python needs_you_post.py ask     PermissionRequest, Notification (permission_prompt / elicitation_dialog),
                                   PreToolUse for AskUserQuestion / ExitPlanMode
  python needs_you_post.py clear   PostToolUse, PostToolUseFailure, UserPromptSubmit, Stop, SessionEnd

Rules: never slow Claude down and never get in its way. Prints NOTHING (a hook's output could be read as a decision), always
exits 0, gives up after ~1 s. "clear" only talks to the hub when this session posted an "ask" (a marker file in %TEMP%), so the
hook that runs after every tool costs one file check. Only names and plain words go out: the tool's kind, the folder name; never
the command, the file contents or the message body.
Other programs can use it too:  python needs_you_post.py add --key mything --title "Plain words" [--where "..."] [--src Local-Brain]
                                python needs_you_post.py remove --key mything [--src Local-Brain]
"""
import json, os, socket, sys, tempfile

HUB = os.environ.get('LB_NEEDS_YOU_URL', 'http://127.0.0.1:%s/api/x/needs-you' % os.environ.get('LB_PORT', '8190'))
MARK = os.path.join(tempfile.gettempdir(), 'lb-needs-you')
TOOLS = {'Bash': 'run a command', 'PowerShell': 'run a command', 'Edit': 'change a file', 'Write': 'write a file',
         'MultiEdit': 'change a file', 'NotebookEdit': 'change a notebook', 'WebFetch': 'open a web page', 'WebSearch': 'search the web',
         'Read': 'read a file', 'Skill': 'use a skill', 'Agent': 'start a helper', 'Task': 'start a helper'}


def post(body):
    try:
        import urllib.request
        req = urllib.request.Request(HUB, data=json.dumps(body).encode('utf-8'), headers={'Content-Type': 'application/json'}, method='POST')
        urllib.request.urlopen(req, timeout=0.4).read()
        return True
    except Exception:
        return False


def safe(s):
    return ''.join(c for c in str(s or '') if c.isalnum() or c in '-_.')[:80]


def call_key(ev):
    """which tool call an ask is about: its tool_use_id, else the tool name + a hash of its input (the PermissionRequest and the
    PostToolUse of the same call give the same key). Only that call's PostToolUse clears the ask, so another tool finishing in the
    same session (a background helper, a parallel read) does not take away an alert that still waits."""
    import hashlib
    tool = str(ev.get('tool_name') or '')
    if not tool: return ''
    try: inp = json.dumps(ev.get('tool_input'), sort_keys=True, default=str)
    except Exception: inp = ''
    return tool + ':' + hashlib.sha1(inp.encode('utf-8', 'replace')).hexdigest()[:16]


def what(ev):
    name = ev.get('hook_event_name') or ''
    tool = str(ev.get('tool_name') or '')
    if name == 'PreToolUse' and tool == 'AskUserQuestion': return 'Claude has a question for you'
    if name == 'PreToolUse' and tool == 'ExitPlanMode': return 'Claude has a plan for you to approve'
    if name == 'Notification':
        t = ev.get('notification_type') or ''
        if t == 'elicitation_dialog': return 'Claude needs an answer from you'
        if t and t != 'permission_prompt': return None                 # idle_prompt, auth_success...: not a click he must make
        if not tool: return 'Claude needs your permission'
    if tool.startswith('mcp__'):
        part = tool.split('__')
        return 'Claude wants to use the %s tool' % (part[1] if len(part) > 1 else 'MCP').replace('_', ' ')[:40]
    if tool: return 'Claude wants to %s' % TOOLS.get(tool, 'use ' + safe(tool))
    return 'Claude needs your permission'


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else ''
    if mode in ('add', 'remove'):
        a = sys.argv[2:]; opt = {a[i].lstrip('-'): a[i + 1] for i in range(0, len(a) - 1, 2) if a[i].startswith('--')}
        body = {'action': 'add' if mode == 'add' else 'clear', 'src': opt.get('src', 'Local-Brain'), 'key': opt.get('key', ''),
                'title': opt.get('title', ''), 'where': opt.get('where', '')}
        sys.exit(0 if post(body) else 1)
    try: ev = json.loads(sys.stdin.read() or '{}')
    except Exception: ev = {}
    sid = safe(ev.get('session_id')) or 'unknown'
    mark = os.path.join(MARK, sid)
    if mode == 'clear':
        if not os.path.exists(mark): return
        if (ev.get('hook_event_name') or '') in ('PostToolUse', 'PostToolUseFailure'):
            try: want = json.load(open(mark, encoding='utf-8')).get('k') or ''
            except Exception: want = ''
            if want and want != call_key(ev): return          # another call finished: the ask still waits
        if post({'action': 'clear', 'src': 'Claude', 'key': sid}):   # the marker goes only once the hub has it, so a failed
            try: os.remove(mark)                                      # clear (hub restarting) is tried again by the next hook
            except OSError: pass
        return
    if mode != 'ask': return
    title = what(ev)
    if not title: return
    cwd = str(ev.get('cwd') or '')
    folder = os.path.basename(os.path.normpath(cwd)) if cwd else ''
    pc = os.environ.get('COMPUTERNAME') or socket.gethostname()
    where = 'Claude on %s%s' % (pc, (', folder ' + folder) if folder else '')
    k = call_key(ev)
    try:
        os.makedirs(MARK, exist_ok=True)
        if k or not os.path.exists(mark):                 # a later Notification for the same prompt keeps the call's key
            with open(mark, 'w', encoding='utf-8') as f: json.dump({'k': k}, f)
    except OSError: pass
    post({'action': 'add', 'src': 'Claude', 'key': sid, 'session': sid, 'title': title, 'where': where[:120]})


if __name__ == '__main__':
    try: main()
    except SystemExit: raise
    except Exception: pass
