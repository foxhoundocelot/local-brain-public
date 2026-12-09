# review_queue.py - the hub side of the Review Queue (Dec 8). Puts things in the queue for an outside reviewer
# (Gemini Web through Tools\gemini_bridge, or any other checker later) and reads their answers back.
# Plain Python 3, stdlib only. The bridge reads pending\ and writes replies\; this file is the only thing that
# writes pending\ and moves answered items to done\.
#
#   python review_queue.py add-staged <folder> [--title "..."]   a code review from a Staged\<feature> folder (.md brief + .patch/.diff)
#   python review_queue.py ask "question" [--file path ...]     a plain question, with optional text files
#   python review_queue.py list [pending|answered|done|all]
#   python review_queue.py show <id>                            the item and every reply
#   python review_queue.py archive <id>                         move an answered item to done\
#
# Layout (contract in Tools\gemini_bridge\README.md and the bridge spec):
#   Review-Queue\pending\<id>.json  +  pending\<id>\<files>     replies\<id>\rN.json (+ rN.patch)     done\
import argparse, datetime, json, os, re, secrets, shutil, sys

ROOT = os.environ.get('LOCALAI_ROOT', r'C:\LocalAI')
KINDS = ('code_review', 'video_check', 'plan_review', 'log_triage', 'question')
ID_RE = re.compile(r'^[a-z0-9][a-z0-9._-]{5,80}$')
MAX_FILE = 5 * 1024 * 1024          # the bridge refuses bigger files
TEXT_EXT = ('.md', '.txt', '.patch', '.diff', '.log', '.json', '.jsonl', '.py', '.ps1', '.bat', '.js', '.css', '.html', '.cs')


def qdir(root=None):
    return os.environ.get('LB_REVIEW_QUEUE') or os.path.join(root or ROOT, 'Review-Queue')


def _dirs(q):
    for s in ('pending', 'replies', 'done'): os.makedirs(os.path.join(q, s), exist_ok=True)


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8', newline='\n') as f: f.write(text)
    os.replace(tmp, path)


def _kind_of(name):
    n = name.lower()
    if n.endswith(('.patch', '.diff')): return 'diff'
    if n.endswith(('.log', '.jsonl')): return 'log'
    if n.endswith('.md'): return 'markdown'
    if n.endswith('.json'): return 'json'
    return 'text'


def new_id(kind, hint=''):
    slug = re.sub(r'[^a-z0-9]+', '-', (hint or kind).lower()).strip('-')[:40] or kind
    return '%s-%s-%s' % (datetime.datetime.now().strftime('%Y%m%d-%H%M'), slug, secrets.token_hex(2))


def enqueue(kind, title, ask, context='', files=None, attachments=None, from_='owner', priority='normal',
            reply_format=None, item_id=None, root=None):
    """Adds one item. files = {name: text} or [(name, path_to_text_file)]. attachments = [path, ...] (listed, never served).
    Returns the item id."""
    if kind not in KINDS: raise ValueError('kind must be one of %s' % ', '.join(KINDS))
    q = qdir(root); _dirs(q)
    iid = item_id or new_id(kind, title)
    if not ID_RE.match(iid): raise ValueError('bad id %r' % iid)
    if os.path.exists(os.path.join(q, 'pending', iid + '.json')): raise ValueError('item %s already exists' % iid)
    flist = []
    pairs = list(files.items()) if isinstance(files, dict) else list(files or [])
    for name, src in pairs:
        name = re.sub(r'[^A-Za-z0-9._-]+', '_', os.path.basename(str(name)))[:80] or 'file.txt'
        if isinstance(files, dict): text = str(src)
        else:
            if os.path.getsize(src) > MAX_FILE: raise ValueError('%s is over 5 MB; split it first' % src)
            with open(src, encoding='utf-8', errors='replace') as f: text = f.read()
        if len(text.encode('utf-8')) > MAX_FILE: raise ValueError('%s is over 5 MB; split it first' % name)
        _write(os.path.join(q, 'pending', iid, name), text)
        flist.append({'name': name, 'path': 'pending/%s/%s' % (iid, name), 'kind': _kind_of(name), 'chars': len(text)})
    att = []
    for p in attachments or []:
        try: size = os.path.getsize(p)
        except OSError: size = None
        att.append({'name': os.path.basename(p), 'local_path': os.path.abspath(p), 'bytes': size,
                    'note': 'binary, not served; ask the owner to upload it to this chat if you need to see it'})
    env = {'schema': 'lb.review.v1', 'id': iid, 'kind': kind, 'title': str(title)[:200], 'from': from_,
           'created': datetime.datetime.now().astimezone().isoformat(timespec='seconds'), 'priority': priority,
           'ask': str(ask)[:4000], 'context': str(context or '')[:8000], 'files': flist, 'attachments': att}
    if reply_format: env['reply_format'] = reply_format
    _write(os.path.join(q, 'pending', iid + '.json'), json.dumps(env, indent=1, ensure_ascii=False) + '\n')
    return iid


