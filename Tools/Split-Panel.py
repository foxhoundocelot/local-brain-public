# Split-Panel.py - cuts the one-file panel.py into Panel\parts\*.py (block E3). Same code, same order, loaded into one namespace.
#
#   python Split-Panel.py <panel.py> <out folder>
#
# Cuts only at the section headers below (found by their text, so line numbers may move). Refuses if a header is missing, if a part
# does not parse, or if the set of top-level names changes. Writes parts\names.txt (the name list Tools\smoke.py checks against).
import ast, os, sys

CUTS = [
    ('00_core.py', None),
    ('10_hardware_services.py', '# ----------------------------------------------------------------------------- hardware'),
    ('20_comfy_pictures.py', '# ----------------------------------------------------------------------------- ComfyUI: progress over its websocket'),
    ('25_asset_queue_styles.py', '# ----------------------------------------------------------------------------- asset queue (Run-Queue.ps1)'),
    ('30_models_online.py', '# ----------------------------------------------------------------------------- hosted chat providers'),
    ('40_chat_workspaces_library.py', '# ----------------------------------------------------------------------------- chat history (saved on this PC)'),
    ('45_night_backups_review.py', '# ----------------------------------------------------------------------------- Night shift: a to-do list'),
    ('50_tools_selftest.py', '# ----------------------------------------------------------------------------- AI tools page: router scoreboard'),
    ('55_chat_tools_agents.py', '# ----------------------------------------------------------------------------- v34: the chat AI knows the cluster'),
    ('60_swaps_runner_plans.py', '# ----------------------------------------------------------------------------- v34: context size, recall from this chat'),
    ('70_nodes.py', '# ----------------------------------------------------------------------------- Neurons: other PCs as nodes'),
    ('75_studio_inventory_files.py', '# ---- v44: the Studio.'),
    ('80_node_updates_power_cards.py', '# ----------------------------------------------------------------------------- Neuron updates, served to the nodes'),
    ('90_web.py', '# ----------------------------------------------------------------------------- web server'),
    ('95_remote_dispatch_main.py', '# ----------------------------------------------------------------------------- remote door: Local-Brain from the phone'),
]

LOADER = '''# panel.py - Local-Brain, the hub. The code lives in Panel\\parts\\*.py; this loader runs every part, in name order, in this one
# namespace (so every function still sees every other, and tracebacks name the part file and line). Design: BUILD-BRIEF-E.md, E3.
import os as _os
_HERE = _os.path.dirname(_os.path.abspath(__file__))
import sys as _sys
if _HERE not in _sys.path: _sys.path.insert(0, _HERE)       # the embeddable Python does not add the script's folder by itself
_PARTS = _os.path.join(_HERE, 'parts')
for _f in sorted(_os.listdir(_PARTS)):
    if _f.endswith('.py'):
        _p = _os.path.join(_PARTS, _f)
        with open(_p, encoding='utf-8') as _fh:
            exec(compile(_fh.read(), _p, 'exec'), globals())
'''


def top_names(src):
    out = set()
    for n in ast.parse(src).body:
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)): out.add(n.name)
        elif isinstance(n, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            ts = n.targets if isinstance(n, ast.Assign) else [n.target]
            for t in ts:
                for x in ast.walk(t):
                    if isinstance(x, ast.Name): out.add(x.id)
        elif isinstance(n, (ast.Import, ast.ImportFrom)):
            for a in n.names: out.add((a.asname or a.name).split('.')[0])
    return out


def split(text):
    lines = text.splitlines(keepends=True)
    starts = [0]
    for name, head in CUTS[1:]:
        hit = [i for i, l in enumerate(lines) if l.startswith(head) and i > starts[-1]]
        if not hit: raise SystemExit('header not found (or out of order): ' + head)
        starts.append(hit[0])
    starts.append(len(lines))
    return [(CUTS[k][0], ''.join(lines[starts[k]:starts[k + 1]])) for k in range(len(CUTS))]


def main():
    src, out = sys.argv[1], sys.argv[2]
    text = open(src, encoding='utf-8').read()
    if 'parts' in text[:400] and 'exec(compile' in text[:1200]: raise SystemExit('this panel.py is already a loader')
    before = top_names(text)
    parts = split(text)
    after = set()
    for name, body in parts:
        try: after |= top_names(body)
        except SyntaxError as e: raise SystemExit('%s does not parse on its own: %s' % (name, e))
    if before != after: raise SystemExit('name sets differ: %s' % sorted(before ^ after))
    pd = os.path.join(out, 'parts'); os.makedirs(pd, exist_ok=True)
    for name, body in parts:
        with open(os.path.join(pd, name), 'w', encoding='utf-8', newline='') as f: f.write(body)
    with open(os.path.join(pd, 'names.txt'), 'w', encoding='utf-8') as f: f.write('\n'.join(sorted(after)) + '\n')
    with open(os.path.join(out, 'panel.py'), 'w', encoding='utf-8', newline='') as f: f.write(LOADER)
    print('split into %d parts, %d top-level names, identical' % (len(parts), len(after)))


if __name__ == '__main__':
    main()
