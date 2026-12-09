"""Tests for Tools\\vox_finish.py (voxel pipeline phase 1a). Plain script: python t_vox_finish.py  -> exit 0 = all pass.
Also runs under pytest (test_* functions). CPU only. Fixtures in fixtures\\ (see fixtures\\README.txt).

T1 kit copies   T2 facing + left/right   T3 round trip   T4 clean-up   T5 colours   T6 QA + READY   T7 density
Phase 1b part A: T8 yaw   T9 mirror after yaw (hearse)   T10 vehicle facing FAIL   T11 self-limiting ramp
                 T12 QA block replaced on a re-run   T13 auto yaw + nose, notes and warns in the QA block
Dec 3 review (Antigravity): T14 one antenna is pruned before mirroring (no two horns), wing mirrors and poles stay
                 T15 --flatten (experimental) moves grey speckle on a flat face, never a red light
"""
import hashlib, os, shutil, sys, tempfile, traceback
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.normpath(os.path.join(HERE, '..', '..'))
FIX = os.path.join(HERE, 'fixtures')
OUT = os.path.join(HERE, 't2_out')
sys.path.insert(0, TOOLS)
import vox_finish as vf          # noqa: E402  (puts voxkit_ref on sys.path)
import voxkit, qa                # noqa: E402


# ------------------------------------------------------------------ helpers

def _model(g, cols):
    """voxkit model from an index grid and {index: rgb}"""
    pal = voxkit.Palette()
    lut = {}
    for i in sorted(cols):
        lut[i] = pal(*cols[i])
    out = np.zeros_like(g)
    for i, j in lut.items():
        out[g == i] = j
    m = voxkit.Model('t', *g.shape, pal); m.g = out
    return m


def _rgba_from_palette(pal):
    rgba = np.zeros((256, 4), np.uint8); rgba[:, 3] = 255
    for i, c in pal.rgb.items():
        rgba[i - 1, :3] = c
    return rgba


def _finish_grid(g, cols, name, out, **kw):
    m = _model(g, cols)
    return vf.finish(None, name, grid=m.g, rgba=_rgba_from_palette(m.pal), out=out, **kw)


def _read_pack(root, pack, name):
    p, rgba = vf.read_vox(os.path.join(root, pack, 'vox', name + '.vox'))
    return vf.from_pack_file(p), rgba


def _word_mask(word, scale=1):
    rows = []
    for r in range(5):
        line = []
        for ch in word.upper():
            glyph = voxkit.FONT.get(ch, voxkit.FONT[' '])
            w = max(len(x) for x in glyph)
            line += [c == '#' for c in glyph[r].ljust(w, '.')] + [False]
        rows.append(line[:-1])
    m = np.array(rows, bool)
    return np.kron(m, np.ones((scale, scale), bool))


def _best_match(face_idx, word):
    """best share of the word's lit cells found (and no extra cells of that colour in the window) anywhere on a
    face image, over every colour and scale 1-3. Returns the score (1.0 = exact)."""
    best = 0.0
    H, W = face_idx.shape
    for c in np.unique(face_idx):
        if c == 0: continue
        mask = face_idx == c
        for s in (1, 2, 3):
            t = _word_mask(word, s)
            th, tw = t.shape
            if th > H or tw > W: continue
            on = t.sum()
            for y in range(H - th + 1):
                rowm = mask[y:y + th]
                if not rowm.any(): continue
                for x in range(W - tw + 1):
                    win = rowm[:, x:x + tw]
                    hits = (win & t).sum()
                    if hits < 0.6 * on: continue
                    extra = (win & ~t).sum()
                    best = max(best, (hits - extra) / on)
    return best


def _first_hit(occ_idx, axis, from_high):
    """colour index of the first filled cell seen along `axis` (from the high end if from_high)"""
    g = occ_idx if not from_high else np.flip(occ_idx, axis)
    g = np.moveaxis(g, axis, 0)
    filled = g > 0
    first = filled.argmax(0)
    out = np.take_along_axis(g, first[None], 0)[0]
    out[~filled.any(0)] = 0
    return out


# ------------------------------------------------------------------ T1

