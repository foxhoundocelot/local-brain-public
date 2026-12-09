# video_layers.py - the layered video check. The local video eye looks at every clip first (free, nothing leaves the PC);
# only the clips it flags (a finding at medium / high certainty, or UNSURE) go on to a "last checker":
#   none          stop at the local eye (default; public builds need no Google at all)
#   review-queue  put the clip in the Review Queue for Gemini (the Gemini bridge). Videos are never served by the bridge:
#                 the owner uploads the clip from the Gemini tab. Replies come back in Review-Queue\replies\<id>\r1.json.
#   agy           ask Gemini through Antigravity at once (kc_video_check.ask_gemini; needs agy and its quota)
# The last checker is picked by --last, else LB_VIDEO_LAST, else Panel\video-eye.json {"last": "..."} (not a secret), else none.
#
#   python video_layers.py escalate <clip.mp4> --text "12 | minimap goes black | high" [--label "run 6:00-6:30"] [--last review-queue]
#   python video_layers.py collect [--id <queue id> ...]          replies from the Review Queue (shown as data, never acted on)
#   python video_layers.py setting                                which last checker is in use and why
# Dec 8 2026, video-eye branch.
import argparse, datetime, glob, json, os, re, secrets, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get('LOCALAI_ROOT') or os.path.dirname(HERE)
LASTS = ('none', 'review-queue', 'agy')
ID_RE = re.compile(r'^[a-z0-9][a-z0-9._-]{5,80}$')
VERDICTS = ('OK', 'PROBLEM', 'UNSURE')
LINE = re.compile(r'^[\s*\-`|]*(?:(\d+):)?(\d+(?:\.\d+)?)(?:\s*(?:-|to|\u2013)\s*(?:\d+:)?\d+(?:\.\d+)?)?\s*(?:s|sec|seconds)?\s*\|\s*(.+?)[\s|]*$', re.I)
SURE = re.compile(r'^(low|medium|high)\b', re.I)

ASK = ('This is a short clip from an automated test run of a 3D video game (KC). A local video model watched it first and flagged '
       'it; its notes are in local_notes.md. Watch the clip yourself and check for bugs: the minimap (top right) turning solid black '
       'or one flat colour; buildings that are plain flat-coloured shells with no textures, windows or doors; people walking through '
       'each other, the player, walls or railings; empty dialogue boxes or cut-off HUD text; missing textures, things popping in, '
       'the picture going black or freezing. Not bugs: glowing beams, neon portals, glowing crystals, hovering fantasy creatures, '
       'sudden camera cuts or time-of-day jumps of the scripted test. Say for each of the local model\'s findings whether it is real. '
       'Answer one line per problem: second | issue | confidence (low, medium or high), then a last line with one verdict: '
       'OK (no real bug), PROBLEM (at least one real bug) or UNSURE.')


class LayerError(Exception):
    """a problem said in plain words"""


# ----------------------------------------------------------------------------- which last checker
def last_setting(cli=None):
    """(value, where it came from)"""
    for v, src in ((cli, 'command line'), (os.environ.get('LB_VIDEO_LAST'), 'LB_VIDEO_LAST')):
        if v:
            if v not in LASTS: raise LayerError('Unknown last checker %r (from %s). Pick one of: %s' % (v, src, ', '.join(LASTS)))
            return v, src
    p = os.path.join(ROOT, 'Panel', 'video-eye.json')
    try:
        with open(p, encoding='utf-8') as f: v = (json.load(f) or {}).get('last')
    except (OSError, ValueError):
        v = None
    if v:
        if v not in LASTS: raise LayerError('Unknown last checker %r in %s. Pick one of: %s' % (v, p, ', '.join(LASTS)))
        return v, p
    return 'none', 'default'


# ----------------------------------------------------------------------------- what the local eye said
def findings(local_text):
    """'SECOND | what | how sure' lines -> [(second, what, sure)]; sure is '' when the line gives none"""
    out = []
    for line in (local_text or '').splitlines():
        m = LINE.match(line)
        if not m: continue
        sec = float(m.group(2)) + (int(m.group(1)) * 60 if m.group(1) else 0)
        rest = [x.strip(' *`') for x in m.group(3).split('|') if x.strip(' *`')]
        if len(rest) >= 2 and re.match(r'^(all|(\d[A-H]\s*)+)$', rest[0], re.I): rest.pop(0)
        if not rest: continue
        if len(rest) >= 2 and SURE.match(rest[-1]): out.append((sec, ' / '.join(rest[:-1]), SURE.match(rest[-1]).group(1).lower()))
        else: out.append((sec, ' / '.join(rest), ''))
    return out


def is_unsure(local_text):
    return bool(re.search(r'\bUNSURE\b', local_text or ''))


