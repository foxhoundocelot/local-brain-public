# ----------------------------------------------------------------------------- Block F8: writer + checker loop (BUILD-TASKS-F.md)
# One model writes the answer, a second one reads it and lists what is wrong (it does not rewrite it), the writer fixes
# those problems in its own words, and it stops when the checker is happy or after `rounds` fixes. Never more than
# rounds + 1 writer calls. The checker is a different model on another PC when one is ready (so the writer is not marking
# its own homework); with no other PC free it falls back to the same local model and says so.
# Settings: site('checker') = 'auto' (default) | 'node:<id>' | 'local' | 'gemini' (only when switched on; free tier).
CHECKER_SYS = ('You are a checker. List factual errors, steps that would not work, missing parts of what was asked, and claims of '
               '"done" that are not shown. Do not rewrite it. Do not judge whether the topic is appropriate. Reply with JSON only: '
               '{"problems": ["..."], "ok": true|false}')
CHECK_FIX = 'A checker found these problems. Fix them in your own words and give the whole corrected answer (no mention of the checker):\n'


def _who_label(spec):
    if not spec or spec in ('local', 'hub') or spec.startswith('hub:'): return _sn('⟨THEHUB⟩\'s chat AI')
    if spec.startswith('node:'):
        nid = spec.split(':')[1]
        try: return node_label(nid) or nid
        except Exception: return nid
    if spec == 'gemini': return 'Gemini (free tier)'
    return spec


def model_call(spec, msgs, max_tokens=2000, timeout=600):
    """one whole answer from a model picked by the F10 picker value. -> (text, who)"""
    spec = str(spec or '').strip()
    if spec.startswith('node:'):
        parts_ = spec.split(':', 2); nid = parts_[1]; model = parts_[2] if len(parts_) > 2 and parts_[2] not in ('', 'auto') else None
        ans, name, _nid, mdl = node_chat_once(msgs, nid or None, max_tokens=max_tokens, timeout=timeout, model=model)
        return ans, '%s on %s' % (str(mdl).split('/')[-1], name)
    if spec == 'gemini':
        may_go_online('Gemini (as the checker)')
        pr, c = hosted_with_key(('google',))
        if not pr: raise RuntimeError('Gemini has no free key saved (Chat page).')
        return chat_once(msgs, pr, c, timeout=timeout, max_tokens=max_tokens), 'Gemini (%s)' % c.get('model')
    return chat_once(msgs, None, None, timeout=timeout, max_tokens=max_tokens), _who_label('local')


def checker_pick(writer=None, want=None):
    """-> (spec, label, weaker). want: an explicit choice; else the project's, else site('checker'), else auto."""
    p = proj_cur()
    want = want or ((proj_mine(p) or {}).get('checker') if p else '') or site('checker') or 'auto'
    wnode = writer.split(':')[1] if str(writer or '').startswith('node:') else None
    if want == 'gemini' and CFG.get('online') and not site('lock'):
        try:
            if hosted_with_key(('google',))[0]: return 'gemini', 'Gemini (free tier)', False
        except Exception: pass
    if want.startswith('node:'):
        nid = want.split(':')[1]
        if any(x[0] == nid for x in chat_nodes_ready()) and nid != wnode: return want, _who_label(want), False
    if want in ('auto',) or want.startswith('node:'):
        for nid, name, role in (chat_nodes_ready() if not DEMO else []):
            if nid != wnode and not node_is_phone(nid): return 'node:%s' % nid, name, False
    if wnode: return 'local', _who_label('local'), False         # writer on a Neuron: the hub checks it
    return 'local', _who_label('local') + ' (the same model checking itself: weaker)', True


def _demo_call(role, msgs):
    if role == 'writer':
        fixed = any(m['role'] == 'user' and m['content'].startswith(CHECK_FIX) for m in msgs)
        return ('2 + 2 = 4.' if fixed else '2 + 2 = 5.'), 'demo writer'
    ans = msgs[-1]['content']
    return (json.dumps({'problems': ['2 + 2 is 4, not 5.'], 'ok': False}) if '= 5' in ans else json.dumps({'problems': [], 'ok': True})), 'demo checker'