def test_t1_kit_copies():
    kit = vf.KIT_DIR
    vt = os.path.join(kit, 'VERSION.txt')
    assert os.path.isfile(vt), 'no VERSION.txt in %s' % kit
    rows = [ln.split() for ln in open(vt, encoding='utf-8') if ln.strip() and not ln.startswith('#')]
    assert rows, 'VERSION.txt lists no files'
    seen = set()
    for r in rows:
        fn, sha = r[0], r[1]
        h = hashlib.sha1(open(os.path.join(kit, fn), 'rb').read()).hexdigest()
        assert h == sha, '%s changed: sha1 %s, VERSION.txt says %s' % (fn, h, sha)
        seen.add(fn)
    for need in ('voxkit.py', 'qa.py'):
        assert need in seen, '%s missing from VERSION.txt' % need


# ------------------------------------------------------------------ T2

def test_t2_pack_lettering():
    """a real pack sign (HospitalSign, VoxelCity_Landmarks_HD, copied): read as stored (right-handed, z up) the
    lettering is on +y and reads BACKWARDS from +y; put into the voxkit grid it reads right for a viewer of +Z
    (voxkit: 'viewer sees +x on their left'), the way hdkit.text_front writes it."""
    p, _ = vf.read_vox(os.path.join(FIX, 'HospitalSign.vox'))
    # file as stored, seen from +y: viewer's right is -x -> image columns run from high x to low x
    face = _first_hit(p, 1, True)            # [x, z]
    img = face.T[::-1, ::-1]                 # rows z top-down, columns high x -> low x
    normal_raw = max(_best_match(img, 'HOSPITAL'), _best_match(img, 'EMERGENCY'))
    mirror_raw = max(_best_match(img[:, ::-1], 'HOSPITAL'), _best_match(img[:, ::-1], 'EMERGENCY'))
    assert mirror_raw >= 0.95 and normal_raw < 0.8, \
        'pack file lettering: reads normally %.2f, mirrored %.2f (expected mirrored)' % (normal_raw, mirror_raw)
    # voxkit grid, front face (+Z) seen from +z: viewer sees +x on the left -> columns high x -> low x, rows y top-down
    g = vf.from_pack_file(p)
    gf = _first_hit(g, 2, True)              # [x, y]
    gimg = gf.T[::-1, ::-1]
    normal_g = max(_best_match(gimg, 'HOSPITAL'), _best_match(gimg, 'EMERGENCY'))
    assert normal_g >= 0.95, 'grid front face lettering reads %.2f (expected normal)' % normal_g
    # where the word starts: the first letter is at HIGH grid x (viewer's left), so the word ends at low grid x
    return normal_raw, mirror_raw, normal_g


def test_t2_fixture_marks():
    """the marked fixture (fixtures\\t2_marks.glb: front nub on glTF +Z, fin on glTF +X = the object's own left)
    went through the UNCHANGED h3d_voxelize.py (fixtures\\t2_marks_voxels_16.vox, made on the Z440) and now
    through vox_finish: in the exported pack file, read back into the voxkit grid, the nub is at high z (front)
    and the fin at LOW x - the object's left as the packs have it (the side where a pack sign's text ends)."""
    tmp = tempfile.mkdtemp(prefix='vf_t2_')
    try:
        passed, log = vf.finish(os.path.join(FIX, 't2_marks_voxels_16.vox'), 'T2Marks', kind='prop', pack='T2_HD', out=tmp)
        g, _ = _read_pack(tmp, 'T2_HD', 'T2Marks')
        occ = g > 0
        per_x = occ.sum((1, 2)); per_z = occ.sum((0, 1))
        fin_x = np.nonzero(per_x < 0.75 * np.median(per_x))[0]
        nub_z = np.nonzero(per_z < 0.3 * np.median(per_z))[0]
        assert len(fin_x) and fin_x.max() < occ.shape[0] / 2, 'fin (object left) at x %s of %d - expected low x' % (fin_x.tolist(), occ.shape[0])
        assert len(nub_z) and nub_z.min() > occ.shape[2] / 2, 'front nub at z %s of %d - expected high z' % (nub_z.tolist(), occ.shape[2])
        # the fixture is 0.5 m tall: 8 voxels at 16 per m
        assert occ.shape[1] == 8, 'height %d voxels, expected 8' % occ.shape[1]
        return fin_x.tolist(), nub_z.tolist(), occ.shape
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ------------------------------------------------------------------ T3