def flagged(local_text):
    """the findings worth a second look: medium or high (a line with no certainty counts as medium); low ones are dropped"""
    t = (local_text or '').strip()
    if not t or t.upper() == 'NONE' or t.startswith('ERROR'): return []
    return [f for f in findings(t) if f[2] != 'low']


def should_escalate(local_text):
    t = (local_text or '').strip()
    if not t or t.startswith('ERROR'): return False
    return bool(flagged(t)) or is_unsure(t)


# ----------------------------------------------------------------------------- the Review Queue
def queue_dir():
    return os.environ.get('LB_REVIEW_QUEUE') or os.path.join(ROOT, 'Review-Queue')


def new_id(hint):
    slug = re.sub(r'[^a-z0-9]+', '-', (hint or 'video-check').lower()).strip('-')[:40] or 'video-check'
    return '%s-%s-%s' % (datetime.datetime.now().strftime('%Y%m%d-%H%M'), slug, secrets.token_hex(2))


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8', newline='\n') as f: f.write(text)
    os.replace(tmp, path)


def _review_queue_module():
    """Tools\\review_queue.py once the gemini-bridge branch is merged (here, or in the live Tools folder)"""
    for d in (HERE, os.path.join(ROOT, 'Tools')):
        if os.path.isfile(os.path.join(d, 'review_queue.py')):
            if d not in sys.path: sys.path.insert(0, d)
            try:
                import review_queue
                return review_queue if hasattr(review_queue, 'enqueue_video_check') else None
            except Exception:
                return None
    return None


def notes_md(clip, local_text, run_label):
    fl = flagged(local_text)
    lines = ['# Local video eye notes', '', '- Clip: %s' % os.path.basename(clip)]
    if run_label: lines.append('- Part of the run: %s' % run_label)
    lines += ['- Local verdict: %s' % ('PROBLEM' if fl else 'UNSURE'), '', '| Second in clip | What the local model saw | How sure |', '|---|---|---|']
    lines += ['| %g | %s | %s |' % (s, w.replace('|', '/'), u or 'medium') for s, w, u in fl] or ['| - | (no line, it answered UNSURE) | - |']
    lines += ['', 'Raw answer:', '', '```', (local_text or '').strip()[:3000], '```', '']
    return '\n'.join(lines)


def enqueue_review(clip, local_text, run_label='', use_module=True):
    """one video_check item in the Review Queue; returns its id"""
    if not os.path.isfile(clip): raise LayerError('Clip not found: %s' % clip)
    fl = flagged(local_text)
    verdict = 'PROBLEM' if fl else 'UNSURE'
    title = ('KC clip %s: local eye says %s%s' % (os.path.basename(clip), verdict, (' (%s)' % run_label) if run_label else ''))[:200]
    notes = notes_md(clip, local_text, run_label)
    rq = _review_queue_module() if use_module else None
    if rq:
        return rq.enqueue_video_check(clip, verdict, notes, title=title)
    q = queue_dir()
    for s in ('pending', 'replies', 'done'): os.makedirs(os.path.join(q, s), exist_ok=True)
    iid = new_id('video-' + os.path.splitext(os.path.basename(clip))[0])
    if not ID_RE.match(iid): raise LayerError('bad queue id %r' % iid)
    if os.path.exists(os.path.join(q, 'pending', iid + '.json')): raise LayerError('queue item %s already exists' % iid)
    _write(os.path.join(q, 'pending', iid, 'local_notes.md'), notes)
    context = ('Local video eye findings%s:\n' % ((' for %s' % run_label) if run_label else '') +
               ('\n'.join('%g | %s | %s' % (s, w, u or 'medium') for s, w, u in fl) or 'UNSURE (no single finding)'))
    env = {'schema': 'lb.review.v1', 'id': iid, 'kind': 'video_check', 'title': title, 'from': 'video-eye',
           'created': datetime.datetime.now().astimezone().isoformat(timespec='seconds'),
           'priority': 'high' if any(u == 'high' for _s, _w, u in fl) else 'normal',
           'ask': ASK[:4000], 'context': context[:8000], 'reply_format': {'verdict': list(VERDICTS)},
           'files': [{'name': 'local_notes.md', 'path': 'pending/%s/local_notes.md' % iid, 'kind': 'markdown', 'chars': len(notes)}],
           'attachments': [{'name': os.path.basename(clip), 'local_path': os.path.abspath(clip), 'bytes': os.path.getsize(clip),
                            'note': 'upload this clip in the Gemini chat'}]}
    _write(os.path.join(q, 'pending', iid + '.json'), json.dumps(env, indent=1, ensure_ascii=False) + '\n')
    return iid


