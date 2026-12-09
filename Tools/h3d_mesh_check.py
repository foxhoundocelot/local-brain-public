# h3d_mesh_check.py - quick geometry/texture checks on a finished asset, no AI needed.
#   blender.exe -b --factory-startup --python h3d_mesh_check.py -- model.glb [kind] [ref.png]
#   kind: character | creature | prop (default: guessed from the skeleton)
# Prints one line:  MESHCHECK {json}   and exits 0 (pass), 2 (fail) or 1 (could not check).
# Checks: flat card, stray objects, loose bits, floor slab, black speckle / unpainted texture, T-pose (characters).
import sys, json, math, bpy
import numpy as np
argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else sys.argv[1:]
src = argv[0]; kind = argv[1] if len(argv) > 1 else ''; ref = argv[2] if len(argv) > 2 else ''
if kind == 'auto': kind = ''
res = {'file': src, 'fails': [], 'warnings': [], 'stats': {}}
def fail(k, why): res['fails'].append(k); res['stats'][k + '_why'] = why
def warn(k, why): res['warnings'].append(k); res['stats'][k + '_why'] = why
try:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=src)
    sc = bpy.context.scene
    shapes = {pb.custom_shape for o in sc.objects if o.type == 'ARMATURE' for pb in o.pose.bones if pb.custom_shape}
    meshes = [o for o in sc.objects if o.type == 'MESH' and o not in shapes and not any(c.name == 'glTF_not_exported' for c in o.users_collection)]
    arm = next((o for o in sc.objects if o.type == 'ARMATURE'), None)
    if not meshes: raise RuntimeError('no mesh in the file')
    if not kind:
        names = [b.name for b in arm.data.bones] if arm else []
        kind = 'character' if 'LeftUpperArm' in names else ('creature' if arm else 'prop')
    res['kind'] = kind
    # ---- stray objects: the body is the mesh with the most vertices; any other mesh that is small or far bigger is suspect
    meshes.sort(key=lambda o: -len(o.data.vertices)); body = meshes[0]
    def wverts(o):
        m = np.array(o.matrix_world); v = np.empty(len(o.data.vertices) * 3); o.data.vertices.foreach_get('co', v)
        v = v.reshape(-1, 3); return v @ m[:3, :3].T + m[:3, 3]
    V = wverts(body); mn, mx = V.min(0), V.max(0); size = mx - mn
    stray = []
    for o in meshes[1:]:
        W = wverts(o); s = W.max(0) - W.min(0)
        if len(o.data.vertices) < 0.05 * len(V) or (s > size * 1.05).any(): stray.append('%s (%d verts, %.2f m)' % (o.name, len(o.data.vertices), s.max()))
    res['stats']['objects'] = [o.name for o in meshes]
    if stray: fail('stray_object', 'extra objects in the file: ' + ', '.join(stray))
    # glTF is Y-up but Blender imports it Z-up: height = z
    H = float(size[2]); res['stats']['size_m'] = [round(float(x), 3) for x in size]
    # ---- flat card: thinnest side vs widest (a billboard instead of a body)
    thin = float(min(size)) / max(1e-6, float(max(size))); res['stats']['thin_ratio'] = round(thin, 3)
    if thin < (0.15 if kind == 'character' else 0.03): fail('flat_card', 'thinnest side is %.0f%% of the widest' % (thin * 100))
    elif thin < 0.15: warn('thin', 'thinnest side is %.0f%% of the widest' % (thin * 100))
    # ---- loose bits: connected parts of the body mesh (welded by position) and how big they are
    me = body.data; nv = len(me.vertices)
    key = np.unique(np.round(V / max(H, 1e-6), 4), axis=0, return_inverse=True)[1].ravel()
    par = np.arange(key.max() + 1)
    def find(a):
        while par[a] != a: par[a] = par[par[a]]; a = par[a]
        return a
    E = np.empty(len(me.edges) * 2, dtype=np.int64); me.edges.foreach_get('vertices', E); E = key[E.reshape(-1, 2)]
    for a, b in E:
        ra, rb = find(a), find(b)
        if ra != rb: par[ra] = rb
    roots = np.array([find(k) for k in key]); _, cnt = np.unique(roots, return_counts=True); cnt = np.sort(cnt)[::-1]
    loose = int((cnt[1:] > 0).sum()); loose_share = float(cnt[1:].sum()) / nv
    res['stats']['parts'] = int(len(cnt)); res['stats']['loose_vert_pct'] = round(loose_share * 100, 2)
    if loose_share > 0.04: warn('loose_bits', '%d loose pieces holding %.1f%% of the vertices' % (loose, loose_share * 100))
    # ---- floor slab: the bottom band is much wider than the body just above it
    z = V[:, 2] - mn[2]
    band = V[z < 0.04 * H]; above = V[(z > 0.08 * H) & (z < 0.3 * H)]
    if len(band) > 20 and len(above) > 20:
        r = float(np.ptp(band[:, :2], 0).max() / max(1e-6, np.ptp(above[:, :2], 0).max()))
        res['stats']['floor_ratio'] = round(r, 2)
        if r > 1.45 and kind != 'prop': fail('floor_slab', 'the bottom is %.1fx wider than the body above it' % r)
    # ---- texture: sample the base colour over the surface (area-weighted) and look for black speckle / unpainted grey
    img = None
    for s in body.material_slots:
        if s.material and s.material.use_nodes:
            for n in s.material.node_tree.nodes:
                if n.type == 'TEX_IMAGE' and n.image: img = n.image; break
        if img: break
    LUM = np.array([0.2126, 0.7152, 0.0722])
    def ref_grey():
        # grey share of the picture the model was made from (<name>_cut.png next to the model, or the ref argument)
        import os, glob
        r = ref or next(iter(sorted(glob.glob(os.path.join(os.path.dirname(src), '*_cut.png')))), '')
        if not r or not os.path.isfile(r): return None
        im = bpy.data.images.load(r); w, h = im.size; p = np.empty(w * h * 4, dtype=np.float32); im.pixels.foreach_get(p); p = p.reshape(-1, 4)
        # Nov 22 (audit S20): share of the OBJECT, not of the whole frame - cut.png has no alpha, so the white background was
        # in the total (care station: picture 7% grey reported, ~24% real -> a false "unpainted" warning for the review).
        # BiRefNet's mask (<stem>_mask.png) when it belongs to the picture, else everything that is not near-white.
        keep = p[:, 3] > 0.5
        mf = os.path.splitext(r)[0] + '_mask.png'
        mm = None
        if os.path.isfile(mf) and os.path.getmtime(mf) >= os.path.getmtime(r) - 120:
            mi = bpy.data.images.load(mf)
            if tuple(mi.size) == (w, h):
                mm = np.empty(w * h * 4, dtype=np.float32); mi.pixels.foreach_get(mm); mm = mm.reshape(-1, 4)[:, :3].mean(1) > 0.5
        keep &= mm if mm is not None else (p[:, :3].min(1) < 0.94)
        res['stats']['ref_mask'] = 'birefnet' if mm is not None else 'not white'
        p = p[keep][:, :3]
        if len(p) < 100: return None
        res['stats']['ref'] = os.path.basename(r)
        l = p @ LUM; sa = p.max(1) - p.min(1)
        return float(((sa < 0.02) & (l > 0.35) & (l < 0.85)).mean())
    def judge(lum, sat, speck, where, hard=True):
        dark = float((lum < 0.03).mean()); grey = float(((sat < 0.02) & (lum > 0.35) & (lum < 0.85)).mean())
        res['stats'].update(colour_from=where, dark_pct=round(dark * 100, 2), speckle_pct=round(speck * 100, 2), flat_grey_pct=round(grey * 100, 2))
        if speck > 0.015: (fail if hard else warn)('black_speckle', '%.1f%% of the surface is black holes in the colours' % (speck * 100))
        rg = ref_grey()
        if rg is not None: res['stats']['ref_grey_pct'] = round(rg * 100, 2)
        if grey > (rg if rg is not None else 0.0) + 0.05:
            warn('unpainted', '%.0f%% of the surface is flat grey, the picture has %s' % (grey * 100, ('%.0f%%' % (rg * 100)) if rg is not None else 'no reference to compare'))
    if img is not None and me.uv_layers:
        w, h = img.size; px = np.empty(w * h * 4, dtype=np.float32); img.pixels.foreach_get(px); px = px.reshape(h, w, 4)[..., :3]
        me.calc_loop_triangles(); T = np.empty(len(me.loop_triangles) * 3, dtype=np.int64); me.loop_triangles.foreach_get('loops', T); T = T.reshape(-1, 3)
        TV = np.empty(len(me.loop_triangles) * 3, dtype=np.int64); me.loop_triangles.foreach_get('vertices', TV); TV = TV.reshape(-1, 3)
        UV = np.empty(len(me.loops) * 2, dtype=np.float32); me.uv_layers.active.data.foreach_get('uv', UV); UV = UV.reshape(-1, 2)
        P = V[TV]; area = 0.5 * np.linalg.norm(np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0]), axis=1)
        rng = np.random.default_rng(1); N = 60000
        ti = rng.choice(len(T), N, p=area / area.sum()); r1 = np.sqrt(rng.random(N)); r2 = rng.random(N)
        bc = np.stack([1 - r1, r1 * (1 - r2), r1 * r2], 1)
        uv = (UV[T[ti]] * bc[:, :, None]).sum(1) % 1.0
        iy = np.clip((uv[:, 1] * h).astype(int), 2, h - 3); ix = np.clip((uv[:, 0] * w).astype(int), 2, w - 3)
        c = px[iy, ix]; lum = c @ LUM
        nb = np.stack([px[iy + dy, ix + dx] for dy, dx in ((-2, 0), (2, 0), (0, -2), (0, 2))], 1) @ LUM
        res['stats'].update(texture=img.name, tex_size=[w, h])
        judge(lum, c.max(1) - c.min(1), float(((lum < 0.03) & (nb.max(1) > 0.25)).mean()), 'texture')
    elif me.color_attributes:
        ca = me.color_attributes.active_color or me.color_attributes[0]
        C = np.empty(len(ca.data) * 4, dtype=np.float32); ca.data.foreach_get('color', C); C = C.reshape(-1, 4)[:, :3]
        if ca.domain == 'CORNER':          # average the corners onto the vertices
            LV = np.empty(len(me.loops), dtype=np.int64); me.loops.foreach_get('vertex_index', LV)
            acc = np.zeros((nv, 3)); np.add.at(acc, LV, C); n = np.bincount(LV, minlength=nv)[:, None]; C = acc / np.maximum(n, 1)
        C = np.clip(C, 0, 1) ** (1 / 2.2) if ca.data_type == 'FLOAT_COLOR' else C     # linear -> display, like the texture path
        lum = C @ LUM; Ev = np.empty(len(me.edges) * 2, dtype=np.int64); me.edges.foreach_get('vertices', Ev); Ev = Ev.reshape(-1, 2)
        nbmax = np.zeros(nv); np.maximum.at(nbmax, Ev[:, 0], lum[Ev[:, 1]]); np.maximum.at(nbmax, Ev[:, 1], lum[Ev[:, 0]])
        judge(lum, C.max(1) - C.min(1), float(((lum < 0.03) & (nbmax > 0.25)).mean()), 'vertex colours', hard=False)
    elif kind != 'prop': warn('no_colour', 'no texture or vertex colours on the body')
    # ---- T-pose: characters whose arms stick out sideways in the rest pose and have no clip to bring them down
    if arm and kind == 'character':
        bn = {b.name: b for b in arm.data.bones}; mw = arm.matrix_world
        ang = []
        for s in ('Left', 'Right'):
            if s + 'UpperArm' in bn and s + 'Hand' in bn:
                a = mw @ bn[s + 'UpperArm'].head_local; hnd = mw @ bn[s + 'Hand'].head_local; d = hnd - a
                ang.append(math.degrees(math.acos(max(-1, min(1, -d.z / max(1e-6, d.length))))))     # 0 = straight down, 90 = sideways
        clips = [a.name for a in bpy.data.actions]
        # the hands of the skeleton must be where the mesh's hands are (the far left/right ends of the arms)
        off = []
        for s_, sg in (('Left', 1), ('Right', -1)):
            if s_ + 'Hand' not in bn: continue
            hp = np.array(mw @ bn[s_ + 'Hand'].head_local); up = V[V[:, 2] > mn[2] + 0.35 * H]
            tip = up[np.argmax(sg * up[:, 0])] if sg * hp[0] > 0 else up[np.argmin(sg * up[:, 0])]
            if s_ + 'LowerArm' in bn and np.linalg.norm(tip - np.array(mw @ bn[s_ + 'LowerArm'].head_local)) < 0.10 * H:
                continue                       # the widest point is a puffy sleeve at the elbow, not the hand
            off.append(float(abs(tip[0] - hp[0]) / H))
        res['stats']['hand_offset_pct'] = [round(o * 100) for o in off]
        if off and max(off) > 0.12: fail('skeleton_mismatch', 'a hand bone is %.0f%% of the height away from the mesh hand: the arms will stretch' % (max(off) * 100))
        res['stats'].update(arm_angle_deg=[round(x) for x in ang], clips=clips)
        if ang and min(ang) > 60:
            (warn if clips else fail)('t_pose', 'arms are %d deg from hanging down%s' % (min(ang), '' if clips else ' and the file has no animation to lower them'))
    res['ok'] = not res['fails']
except Exception as e:
    res['ok'] = None; res['error'] = str(e)[:300]
print('MESHCHECK ' + json.dumps(res))
sys.stdout.flush()
import os; os._exit(0 if res.get('ok') else (2 if res.get('ok') is False else 1))
