# t_backup.py - tests the nightly backup rules (Panel\parts\45_night_backups_review.py, backup section, and the Backups
# card "set" request in 90_web.py) on a throw-away folder tree. Never touches the real install or the real backup location.
# Run:  python Tools\tests\backup\t_backup.py [Panel folder]
import collections, json, os, re, shutil, sys, tempfile, textwrap, threading, time, zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
SRC_PANEL = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.abspath(os.path.join(HERE, '..', '..', '..', 'Panel'))
SECTION = '# ----------------------------------------------------------------------------- backups: nightly zip + mirror'
OK, BAD = [], []
def check(name, cond, extra=''):
    (OK if cond else BAD).append(name); print(('PASS ' if cond else 'FAIL ') + name + ('' if cond else '  ' + str(extra)[:400]))

class FakeShutil:
    """shutil for the code under test: the tests swap disk_usage / copy2 to play a full, silent or failing share"""
    disk_usage = staticmethod(shutil.disk_usage); copy2 = staticmethod(shutil.copy2)
DU = collections.namedtuple('DU', 'total used free')

def load_backup_section(root, panel_dir, cfg):
    src = open(os.path.join(SRC_PANEL, 'parts', '45_night_backups_review.py'), encoding='utf-8').read()
    a = src.index(SECTION); b = src.index('def backup_bg():')
    def load_json(p, d):
        try:
            with open(p, encoding='utf-8') as f: return json.load(f)
        except (OSError, ValueError): return d
    def save_json(p, d):
        with open(p, 'w', encoding='utf-8') as f: json.dump(d, f)
    ns = dict(os=os, re=re, shutil=FakeShutil(), threading=threading, time=time, zipfile=zipfile, J=os.path.join, ROOT=root,
              PANEL_DIR=panel_dir, CFG=cfg, load_json=load_json, save_json=save_json, plog=lambda m: None, _sn=lambda s: s)
    exec(compile(src[a:b], '45_backup_section', 'exec'), ns)
    return ns

def load_web_set():
    """the Backups card 'set' branch of 90_web.py as a function f(self, b, CFG, saved) -> what self.send got"""
    src = open(os.path.join(SRC_PANEL, 'parts', '90_web.py'), encoding='utf-8').read()
    a = src.index("if u.path == '/api/backup':", src.index('def do_POST')); a = src.index("if a == 'set':", a); a = src.index('\n', a) + 1
    body = textwrap.indent(textwrap.dedent(src[a:src.index("if a == 'test':", a)]), '    ')
    ns = {'BACKUP_KEEP': 7, 'CFG_FILE': 'settings.json'}
    exec('def f(self, b, CFG, save_json):\n' + body, ns)
    return ns['f']
class Sender:
    def send(self, code, obj): return code, obj

def put(root, rel, size=10, text=None):
    p = os.path.join(root, *rel.split('/')); os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'wb') as f: f.write(text.encode() if text is not None else b'x' * size)
def status(panel): return json.load(open(os.path.join(panel, 'backup-status.json'), encoding='utf-8'))

