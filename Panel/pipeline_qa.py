# pipeline_qa.py - shared checks for any pipeline where a model writes something, a checker or reviewer judges it, and a fail
# goes back for another try (Dec 8; first written for the voxel plans loop on Dec 4, now shared). Plain functions, no panel
# state, so a part, a plugin or a test can use it the same way:
#   import pipeline_qa as PQ        (Panel is on the import path in Local-Brain; elsewhere load it by file)
#   PQ.qa_lines(text)               -> the QA head line and its [FAIL] / [WARN] findings from a checker's printout
#   PQ.feedback(fails, fallback, lead) -> one plain sentence for the writer: what failed, else the end of the printout
#   PQ.note_problem(obj, field)     -> a required one-line note is missing (text to send back), or None
#   PQ.extract(text, want)          -> (object, None) or (None, why): the JSON object in a model's answer; the first object that
#                                      has the field `want` wins over fragments inside it; an answer cut off mid-JSON says so
#   PQ.cut_off(text)                -> True when the answer stops inside an unclosed JSON object (ran out of tokens)
#   PQ.rounds(cfg, key, default)    -> the retry cap from a settings dict, kept between 1 and 20
#   PQ.retry_note(why, label)       -> the line to send back after a cut-off or unreadable answer
import json, re

QA_LINE = re.compile(r'\s*(QA |\[?(FAIL|WARN)\]?\b)')
FAIL_PREFIX = re.compile(r'^\[?FAIL\]?\s*')


def qa_lines(text):
    """the QA lines of a checker's printout: the head ("QA name (kind): FAIL ...") and its findings, printed as "  [FAIL] ..." /
    "  [WARN] ..." (the brackets were missed before Dec 4, so a fail went back to the writer blank)"""
    return [l.strip() for l in (text or '').splitlines() if QA_LINE.match(l)]


def failed(lines):
    """the failed findings out of qa_lines(), without their [FAIL] mark"""
    return [FAIL_PREFIX.sub('', q) for q in lines or [] if re.match(r'\[?FAIL\]?\s', q)]


def feedback(fails, fallback='', lead='It failed the check: ', limit=900):
    """one plain sentence for the writer: the failed findings, else the end of the printout, else 'no reason was printed'"""
    why = '; '.join(str(f) for f in fails or [] if str(f).strip()) or (fallback or '').strip()[-400:] or 'no reason was printed'
    return (lead + why)[:limit]


def note_problem(obj, field='note', what='plan'):
    """a short note is required (what is not as asked, or "all as asked"): None when it is there, else what to send back"""
    n = obj.get(field) if isinstance(obj, dict) else None
    if isinstance(n, str) and n.strip(): return None
    return 'The %s has no "%s": add one short line saying what is not as asked and why, or "all as asked".' % (what, field)


def _strip_thinking(text):
    t = re.sub(r'<think>.*?</think>', '', text or '', flags=re.S)
    if '<think>' in t: t = t[:t.index('<think>')]              # thinking that never closed: nothing after it is an answer
    return t


def _scan(t):
    """every top-level-or-nested {...} start in order: yields (start, end or -1 when it never closes)"""
    i = t.find('{')
    while i >= 0:
        depth, ins, esc, end = 0, False, False, -1
        for j in range(i, len(t)):
            c = t[j]
            if ins:
                if esc: esc = False
                elif c == '\\': esc = True
                elif c == '"': ins = False
            elif c == '"': ins = True
            elif c == '{': depth += 1
            elif c == '}':
                depth -= 1
                if depth == 0: end = j; break
        yield i, end
        i = t.find('{', i + 1) if end < 0 else t.find('{', end + 1)


def extract(text, want=None, label=None):
    """the JSON object in a model's answer (wrapped in words or code fences) -> (obj, None) or (None, why).
    The first object with the field `want` wins (a fragment inside it, like a plan's "base", no longer does); braces in prose
    do not end the search; an unclosed <think> is dropped; an answer cut off mid-JSON is said to be cut off."""
    label = label or want or 'JSON'
    t = _strip_thinking(text)
    found, cut, bad = [], False, None
    for i, end in _scan(t):
        if end < 0: cut = True; continue                       # unclosed: look inside it too, but remember
        try:
            o = json.loads(t[i:end + 1])
            if isinstance(o, dict):
                if want is None or want in o: return o, None
                found.append(o)
        except ValueError as e:
            bad = bad or 'the JSON does not parse: %s' % e
    if cut: return None, 'the answer was cut off before the %s JSON ended: reply with the %s JSON only, no working-out before it.' % (label, label)
    if found: return found[0], None
    return None, bad or 'no JSON object found in the answer'


def cut_off(text):
    """True when the answer stops inside an unclosed JSON object (the model ran out of tokens mid-answer)"""
    return any(end < 0 for _, end in _scan(_strip_thinking(text)))


def rounds(cfg, key, default=4, lo=1, hi=20):
    """a retry cap from a settings dict (e.g. the panel's CFG), kept between lo and hi"""
    try: n = int((cfg or {}).get(key) or default)
    except (TypeError, ValueError): n = default
    return max(lo, min(hi, n))


def retry_note(why, label='JSON'):
    """the line sent back after a cut-off or unreadable answer"""
    return 'Your last answer could not be used (%s). Reply again with the %s JSON only, nothing before or after it.' % (why, label)
