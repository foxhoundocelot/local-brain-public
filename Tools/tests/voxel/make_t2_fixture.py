"""Builds the T2 fixture: t2_marks.glb, a plain box with two marks, in glTF axes (y up, front = +Z).
  front mark: a nub on the +Z face, high up, centred in x
  left mark : a fin on the +X face (the object's own left when it faces +Z), at the back half
Body 1.00 x 0.50 x 0.60 m (x, y, z). No textures; h3d_voxelize is run with a flat colour.
usage: python make_t2_fixture.py out.glb
"""
import json, struct, sys
import numpy as np


def box(x0, x1, y0, y1, z0, z1):
    v = np.array([[x, y, z] for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)], np.float32)
    # 8 corners, index = 4*ix + 2*iy + iz
    q = [(0, 1, 3, 2), (4, 6, 7, 5),      # -x, +x
         (0, 4, 5, 1), (2, 3, 7, 6),      # -y, +y
         (0, 2, 6, 4), (1, 5, 7, 3)]      # -z, +z
    t = []
    for a, b, c, d in q:
        t += [(a, b, c), (a, c, d)]
    return v, np.array(t, np.uint32)


def build():
    parts = [box(-0.50, 0.50, 0.00, 0.50, -0.30, 0.30),      # body
             box(-0.12, 0.12, 0.30, 0.45, 0.30, 0.45),       # front nub (+Z)
             box(0.50, 0.70, 0.05, 0.45, -0.28, -0.05)]      # left fin (+X), back half
    vs, ts, off = [], [], 0
    for v, t in parts:
        vs.append(v); ts.append(t + off); off += len(v)
    return np.concatenate(vs), np.concatenate(ts)


def write_glb(path, v, t):
    vb = v.astype('<f4').tobytes(); ib = t.astype('<u4').tobytes()
    bin_ = vb + ib
    bin_ += b'\0' * ((4 - len(bin_) % 4) % 4)
    gl = {"asset": {"version": "2.0", "generator": "voxpipe t2 fixture"},
          "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0, "name": "t2_marks"}],
          "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1}]}],
          "buffers": [{"byteLength": len(bin_)}],
          "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": len(vb), "target": 34962},
                          {"buffer": 0, "byteOffset": len(vb), "byteLength": len(ib), "target": 34963}],
          "accessors": [{"bufferView": 0, "componentType": 5126, "count": len(v), "type": "VEC3",
                         "min": v.min(0).tolist(), "max": v.max(0).tolist()},
                        {"bufferView": 1, "componentType": 5125, "count": t.size, "type": "SCALAR"}]}
    js = json.dumps(gl).encode(); js += b' ' * ((4 - len(js) % 4) % 4)
    out = struct.pack('<4sII', b'glTF', 2, 12 + 8 + len(js) + 8 + len(bin_))
    out += struct.pack('<I4s', len(js), b'JSON') + js + struct.pack('<I4s', len(bin_), b'BIN\0') + bin_
    open(path, 'wb').write(out)


if __name__ == '__main__':
    v, t = build()
    write_glb(sys.argv[1] if len(sys.argv) > 1 else 't2_marks.glb', v, t)
    print('t2 fixture:', len(v), 'verts', len(t), 'tris')
