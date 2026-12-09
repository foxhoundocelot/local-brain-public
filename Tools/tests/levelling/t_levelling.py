# t_levelling.py - Nov 27, code chat. Tests Tools/h3d_level.py (the levelling h3d_pbr.py does with level=1) without Blender.
#   Made shapes: a tilted table (flat top), a cone (no flat top), a straight box, a 50-degree tilt (left alone), and the turn,
#   Euler angles and prop_fix.txt reading.
#   --real: also measures raw.glb of real props in C:\LocalAI\Queue\State and compares with the angle Unity's Level() logged
#   on Nov 20 (workbench 14.5, trough 32.7, charging dock 20.6). CPU only, a few seconds.
# Run: python t_levelling.py [--real]   (needs numpy)
import json, os, struct, sys
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
sys.path.insert(0, os.path.join(ROOT, 'Tools'))
import h3d_level as L

ok = bad = 0
def check(name, cond, extra=''):
    global ok, bad
    if cond: ok += 1; print('  ok   ' + name)
    else: bad += 1; print('  FAIL ' + name + ('  (' + str(extra) + ')' if extra else ''))

def rot(axis, deg):
    a = np.radians(deg); c, s = np.cos(a), np.sin(a)
    return {'x': np.array(((1, 0, 0), (0, c, -s), (0, s, c))), 'y': np.array(((c, 0, s), (0, 1, 0), (-s, 0, c))),
            'z': np.array(((c, -s, 0), (s, c, 0), (0, 0, 1)))}[axis]

def box(sx, sy, sz, z0=0.0):
    """closed box as triangles, normals outward"""
    v = np.array([(x, y, z) for x in (-sx, sx) for y in (-sy, sy) for z in (z0, z0 + sz)], float)
    i = lambda x, y, z: x * 4 + y * 2 + z
    quads = [(i(0,0,1), i(1,0,1), i(1,1,1), i(0,1,1)), (i(0,0,0), i(0,1,0), i(1,1,0), i(1,0,0)),
             (i(0,0,0), i(1,0,0), i(1,0,1), i(0,0,1)), (i(0,1,0), i(0,1,1), i(1,1,1), i(1,1,0)),
             (i(0,0,0), i(0,0,1), i(0,1,1), i(0,1,0)), (i(1,0,0), i(1,1,0), i(1,1,1), i(1,0,1))]
    t = []
    for a, b, c, d in quads: t += [(a, b, c), (a, c, d)]
    return v[np.array(t)]

def table():
    """a top 1.2 x 0.8 on four thin legs"""
    parts = [box(0.6, 0.4, 0.05, 0.75)] + [box(0.03, 0.03, 0.75) + np.array((x, y, 0)) for x in (-0.55, 0.55) for y in (-0.35, 0.35)]
    return np.concatenate(parts)

def cone(n=48):
    a = np.linspace(0, 2 * np.pi, n, endpoint=False); ring = np.stack((np.cos(a) * 0.1, np.sin(a) * 0.1, np.zeros(n)), 1)
    tip = np.array((0, 0, 3.0)); t = []
    for k in range(n):
        p, q = ring[k], ring[(k + 1) % n]; t.append((p, q, tip)); t.append((q, p, np.zeros(3)))
    return np.array(t)

def tilt_of(tris):
    return L.estimate(tris)[1]

print('== made shapes')
T = table()
for axis, deg in (('x', 14.5), ('y', -16.6), ('x', 32.7)):
    tt = T @ rot(axis, deg).T
    R, tilt, flat, why = L.decide(tt)
    check('table tilted %s %.1f: found %.1f' % (axis, deg, tilt), abs(tilt - abs(deg)) < 0.2 and why == 'levelled', why)
    after = tilt_of(tt @ R.T)
    check('  after the turn: %.2f deg' % after, after < 0.2)
    z = (tt @ R.T)[..., 2]; check('  legs point down again (top above legs)', np.percentile(z, 95) > np.percentile(z, 5))
R, tilt, flat, why = L.decide(T)
check('straight table left alone', R is None and why == 'already straight', (tilt, why))
plate = box(0.6, 0.4, 0.0005, 0.75)[:2]                                   # just a top, no sides
R, tilt, flat, why = L.decide(plate @ rot('x', 50).T)
check('a top tipped 50 degrees: left alone (outside the 40-degree search, like Unity)', R is None, (tilt, why))
R, tilt, flat, why = L.decide(T @ rot('x', 50).T)
print('     note: a whole table tipped 50 degrees finds its side (%.0f deg) - same as Unity; real props top out near 33' % tilt)
R, tilt, flat, why = L.decide(cone() @ rot('x', 20).T)
check('tilted cone: no flat top, left alone (flat %.2f%%)' % (100 * flat), R is None and 'no flat top' in why, (tilt, flat, why))
check('empty mesh: no crash', L.decide(np.zeros((0, 3, 3)))[0] is None)

print('== turn and angles')
for v in ((0, 0, 1), (0, 0, -1), (0.3, -0.2, 0.9), (1, 0, 0)):
    v = np.array(v, float); v /= np.linalg.norm(v); R = L.rotation_to_up(v)
    check('rotation_to_up %s' % np.round(v, 2), np.allclose(R @ v, (0, 0, 1), atol=1e-9) and np.allclose(R @ R.T, np.eye(3), atol=1e-9)
          and abs(np.linalg.det(R) - 1) < 1e-9)
