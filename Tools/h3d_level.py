# h3d_level.py (Nov 27, code chat) - stand a tilted prop up straight, the same way Unity's LocalAIWorldProps.cs Level() v7
# does it (Nov 20), so every file made in Blender (clean.glb, _game, _textured, voxels, 6-view paint) is already upright.
# Pixal3D / TRELLIS.2 props often come out tipped 10-33 degrees toward the camera (workbench 14.5, picnic table 16.6,
# water trough 32.7, charging dock 20.6). The method: the biggest flat surface that faces up (table top, seat, water, rim):
# the area-weighted mean of the triangle normals near "up", narrowed 40 -> 20 -> 10 -> 6 degrees. Things with no flat top
# (under 1% of the surface: cones, lamp posts) are left alone, and so is a top tilted under 1.5 or over 40 degrees.
# Pure numpy (no bpy), so Tools\tests\levelling tests it without Blender. Blender is Z-up: "up" is +Z here.
import numpy as np

UP = np.array((0.0, 0.0, 1.0))


def estimate(tris):
    """tris: (n, 3, 3) triangle corners. Returns (est_up, tilt_deg, flat_share): the flat top's normal, its angle to +Z
    and the share of the surface (by area) within 6 degrees of it."""
    tris = np.asarray(tris, np.float64)
    if len(tris) == 0: return UP.copy(), 0.0, 0.0
    cr = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
    m = np.linalg.norm(cr, axis=1); ok = m > 1e-12
    nrm = cr[ok] / m[ok, None]; ar = 0.5 * m[ok]; total = ar.sum()
    est = UP.copy()
    if len(nrm) == 0 or total <= 0: return est, 0.0, 0.0
    for tol in (40.0, 20.0, 10.0, 6.0):
        sel = nrm @ est > np.cos(np.radians(tol))
        s = (nrm[sel] * ar[sel, None]).sum(axis=0)
        if s @ s < 1e-20: break
        est = s / np.linalg.norm(s)
    flat = float(ar[nrm @ est > np.cos(np.radians(6.0))].sum() / total)
    tilt = float(np.degrees(np.arccos(np.clip(est @ UP, -1.0, 1.0))))
    return est, tilt, flat


def rotation_to_up(v):
    """3x3 matrix that turns unit vector v onto +Z by the shortest way (Rodrigues)"""
    v = np.asarray(v, np.float64); v = v / np.linalg.norm(v)
    ax = np.cross(v, UP); s = np.linalg.norm(ax); c = float(v @ UP)
    if s < 1e-12: return np.eye(3) if c > 0 else np.diag((1.0, -1.0, -1.0))
    k = ax / s; K = np.array(((0, -k[2], k[1]), (k[2], 0, -k[0]), (-k[1], k[0], 0)))
    return np.eye(3) + s * K + (1 - c) * (K @ K)


def decide(tris, min_flat=0.01, min_tilt=1.5, max_tilt=40.0):
    """(R or None, tilt_deg, flat_share, why). R is None when the prop is left as it is (same rules as Unity)."""
    est, tilt, flat = estimate(tris)
    if flat < min_flat: return None, tilt, flat, 'no flat top (%.1f%% of the surface)' % (100 * flat)
    if tilt < min_tilt: return None, tilt, flat, 'already straight'
    if tilt > max_tilt: return None, tilt, flat, 'top tilted over %.0f degrees, left alone' % max_tilt
    return rotation_to_up(est), tilt, flat, 'levelled'


def euler_xyz_deg(R):
    """the same turn as Blender XYZ Euler angles in degrees (for frame.json)"""
    sy = -R[2, 0]
    y = np.arcsin(np.clip(sy, -1, 1))
    if abs(np.cos(y)) > 1e-6: x = np.arctan2(R[2, 1], R[2, 2]); z = np.arctan2(R[1, 0], R[0, 0])
    else: x = np.arctan2(-R[1, 2], R[1, 1]); z = 0.0
    return [round(float(np.degrees(a)), 2) for a in (x, y, z)]


def prop_fix(name, path):
    """Unity's per-prop override line for this name in Tools/Unity/prop_fix.txt: 'nolevel', 'manual' (rx ry rz, which
    Unity applies itself), or None"""
    try:
        for l in open(path, encoding='utf-8'):
            t = l.split('#')[0].split()
            if len(t) >= 2 and t[0] == name: return 'nolevel' if t[1] == 'nolevel' else ('manual' if len(t) >= 4 else None)
    except OSError: pass
    return None
