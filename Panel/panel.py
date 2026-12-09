# panel.py - Local-Brain, the hub. The code lives in Panel\parts\*.py; this loader runs every part, in name order, in this one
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