def test_t3_round_trip():
    pal = voxkit.Palette()
    m = voxkit.Model('T3', 23, 14, 9, pal)
    a, b, c = pal(200, 40, 30), pal(30, 90, 200), pal(240, 230, 210)
    m.box(0, 22, 0, 3, 0, 8, a); m.box(2, 6, 4, 12, 1, 4, b); m.box(15, 22, 4, 6, 6, 8, c)
    m.text('AB7', 21, 6, 8, '-x', b)
    rng = np.random.RandomState(3)
    for _ in range(40):
        m.set(rng.randint(23), rng.randint(14), rng.randint(9), c)
    tmp = tempfile.mkdtemp(prefix='vf_t3_')
    try:
        path = os.path.join(tmp, 'T3.vox')
        voxkit.write_vox(m, path)
        p, rgba = vf.read_vox(path)
        g = vf.from_pack_file(p)
        assert g.shape == m.g.shape, 'shape %s != %s' % (g.shape, m.g.shape)
        assert np.array_equal(g, m.g), '%d cells differ' % int((g != m.g).sum())
        for i, col in pal.rgb.items():
            assert tuple(rgba[i - 1, :3]) == tuple(col), 'palette %d differs' % i
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ------------------------------------------------------------------ T4

def _t4_fixture():
    g = np.zeros((16, 16, 16), np.uint8)
    g[2:14, 0:6, 2:14] = 1                 # body, on the ground
    g[6:9, 2:4, 6:9] = 0                   # sealed cavity 3 x 2 x 3
    g[7, 5, 4] = 0                         # one-voxel pit in the top
    g[3:9, 6:11, 10] = 1                   # plate on top, one voxel thick in z
    g[10:12, 12:14, 3:5] = 1               # floating speck 2 x 2 x 2, well above the body
    g[4:9, 2, 13] = 2                      # a one-voxel stripe, 5 long, on the front face (z = 13)
    g[11, 3, 13] = 3                       # a single stray voxel of another colour on the front face
    cols = {1: (120, 125, 130), 2: (220, 40, 40), 3: (40, 200, 60)}
    return g, cols


def test_t4_cleanup():
    g, cols = _t4_fixture()
    occ = g > 0
    rgb = np.zeros(g.shape + (3,)); [rgb.__setitem__(g == i, c) for i, c in cols.items()]
    log = {}
    o2, r2 = vf.clean_shape(occ.copy(), rgb.copy(), log)
    assert o2[6:9, 2:4, 6:9].all(), 'sealed cavity not filled'
    assert o2[7, 5, 4], 'pit not closed'
    assert not o2[10:12, 12:14, 3:5].any(), 'floating speck still there'
    plate = o2[3:9, 6:11, 9:12].sum(2)
    assert (plate >= 2).all(), 'plate still one voxel thick somewhere'
    assert log['cavity_filled'] == 18 and log['floating_dropped'] == 8, log
    # colours: the stripe (5 long) survives the majority filter, the single stray voxel does not
    lab, bases = vf.base_colours(o2, r2, log)
    lab = vf.majority_filter(o2, lab, log)
    stripe = lab[4:9, 2, 13]
    body = lab[3, 4, 13]
    assert len(set(stripe.tolist())) == 1 and stripe[0] != body, 'stripe lost: %s vs body %s' % (stripe, body)
    assert lab[11, 3, 13] == lab[10, 3, 13], 'single stray voxel kept its colour'


# ------------------------------------------------------------------ T5