for e in ((10, 0, 0), (0, -20, 0), (12, 7, -3)):
    M = rot('z', e[2]) @ rot('y', e[1]) @ rot('x', e[0])          # Blender XYZ Euler
    check('euler_xyz_deg %s' % (e,), np.allclose(L.euler_xyz_deg(M), e, atol=0.01), L.euler_xyz_deg(M))

print('== prop_fix.txt')
import tempfile
pf = os.path.join(tempfile.mkdtemp(), 'prop_fix.txt')
open(pf, 'w').write('# comment\nramp_a nolevel   # meant to slope\nsign_b 10 0 5\nodd_c\n')
check('nolevel', L.prop_fix('ramp_a', pf) == 'nolevel')
check('manual angles left to Unity', L.prop_fix('sign_b', pf) == 'manual')
check('not listed / bad line', L.prop_fix('odd_c', pf) is None and L.prop_fix('other', pf) is None)
check('no file', L.prop_fix('x', pf + '.missing') is None)
check('the real prop_fix.txt reads', L.prop_fix('nothing_here', os.path.join(ROOT, 'Tools', 'Unity', 'prop_fix.txt')) is None)

def glb_tris(path):
    """triangles of every mesh in a .glb, with the node transforms applied (minimal reader: POSITION + indices)"""
    with open(path, 'rb') as f: data = f.read()
    n = struct.unpack('<I', data[12:16])[0]; g = json.loads(data[20:20 + n]); o = 20 + n
    binlen = struct.unpack('<I', data[o:o + 4])[0]; B = data[o + 8:o + 8 + binlen]
    CT = {5126: np.float32, 5125: np.uint32, 5123: np.uint16, 5121: np.uint8}; NC = {'SCALAR': 1, 'VEC3': 3}
    def acc(i):
        a = g['accessors'][i]; bv = g['bufferViews'][a['bufferView']]; dt = np.dtype(CT[a['componentType']]); k = NC[a['type']]
        st = bv.get('byteStride') or dt.itemsize * k; off = bv.get('byteOffset', 0) + a.get('byteOffset', 0)
        raw = np.frombuffer(B, np.uint8, count=st * (a['count'] - 1) + dt.itemsize * k, offset=off)
        return np.lib.stride_tricks.as_strided(raw.view(np.uint8), (a['count'], k * dt.itemsize), (st, 1)).copy().view(dt).reshape(a['count'], k)
    def local(nd):
        if 'matrix' in nd: return np.array(nd['matrix'], float).reshape(4, 4).T
        M = np.eye(4); x, y, z, w = nd.get('rotation', (0, 0, 0, 1))
        Rq = np.array(((1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)), (2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)), (2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y))))
        M[:3, :3] = Rq * np.array(nd.get('scale', (1, 1, 1))); M[:3, 3] = nd.get('translation', (0, 0, 0)); return M
    out = []
    def walk(i, P):
        nd = g['nodes'][i]; M = P @ local(nd)
        if 'mesh' in nd:
            for pr in g['meshes'][nd['mesh']]['primitives']:
                V = acc(pr['attributes']['POSITION']).astype(float); V = V @ M[:3, :3].T + M[:3, 3]
                I = acc(pr['indices']).ravel() if 'indices' in pr else np.arange(len(V))
                out.append(V[I.reshape(-1, 3)])
        for c in nd.get('children', []): walk(c, M)
    for i in g['scenes'][g.get('scene', 0)]['nodes']: walk(i, np.eye(4))
    tris = np.concatenate(out)
    return tris[..., [0, 2, 1]] * np.array((1, -1, 1))       # glTF Y-up -> Blender Z-up (x, -z, y)

if '--real' in sys.argv:
    print('== real props (raw.glb, compared with what Unity Level() logged Nov 20)')
    S = r'C:\LocalAI\Queue\State'
    # the charging dock was re-made on Nov 21 00:24 (after Unity's Nov 20 log): the model Unity measured is in old\
    unity = {'base_water_trough': 32.7, r'base_charging_dock\old\20261121-002416-shape3d': 20.6}
    for name in ('base_workbench_modern', 'base_water_trough', 'base_water_trough_v2', 'base_charging_dock',
                 r'base_charging_dock\old\20261121-002416-shape3d', 'neon_street_lamp'):
        p = os.path.join(S, name, 'raw.glb')
        if not os.path.isfile(p): print('     (no raw.glb for %s)' % name); continue
        R, tilt, flat, why = L.decide(glb_tris(p))
        u = unity.get(name)
        print('     %-46s top tilted %5.1f deg, flat %4.1f%% -> %s%s' % (name, tilt, 100 * flat, why, '' if u is None else '   (Unity: %.1f)' % u))
        if u is not None: check('%s within 2 deg of Unity' % name, abs(tilt - u) < 2.0, tilt)
        if name.startswith('neon_street_lamp'): check('street lamp not turned much (left alone or under 5 deg)', R is None or tilt < 5, (tilt, why))

print('\n%d ok, %d failed' % (ok, bad))
sys.exit(1 if bad else 0)
