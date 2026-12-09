"""unity_cc.py - compile a Unity project's C# scripts on this PC with the compiler that ships inside Unity (no Unity
window, no project open), against Unity's engine reference files. Staged (changed) files override the originals; a small
stub (stub.cs beside this file) stands in for URP. A pre-check only: the real Unity compile is still the real test.

  python unity_cc.py --orig <copy of the project's scripts> [--stage <changed files>] [--unity <Editor or Editor\\Data>]
                     [--out <folder for the .rsp, .log and .dll files>] [--skip <rel folder>] [--keep <name part>]
                     [--defines A,B] [--stub yes|no] [--passes 1|2]

--skip / --keep: leave out every file under one folder (relative to --orig, e.g. Assets\\MyGame\\Editor) except files
whose path holds the --keep text (e.g. buildmenu). Packages it cannot see (FishNet, Input System...) must be stubbed or
their files left out.
--passes 2 (from the Bit Lands compile check): first the game code alone, WITHOUT Unity's editor files and
without UNITY_EDITOR (catches game code that only builds inside the editor), then every file under an Editor folder
against that result + the editor files, like Unity's own split. Exit 0 = errors 0; 1 = compile errors; 2 = set-up problem.
"""
import os, glob, subprocess, sys, argparse

ap = argparse.ArgumentParser()
ap.add_argument('--orig', required=True)
ap.add_argument('--stage', default='')
ap.add_argument('--unity', default='', help='Unity Editor folder (or its Data folder); empty = newest under Unity Hub')
ap.add_argument('--out', default='')
ap.add_argument('--skip', default='')
ap.add_argument('--keep', default='')
ap.add_argument('--defines', default='UNITY_EDITOR,UNITY_6000_0_OR_NEWER')
ap.add_argument('--stub', default='yes')
ap.add_argument('--passes', default='1')
a = ap.parse_args()


def find_unity(u):
    if not u:
        eds = sorted(glob.glob(r'C:\Program Files\Unity\Hub\Editor\*\Editor'))
        if not eds: return ''
        u = eds[-1]
    u = u.rstrip('\\/')
    if os.path.basename(u).lower() == 'unity.exe': u = os.path.dirname(u)
    if os.path.isdir(os.path.join(u, 'Data')): u = os.path.join(u, 'Data')
    return u


U = find_unity(a.unity)
ORIG = os.path.abspath(a.orig.rstrip('\\/'))
STAGE = os.path.abspath(a.stage.rstrip('\\/')) if a.stage else ''
OUT = os.path.abspath(a.out) if a.out else os.path.dirname(os.path.abspath(__file__))
HERE = os.path.dirname(os.path.abspath(__file__))
if not U or not os.path.isdir(os.path.join(U, 'Managed', 'UnityEngine')):
    print('SETUP: no Unity editor found (give --unity, e.g. C:\\Program Files\\Unity\\Hub\\Editor\\<version>\\Editor)'); sys.exit(2)
if not os.path.isdir(ORIG):
    print('SETUP: no folder at --orig', ORIG); sys.exit(2)
if STAGE and not os.path.isdir(STAGE):
    print('SETUP: no folder at --stage', STAGE); sys.exit(2)
csc = sorted(glob.glob(os.path.join(U, 'DotNetSdk', 'sdk', '*', 'Roslyn', 'bincore', 'csc.dll')))
dotnet = os.path.join(U, 'DotNetSdk', 'dotnet.exe')
if not csc or not os.path.isfile(dotnet):
    print('SETUP: this Unity has no DotNetSdk compiler (DotNetSdk\\dotnet.exe + sdk\\*\\Roslyn\\bincore\\csc.dll)'); sys.exit(2)
os.makedirs(OUT, exist_ok=True)
print('unity', U)


def rel(root, p): return os.path.relpath(p, root).lower()


orig = {rel(ORIG, p): p for p in glob.glob(ORIG + r'\**\*.cs', recursive=True)}
stage = {rel(STAGE, p): p for p in glob.glob(STAGE + r'\**\*.cs', recursive=True)} if STAGE else {}
files = dict(orig); files.update(stage)
if a.skip:
    ed = os.path.normpath(a.skip.strip('\\/')).lower()
    keep = a.keep.lower()
    files = {k: v for k, v in files.items() if not (k.startswith(ed) and not (keep and keep in k))}
if a.stub.lower() != 'no':
    files['stub'] = os.path.join(HERE, 'stub.cs')
if not [k for k in files if k != 'stub']:
    print('SETUP: no .cs files found under', ORIG); sys.exit(2)
allrefs = glob.glob(U + r'\Managed\UnityEngine\*.dll') + [U + r'\NetStandard\ref\2.1.0\netstandard.dll']
DEFS = [d.strip() for d in a.defines.replace(';', ',').split(',') if d.strip()]


def is_editor(k): return k != 'stub' and 'editor' in k.replace('/', '\\').split('\\')[:-1]


def compile_pass(name, fl, refs, defs):
    dll = os.path.join(OUT, name + '.dll'); rf = os.path.join(OUT, name + '.rsp'); lg = os.path.join(OUT, name + '.log')
    rsp = ['-nologo', '-target:library', '-langversion:9', '-nostdlib', '-noconfig', '-warn:4', '-out:' + dll]
    if defs: rsp.append('-define:' + ';'.join(defs))
    rsp += ['-r:"%s"' % r for r in refs] + ['"%s"' % f for f in fl.values()]
    open(rf, 'w').write('\n'.join(rsp))
    r = subprocess.run([dotnet, csc[-1], '@' + rf], capture_output=True, text=True)
    lines = (r.stdout + r.stderr).splitlines()
    open(lg, 'w').write('\n'.join(lines))
    err = [l for l in lines if ': error ' in l]
    warn = [l for l in lines if ': warning ' in l and STAGE and STAGE in l]
    print(name, 'files', len(fl), 'exit', r.returncode, 'errors', len(err), 'staged warnings', len(warn))
    for l in err: print((l.replace(STAGE, 'S') if STAGE else l).replace(ORIG, 'O')[:240])
    if warn: print('--- warnings in staged files')
    for l in sorted(set(warn)): print(l.replace(STAGE, 'S')[:240])
    print('full compiler output:', lg)
    return bool(err) or r.returncode != 0, dll


if a.passes.strip() == '2':
    game = {k: v for k, v in files.items() if not is_editor(k)}
    eds = {k: v for k, v in files.items() if is_editor(k)}
    noed = [r for r in allrefs if not os.path.basename(r).lower().startswith('unityeditor')]
    bad1, dll1 = compile_pass('game', game, noed, [d for d in DEFS if d != 'UNITY_EDITOR'])
    bad2 = False
    if eds:
        if bad1: print('editor pass skipped: the game code has errors')
        else: bad2, _ = compile_pass('editor', eds, allrefs + [dll1], DEFS)
    else: print('editor: no files under an Editor folder')
    sys.exit(1 if bad1 or bad2 else 0)
bad, _ = compile_pass('cc', files, allrefs, DEFS)
sys.exit(1 if bad else 0)