def test_t5_colours():
    rng = np.random.RandomState(5)
    g = np.zeros((40, 24, 30), np.uint8)
    greys = {i: (118 + i, 120 + i, 122 + i) for i in range(1, 41)}       # 40 near-identical greys
    body = rng.randint(1, 41, size=(36, 20, 26)).astype(np.uint8)
    g[2:38, 0:20, 2:28] = body
    # a red cap and salt-and-pepper noise (black / white) on everything
    g[2:38, 20:24, 2:28] = 41
    noise = rng.rand(*g.shape) < 0.05
    g[noise & (g > 0)] = rng.choice([42, 43], size=int((noise & (g > 0)).sum()))
    cols = dict(greys); cols[41] = (190, 40, 35); cols[42] = (10, 10, 10); cols[43] = (250, 250, 250)
    tmp = tempfile.mkdtemp(prefix='vf_t5_')
    try:
        passed, log = _finish_grid(g, cols, 'T5Colours', tmp, kind='prop', pack='T5_HD')
        assert log['bases'] <= 12, '%d base colours' % log['bases']
        nz = [t for l, t in log['qa'] if l == 'INFO'][-1]
        val = float(nz.split('surface noise ')[1].split(',')[0])
        assert val < 0.40, 'surface noise %.2f' % val
        return log['bases'], val
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ------------------------------------------------------------------ T6

def test_t6_qa_ready():
    tmp = tempfile.mkdtemp(prefix='vf_t6_')
    try:
        ok = np.zeros((16, 16, 16), np.uint8); ok[0:16, 0:16, 0:16] = 1          # 1 m cube: a fine prop
        big = np.zeros((128, 8, 8), np.uint8); big[:] = 1                         # 8 m long: too big for a prop (max 6 m)
        cols = {1: (150, 120, 90)}
        ready = os.path.join(tmp, 'T6_HD', 'READY.txt')
        p1, _ = _finish_grid(ok, cols, 'T6Good', tmp, kind='prop', pack='T6_HD')
        assert p1 and os.path.isfile(ready), 'one good model: READY.txt expected'
        p2, _ = _finish_grid(big, cols, 'T6Bad', tmp, kind='prop', pack='T6_HD')
        assert not p2, 'an 8 m prop should FAIL qa'
        assert not os.path.isfile(ready), 'READY.txt still there with a failing model in the pack'
        fixed = np.zeros((64, 8, 8), np.uint8); fixed[:] = 1                      # 4 m: fine
        p3, _ = _finish_grid(fixed, cols, 'T6Bad', tmp, kind='prop', pack='T6_HD')
        assert p3 and os.path.isfile(ready), 'fixed model: READY.txt expected again'
        qs = open(os.path.join(tmp, 'T6_HD', 'QA_summary.txt'), encoding='utf-8').read()
        assert qs.count('QA T6Bad') == 1 and qs.count('QA T6Good') == 1, 'QA_summary.txt: one block per model (re-run replaces it)'
        assert 'QA T6Bad (prop): PASS' in qs, 'T6Bad block should be the fixed (passing) run'
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ------------------------------------------------------------------ T7

def test_t7_density():
    tmp = tempfile.mkdtemp(prefix='vf_t7_')
    try:
        before = (voxkit.V, voxkit.VPM, qa.VPM, dict(qa.CATEGORIES))
        g = np.zeros((32, 32, 32), np.uint8); g[:] = 1                            # 32 voxels
        p16, l16 = _finish_grid(g, {1: (90, 140, 200)}, 'T7At16', tmp, kind='prop', pack='T7_HD', vpm=16)
        p32, l32 = _finish_grid(g, {1: (90, 140, 200)}, 'T7At32', tmp, kind='prop', pack='T7_HD32', vpm=32)
        assert l16['size_m'] == [2.0, 2.0, 2.0], l16['size_m']
        assert l32['size_m'] == [1.0, 1.0, 1.0], l32['size_m']
        info32 = [t for l, t in l32['qa'] if l == 'INFO'][-1]
        assert info32.startswith('1.00 m footprint, 1.00 m tall'), info32
        obj = open(os.path.join(tmp, 'T7_HD32', 'obj', 'T7At32.obj'), encoding='utf-8').read()
        xs = [float(ln.split()[1]) for ln in obj.splitlines() if ln.startswith('v ')]
        assert abs(max(xs) - min(xs) - 1.0) < 1e-3, 'obj width %.3f m at 32 per m' % (max(xs) - min(xs))
        after = (voxkit.V, voxkit.VPM, qa.VPM, dict(qa.CATEGORIES))
        assert after == before, 'kit settings not put back: %s -> %s' % (before[:3], after[:3])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ------------------------------------------------------------------ phase 1b part A

