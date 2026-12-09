# glia_render_setup.py - runs inside Blender before a Glia render chunk (runner blender-render in Tools\Glia-Worker.ps1, Glia Phase 2,
# Nov 27 2026). Stops with a clear error when the .blend points at a texture / linked file that is not there (no pink renders on
# one PC), picks CPU or GPU for Cycles (GPU: OptiX, else CUDA, only on the cards GLIA_GPUS names), sets samples and PNG output.
# Settings come from the worker as environment variables: GLIA_DEVICE (cpu|gpu), GLIA_GPUS (card words, comma), GLIA_SAMPLES (0 = file).
import os
import bpy

sc = bpy.context.scene
dev = (os.environ.get('GLIA_DEVICE') or 'cpu').lower()
only = [w.strip().lower() for w in (os.environ.get('GLIA_GPUS') or '').split(',') if w.strip()]
try: samples = int(os.environ.get('GLIA_SAMPLES') or 0)
except ValueError: samples = 0

missing = []
for im in bpy.data.images:
    if im.source in ('FILE', 'SEQUENCE', 'MOVIE') and not im.packed_file and im.filepath:
        p = bpy.path.abspath(im.filepath)
        if not os.path.exists(p): missing.append(im.filepath)
for lib in bpy.data.libraries:
    if not os.path.exists(bpy.path.abspath(lib.filepath)): missing.append(lib.filepath)
if missing:
    raise RuntimeError('GLIA: the .blend needs files that are not packed: %s (File > External Data > Pack Resources, then save)'
                       % ', '.join(sorted(set(missing))[:8]))

eng = sc.render.engine
used = 'CPU'
if eng == 'CYCLES':
    if samples > 0: sc.cycles.samples = samples
    if dev == 'gpu':
        prefs = bpy.context.preferences.addons['cycles'].preferences
        names = []
        for kind in ('OPTIX', 'CUDA'):
            try: prefs.compute_device_type = kind
            except TypeError: continue
            try: prefs.refresh_devices()
            except AttributeError: prefs.get_devices()
            pick = [d.name for d in prefs.devices if d.type == kind and (not only or any(w in d.name.lower() for w in only))]
            if pick:
                for d in prefs.devices: d.use = d.type == kind and d.name in pick
                names = pick; used = '%s %s' % (kind, ', '.join(pick)); break
        if not names: raise RuntimeError('GLIA: no allowed GPU found for Cycles (allowed: %s)' % (', '.join(only) or 'any'))
        sc.cycles.device = 'GPU'
    else:
        sc.cycles.device = 'CPU'
sc.render.use_overwrite = True
sc.render.use_placeholder = False
sc.render.use_file_extension = True
sc.render.image_settings.file_format = 'PNG'
print('GLIA: engine %s, device %s, samples %s, %dx%d %d%%, frames %d-%d in the file'
      % (eng, used, getattr(sc.cycles, 'samples', '-') if eng == 'CYCLES' else '-', sc.render.resolution_x, sc.render.resolution_y,
         sc.render.resolution_percentage, sc.frame_start, sc.frame_end), flush=True)
