# ask_brain.py - "ask the brain first" (Nov 24, code chat; Owner's idea): an AI working for Owner asks the cluster about a past
# project instead of reading whole chats, logs or notes itself. Local-Brain's libraries are searched (word + meaning search), the local
# chat AI (Qwen3-30B on the M40, free) reads only the best passages and answers in a few lines with the files it used.
#   python C:\LocalAI\Tools\ask_brain.py "what card stats did we settle on for Clippie?"
#   python C:\LocalAI\Tools\ask_brain.py --lib Gemini-History --lib Claude-History "..."     (default: all the history/notes libraries)
#   (a question that names a project, e.g. Robot or KC, also gets that project's page from Library\Projects first)
#   python C:\LocalAI\Tools\ask_brain.py --raw "..."      just the matching passages (no AI answer)
import argparse, json, os, re, sys, time, urllib.error, urllib.request

HUB = 'http://127.0.0.1:8190'
LLM = 'http://127.0.0.1:8080/v1/chat/completions'
DEFAULT_LIBS = ['Archive', 'Gemini-History', 'Claude-History', 'Claude-Chats', 'Project-Notes']
LIBRARY = r'C:\LocalAI\Library'   # Dec 1: Claude-Chats only exists after Tools\Import-Claude-Chats.bat has run; skip missing ones


def owner_name(t):
    """Dec 4: old owner names (site.json owner.old_nicks) -> the current one (owner.name), as the panel's search does"""
    import re
    try: o = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'Panel', 'site.json'), encoding='utf-8-sig')).get('owner') or {}
    except (OSError, ValueError): return t
    new = o.get('name') or ''; m = {}
    for x in (o.get('old_nicks') or []):
        if isinstance(x, str) and x.strip() and new and x != new: m.update({x: new, x.lower(): new.lower(), x.upper(): new.upper()})
    if not m: return t
    return re.sub(r'\b(%s)\b' % '|'.join(sorted(map(re.escape, m), key=len, reverse=True)), lambda g: m[g.group(1)], t)


def post(url, body, timeout):
    req = urllib.request.Request(url, json.dumps(body).encode('utf-8'), {'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=timeout) as r: return json.loads(r.read().decode('utf-8'))


def search(libs, q, budget):
    hits = []
    for lib in libs:
        if os.path.isdir(LIBRARY) and not os.path.isdir(os.path.join(LIBRARY, lib)):
            print('(library %s not made yet - skipped)' % lib, file=sys.stderr); continue
        try: d = post(HUB + '/api/library', {'action': 'search', 'name': lib, 'q': q}, 60)
        except urllib.error.HTTPError as e:      # the hub says why in its JSON body (e.g. "No library called ...")
            try: why = json.loads(e.read().decode('utf-8')).get('error') or e
            except Exception: why = e
            print('(library %s skipped: %s)' % (lib, why), file=sys.stderr); continue
        except Exception as e: print('(library %s: %s)' % (lib, e), file=sys.stderr); continue
        for h in d.get('hits') or []: h['lib'] = lib; hits.append(h)
    hits.sort(key=lambda h: -float(h.get('score') or 0))
    out, used = [], 0
    for h in hits:
        t = str(h.get('text') or '')
        if used + len(t) > budget: continue
        out.append(h); used += len(t)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('question'); ap.add_argument('--lib', action='append'); ap.add_argument('--raw', action='store_true')
    ap.add_argument('--where', action='store_true', help='"where were we on <project>": that project\'s files from the docs '
                    'lookup table, cheapest useful first (newest hand-off first, with ~tokens), no AI needed')
    ap.add_argument('--budget', type=int, default=12000, help='characters of passages given to the local AI')
    a = ap.parse_args()
    if hasattr(sys.stdout, 'reconfigure'): sys.stdout.reconfigure(encoding='utf-8', errors='replace')   # --raw piped crashed on cp1252
    if a.where:                      # instant and free: Tools\docs_index.py reads the file list, no hub or local AI
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import docs_index
        print(owner_name(docs_index.where(a.question))); return
    t0 = time.time()
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import project_lookup            # Nov 25: a question that names a project gets that project's page first (plan step 4)
    page, projs = ('', []) if a.lib else project_lookup.context(a.question, min(6000, a.budget // 2))
    hits = search(a.lib or DEFAULT_LIBS, a.question, a.budget - len(page))
    if page: hits.insert(0, {'lib': 'Projects', 'file': ' + '.join(p + '.md' for p in projs), 'text': page, 'part': 0, 'score': 99})
    if not hits: print('Nothing in the libraries matches that.'); return
    if a.raw:
        for h in hits: print('--- %s / %s (part %s, score %s)\n%s\n' % (h['lib'], h['file'], h.get('part'), h.get('score'), h['text']))
        return
    ctx = '\n\n'.join('[%d] %s / %s\n%s' % (i + 1, h['lib'], h['file'], h['text']) for i, h in enumerate(hits))
    msgs = [{'role': 'system', 'content': 'You answer questions about Owner\'s past projects using ONLY the numbered passages from his old chats and notes. '
                                          'Be short: at most 8 lines, facts, names, numbers and decisions. After each fact put the passage number in brackets. '
                                          'If the passages do not answer it, say exactly what is missing. Never invent.'},
            {'role': 'user', 'content': 'Passages:\n\n%s\n\nQuestion: %s' % (ctx, a.question)}]
    try:
        # Dec 1: Qwen3.6 thinks first by default and spent all 500 tokens on it (blank answer): thinking off for this call
        r = post(LLM, {'messages': msgs, 'max_tokens': 800, 'temperature': 0.2,
                       'chat_template_kwargs': {'enable_thinking': False}}, 300)
        ans = re.sub(r'(?s)^.*?</think>', '', str(r['choices'][0]['message'].get('content') or '')).strip()
        if not ans: raise ValueError('blank answer')
    except Exception as e:
        print('The local chat AI did not answer (%s) - the passages instead:\n' % e)
        for h in hits: print('--- %s / %s\n%s\n' % (h['lib'], h['file'], h['text'][:1500]))
        return
    print(ans)
    print('\nSources: ' + '; '.join('[%d] %s / %s' % (i + 1, h['lib'], h['file']) for i, h in enumerate(hits)))
    print('(%d passages, %.0f s, local AI)' % (len(hits), time.time() - t0))


if __name__ == '__main__':
    main()
