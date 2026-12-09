# swatch.py <before.glb> <after.glb> <out.png> - the Foliage recolour plug-in's before/after picture: the base-colour paint of the
# model before and after, side by side (no 3D render needed, so it is instant). Uses read_glb from recolor.py beside it.
import sys, os, io
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from recolor import read_glb
from PIL import Image, ImageDraw


def first_image(p):
    j, b = read_glb(p)
    for im in j.get('images') or []:
        if 'bufferView' not in im: continue
        v = j['bufferViews'][im['bufferView']]
        return Image.open(io.BytesIO(b[v.get('byteOffset', 0): v.get('byteOffset', 0) + v['byteLength']])).convert('RGB')
    return None


a, b, out = sys.argv[1:4]
A, B = first_image(a), first_image(b)
if A is None or B is None: raise SystemExit('no paint picture inside the model')
S = 256; sheet = Image.new('RGB', (S * 2 + 30, S + 34), (38, 34, 58)); d = ImageDraw.Draw(sheet)
sheet.paste(A.resize((S, S)), (10, 26)); sheet.paste(B.resize((S, S)), (S + 20, 26))
d.text((10, 6), 'before', fill=(255, 255, 255)); d.text((S + 20, 6), 'after: ' + os.path.basename(b)[:40], fill=(255, 255, 255))
sheet.save(out); print('swatch', out)