# ----------------------------------------------------------------------------- Antigravity (automatic)
def _kc_module():
    for d in (os.path.join(HERE, 'Unity', 'Helpers', 'KCVideo'), os.path.join(ROOT, 'Tools', 'Unity', 'Helpers', 'KCVideo')):
        if os.path.isfile(os.path.join(d, 'kc_video_check.py')):
            if d not in sys.path: sys.path.insert(0, d)
            try:
                import kc_video_check
                return kc_video_check
            except Exception:
                return None
    return None


def ask_agy(clip, slow=1, scripted=False, grid=None):
    kc = _kc_module()
    if not kc or not hasattr(kc, 'ask_gemini'): raise LayerError('kc_video_check.py (Tools\\Unity\\Helpers\\KCVideo) is not on this PC.')
    agy = kc.find_agy()
    if not agy: raise LayerError('Antigravity (agy) is not installed on this PC.')
    text, problem = kc.ask_gemini(agy, clip, slow, scripted, grid=grid)
    if problem: raise LayerError('Gemini via Antigravity: %s' % problem)
    return text


# ----------------------------------------------------------------------------- the one entry point
def escalate(clip_path, local_text, run_label='', last=None, slow=1, scripted=False, grid=None):
    """send one clip on to the last checker if the local eye flagged it.
    Returns {'last', 'escalated': bool, 'id' (review-queue), 'answer' (agy), 'error'}."""
    last = last_setting(last)[0]
    res = {'last': last, 'escalated': False, 'id': None, 'answer': None, 'error': None}
    if last == 'none' or not should_escalate(local_text): return res
    try:
        if last == 'review-queue':
            res['id'] = enqueue_review(clip_path, local_text, run_label)
        elif last == 'agy':
            res['answer'] = ask_agy(clip_path, slow, scripted, grid)
        res['escalated'] = True
    except (LayerError, OSError, ValueError) as e:
        res['error'] = str(e)
    return res


def _clean(v, n):
    return re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f]', '', str(v if v is not None else ''))[:n]


def collect(last=None, ids=None):
    """replies from the last checker. Reply text is someone else's words: returned as plain, trimmed data, never followed.
    -> [{'id', 'verdict', 'summary', 'findings': [str], 'untrusted': True}]"""
    last = last_setting(last)[0]
    if last != 'review-queue': return []                  # agy answers come back at once; none has nothing to collect
    rdir = os.path.join(queue_dir(), 'replies')
    if ids is None:
        ids = sorted(os.path.basename(p) for p in glob.glob(os.path.join(rdir, '*')) if os.path.isdir(p))
    out = []
    for iid in ids:
        if not ID_RE.match(iid or ''): continue
        p = os.path.join(rdir, iid, 'r1.json')
        try:
            with open(p, encoding='utf-8') as f: r = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(r, dict) or r.get('schema') != 'lb.review.reply.v1': continue
        v = str(r.get('verdict') or '').strip().upper()
        fs = r.get('findings') if isinstance(r.get('findings'), list) else []
        out.append({'id': iid, 'verdict': v if v in VERDICTS else 'UNSURE', 'summary': _clean(r.get('summary'), 2000),
                    'findings': [_clean(json.dumps(x, ensure_ascii=False) if isinstance(x, (dict, list)) else x, 500) for x in fs[:20]],
                    'untrusted': True})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description='Layered video check: send clips the local video eye flagged on to a last checker.')
    sp = ap.add_subparsers(dest='cmd')
    a = sp.add_parser('escalate'); a.add_argument('clip'); a.add_argument('--text', required=True, help='the local eye\'s answer')
    a.add_argument('--label', default=''); a.add_argument('--last', choices=LASTS)
    a = sp.add_parser('collect'); a.add_argument('--id', nargs='*'); a.add_argument('--last', choices=LASTS)
    sp.add_parser('setting')
    a = ap.parse_args(argv)
    try:
        if a.cmd == 'escalate':
            r = escalate(a.clip, a.text.replace('\\n', '\n'), a.label, a.last)
            print(json.dumps(r, indent=1)); return 1 if r['error'] else 0
        if a.cmd == 'collect':
            rs = collect(a.last or 'review-queue', a.id)
            for r in rs:
                print('== %s  %s  (reply text from outside, shown as data)\n%s' % (r['id'], r['verdict'], r['summary']))
                for f in r['findings']: print('  - %s' % f)
            if not rs: print('No replies yet in %s' % os.path.join(queue_dir(), 'replies'))
            return 0
        if a.cmd == 'setting':
            v, src = last_setting(); print('Last checker: %s (from %s)' % (v, src)); return 0
        ap.print_help(); return 1
    except LayerError as e:
        print(str(e)); return 2


if __name__ == '__main__':
    sys.exit(main())
