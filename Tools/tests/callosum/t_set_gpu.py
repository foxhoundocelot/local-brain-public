# Set-GPU-For-App.ps1 (Dec 3, part holds): on a throw-away registry key with a fake card list. igpu / high / a named card /
# windows (off) / show, the board's card names (2060s, am5:2060s), an unknown or unclear card is refused and writes nothing.
# Run: python Tools\tests\callosum\t_set_gpu.py     (Windows only; touches only HKCU\Software\LocalAI-Test)
import os, sys, json, subprocess, tempfile, winreg
HERE = os.path.dirname(os.path.abspath(__file__))
PS1 = os.path.join(HERE, '..', '..', 'Set-GPU-For-App.ps1')
R = []
def ok(name, cond, extra=''): R.append(bool(cond)); print(('PASS ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra else ''))
SUB = r'Software\LocalAI-Test\gpupref-%d' % os.getpid()
CARDS = json.dumps([{'Name': 'NVIDIA GeForce RTX 5060', 'Id': r'PCI\VEN_10DE&DEV_2D05&SUBSYS_53511458&REV_A1\4&1'},
                    {'Name': 'NVIDIA GeForce RTX 2060 SUPER', 'Id': r'PCI\VEN_10DE&DEV_1F06&SUBSYS_86941043&REV_A1\4&2'},
                    {'Name': 'AMD Radeon(TM) Graphics', 'Id': r'PCI\VEN_1002&DEV_164E&SUBSYS_7E121462&REV_C7\4&3'}])
CF = os.path.join(tempfile.mkdtemp(prefix='gpupref_'), 'cards.json')
open(CF, 'w', encoding='utf-8').write(CARDS)
EXE = r'D:\Builds\KC Test\KC.exe'
def run(*a):
    r = subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', PS1, '-Exe', EXE, '-Key', 'HKCU:\\' + SUB, '-CardsFile', CF] + list(a),
                       capture_output=True, text=True)
    return r.returncode, (r.stdout + r.stderr).strip()
def val():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, SUB) as k: return winreg.QueryValueEx(k, EXE)[0]
    except OSError: return None
try:
    code, out = run('-Show')
    ok('show with nothing set', code == 0 and 'not set' in out and val() is None, out)
    code, out = run('-Card', 'igpu')
    ok('igpu = power saving', code == 0 and val() == 'GpuPreference=1;', (out, val()))
    code, out = run('-Card', 'high')
    ok('high = high performance', code == 0 and val() == 'GpuPreference=2;', (out, val()))
    want = 'SpecificAdapter=10DE&1F06&86941043;GpuPreference=1073741824;'      # hex ids: the form the AM5's Windows took
    code, out = run('-Card', '2060s')
    ok('board name 2060s = the 2060 SUPER by its id', code == 0 and val() == want and '2060 SUPER' in out, (out, val()))
    run('-Card', 'windows'); code, out = run('-Card', 'am5:5060')
    ok('am5:5060 works too', code == 0 and val() == 'SpecificAdapter=10DE&2D05&53511458;GpuPreference=1073741824;', (out, val()))
    code, out = run('-Card', 'nvidia')
    ok('a word naming two cards is refused, the old choice stays', code == 3 and 'no single card' in out and '&2D05&' in (val() or ''), (code, out))
    code, out = run('-Card', '3090')
    ok('a card this PC does not have is refused', code == 3, (code, out))
    code, out = run('-Show')
    ok('show prints the choice', code == 0 and 'SpecificAdapter' in out, out)
    code, out = run('-Card', 'windows')
    ok('windows = the choice is removed', code == 0 and val() is None, (out, val()))
    code, out = run('-Card', 'windows')
    ok('... twice is fine', code == 0 and val() is None, out)
finally:
    for k in (SUB, r'Software\LocalAI-Test'):
        try: winreg.DeleteKey(winreg.HKEY_CURRENT_USER, k)
        except OSError: pass
print('\n%d/%d passed' % (sum(R), len(R)))
sys.exit(0 if all(R) else 1)