def main():
    tmp = tempfile.mkdtemp(prefix='lb_backup_')
    try:
        root = os.path.join(tmp, 'LocalAI'); share = os.path.join(tmp, 'share'); panel = os.path.join(root, 'Panel')
        for rel in ('Panel/panel.py', 'Panel/parts/00_core.py', 'Panel/output/x.png', 'Panel/voice-cache/a.wav', 'Panel/Output/y.png',
                    'Tools/smoke.py', 'Tools/Reference/ref_libraries.py', 'Tools/Ghidra/ghidra.jar', 'Tools/ffmpeg/bin/ffmpeg.txt',
                    'Tools/FFmpeg/bin/other.txt', 'Tools/WHISPER/model.txt', 'Tools/whisper/model.txt', 'Tools/Kiwix/a.txt', 'Tools/Unity/Editor/Tool.cs',
                    'Library/Archive/INDEX.md', 'Library/Code-Lib/README.md', 'Library/Code-Lib/src/.git/HEAD', 'Library/Code-Lib/src/cores/main.cpp',
                    'Library/My Notes/notes.txt', 'Library/Own-Repo/.git/HEAD', 'Library/Own-Repo/deep/proj/main.py', 'Library/Own-Repo/deep/proj/.git/HEAD',
                    'Library/Worktree/a.py', 'Chats/c1.json', 'Memory/m.md',
                    'Queue/Queue-Log.txt', 'Queue/State/job/pic.png', 'Claude-Tasks/in/req.txt', 'Claude-Tasks/in/ref.png', 'Claude-Tasks/out/res.txt',
                    'Handoff/h.md', 'README.md', 'Keys/secret.txt', 'Claude-Tasks/demo-video/video/f0001.jpg',
                    'Claude-Tasks/demo-video/clip.mp4', 'Claude-Tasks/demo-video/report.md', 'Claude-Tasks/other-job/shot.png',
                    'Tools/Unity/.wt/some-branch/Big.cs', 'Tools/Unity/__PyCache__/x.pyc', 'Assets/Set/first/model.glb'):
            put(root, rel)
        put(root, 'Library/Code-Lib/src/.git/config', text='[core]\n\tbare = false\n[remote "origin"]\n\turl = https://example.invalid/lib.git\n\tfetch = +refs/heads/*\n')
        put(root, 'Library/Own-Repo/.git/config', text='[core]\n\tbare = false\n[branch "main"]\n\turl = not-a-remote\n')
        put(root, 'Library/Own-Repo/deep/proj/.git/config', text='[core]\n\tbare = false\n')
        put(root, 'Library/Worktree/.git', text='gitdir: ../somewhere/.git/worktrees/x\n')
        put(root, 'Tools/big-model.gguf', 21 * 2**20)        # downloaded model over 20 MB under Tools: out
        put(root, 'Tools/small-thing.zip', 1024)              # small archive: in
        put(root, 'Memory/huge.txt', 201 * 2**20)             # over 200 MB of anything: out
        put(root, 'Library/Archive/my-export.zip', 21 * 2**20)    # the user's own archive, outside Tools/Panel: in
        put(root, 'Handoff/trained.safetensors', 21 * 2**20)      # a locally trained model, outside Tools/Panel: in
        os.makedirs(share)
        cfg = {'backup_target': share}
        ns = load_backup_section(root, panel, cfg); sh = ns['shutil']
        def arcset(**kw): return {a.replace(os.sep, '/') for _, a, _ in ns['backup_files'](**kw)}

        big = []; arcs = arcset(big=big)
        for want in ('Panel/panel.py', 'Panel/parts/00_core.py', 'Tools/smoke.py', 'Tools/Reference/ref_libraries.py', 'Tools/Unity/Editor/Tool.cs',
                     'Library/Archive/INDEX.md', 'Library/Code-Lib/README.md', 'Library/My Notes/notes.txt', 'Chats/c1.json',
                     'Memory/m.md', 'Queue/Queue-Log.txt', 'Claude-Tasks/out/res.txt', 'Claude-Tasks/demo-video/report.md', 'Handoff/h.md', 'README.md', 'Tools/small-thing.zip'):
            check('keeps ' + want, want in arcs)
        for gone in ('Panel/output/x.png', 'Panel/voice-cache/a.wav', 'Tools/Ghidra/ghidra.jar', 'Tools/ffmpeg/bin/ffmpeg.txt',
                     'Tools/whisper/model.txt', 'Tools/Kiwix/a.txt', 'Queue/State/job/pic.png', 'Claude-Tasks/in/req.txt', 'Keys/secret.txt',
                     'Tools/big-model.gguf', 'Memory/huge.txt', 'Claude-Tasks/demo-video/video/f0001.jpg',
                     'Claude-Tasks/demo-video/clip.mp4', 'Tools/Unity/.wt/some-branch/Big.cs'):
            check('leaves out ' + gone, gone not in arcs)
        check('folder skips ignore upper/lower case (Tools/FFmpeg, Tools/WHISPER, Panel/Output, __PyCache__)',
              not {'Tools/FFmpeg/bin/other.txt', 'Tools/WHISPER/model.txt', 'Panel/Output/y.png', 'Tools/Unity/__PyCache__/x.pyc'} & arcs)
        check('Library: a git clone with a remote url is left out whole', not [a for a in arcs if a.startswith('Library/Code-Lib/src/')])
        check('Library: own git repo (no remote) is kept, at any depth, without its .git',
              'Library/Own-Repo/deep/proj/main.py' in arcs and not [a for a in arcs if '/.git/' in a], sorted(a for a in arcs if 'Own-Repo' in a))
        check('Library: a folder whose .git is a file (worktree / submodule) is left out', 'Library/Worktree/a.py' not in arcs and 'Library/Worktree/.git' not in arcs)
        check('Library: the user\'s own big zip is kept', 'Library/Archive/my-export.zip' in arcs)
        check('big model file outside Tools/Panel is kept', 'Handoff/trained.safetensors' in arcs)
        check('files left out for size are reported (2: model under Tools, 200 MB file)',
              sorted(a.replace(os.sep, '/') for a, _ in big) == ['Memory/huge.txt', 'Tools/big-model.gguf'] and all(s > 20 * 2**20 for _, s in big), big)

        cfg['backup_skip'] = ['Library\\My Notes']
        arcs2 = arcset()
        check('Backups card extra skip works (Library\\My Notes)', 'Library/My Notes/notes.txt' not in arcs2 and 'Library/Archive/INDEX.md' in arcs2)
        cfg['backup_skip'] = 'Library/My Notes'
        check('extra skip also takes a plain string with / slashes', 'Library/My Notes/notes.txt' not in arcset())
        cfg['backup_skip'] = ['chats', 'LIBRARY/archive/']
        arcs2 = arcset()
        check('extra skip takes a top-level folder name, any case', 'Chats/c1.json' not in arcs2 and 'Library/Archive/INDEX.md' not in arcs2 and 'Memory/m.md' in arcs2)
        cfg['backup_skip'] = [os.path.join(root, 'Library', 'Archive').upper().replace(root.upper(), root.swapcase()), 'X:\\elsewhere\\Library', '\\\\pc\\share\\Chats']
        arcs2 = arcset()
        check('extra skip takes a full path into the LocalAI folder; a path elsewhere is ignored',
              'Library/Archive/INDEX.md' not in arcs2 and 'Library/My Notes/notes.txt' in arcs2 and len(ns['backup_skip_extra']()) == 1, ns['backup_skip_extra']())
        for junk in (5, {'a': 1}, [1, None, 'Styles'], True):
            cfg['backup_skip'] = junk
            try: st = ns['backup_status'](); ok = st['skip'] == (['Styles'] if isinstance(junk, list) else []) and arcset()
            except Exception as e: ok = False; st = e
            check('junk backup_skip in settings (%r) does not break the card or the backup' % (junk,), ok, st)
        cfg['backup_skip'] = ['Zeta', 'alpha', ' Mid ']
        check('status shows the leave-out list in the user\'s order', ns['backup_status']()['skip'] == ['Zeta', 'alpha', 'Mid'])
        cfg.pop('backup_skip')

        plan = ns['backup_plan']()
        check('dry run counts files, lists biggest folders and the big files left out', plan['files'] == len(arcs) and plan['biggest'] and plan['keep'] == 7 and plan['skipped_big'] == 2, plan)

        check('keep default 7', ns['backup_keep']() == 7)
        cfg['backup_keep'] = '3'; check('keep from settings', ns['backup_keep']() == 3)
        cfg['backup_keep'] = 999; check('keep capped at 60', ns['backup_keep']() == 60)
        cfg['backup_keep'] = 'junk'; check('bad keep falls back to 7', ns['backup_keep']() == 7)
        cfg['backup_keep'] = 3

        # ---- make room. Sizes in bytes: every old zip is 1000 bytes, the margin is passed in.
        daily = os.path.join(share, 'daily'); os.makedirs(daily)
        names5 = ['LocalAI-2026-01-0%d_1300.zip' % d for d in range(1, 6)]
        def fresh():
            for f in os.listdir(daily): os.remove(os.path.join(daily, f))
            for n in names5: put(share, 'daily/' + n, 1000)
        def freer(base, per=1000): return lambda: base + (5 - len(ns['_backup_zips'](daily))) * per
        room = ns['backup_make_room']
        fresh(); put(share, 'daily/LocalAI-keep.zip', 1000); put(share, 'daily/LocalAI-2026-01-09_1300.zip.part', 1000); put(share, 'daily/notes.zip', 10)
        check('only LocalAI-YYYY-MM-DD_HHMM.zip counts as a backup zip', ns['_backup_zips'](daily) == names5, ns['_backup_zips'](daily))
        gone = room(daily, 200, freer(500), margin=2000)
        check('make room drops oldest first until need + margin fits', gone == names5[:2], gone)
        check('make room never touches a renamed zip (LocalAI-keep.zip)', os.path.isfile(os.path.join(daily, 'LocalAI-keep.zip')))
        fresh(); gone = room(daily, 200, freer(5000), margin=2000)
        check('enough room already: nothing removed', gone == [] and ns['_backup_zips'](daily) == names5, gone)
        fresh()
        try: room(daily, 9000, freer(500), margin=2000); ok = False
        except RuntimeError as e: ok = 'Not enough room' in str(e)
        check('cannot fit even after removing everything: clear error and NOTHING removed', ok and ns['_backup_zips'](daily) == names5, ns['_backup_zips'](daily))
        fresh(); gone = room(daily, 200, freer(500), margin=10**9)
        check('margin out of reach but the zip fits: nothing removed, no error', gone == [] and ns['_backup_zips'](daily) == names5, gone)
        fresh(); gone = room(daily, 2400, freer(500), margin=10**9)
        check('margin out of reach, zip does not fit yet: removes just enough for the zip', gone == names5[:2], gone)
        fresh(); gone = room(daily, 200, freer(500, per=0), margin=2000)
        check('removing frees nothing (quota / recycle bin): stops after one, no error', gone == names5[:1], gone)
        fresh()
        try: room(daily, 4400, freer(500), margin=0); left = ns['_backup_zips'](daily)
        except RuntimeError: left = None
        check('newest zip is never removed', left == names5[-1:], left)
        fresh()
        def boom(p): raise OSError('share cannot report free space')
        sh.disk_usage = boom
        try: gone = room(daily, 10**15)
        except Exception as e: gone = e
        check('disk_usage OSError: make room is skipped, nothing removed, no error', gone == [] and ns['_backup_zips'](daily) == names5, gone)
        check('disk_usage OSError: margin falls back to the full BACKUP_MARGIN_GB', ns['_backup_margin'](daily) == ns['BACKUP_MARGIN_GB'] * 2**30)
        sh.disk_usage = lambda p: DU(50 * 2**30, 0, 50 * 2**30)
        check('small drive: margin is 10% of its size', ns['_backup_margin'](daily) == 5 * 2**30)
        sh.disk_usage = lambda p: DU(4000 * 2**30, 0, 4000 * 2**30)
        check('big drive: margin is BACKUP_MARGIN_GB', ns['_backup_margin'](daily) == ns['BACKUP_MARGIN_GB'] * 2**30)

        # ---- long paths (Windows only)
        lp = ns['_backup_long']; deep = '\\'.join(['folder-name'] * 25)
        check('long path: UNC destination gets \\\\?\\UNC\\', lp('\\\\pc\\share\\' + deep, nt=True) == '\\\\?\\UNC\\pc\\share\\' + deep)
        check('long path: drive destination gets \\\\?\\ and / is turned into \\', lp('D:/Backups\\' + deep, nt=True) == '\\\\?\\D:\\Backups\\' + deep)
        check('long path: short, already prefixed and relative paths are left alone', lp('\\\\pc\\share\\x', nt=True) == '\\\\pc\\share\\x'
              and lp('\\\\?\\D:\\' + deep, nt=True) == '\\\\?\\D:\\' + deep and lp(deep, nt=True) == deep)
        check('long path: nothing is changed off Windows', os.name == 'nt' or lp('/' + deep.replace('\\', '/')) == '/' + deep.replace('\\', '/'))

        # ---- full runs. disk_usage OSError all the way through: the backup must still work (as it did before make-room existed)
        fresh(); put(share, 'daily/LocalAI-2026-01-09_1300.zip.part', 5000); put(share, 'daily/LocalAI-keep.zip', 10); sh.disk_usage = boom
        cfg['backup_skip'] = ['Claude-Tasks\\other-job']
        r = ns['backup_run']('test')
        st = status(panel)
        arcs.add('Panel/backup-status.json')     # written by the location test just before zipping
        check('full run ok with free space unknown, status written', st.get('ok') is True and st.get('files') == len(arcs) and 'raw_mb' in st and st.get('free_gb') is None, st)
        with zipfile.ZipFile(os.path.join(daily, st['zip'])) as z: names = {n.replace('\\', '/') for n in z.namelist()}
        check('zip holds exactly the planned files', names == arcs, sorted(names ^ arcs)[:10])
        check('stale .part from an earlier crash is removed, none left behind', not [f for f in os.listdir(daily) if f.endswith('.part')], os.listdir(daily))
        check('status counts the big files left out', st.get('skipped_big') == 2 and len(st.get('skipped_big_names') or []) == 2 and 'big file' in r['message'], st)
        check('mirror copied the per-job pictures and the assets', os.path.isfile(os.path.join(share, 'mirror', 'Queue-State', 'job', 'pic.png'))
              and os.path.isfile(os.path.join(share, 'mirror', 'Assets', 'Set', 'first', 'model.glb')))
        tm = os.path.join(share, 'mirror', 'Claude-Tasks-Media')
        check('task video frames + clips go to the mirror instead', os.path.isfile(os.path.join(tm, 'demo-video', 'video', 'f0001.jpg')) and os.path.isfile(os.path.join(tm, 'demo-video', 'clip.mp4')))
        check('task text files are NOT doubled into the media mirror', not os.path.exists(os.path.join(tm, 'demo-video', 'report.md')))
        check('mirror leaves out Claude-Tasks\\in like the zip does', not os.path.exists(os.path.join(tm, 'in')))
        check('extra skip applies to the mirror too (Claude-Tasks\\other-job)', not os.path.exists(os.path.join(tm, 'other-job')) and st.get('mirror_errors') == 0)
        check('keep prunes dated zips only (3 kept, renamed zip untouched)', st.get('kept') == 3 and os.path.isfile(os.path.join(daily, 'LocalAI-keep.zip')), st)
        sh.disk_usage = shutil.disk_usage
        for n in ('LocalAI-2025-11-2%d_1300.zip' % d for d in range(6, 10)): put(share, 'daily/' + n, 100)   # older names sort first
        time.sleep(1.1); ns['backup_run']('test2')
        zips = ns['_backup_zips'](daily)
        check('keeps only the newest N (3) after a run', len(zips) == 3 and zips[-1] == status(panel)['zip'], zips)
        st2 = status(panel)
        check('second run copies nothing new to the mirrors', st2.get('mirrored') == 0 and st2.get('mirror_full') is False and st2.get('mirror_errors') == 0, st2)

        cfg['backup_skip'] = ['Assets', 'Queue']; put(root, 'Assets/Set/second/model.glb', 50); put(root, 'Queue/State/job2/pic.png', 50)
        put(root, 'Claude-Tasks/other-job/shot2.png', 50)
        def bad_copy(a, b, *k, **kw):
            if a.endswith('shot2.png'): raise OSError(36, 'File name too long')
            return shutil.copy2(a, b, *k, **kw)
        sh.copy2 = bad_copy; r = ns['backup_run']('test3'); st3 = status(panel)
        check('top-level extra skip stops that mirror (Assets) and one under a skipped folder (Queue\\State)',
              not os.path.exists(os.path.join(share, 'mirror', 'Assets', 'Set', 'second')) and not os.path.exists(os.path.join(share, 'mirror', 'Queue-State', 'job2')))
        check('a failed mirror copy is counted and named, the rest still copied', st3.get('ok') is True and st3.get('mirror_errors') == 1 and st3.get('mirrored') == 1
              and 'shot2.png' in st3.get('mirror_error_first', '') and 'could NOT be copied' in r['message'] and os.path.isfile(os.path.join(tm, 'other-job', 'shot.png')), st3)
        sh.copy2 = shutil.copy2; cfg.pop('backup_skip'); ns['backup_run']('test4'); st4 = status(panel)
        check('next run copies what failed or was skipped before, error count back to 0', st4.get('mirror_errors') == 0 and st4.get('mirrored') == 3
              and os.path.isfile(os.path.join(tm, 'other-job', 'shot2.png')), st4)

        real = shutil.disk_usage(share)
        sh.disk_usage = lambda p: DU(real.total + 10**15, 0, min(real.free, 2**30))     # a big share with 1 GB left: under the margin
        put(root, 'Assets/Set/new_asset/model.glb', 50); before = ns['_backup_zips'](daily)
        ns['backup_run']('test5'); st5 = status(panel)
        check('nearly full share: mirror skips the copy and says so, zip still made, no history lost for nothing', st5.get('ok') and st5.get('mirror_full') is True
              and st5.get('low_room') is True and not os.path.exists(os.path.join(share, 'mirror', 'Assets', 'Set', 'new_asset', 'model.glb'))
              and set(before[1:]) <= set(ns['_backup_zips'](daily)) and st5.get('zip') in ns['_backup_zips'](daily), (st5, before, ns['_backup_zips'](daily)))
        sh.disk_usage = shutil.disk_usage

        # ---- one at a time
        check('lock is free after a run', not ns['BK_LOCK'].locked() and ns['BK']['running'] is False)
        ns['BK_LOCK'].acquire(); last = status(panel).get('last')
        try: ns['backup_run']('second'); ok = False
        except RuntimeError as e: ok = 'already running' in str(e)
        check('a second backup is refused while one holds the lock, and leaves lock and status alone',
              ok and ns['BK_LOCK'].locked() and status(panel).get('ok') is True and status(panel).get('last') == last)
        ns['BK_LOCK'].release()
        cfg['backup_target'] = os.path.join(root, 'README.md', 'nope')      # cannot be created: the run fails
        try: ns['backup_run']('bad'); ok = False
        except RuntimeError: ok = True
        check('a failed run says so and frees the lock', ok and status(panel).get('ok') is False and not ns['BK_LOCK'].locked() and ns['BK']['running'] is False)
        cfg['backup_target'] = share

        # ---- the Backups card "set" request (90_web.py)
        f = load_web_set(); saved = []; save = lambda p, d: saved.append(dict(d))
        c = {'backup_hour': 13}; code, _ = f(Sender(), {'action': 'set', 'target': ' D:\\B ', 'hour': '1.5', 'on': True, 'keep': '1e1', 'skip': 'a\n b ;c\n\n'}, c, save)
        check('web set: saves, takes 1.5 and 1e1 as numbers, splits the skip text', code == 200 and c == {'backup_target': 'D:\\B', 'backup_hour': 1, 'backup_on': True,
              'backup_keep': 10, 'backup_skip': ['a', 'b', 'c']} and saved == [c], c)
        c = {}; code, _ = f(Sender(), {'skip': ['x', ' y ', ''], 'keep': 999, 'hour': -3}, c, save)
        check('web set: skip as a list, numbers clamped', code == 200 and c == {'backup_skip': ['x', 'y'], 'backup_keep': 60, 'backup_hour': 0}, c)
        for badb in ({'target': 'X:\\new', 'hour': 5, 'keep': 'abc'}, {'target': 'X:\\new', 'hour': [1]}, {'target': 'X:\\new', 'keep': 'inf'},
                     {'target': 'X:\\new', 'skip': 5}, {'target': 'X:\\new', 'skip': ['a', 3]}, {'target': ['X']}, {'hour': 'nan'}):
            c = {'backup_target': 'old', 'backup_hour': 13}; n = len(saved)
            try: code, body = f(Sender(), badb, c, save)
            except Exception as e: code, body = 500, repr(e)
            check('web set: bad input %r -> 400, nothing changed or saved' % (badb,), code == 400 and 'error' in body and c == {'backup_target': 'old', 'backup_hour': 13} and len(saved) == n, (code, body, c))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print('\n%d passed, %d failed' % (len(OK), len(BAD)))
    sys.exit(1 if BAD else 0)

if __name__ == '__main__': main()
