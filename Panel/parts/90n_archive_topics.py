# 90n_archive_topics.py - /archive picks the right topic (Nov 26; the owner: "fix the things to know for me").
# The local AI only saw topic NAMES, so game chats about rooms, NPC voices and builds landed under "KC TCG" (the card game)
# instead of "KC Battle Buddies". This gives it one line on what each topic covers, from Library\Archive\_topics.json
# (edit that file to add or change topics; no restart needed), and replaces archive_classify (90g) with the same code plus those lines.
# Re-filing chats already in the wrong topic: runner {"tool":"archive_refile","topic":"KC TCG"} (add "dry": true to only list
# what would move). A moved chat keeps its file name; its backed-up files (_files\<topic>\<chat>) move with it, its Topic: line
# and file list are updated, and so are the auto-archive record, the archive-handoff record and its Handoffs entry title.
ARCH_TOPICS_FILE = J(ARCHIVE_DIR, '_topics.json')
ARCH_TOPICS_DEFAULT = {
    'KC TCG': 'Khaos Continuum trading card game only: card designs, card art templates, card text and spelling, rules, decks and starter decks, The Game Crafter printing, the KC Playtest app and kctcg site.',
    'KC Battle Buddies': 'the KC Battle Buddies Unity PC game (and its ESP32 creature handhelds): towns such as Rutherford and Seedsdale, rooms and doors, interiors, NPCs, dialogue and voices, props, shops, the KC test room, kz builds and playtests.',
    'KC Creature Creator': 'the creature creator tool: building creatures from parts, drag and drop, part libraries.',
    'Lineage': 'Lineage: the Spore-like creature game spun off from the KC Creature Creator (stages, design of the full game).',
    'Local-Brain': 'the Local-Brain hub, Neuron/Cortex apps, the cluster, the asset pipeline code, runner and panel features.',
    'Claude Code': 'Claude Code setup itself: CLAUDE.md, skills, plugins/mods, hand-off tooling, remote access for Claude Code.',
    'Digi-Forge': 'Digi-Forge, the offline Tinkercad-style CAD/maker app.',
    'Fable': 'chats that were mainly design/planning work run on the Fable model for another project (only when no project topic fits better).',
    'Block Gate': 'Block Gate, the Stargate-inspired voxel RTS.',
    'SFC3': 'the Starfleet Command 3 rebuild in Unity.',
    'Voxel City': 'VoxelCity, the voxel city builder.',
    'Robot': 'the Robot robot and Robot\'s Brain.',
    'Bident': 'the Bident handheld console.',
}


def arch_topic_notes():
    d = load_json(ARCH_TOPICS_FILE, None)
    if not isinstance(d, dict):
        d = dict(ARCH_TOPICS_DEFAULT)
        try: save_json(ARCH_TOPICS_FILE, d)
        except Exception: pass
    return {str(k): str(v) for k, v in d.items()}


def archive_classify(text, hint=''):
    """-> topic, title, summary, keywords (90g's version, plus what each topic covers)"""
    topics = archive_topics()
    notes = arch_topic_notes()
    first = next((l.strip() for l in text.splitlines() if l.strip()), '')
    guess = {'topic': hint or 'Unsorted', 'title': archive_safe(first, 60) or 'Pasted chat', 'summary': first[:160], 'keywords': []}
    sample = text if len(text) <= 9000 else text[:6500] + '\n\n[...]\n\n' + text[-2500:]
    meaning = '\n'.join('- %s: %s' % (k, v) for k, v in notes.items())
    msgs = [{'role': 'system', 'content':
             'You file a pasted AI chat conversation into the owner\'s archive. Reply with ONLY a JSON object: '
             '{"topic": "...", "title": "...", "summary": "...", "keywords": ["...", "..."]}. '
             'topic = the short project name the chat is MAINLY about, 1-3 words. Pick by what the work was on, not by a word that '
             'appears in the chat. What the topics cover:\n' + meaning + '\n'
             'Use one of the existing topics when it is the same project; only make a new one when none fits. Never a sentence. '
             'title = 4-9 words saying what this chat did. summary = one sentence: what was decided or made, with names and numbers. '
             'keywords = 3-8 words someone would search for.' + (' The user asked for topic "%s".' % hint if hint else '')},
            {'role': 'user', 'content': 'Existing topics: %s\n\nPasted chat:\n\n%s\n\nJSON object only:' % (', '.join(topics) or '(none yet)', sample)}]
    try:
        r = http_json(LLAMA + '/v1/chat/completions', {'messages': msgs, 'max_tokens': 300, 'temperature': 0.1}, timeout=240)
        a = re.sub(r'(?s)<think>.*?</think>', '', r['choices'][0]['message']['content'] or '')
        d = json.loads(re.search(r'\{.*\}', a, re.S).group(0))
    except Exception as e:
        plog('archive: the local AI did not sort it (%r) - saved under %s' % (e, guess['topic'])); return guess['topic'], guess['title'], guess['summary'], []
    topic = archive_safe(hint or d.get('topic'), 40) or guess['topic']
    low = {x.lower(): x for x in list(topics) + list(notes)}
    topic = low.get(topic.lower(), topic)
    kw = [archive_safe(k, 30) for k in (d.get('keywords') or []) if archive_safe(k, 30)][:8]
    return topic, archive_safe(d.get('title'), 70) or guess['title'], re.sub(r'\s+', ' ', str(d.get('summary') or guess['summary'])).strip()[:300], kw