def enqueue_video_check(clip, local_verdict, notes, title='', extra_text=None, root=None):
    """For video-eye: a clip the local model called PROBLEM or UNSURE goes to the outside checker."""
    files = {'local_notes.txt': notes}
    if extra_text: files.update(extra_text)
    return enqueue('video_check', title or 'Check clip %s (local: %s)' % (os.path.basename(clip), local_verdict),
                   'The local video model marked this clip %s. Read its notes. Say OK or PROBLEM per issue and what to look at. '
                   'If you need to see the clip, ask the owner to upload it.' % local_verdict,
                   context='Local verdict: %s' % local_verdict, files=files, attachments=[clip], from_='video-eye',
                   reply_format={'verdict': ['OK', 'PROBLEM', 'UNSURE']}, root=root)


def add_staged(folder, title='', root=None):
    """A code review from a Staged\\<feature> folder: every .md at its top level (brief, notes) and every .patch/.diff in it."""
    folder = os.path.abspath(folder)
    if not os.path.isdir(folder): raise ValueError('not a folder: %s' % folder)
    picks = []
    for dirpath, dirs, names in os.walk(folder):
        dirs[:] = [d for d in dirs if d.lower() not in ('files', '.git', '__pycache__', 'context', 'modified', 'screens')]
        for n in sorted(names):
            p = os.path.join(dirpath, n); low = n.lower()
            top = dirpath == folder
            if low.endswith(('.patch', '.diff')) or (top and low.endswith('.md')):
                picks.append((n if top else os.path.relpath(p, folder).replace(os.sep, '_'), p))
    if not picks: raise ValueError('no .md brief or .patch/.diff found in %s' % folder)
    brief = next((n for n, _ in picks if 'brief' in n.lower()), None)
    feat = os.path.basename(folder)
    ask = ('Review the staged branch "%s" before it is merged. %sRead the diff(s) page by page. '
           'Give GO or NO-GO, blockers first, then should-fix and nits, each with file and line. '
           'A patch draft is welcome but nothing applies it automatically.' % (feat, ('Start with %s. ' % brief) if brief else ''))
    return enqueue('code_review', title or 'Review staged branch: %s' % feat, ask, files=picks, from_='staged-review',
                   reply_format={'verdict': ['GO', 'NO-GO', 'NEEDS-INFO']}, root=root)


def replies(iid, root=None):
    d = os.path.join(qdir(root), 'replies', iid); out = []
    if os.path.isdir(d):
        for n in sorted(os.listdir(d), key=lambda n: int(re.sub(r'\D', '', n) or 0)):
            if re.match(r'^r\d+\.json$', n):
                with open(os.path.join(d, n), encoding='utf-8') as f: out.append(json.load(f))
    return out


