# h3d_voxelize_sj.py - h3d_voxelize.py, unchanged, as a Local-Brain Blender script job (parts\89s_blendjobs.py).
# A script job's args must be plain names (no folders), and only <work>\out (or out\ under the run folder) comes back, so
# this sends the output there: the out.glb name (2nd argument) goes into $SJ_OUT (Script-Worker.ps1 sets it), or out\ under
# the folder Blender runs in (the Dell's own run), and the .vox lands next to it as usual. Everything else is h3d_voxelize.py.
# Dec 3 (voxel pipeline 1b): the queue's voxel finish makes the cubes from the PAINTED <name>_game.glb on another PC with it:
#   blender -b --factory-startup --python h3d_voxelize_sj.py -- <name>_game.glb <name>_voxels_16.glb 16 tex cut.png
import os, sys, runpy

i = sys.argv.index('--') if '--' in sys.argv else len(sys.argv)
argv = sys.argv[i + 1:]
if len(argv) < 3:
    print('usage: blender -b --factory-startup --python h3d_voxelize_sj.py -- in.glb out.glb voxels_per_metre [tex] [picture]')
    sys.exit(1)
out = os.environ.get('SJ_OUT') or os.path.join(os.getcwd(), 'out')
os.makedirs(out, exist_ok=True)
argv[1] = os.path.join(out, os.path.basename(argv[1]))
sys.argv = sys.argv[:i] + ['--'] + argv
print('h3d_voxelize_sj: writing %s' % argv[1])
runpy.run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'h3d_voxelize.py'), run_name='__main__')