def _arch_swap_paths(path_json, old, new):
    st = load_json(path_json, None)
    if st is None: return 0
    n = [0]
    def walk(x):
        if isinstance(x, dict):
            for k in list(x):
                if isinstance(x[k], str) and os.path.normcase(x[k]) == os.path.normcase(old): x[k] = new; n[0] += 1
                else: walk(x[k])
                if k == old: x[new] = x.pop(k); n[0] += 1
        elif isinstance(x, list):
            for i, v in enumerate(x):
                if isinstance(v, str) and os.path.normcase(v) == os.path.normcase(old): x[i] = new; n[0] += 1
                else: walk(v)
    walk(st)
    if n[0]: save_json(path_json, st)
    return n[0]


def _arch_rename_handoff(old_title, new_title):
    with HO['lock']:
        t = ho_read(ho_src())
        if not t: return False
        es = ho_parse(t); hit = False
        for e in es:
            if e['title'].strip().lower() == old_title.lower():
                e['md'] = e['md'].replace(': ' + e['title'], ': ' + new_title, 1); e['title'] = new_title; hit = True
        if hit: ho_write_file(ho_src(), ho_render(HO_HUB, es))
    if hit:
        try: ho_own_sync()
        except Exception: pass
    return hit


def arch_refile(req):
    topic = str(req.get('topic') or '').strip()
    if not topic: raise ValueError('say which topic to re-check, e.g. {"tool":"archive_refile","topic":"KC TCG"}')
    dry = bool(req.get('dry'))
    out, errors = [], []
    for p in afiles_chats(topic):
        try:
            with open(p, encoding='utf-8', errors='replace') as f: raw = f.read()
            body = raw.split('\n---\n', 1)[1] if '\n---\n' in raw else raw
            body = body.split('\n' + AFILES_MARK)[0]
            new_topic = archive_classify(body)[0]
            old_topic = os.path.basename(os.path.dirname(p))
            if new_topic.lower() == old_topic.lower(): out.append({'chat': os.path.basename(p), 'stays': old_topic}); continue
            rec = {'chat': os.path.basename(p), 'from': old_topic, 'to': new_topic}
            if dry: out.append(rec); continue
            nd = J(ARCHIVE_DIR, new_topic); os.makedirs(nd, exist_ok=True)
            np_ = J(nd, os.path.basename(p))
            if os.path.exists(np_): raise RuntimeError('%s already exists in %s' % (os.path.basename(p), new_topic))
            stem = os.path.splitext(os.path.basename(p))[0]
            of, nf = J(AFILES_DIR, old_topic, stem), J(AFILES_DIR, new_topic, stem)
            text = re.sub(r'(?m)^Topic: .*$', 'Topic: ' + new_topic, raw, count=1)
            text = text.replace('_files\\%s\\%s' % (old_topic, stem), '_files\\%s\\%s' % (new_topic, stem))
            text = text.replace('_files/%s/%s' % (old_topic, stem), '_files/%s/%s' % (new_topic, stem))
            with open(np_, 'w', encoding='utf-8', newline='') as f: f.write(text)
            os.remove(p)
            if os.path.isdir(of): os.makedirs(os.path.dirname(nf), exist_ok=True); shutil.move(of, nf)
            _arch_swap_paths(J(ARCHIVE_DIR, '_auto.json'), p, np_)
            ah = load_json(AH_STATE, {}) or {}
            old_title = ah.pop(p, None)
            if old_title is not None:
                new_title = new_topic + old_title[len(old_topic):] if old_title.startswith(old_topic) else old_title
                ah[np_] = new_title; save_json(AH_STATE, ah)
                rec['handoff'] = new_title if _arch_rename_handoff(old_title, new_title) else 'entry not found'
            out.append(rec); plog('archive refile: %s %s -> %s' % (os.path.basename(p), old_topic, new_topic))
        except Exception as e:
            errors.append('%s: %s' % (os.path.basename(p), str(e)[:200]))
    if not dry and any('to' in r for r in out):
        archive_index(); VEC_USED['Archive'] = time.time()
        try:
            if os.path.isdir(J(ARCHIVE_DIR, topic)) and not os.listdir(J(ARCHIVE_DIR, topic)): os.rmdir(J(ARCHIVE_DIR, topic))
        except OSError: pass
    return {'ok': not errors, 'dry': dry, 'topic': topic, 'moved' if not dry else 'would_move': [r for r in out if 'to' in r],
            'stays': [r['chat'] for r in out if 'stays' in r], 'errors': errors}


ext_runner_tool('archive_refile', arch_refile)
RUNNER_READ_ONLY['archive_refile'] = lambda r: False