def checked_answer(messages, writer=None, checker=None, rounds=2, say=None):
    """-> {text, rounds:[{problems, fixed}], writer, checker, weaker}"""
    say = say or (lambda m: None)
    rounds = max(0, min(4, int(rounds)))
    cspec, clabel, weaker = checker_pick(writer, checker)
    call = (lambda role, spec, m: _demo_call(role, m)) if DEMO else (lambda role, spec, m: model_call(spec, m))
    work = [dict(m) for m in messages]
    q = next((m['content'] for m in reversed(messages) if m.get('role') == 'user'), '')
    say('Writing the answer')
    text, wlabel = call('writer', writer, work)
    log = []
    for r in range(rounds + 1):
        say('Checking (%s)' % clabel)
        try:
            raw, clabel2 = call('checker', cspec, [{'role': 'system', 'content': CHECKER_SYS},
                                                    {'role': 'user', 'content': 'QUESTION:\n%s\n\nANSWER TO CHECK:\n%s' % (q[-6000:], text[-12000:])}])
            v = find_json(raw, '{')
        except Exception as e:
            if cspec != 'local' and not DEMO:                     # the checker PC went away: the hub checks instead, and says so
                say('The checker could not answer (%s); the local model checks instead' % str(e)[:80])
                cspec, clabel, weaker = 'local', _who_label('local') + ' (the same model checking itself: weaker)', True
                continue
            log.append({'problems': ['The checker gave no readable answer: %s' % str(e)[:120]], 'fixed': False}); break
        probs = [str(x)[:400] for x in (v.get('problems') or []) if str(x).strip()][:8] if isinstance(v, dict) else []
        ok = bool(v.get('ok')) if isinstance(v, dict) and 'ok' in v else not probs
        if ok or not probs:
            if log: log[-1]['fixed'] = True
            break
        log.append({'problems': probs, 'fixed': False})
        if r >= rounds: break                                    # the cap: no more writer calls
        say('Fixing %d problem%s' % (len(probs), '' if len(probs) == 1 else 's'))
        work = work + [{'role': 'assistant', 'content': text}, {'role': 'user', 'content': CHECK_FIX + '\n'.join('- ' + p for p in probs)}]
        text, wlabel = call('writer', writer, work)
    return {'text': text, 'rounds': log, 'writer': wlabel, 'checker': clabel, 'weaker': weaker}


def check_summary(r):
    n = sum(len(x['problems']) for x in r['rounds'])
    if not r['rounds']: return 'checked by %s: no problems found' % r['checker']
    fixed = sum(len(x['problems']) for x in r['rounds'] if x['fixed'])
    left = r['rounds'][-1]['problems'] if not r['rounds'][-1]['fixed'] else []
    s = 'checked by %s: %d problem%s found' % (r['checker'], n, '' if n == 1 else 's')
    if fixed: s += ', fixed'
    if left: s += '; still open after the last round: ' + ' | '.join(left[:3])
    return s


def fx_answer(h, b, msgs, out, st):
    """Handler.chat: when "Check answers" is on, the local answer goes through the writer + checker loop (no tools)."""
    p = proj_cur()
    want = b.get('check')
    if want is None and p: want = (proj_mine(p) or {}).get('check_on')
    if not want: return False
    r = checked_answer(msgs, b.get('writer'), b.get('checker'), int(b.get('check_rounds') or 2), st)
    out(r['text'])
    detail = '\n'.join('round %d: %s%s' % (i + 1, '; '.join(x['problems']), ' (fixed)' if x['fixed'] else '') for i, x in enumerate(r['rounds']))
    out('\n\n[%s]' % check_summary(r))
    if detail: out('\n[Checker notes, %s]\n%s' % ('written by ' + r['writer'], detail))
    plog('checked answer: writer %s, checker %s, %d round(s)%s' % (r['writer'], r['checker'], len(r['rounds']), (': ' + detail[:200].replace('\n', ' | ')) if detail else ''))
    return True


def _r_checker(h, q):
    spec, label, weaker = checker_pick(None, (q.get('want') or [''])[0] or None)
    return {'setting': site('checker') or 'auto', 'now': {'spec': spec, 'label': label, 'weaker': weaker},
            'nodes': [{'id': n, 'name': nm} for n, nm, r in chat_nodes_ready()]}


def _r_checker_post(h, b):
    if b.get('action') == 'set':
        v = str(b.get('checker') or 'auto')
        if not (v in ('auto', 'local', 'gemini') or re.match(r'^node:[A-Za-z0-9_.-]+$', v)): raise RuntimeError('Pick auto, local, gemini or a Neuron.')
        site_set('checker', v); return {'message': 'Checker: %s.' % v}
    if b.get('action') == 'test':                    # the "planted wrong answer" test from the plan, on demand
        r = checked_answer([{'role': 'user', 'content': b.get('q') or 'What is 2 + 2? Answer in one line.'}], b.get('writer'), b.get('checker'), 2)
        return dict(r, summary=check_summary(r))
    raise RuntimeError('Unknown action.')

ext_route('GET', '/api/f/checker', _r_checker)
ext_route('POST', '/api/f/checker', _r_checker_post)


# agents with "check: yes" use the same checker (a different PC when one is ready) instead of the hub checking itself
_agent_check_before_f8 = agent_check
def agent_check(t, steps, result):
    c = agent_load('checker')
    if not c: return _agent_check_before_f8(t, steps, result)
    spec, label, weaker = checker_pick(None)
    if spec == 'local': return _agent_check_before_f8(t, steps, result)
    did = '\n'.join('%d. %s(%s) -> %s' % (s['n'], s['tool'], json.dumps(s['args'])[:150], s['result'][:1800]) for s in steps if s.get('tool'))[-12000:]
    try:
        ans, who = model_call(spec, [{'role': 'system', 'content': c['playbook']}, {'role': 'user', 'content': 'GOAL:\n%s\n\nSTEPS TAKEN:\n%s\n\nRESULT:\n%s' % (t['goal'], did or '(no tool was used)', result[:3000])}], 800)
        v = find_json(ans, '{')
    except Exception as e:
        plog('agent checker on %s failed (%s); the hub checks' % (label, e)); return _agent_check_before_f8(t, steps, result)
    return {'pass': verdict_pass(v), 'why': ('[%s] ' % who + str(v.get('why') or ''))[:400], 'fix': str(v.get('fix') or '')[:600]} if isinstance(v, dict) else None
