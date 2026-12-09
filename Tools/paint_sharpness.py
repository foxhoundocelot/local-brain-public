# paint_sharpness.py - sharpness score of painted-model renders (Dec 8, blender-paint chat), for the paint check.
# Score = variance of the Laplacian over the object's pixels (higher = sharper), the usual blur measure; the transparent
# background is left out, so it compares the paint, not the outline. Runs with Blender's own Python (numpy inside):
#   blender.exe -b --factory-startup --python paint_sharpness.py -- render1.png [render2.png ...]
# prints one line per picture: "<score>  <file>". Compare versions of the SAME model rendered the same way.
import bpy, sys, numpy as np
for path in sys.argv[sys.argv.index('--') + 1:]:
    im = bpy.data.images.load(path); w, h = im.size
    px = np.array(im.pixels[:], np.float32).reshape(h, w, im.channels)
    g = px[:, :, :3] @ np.array([0.299, 0.587, 0.114], np.float32)
    a = px[:, :, 3] > 0.99 if im.channels == 4 else g < 0.97
    lap = -4 * g + np.roll(g, 1, 0) + np.roll(g, -1, 0) + np.roll(g, 1, 1) + np.roll(g, -1, 1)
    inner = a & np.roll(a, 2, 0) & np.roll(a, -2, 0) & np.roll(a, 2, 1) & np.roll(a, -2, 1)   # not the outline itself
    print("%.2f  %s" % (lap[inner].var() * 1e4, path), flush=True)
    bpy.data.images.remove(im)
