# t_picker_safe.py - Dec 1 2026 security check: the Cortex drive picker (intranet-drives.ps1) must not trust drives.json,
# which sits on the Cluster share where the shared assetuser login can write it. Plants the reported attack (a folder name
# with '&' that makes the old `cmd /c rmdir` run a .bat) in a throw-away share, over a FAKE drive (a subst letter).
# Runs the old script from audit-nov22 first to prove the attack is real, then the fixed one. The planted .bat only writes a
# marker file in the throw-away folder. Never touches a real drive or the real cluster share. No admin.
#   python Tools\tests\local-web\t_picker_safe.py
import json, os, shutil, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
PICKER = os.path.join(REPO, 'Neuron', 'Neuron', 'profiles', 'cortex-z440', 'intranet-drives.ps1')
ok = bad = 0
def check(name, cond, extra=''):
    global ok, bad
    if cond: ok += 1; print('  ok   ' + name)
    else: bad += 1; print('  FAIL ' + name + ('  (' + str(extra)[:600] + ')' if extra else ''))

tmp = tempfile.mkdtemp(prefix='lbpick-')
assert ' ' not in tmp, 'the attack needs a path without spaces: ' + tmp
share, fake = os.path.join(tmp, 'share'), os.path.join(tmp, 'fakedrive')
drives = os.path.join(share, 'Drives')
os.makedirs(os.path.join(fake, 'Docs')); os.makedirs(share)
open(os.path.join(fake, 'Docs', 'keep.txt'), 'w').write('drive file')
MARK = os.path.join(tmp, 'pwned.txt')
open(os.path.join(tmp, 'pwn.bat'), 'w').write('@echo pwned> "%~dp0pwned.txt"\r\n')
old_ps = os.path.join(tmp, 'old-picker.ps1')
with open(old_ps, 'wb') as f:
    f.write(subprocess.run(['git', '-C', REPO, 'show', 'audit-nov22:Neuron/Neuron/profiles/cortex-z440/intranet-drives.ps1'], capture_output=True, check=True).stdout)
L = next(c for c in 'ZYXWVUTSRP' if not os.path.exists(c + ':\\'))
Q = next(c for c in 'QONMKJIH' if c != L and not os.path.exists(c + ':\\'))           # a letter with no drive behind it
subprocess.run(['subst', L + ':', fake], check=True)

def run(script, *args):
    r = subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', script] + list(args),
                       capture_output=True, text=True, timeout=120, cwd=tmp, env=dict(os.environ, PWNDIR=tmp))
    return (r.stdout or '') + (r.stderr or '')
def apply(script, letters):
    f = os.path.join(tmp, 'choice.json'); json.dump({'drives': [{'letter': x, 'mode': 'rw'} for x in letters]}, open(f, 'w'))
    return run(script, '-Apply', f, '-Root', share, '-NoAdmin')
def state(): return json.load(open(os.path.join(drives, 'drives.json'), encoding='utf-8-sig'))
def plant(extra):
    j = state(); j['drives'] = [d for d in j['drives'] if d['letter'] == L] + extra
    json.dump(j, open(os.path.join(drives, 'drives.json'), 'w', encoding='utf-8'))
def is_link(p): return os.path.isdir(p) and bool(os.stat(p, follow_symlinks=False).st_file_attributes & 0x400)

try:
    out = apply(PICKER, [L])
    folder = state()['drives'][0]['folder']; link = os.path.join(drives, folder)
    check('normal apply: the fake drive gets its link', is_link(link) and folder.startswith(L + '-'), out)
    # lands on the real link, so the old check passes; cmd runs %PWNDIR%\pwn.bat (a real attacker would use a \\host\share path)
    attack = 'x&%PWNDIR%\\pwn&\\..\\..\\' + folder
    evil = [{'letter': Q, 'folder': attack, 'mode': 'rw', 'acl_set': True}]

    print('== old script (audit-nov22): the attack is real')
    plant(evil); out = apply(old_ps, [L])
    check('old script ran the planted .bat', os.path.exists(MARK), out)
    if os.path.exists(MARK): os.remove(MARK)

    print('== fixed script')
    if not is_link(link): apply(PICKER, [L])
    plant(evil); out = apply(PICKER, [L])
    check('fixed: the planted .bat did NOT run', not os.path.exists(MARK), out)
    check('fixed: says it ignored the bad folder name', 'bad folder name' in out, out)
    check('fixed: the real link is still there', is_link(link), out)

    plant([{'letter': '&pwn', 'folder': 'x', 'mode': 'rw'}, {'letter': Q + '&pwn', 'folder': Q + '-x', 'mode': 'rw'}])
    out = apply(PICKER, [L])
    check('fixed: bad drive letters are ignored', not os.path.exists(MARK) and 'is not a drive letter' in out, out)

    outside = os.path.join(tmp, 'outside')
    j = state(); j['drives'][0]['folder'] = '..\\outside'; json.dump(j, open(os.path.join(drives, 'drives.json'), 'w'))
    out = apply(PICKER, [L])
    check('fixed: "..\\outside" in drives.json makes no link outside Drives\\', not os.path.exists(outside) and is_link(link)
          and state()['drives'][0]['folder'] == folder, out)

    out = apply(PICKER, ['C:', L + ':'])
    check('choices with a colon still work', is_link(link) and 'Windows drive - left off' in out, out)

    out = apply(PICKER, [])
    check('untick: link removed (with .NET now), drive files untouched', not os.path.exists(link)
          and os.path.exists(os.path.join(fake, 'Docs', 'keep.txt')) and 'taken off the intranet (files untouched)' in out, out)
    check('the picker log notes what it ignored', 'ignored bad' in open(os.path.join(drives, 'picker-log.txt'), encoding='utf-8', errors='replace').read())
finally:
    subprocess.run(['subst', L + ':', '/d'])
    shutil.rmtree(tmp, ignore_errors=True)
print('\n%d ok, %d failed' % (ok, bad))
sys.exit(1 if bad else 0)
