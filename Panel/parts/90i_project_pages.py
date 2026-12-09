# 90i_project_pages.py - the chat reads the project page first (Nov 25, code chat; Panel/PLAN-project-pages.md step 4).
# When the owner's chat message names a project (Robot, Battle Buddies, KC, Gizmo...: page names and Library\Projects\aliases.json),
# the best slice of that project's page (Library\Projects\<Project>.md, built by Tools\project_pages.py) goes in as a system message
# before the AI answers. The slicing lives in Tools\project_lookup.py, shared with ask_brain.py. Owner only: the pages are his chats.
# /archive messages are left alone (90g handles them).
import importlib.util as _ilu


def _proj_lookup():
    """Tools\\project_lookup.py, loaded once (None if it is missing or broken: the chat then works as before)"""
    if '_PL' not in globals():
        try:
            spec = _ilu.spec_from_file_location('project_lookup', J(TOOLS, 'project_lookup.py'))
            m = _ilu.module_from_spec(spec); spec.loader.exec_module(m)
            m.PROJ = J(LIB_DIR, 'Projects')
            globals()['_PL'] = m
        except Exception as e:
            plog('project pages: lookup not loaded (%r)' % e); globals()['_PL'] = None
    return _PL


PROJ_PAGE_BUDGET = 6000      # characters of project page per message


_chat_before_projects = Handler.chat
def projects_chat(self, b):
    msgs = b.get('messages') or []
    last = next((m.get('content', '') for m in reversed(msgs) if m.get('role') == 'user'), '') or ''
    cid = str(b.get('chat_id') or '')
    if last and is_owner() and not ARCHIVE_RE.match(last) and cid not in ARCHIVE_WAIT and len(last) < 4000:
        pl = _proj_lookup()
        if pl:
            try:
                text, ps = pl.context(last, PROJ_PAGE_BUDGET)
                if text:
                    plog('project pages: %s for this message (%d characters)' % (', '.join(ps), len(text)))
                    b['messages'] = [{'role': 'system', 'content':
                                      'the owner\'s project page(s), built from all their old chats about it (each line ends with the chat it came '
                                      'from). Use them for facts about the project; his own notes win over everything else.\n\n' + text}] + msgs
            except Exception as e: plog('project pages failed: %r' % e)
    return _chat_before_projects(self, b)


Handler.chat = projects_chat
