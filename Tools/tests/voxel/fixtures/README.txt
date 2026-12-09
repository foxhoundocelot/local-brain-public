Fixtures for t_vox_finish.py (voxel pipeline phase 1a, Dec 3 2026)

t2_marks.glb              made by ..\make_t2_fixture.py. glTF axes (y up, front +Z). Body 1.0 x 0.5 x 0.6 m,
                          front nub on +Z (high, centred), fin on +X = the object's own left, back half.
t2_marks_voxels_16.vox    t2_marks.glb through the UNCHANGED Tools\h3d_voxelize.py (sha1 36F714C0...), on the Z440
                          (Blender 5.2), 16 per metre, flat colour c86428:
                          blender -b --factory-startup --python h3d_voxelize.py -- t2_marks.glb t2_marks_voxels_16.glb 16 c86428
                          -> 1440 voxels in a 19 x 12 x 8 grid, 1.3 s.
HospitalSign.vox          copy of VoxelCity_Landmarks_HD\vox\HospitalSign.vox (pack untouched), lettering
                          HOSPITAL / EMERGENCY on its front.
hearse_voxels_16.vox      copy of the VoxelCity batch's prop_vc_hearse_voxels_16.vox (h3d_voxelize, unpainted, 30 x 71 x 27,
                          nose on the model's left: yaw 270 faces it front). Phase 1b tests T9, T13 and t_queue_voxel.py.
