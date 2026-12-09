# styles_no_ink.py (Dec 3, mvpaint dial-in step 1) - add "no ink outlines / no glare" wording to the 3D-paint styles in
# Queue\styles.json, so new concept pictures come out 3D-lit without comic outlines (those smudge in the 6-view paint).
#   python styles_no_ink.py            -> shows what would change (changes nothing)
#   python styles_no_ink.py --apply    -> saves Queue\styles.json (copy of the old one beside it: styles.json.before-no-ink)
# Safe to run twice: words already there are not added again. Other styles (cyberpunk, voxel, realistic) are not touched.
import json, os, shutil, sys

HERE = os.path.dirname(os.path.abspath(__file__))
STYLES = r'C:\LocalAI\Queue\styles.json'
IDS = ('stylized3d', 'buddies', 'buddies_world', 'buddies_people')
AVOID = ['black outlines', 'thick ink lines', '2D line art', 'comic book outline', 'flat 2D sticker', 'harsh shadows',
         'bright specular glare', 'floor reflection', 'glowing floor']
LOOK = ['soft even studio lighting', '3D matte figurine render', 'clean solid colour zones', 'no outlines',
        'plain empty white background inside holes and loops']
# 'buddies' keeps its cel-shaded plastic-toy wording (the owner's Nov 20 choice): no "matte figurine" there
LOOK_SKIP = {'buddies': ('3D matte figurine render',)}


def _add(text, words):
    have = [w.strip().lower() for w in (text or '').split(',')]
    new = [w for w in words if w.lower() not in have]
    return (', '.join([text.strip().rstrip(',')] + new) if (text or '').strip() else ', '.join(new)), new


def patch(styles):
    """styles = the list from styles.json; changes it in place, returns [(id, field, words added)]"""
    log = []
    for s in styles:
        if s.get('id') not in IDS: continue
        s['avoid'], n = _add(s.get('avoid', ''), AVOID)
        if n: log.append((s['id'], 'avoid', n))
        s['look'], n = _add(s.get('look', ''), [w for w in LOOK if w not in LOOK_SKIP.get(s['id'], ())])
        if n: log.append((s['id'], 'look', n))
    return log


def main(path=STYLES, apply=False):
    styles = json.load(open(path, encoding='utf-8')); log = patch(styles)
    if not log: print('nothing to add - the styles already have the no-ink wording'); return 0
    for i, f, n in log: print('%-15s %-5s + %s' % (i, f, ', '.join(n)))
    if not apply: print('\n(not saved - run with --apply, or double-click Tools\\Apply-NoInk-Styles.bat)'); return 0
    bak = path + '.before-no-ink'
    if not os.path.isfile(bak): shutil.copyfile(path, bak)
    open(path, 'w', encoding='utf-8', newline='').write(json.dumps(styles, indent=1, ensure_ascii=False))
    print('\nsaved %s (old copy: %s)' % (path, bak)); return 0


if __name__ == '__main__':
    sys.exit(main(apply='--apply' in sys.argv))