def list_items(status='pending', root=None):
    q = qdir(root); rows = []
    for bucket in ('pending', 'done'):
        if status not in ('all', bucket) and not (bucket == 'pending' and status == 'answered'): continue
        d = os.path.join(q, bucket)
        for n in sorted(os.listdir(d)) if os.path.isdir(d) else []:
            if not n.endswith('.json'): continue
            try:
                with open(os.path.join(d, n), encoding='utf-8') as f: e = json.load(f)
            except (OSError, ValueError): continue
            r = len(replies(e.get('id', n[:-5]), root))
            if bucket == 'pending' and status == 'pending' and r: continue
            if status == 'answered' and not r: continue
            rows.append({'id': e.get('id'), 'kind': e.get('kind'), 'title': e.get('title'), 'bucket': bucket, 'replies': r, 'created': e.get('created')})
    return sorted(rows, key=lambda x: x.get('created') or '', reverse=True)


def archive(iid, root=None):
    if not ID_RE.match(iid or ''): raise ValueError('bad id')
    q = qdir(root); src = os.path.join(q, 'pending', iid + '.json')
    if not os.path.isfile(src): raise ValueError('no pending item %s' % iid)
    os.replace(src, os.path.join(q, 'done', iid + '.json'))
    if os.path.isdir(os.path.join(q, 'pending', iid)): shutil.move(os.path.join(q, 'pending', iid), os.path.join(q, 'done', iid))
    return True


def _show(iid):
    q = qdir()
    for b in ('pending', 'done'):
        p = os.path.join(q, b, iid + '.json')
        if os.path.isfile(p):
            with open(p, encoding='utf-8') as f: e = json.load(f)
            print('%s  [%s, %s]\n%s\n' % (e.get('title'), e.get('kind'), b, e.get('ask')))
            break
    else: print('No item %s.' % iid); return 1
    rs = replies(iid)
    if not rs: print('No reply yet.')
    for r in rs:     # the reviewer wrote this text: show it, never run it
        print('--- reply %s (%s, %s): %s\n%s' % (r.get('rev'), r.get('by'), r.get('at'), r.get('verdict'), r.get('summary')))
        for x in r.get('findings') or []:
            print('  [%s] %s%s %s' % (x.get('severity'), x.get('file') or '', (':%s' % x['line']) if x.get('line') else '', x.get('text')))
        if r.get('body_markdown'): print('\n' + r['body_markdown'])
        if r.get('patch_file'): print('\nPatch draft (not applied): %s' % os.path.join(q, 'replies', iid, r['patch_file']))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description='Local-Brain review queue')
    sp = ap.add_subparsers(dest='cmd', required=True)
    a = sp.add_parser('add-staged'); a.add_argument('folder'); a.add_argument('--title', default='')
    a = sp.add_parser('ask'); a.add_argument('question'); a.add_argument('--file', action='append', default=[]); a.add_argument('--title', default='')
    a = sp.add_parser('list'); a.add_argument('status', nargs='?', default='all', choices=['pending', 'answered', 'done', 'all'])
    a = sp.add_parser('show'); a.add_argument('id')
    a = sp.add_parser('archive'); a.add_argument('id')
    o = ap.parse_args(argv)
    try:
        if o.cmd == 'add-staged': print('Queued %s for review.' % add_staged(o.folder, o.title))
        elif o.cmd == 'ask':
            print('Queued %s.' % enqueue('question', o.title or o.question[:80], o.question, files=[(os.path.basename(f), f) for f in o.file]))
        elif o.cmd == 'list':
            rows = list_items(o.status)
            for r in rows: print('%-48s %-11s %-8s replies %d  %s' % (r['id'], r['kind'], r['bucket'], r['replies'], r['title']))
            if not rows: print('Nothing here.')
        elif o.cmd == 'show': return _show(o.id)
        elif o.cmd == 'archive': archive(o.id); print('Moved %s to done.' % o.id)
    except (ValueError, OSError) as e:
        print('Problem: %s' % e); return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
