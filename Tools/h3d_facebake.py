# h3d_facebake.py - one texture per facial expression for a clerk-style character, no Blender, no AI.
#   python h3d_facebake.py <cut.png> <albedo.png> <faces_dir> <name> <out_dir>
# The model's texture (made by h3d_texmesh.py) keeps the front picture as its top-left 1024x1024 tile, at the same
# scale. The faces job (Panel\parts\77_faces.py) made each expression from a head-and-shoulders crop of that same
# front picture. So each expression is pasted straight back where it came from - only the pixels that changed
# (eyes, brows, mouth), with a soft edge - and the model, its UVs and its rig stay exactly the same.
# Writes <out_dir>/<name>_face_<expr>.png for every <name>_<expr>.png found in faces_dir, plus faces.json.
import sys, os, json
import numpy as np
from PIL import Image, ImageFilter


def crop_box(cut_path):
    """the same square faces_crop() in 77_faces.py used: (left, top, S) in front-picture pixels"""
    im = Image.open(cut_path).convert('RGB'); w, h = im.size
    mask = im.convert('L').point(lambda v: 255 if v < 240 else 0)
    x0, y0, x1, y1 = mask.getbbox(); H = y1 - y0
    band = mask.crop((0, y0, w, y0 + int(H * 0.12))).getbbox() or (x0, 0, x1, 0)
    cx = (band[0] + band[2]) / 2.0; S = int(H * 0.38); top = int(y0 - H * 0.03)
    return int(cx - S / 2), top, S, (w, h)


def main(cut, albedo, faces_dir, name, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    left, top, S, (pw, ph) = crop_box(cut)
    alb = np.array(Image.open(albedo).convert('RGB')).astype(np.float32)
    T = alb.shape[1] // 2                                      # tile size (atlas is 2 tiles wide)
    sx, sy = T / pw, T / ph                                    # picture -> tile 0 scale (texmesh's fit_tile)
    # where the crop lands in the atlas
    ax0, ay0 = int(round(left * sx)), int(round(top * sy)); aw, ah = int(round(S * sx)), int(round(S * sy))
    base_path = os.path.join(faces_dir, '%s_bored.png' % name)
    base = np.array(Image.open(base_path).convert('RGB').resize((aw, ah), Image.LANCZOS)).astype(np.float32)
    # the atlas's own pixels in that square (to be safe, compare with these, not with the crop: the texture is the truth)
    gx0, gy0 = max(0, ax0), max(0, ay0); gx1, gy1 = min(T, ax0 + aw), min(alb.shape[0], ay0 + ah)
    # only paste inside the character: around the head the crop is white background in the picture, but in the atlas
    # those pixels were filled with hair/skin colour (texmesh's inward fill), so an edit that nudged the hair outline
    # pasted white streaks onto the hair (npc_cultist, Nov 15)
    cim = Image.open(cut).convert('L').crop((left, top, left + S, top + S)).resize((aw, ah), Image.LANCZOS)
    fg = cim.point(lambda v: 255 if v < 236 else 0).filter(ImageFilter.MinFilter(5)).filter(ImageFilter.GaussianBlur(1.5))
    fg = (np.array(fg).astype(np.float32) / 255.0)[..., None]
    made = {}
    for fn in sorted(os.listdir(faces_dir)):
        if not (fn.startswith(name + '_') and fn.endswith('.png')) or fn.endswith(('_faces_local.png', '_eyes.png')): continue
        expr = fn[len(name) + 1:-4]
        face = np.array(Image.open(os.path.join(faces_dir, fn)).convert('RGB').resize((aw, ah), Image.LANCZOS)).astype(np.float32)
        out = alb.copy()
        if expr != 'bored':
            diff = np.abs(face - base).max(2)                  # only what the expression changed
            m = Image.fromarray(((diff > 18) * 255).astype(np.uint8))
            m = m.filter(ImageFilter.MaxFilter(9)).filter(ImageFilter.GaussianBlur(3))
            a = (np.array(m).astype(np.float32) / 255.0)[..., None]
            a = a * fg
            region = out[gy0:gy1, gx0:gx1]
            fy0, fx0 = gy0 - ay0, gx0 - ax0
            f = face[fy0:fy0 + (gy1 - gy0), fx0:fx0 + (gx1 - gx0)]; aa = a[fy0:fy0 + (gy1 - gy0), fx0:fx0 + (gx1 - gx0)]
            out[gy0:gy1, gx0:gx1] = region * (1 - aa) + f * aa
            made[expr] = round(float(aa.mean()) * 100, 2)      # % of the face square that changed (sanity check)
            if made[expr] > 22:                                # a whole different head or a reframed shot, not an expression
                print('FACEBAKE-WARN %s: %s changed %.0f%% of the face square - not baked (redo that face)' % (name, expr, made[expr]))
                made[expr] = -made[expr]; continue
        else:
            made[expr] = 0.0
        Image.fromarray(out.clip(0, 255).astype(np.uint8)).save(os.path.join(out_dir, '%s_face_%s.png' % (name, expr)))
    info = {'name': name, 'atlas_rect_px': [ax0, ay0, aw, ah], 'atlas_size': [alb.shape[1], alb.shape[0]], 'faces': made}
    json.dump(info, open(os.path.join(out_dir, 'faces.json'), 'w'), indent=1)
    print('FACEBAKE ' + json.dumps(info))


if __name__ == '__main__':
    main(*sys.argv[1:6])
