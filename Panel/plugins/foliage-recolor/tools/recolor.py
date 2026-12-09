# Copied Dec 8 2026 from another chat's tools (recolor.py) into the Foliage recolour plug-in, unchanged below except one marked
# line: a paint picture with see-through parts (leaf cards) keeps them.
# Recolour a Tripo .glb's base-colour texture: leaves (greens) and wood (browns) to alien colours.
import json, struct, sys, io, numpy as np
from PIL import Image
def read_glb(p):
    f = open(p, 'rb').read()
    n = struct.unpack('<I', f[12:16])[0]; j = json.loads(f[20:20+n])
    o = 20 + n; bl = struct.unpack('<I', f[o:o+4])[0]; b = f[o+8:o+8+bl]
    return j, b
def write_glb(p, j, b):
    js = json.dumps(j, separators=(',', ':')).encode(); js += b' ' * ((4 - len(js) % 4) % 4)
    b += b'\0' * ((4 - len(b) % 4) % 4)
    out = struct.pack('<III', 0x46546C67, 2, 12 + 8 + len(js) + 8 + len(b))
    out += struct.pack('<II', len(js), 0x4E4F534A) + js + struct.pack('<II', len(b), 0x004E4942) + b
    open(p, 'wb').write(out)
def replace_view(j, b, vi, data):
    views = j['bufferViews']; v = views[vi]; old0 = v.get('byteOffset', 0); oldlen = v['byteLength']
    pad = (4 - len(data) % 4) % 4; data2 = data + b'\0' * pad
    nb = b[:old0] + data2 + b[old0 + oldlen + ((4 - oldlen % 4) % 4 if True else 0):] if False else None
    # rebuild buffer view by view to be safe
    parts = []; off = 0
    for i, w in enumerate(views):
        d = data if i == vi else b[w.get('byteOffset', 0): w.get('byteOffset', 0) + w['byteLength']]
        w['byteOffset'] = off; w['byteLength'] = len(d)
        parts.append(d); off += len(d)
        p = (4 - off % 4) % 4; parts.append(b'\0' * p); off += p
    nb = b''.join(parts); j['buffers'][0]['byteLength'] = len(nb)
    return nb
def hsv(a):
    im = Image.fromarray(a).convert('HSV'); return np.asarray(im).astype(np.float32)
def remap(img, leaf_h, wood_h, leaf_s=1.15, wood_s=1.1, extra=None):
    a = np.asarray(img.convert('RGB')); h = hsv(a); H, S, V = h[..., 0] * 360 / 255, h[..., 1], h[..., 2]
    leaf = (H > 55) & (H < 200) & (S > 18)
    wood = (~leaf) & (H >= 0) & (H <= 55) & (S > 8) & (V < 225)
    if extra: leaf |= extra(H, S, V)
    out = h.copy()
    # keep each region's shading: shift hue to target, keep relative hue jitter small
    out[..., 0][leaf] = ((leaf_h + (H[leaf] - np.median(H[leaf] if leaf.any() else [0])) * 0.3) % 360) * 255 / 360
    out[..., 1][leaf] = np.clip(S[leaf] * leaf_s + 20, 0, 255)
    out[..., 2][leaf] = np.clip(V[leaf] * 1.15 + 25, 0, 255)
    out[..., 0][wood] = ((wood_h + (H[wood] - np.median(H[wood] if wood.any() else [0])) * 0.3) % 360) * 255 / 360
    out[..., 1][wood] = np.clip(S[wood] * wood_s + 40, 0, 255)
    out[..., 2][wood] = np.clip(V[wood] * 1.15 + 10, 0, 255)
    return Image.fromarray(out.astype(np.uint8), 'HSV').convert('RGB'), leaf.mean(), wood.mean()
if __name__ == '__main__':
    src, dst, lh, wh = sys.argv[1], sys.argv[2], float(sys.argv[3]), float(sys.argv[4])
    j, b = read_glb(src)
    for im in j['images']:
        vi = im['bufferView']; v = j['bufferViews'][vi]
        raw = b[v.get('byteOffset', 0): v.get('byteOffset', 0) + v['byteLength']]
        img = Image.open(io.BytesIO(raw)); new, lf, wf = remap(img, lh, wh)
        if im.get('mimeType') != 'image/jpeg' and (img.mode in ('RGBA', 'LA', 'PA') or 'transparency' in img.info):
            new = new.convert('RGBA'); new.putalpha(img.convert('RGBA').getchannel('A'))      # plug-in change: leaf cut-outs keep their see-through parts
        bio = io.BytesIO(); new.save(bio, 'JPEG' if im.get('mimeType') == 'image/jpeg' else 'PNG', quality=92)
        b = replace_view(j, b, vi, bio.getvalue())
        print(src.split('/')[-1], 'leaf %.0f%% wood %.0f%%' % (lf * 100, wf * 100))
    write_glb(dst, j, b)