def _marked():
    """voxkit-frame fixture: body, front nub at high z, fin on the model's left (low x)"""
    g = np.zeros((14, 6, 10), np.uint8)
    g[2:12, 0:5, 1:8] = 1
    g[6:8, 3:5, 8:10] = 2      # front nub (+Z)
    g[0:2, 1:4, 1:4] = 3       # fin on the left (-x), back half
    return g


def _where(g, c):
    idx = np.argwhere(g == c); return idx.mean(0), g.shape


def test_t8_yaw():
    g = _marked()
    t = g
    for _ in range(4):
        t = vf.turn_yaw(t, 90)
    assert np.array_equal(t, g), 'four quarter turns are not the original'
    for yaw, want in ((0, ('nub', 'high z')), (180, ('nub', 'low z')), (270, ('fin', 'high z')), (90, ('fin', 'low z'))):
        r = vf.turn_yaw(g, yaw)
        c = 2 if want[0] == 'nub' else 3
        (mx, my, mz), shp = _where(r, c)
        hi = mz > shp[2] / 2
        assert hi == (want[1] == 'high z'), 'yaw %d: %s at z %.1f of %d, expected %s' % (yaw, want[0], mz, shp[2], want[1])
    assert int((vf.turn_yaw(g, 90) > 0).sum()) == int((g > 0).sum())


def test_t9_mirror_after_yaw():
    """the hearse (nose on the model's left, test above / spec 12.9) with yaw 270 and --symmetric x: left and right
    equal, front and back still different"""
    tmp = tempfile.mkdtemp(prefix='vf_t9_')
    try:
        passed, log = vf.finish(os.path.join(FIX, 'hearse_voxels_16.vox'), 'T9Hearse', kind='vehicle', pack='T9_HD',
                                out=tmp, yaw=270, symmetric='x')
        g, _ = _read_pack(tmp, 'T9_HD', 'T9Hearse')
        o = g > 0
        assert o.shape[2] > o.shape[0], 'not facing front: %s' % (o.shape,)
        assert np.array_equal(o, o[::-1]), 'left and right not equal after --symmetric x'
        h = o.shape[2] // 2
        front, back = o[:, :, o.shape[2] - h:], o[:, :, :h][:, :, ::-1]
        diff = (front != back).mean()
        assert diff > 0.02, 'front and back halves are the same shape (%.3f differ)' % diff
        assert passed, log['qa']
        return round(float(diff), 3)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_t10_vehicle_facing():
    tmp = tempfile.mkdtemp(prefix='vf_t10_')
    try:
        p0, l0 = vf.finish(os.path.join(FIX, 'hearse_voxels_16.vox'), 'T10Side', kind='vehicle', pack='T10_HD', out=tmp, yaw=0)
        assert not p0 and any('not facing front' in t for lv, t in l0['qa'] if lv == 'FAIL'), l0['qa'][:2]
        p1, l1 = vf.finish(os.path.join(FIX, 'hearse_voxels_16.vox'), 'T10Front', kind='vehicle', pack='T10_HD', out=tmp, yaw=270)
        assert not any('not facing front' in t for lv, t in l1['qa']), l1['qa'][:2]
        pp, lp = vf.finish(os.path.join(FIX, 'hearse_voxels_16.vox'), 'T10Prop', kind='prop', pack='T10_HD', out=tmp, yaw=0)
        assert not any('not facing front' in t for lv, t in lp['qa']), 'the facing rule is for vehicles only'
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_t11_ramp_limit():
    """a busy small model: full ramp over 0.50 -> a lighter ramp is used and logged; a plain block keeps the full ramp.
    qa's own limits are not changed."""
    tmp = tempfile.mkdtemp(prefix='vf_t11_')
    try:
        rng = np.random.RandomState(11)
        g = np.zeros((12, 10, 8), np.uint8)
        g[:, 0:10, :] = (rng.rand(12, 10, 8) * 3).astype(np.uint8) + 1          # three far-apart colours, mixed
        # steps on top so the full ramp has many top edges
        for x in range(0, 12, 2): g[x, 7 + (x // 2) % 3:10, :] = 0
        cols = {1: (200, 30, 30), 2: (30, 200, 30), 3: (30, 30, 200)}
        before = dict(qa.CATEGORIES)
        p, l = _finish_grid(g, cols, 'T11Busy', tmp, kind='prop', pack='T11_HD')
        assert l['ramp'] != 'full' or float(l['ramp_tried'][0].split()[-1]) <= 0.50, l['ramp_tried']
        assert any(t.startswith('ramp: ') for lv, t in l['qa']), 'ramp choice not logged in the QA block'
        q = np.zeros((16, 16, 16), np.uint8); q[:] = 1
        p2, l2 = _finish_grid(q, {1: (150, 150, 150)}, 'T11Plain', tmp, kind='prop', pack='T11_HD')
        assert l2['ramp'] == 'full', l2['ramp_tried']
        assert dict(qa.CATEGORIES) == before
        return l['ramp'], l['ramp_tried']
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_t12_qa_block_replaced():
    tmp = tempfile.mkdtemp(prefix='vf_t12_')
    try:
        q = np.zeros((16, 16, 16), np.uint8); q[:] = 1
        for _ in range(3):
            _finish_grid(q, {1: (120, 90, 60)}, 'T12A', tmp, kind='prop', pack='T12_HD')
        _finish_grid(q, {1: (60, 90, 120)}, 'T12B', tmp, kind='prop', pack='T12_HD')
        qs = open(os.path.join(tmp, 'T12_HD', 'QA_summary.txt'), encoding='utf-8').read()
        assert qs.count('QA T12A') == 1 and qs.count('QA T12B') == 1, qs[:300]
        assert '2 models, 0 FAIL' in qs.splitlines()[0], qs.splitlines()[0]
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_t13_auto_yaw_and_lines():
    tmp = tempfile.mkdtemp(prefix='vf_t13_')
    try:
        p, l = vf.finish(os.path.join(FIX, 'hearse_voxels_16.vox'), 'T13Nose', kind='vehicle', pack='T13_HD', out=tmp,
                         yaw='auto', nose='right', notes=['UNPAINTED: front-picture colours'])
        assert l['yaw'] == 270 and p, (l['yaw'], l['qa'][:2])
        qs = open(os.path.join(tmp, 'T13_HD', 'QA_summary.txt'), encoding='utf-8').read()
        assert '[NOTE] UNPAINTED: front-picture colours' in qs, qs[:400]
        p2, l2 = vf.finish(os.path.join(FIX, 'hearse_voxels_16.vox'), 'T13Unk', kind='vehicle', pack='T13_HD', out=tmp, yaw='auto')
        assert l2['yaw'] == 90, l2['yaw']
        assert any(lv == 'WARN' and 'nose end not checked' in t for lv, t in l2['qa']), l2['qa'][:3]
        p3, l3 = vf.finish(os.path.join(FIX, 'hearse_voxels_16.vox'), 'T13Warn', kind='vehicle', pack='T13_HD', out=tmp,
                           yaw=270, warns=['test warn'])
        assert ('WARN', 'test warn') in [tuple(x) for x in l3['qa']]
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _car_body():
    """a 12 x 8 x 30 'car' in the pack frame (x, y up, z), body index 1, cabin on top, a wing mirror below the cabin top"""
    g = np.zeros((14, 12, 30), np.uint8)
    g[1:13, 0:5, :] = 1                  # body
    g[2:12, 5:8, 6:22] = 1               # cabin, top at y = 7
    g[0, 5:7, 21] = 1                    # wing mirror on the side, top y 6 < cabin top 7 beside it
    return g


def test_t14_spike_prune():
    tmp = tempfile.mkdtemp(prefix='vf_t14_')
    try:
        g = _car_body()
        g[9, 8:12, 8] = 2                # a 1-voxel antenna, 4 tall, on the cabin roof right of the middle
        p, l = _finish_grid(g, {1: (25, 25, 28), 2: (160, 160, 165)}, 'T14Car', tmp, kind='vehicle', symmetric='x')
        assert l['spikes_pruned'] == [1, 4], l['spikes_pruned']
        assert any(lv == 'NOTE' and 'pruned 1 thin spike' in t for lv, t in l['qa']), l['qa']
        out, _ = _read_pack(tmp, 'AI_HD', 'T14Car')
        occ = out > 0
        assert occ.shape[1] == 8, ('antenna still there (or a mirrored horn)', occ.shape)
        assert occ[0, 5:7].any() and occ[-1, 5:7].any(), 'the wing mirror (mirrored to both sides) is gone'
        # a pole holding a lamp up is not a spike: the lamp head is solid
        lamp = np.zeros((7, 40, 7), np.uint8); lamp[2:5, 0:2, 2:5] = 1; lamp[3, 2:34, 3] = 1; lamp[1:6, 34:38, 1:6] = 1
        _, l2 = _finish_grid(lamp, {1: (60, 60, 70)}, 'T14Lamp', tmp, kind='prop')
        assert l2['spikes_pruned'][0] == 0, l2['spikes_pruned']
        # a statue keeps a raised thin staff (not pruned for monuments)
        st = np.zeros((9, 40, 9), np.uint8); st[1:8, 0:30, 1:8] = 1; st[4, 30:38, 4] = 1
        _, l3 = _finish_grid(st, {1: (128, 128, 130)}, 'T14Statue', tmp, kind='statue')
        assert 'spikes_pruned' not in l3, l3.get('spikes_pruned')
        return 'antenna 4 voxels pruned, mirror and lamp pole kept'
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_t15_flatten():
    occ = np.zeros((10, 6, 10), bool); occ[:, :4, :] = True
    bases = [(25, 25, 28), (170, 170, 175), (200, 30, 30)]
    lab = np.full(occ.shape, -1, np.int32); lab[occ] = 0
    lab[3, 3, 3] = 1                     # one grey glare voxel on the black roof
    lab[6, 3, 6] = 2; lab[6, 3, 7] = 2   # a 2-voxel red light on the roof
    log = {}
    out = vf.flatten_faces(occ, lab.copy(), bases, log)
    assert out[3, 3, 3] == 0, 'grey speck on the roof stayed'
    assert out[6, 3, 6] == 2 and out[6, 3, 7] == 2, 'the red light was flattened'
    return 'grey speck flattened (%d cells), red light kept' % log['flattened']


# ------------------------------------------------------------------ runner

TESTS = [('T1 kit copies', test_t1_kit_copies), ('T2a pack lettering', test_t2_pack_lettering),
         ('T2b fixture marks', test_t2_fixture_marks), ('T3 round trip', test_t3_round_trip),
         ('T4 clean-up', test_t4_cleanup), ('T5 colours', test_t5_colours), ('T6 QA + READY', test_t6_qa_ready),
         ('T7 density', test_t7_density), ('T8 yaw', test_t8_yaw), ('T9 mirror after yaw', test_t9_mirror_after_yaw),
         ('T10 vehicle facing', test_t10_vehicle_facing), ('T11 ramp limit', test_t11_ramp_limit),
         ('T12 QA block replaced', test_t12_qa_block_replaced), ('T13 auto yaw + lines', test_t13_auto_yaw_and_lines),
         ('T14 spike prune', test_t14_spike_prune), ('T15 flatten', test_t15_flatten)]

if __name__ == '__main__':
    bad = 0
    print('vox_finish tests  (kit: %s)' % vf.KIT_DIR)
    for name, fn in TESTS:
        try:
            r = fn()
            print('PASS  %-20s %s' % (name, '' if r is None else r))
        except Exception as e:  # noqa: BLE001
            bad += 1
            print('FAIL  %-20s %s' % (name, e))
            traceback.print_exc(limit=2)
    print('%d of %d passed' % (len(TESTS) - bad, len(TESTS)))
    sys.exit(1 if bad else 0)
