"""Live headless Blender E2E & adversarial regression tests for `yichen-worldforge-3d` ($0)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parents[1]
if str(SKILL_ROOT) not in sys.path:
    sys.path.insert(0, str(SKILL_ROOT))

from _core3d.hardware import find_blender_binary

BLENDER_BIN = find_blender_binary()


@unittest.skipIf(
    os.environ.get("BAS_SKIP_BLENDER") == "1" or not BLENDER_BIN,
    "Blender binary not found or BAS_SKIP_BLENDER=1",
)
class BlenderLiveE2ETests(unittest.TestCase):
    def _run_blender_script(self, script_path: Path, extra_args: list[str], expect_ok: bool = True) -> dict:
        env = dict(os.environ)
        env["WORLDFORGE_ROOT"] = str(SKILL_ROOT)
        cmd = [
            BLENDER_BIN,
            "--background",
            "--factory-startup",
            "--python-exit-code",
            "1",
            "--python",
            str(script_path),
            "--",
            *extra_args,
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=90, env=env)
        lines = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip().startswith("{")]
        if expect_ok:
            self.assertEqual(proc.returncode, 0, f"Blender failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}")
        else:
            self.assertNotEqual(proc.returncode, 0, f"Expected failure but got 0:\n{proc.stdout}")
        self.assertTrue(lines, f"No JSON line emitted:\n{proc.stdout}\nSTDERR:\n{proc.stderr}")
        return json.loads(lines[-1])

    def test_full_blender_compat_normalize_physics_and_engine_export(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            raw_glb = td_path / "dirty_raw.glb"
            clean_glb = td_path / "clean_norm.glb"
            rig_glb = td_path / "rigged_raw.glb"
            rig_clean_glb = td_path / "rigged_clean.glb"
            scene_blend = td_path / "master_scene.blend"
            engine_glb = td_path / "godot_export.glb"

            # Setup fixtures covering static dirty prop, legitimate Icosphere, rigged character with skin+action,
            # linked meshes, shape keys, nested collection, scaled parent grounding, quaternion animation,
            # solid-cube camera trap, dynamic obstacle, and layer ownership checks
            setup_script = td_path / "setup_fixtures.py"
            setup_script.write_text(
                f"""
import json, math, sys
sys.path.insert(0, {str(SKILL_ROOT)!r})
import bmesh, bpy
from mathutils import Euler, Quaternion
from _core3d.compat_bpy import probe_compat_shim
from _core3d.asset_ops import ensure_collection, link_only

def make_cube(name, size, loc, col, rough=0.1):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co.x *= size[0]; v.co.y *= size[1]; v.co.z *= size[2]
    me = bpy.data.meshes.new(name + '_m')
    bm.to_mesh(me); bm.free()
    o = bpy.data.objects.new(name, me)
    o.location = loc
    mat = bpy.data.materials.new(name + '_mat')
    mat.use_nodes = True
    bsdf = next(n for n in mat.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
    bsdf.inputs['Roughness'].default_value = rough
    o.data.materials.append(mat)
    link_only(o, col)
    return o

# Fixture A: dirty GLB with parent trap + legitimate textured Icosphere prop (must NOT be deleted!)
bpy.ops.wm.read_factory_settings(use_empty=True)
compat = probe_compat_shim(bpy)
c_raw = ensure_collection(bpy, 'Raw')
parent = bpy.data.objects.new('DIRTY_PARENT', None)
c_raw.objects.link(parent)
parent.location = (2.0, -1.0, 5.0)
parent.rotation_euler = Euler((0, 0, -math.pi/2), 'XYZ')
parent.scale = (0.01, 0.01, 0.01)
prop = make_cube('HeroCrate', (100.0, 100.0, 200.0), (0, 0, 100.0), c_raw, rough=0.08)
prop.parent = parent
ico = make_cube('Icosphere', (40.0, 40.0, 40.0), (80.0, 0, 20.0), c_raw, rough=0.5)
ico.parent = parent
for o in bpy.context.scene.objects:
    o.select_set(True)
bpy.ops.export_scene.gltf(filepath={str(raw_glb)!r}, export_format='GLB', use_selection=True)

# Fixture B: Rigged character with ARMATURE + skin + skeletal animation + stray un-textured Icosphere.001 helper
bpy.ops.wm.read_factory_settings(use_empty=True)
c_rig = ensure_collection(bpy, 'RigRaw')
arm_data = bpy.data.armatures.new('CharArm')
arm_obj = bpy.data.objects.new('CharArm', arm_data)
c_rig.objects.link(arm_obj)
bpy.context.view_layer.objects.active = arm_obj
bpy.ops.object.mode_set(mode='EDIT')
eb = arm_data.edit_bones.new('Root')
eb.head = (0.0, 0.0, 0.0)
eb.tail = (0.0, 0.0, 1.0)
bpy.ops.object.mode_set(mode='OBJECT')

body = make_cube('CharBody', (0.6, 0.4, 2.0), (0.0, 0.0, 1.0), c_rig, rough=0.5)
vg = body.vertex_groups.new(name='Root')
vg.add(list(range(len(body.data.vertices))), 1.0, 'REPLACE')
mod = body.modifiers.new('Armature', 'ARMATURE')
mod.object = arm_obj
body.parent = arm_obj

# Animate pose bone
pb = arm_obj.pose.bones['Root']
pb.rotation_mode = 'QUATERNION'
pb.rotation_quaternion = Quaternion((1, 0, 0, 0))
pb.keyframe_insert(data_path='rotation_quaternion', frame=1)
pb.rotation_quaternion = Quaternion((0.9239, 0, 0, 0.3827))
pb.keyframe_insert(data_path='rotation_quaternion', frame=10)

# Stray un-textured AI rigger helper Icosphere (SHOULD be deleted)
bm_s = bmesh.new(); bmesh.ops.create_icosphere(bm_s, radius=0.05)
me_s = bpy.data.meshes.new('Icosphere.001_m'); bm_s.to_mesh(me_s); bm_s.free()
stray = bpy.data.objects.new('Icosphere.001', me_s)
c_rig.objects.link(stray)

for o in bpy.context.scene.objects:
    o.select_set(True)
bpy.ops.export_scene.gltf(filepath={str(rig_glb)!r}, export_format='GLB', use_selection=True, export_skins=True, export_animations=True)

# Fixture C: Layered .blend with nested child collection under L30_props, scaled parent floating prop,
# valid QUATERNION rotation animation, and location-only QUATERNION camera
bpy.ops.wm.read_factory_settings(use_empty=True)
c00 = ensure_collection(bpy, 'L00_terrain')
c30 = ensure_collection(bpy, 'L30_props')
c30_sub = bpy.data.collections.new('L30_street_furniture')
c30.children.link(c30_sub)
c60 = ensure_collection(bpy, 'L60_camera')

make_cube('L00_ground', (60.0, 60.0, 1.0), (0, 0, -0.5), c00, rough=0.7)
parent_scaled = bpy.data.objects.new('L30_scaled_parent', None)
c30.objects.link(parent_scaled)
parent_scaled.scale = (1.0, 1.0, 2.0)

sign = make_cube('L30_floating_sign', (2.0, 0.3, 1.0), (0, 0, 3.0), c30_sub, rough=0.5)
sign.parent = parent_scaled
sign.rotation_mode = 'QUATERNION'
sign.rotation_quaternion = Quaternion((1, 0, 0, 0))
sign.keyframe_insert(data_path='rotation_quaternion', frame=1)
sign.rotation_quaternion = Quaternion((0.9239, 0, 0, 0.3827))
sign.keyframe_insert(data_path='rotation_quaternion', frame=10)

cd = bpy.data.cameras.new('L60_MainCam')
cam = bpy.data.objects.new('L60_MainCam', cd)
c60.objects.link(cam)
cam.rotation_mode = 'QUATERNION'  # location-only camera in QUATERNION mode must PASS verify_layers!
bpy.context.scene.camera = cam
bpy.context.scene.frame_start = 1
bpy.context.scene.frame_end = 10
for f in (1, 10):
    cam.location = (0.0, -10.0 - f * 0.2, 4.0)
    cam.keyframe_insert(data_path='location', frame=f)
bpy.ops.wm.save_as_mainfile(filepath={str(scene_blend)!r})
print(json.dumps({{'ok': True, 'compat': compat}}))
""",
                encoding="utf-8",
            )
            setup_res = self._run_blender_script(setup_script, [])
            self.assertTrue(setup_res["ok"])

            # 1) Static dirty prop + legitimate textured Icosphere -> Icosphere preserved, normalized to 1.8m!
            norm_res = self._run_blender_script(
                SKILL_ROOT / "modules/3d-asset-forge/scripts/normalize_asset.py",
                ["--input", str(raw_glb), "--output", str(clean_glb), "--target-height", "1.8"],
            )
            self.assertTrue(norm_res["ok"], norm_res)
            self.assertEqual(norm_res["removed_helpers"], [])
            self.assertEqual(norm_res["normalization"]["mesh_count"], 2)
            self.assertAlmostEqual(norm_res["normalization"]["height"], 1.8, places=2)
            self.assertAlmostEqual(norm_res["normalization"]["min_z"], 0.0, places=3)

            # 2) Rigged GLB -> preserves ARMATURE, skin, skeletal Action, removes stray Icosphere.001!
            rig_res = self._run_blender_script(
                SKILL_ROOT / "modules/3d-asset-forge/scripts/normalize_asset.py",
                ["--input", str(rig_glb), "--output", str(rig_clean_glb), "--target-height", "1.75"],
            )
            self.assertTrue(rig_res["ok"], rig_res)
            self.assertTrue(any(n.startswith("Icosphere") for n in rig_res["removed_helpers"]))
            self.assertEqual(rig_res["round_trip"]["post_armature_count"], 1)
            self.assertGreaterEqual(len(rig_res["round_trip"]["post_actions"]), 1)
            self.assertAlmostEqual(rig_res["normalization"]["height"], 1.75, places=2)

            # 3) verify_layers passes with location-only QUATERNION camera and nested L30_street_furniture
            layer_res = self._run_blender_script(
                SKILL_ROOT / "modules/3d-scene-assembly/scripts/verify_layers.py",
                ["--blend", str(scene_blend)],
            )
            self.assertTrue(layer_res["ok"], layer_res)

            # 4) run_physics_gate rejects misspelled collection AND catches floating prop in nested child collection
            bad_col_res = self._run_blender_script(
                SKILL_ROOT / "modules/3d-physics-qa/scripts/run_physics_gate.py",
                ["--blend", str(scene_blend), "--check-collection", "L30_typo"],
                expect_ok=False,
            )
            self.assertFalse(bad_col_res["ok"])
            self.assertIn("grounding_error", bad_col_res)

            # Fails on floating prop under scaled parent before auto-heal
            self._run_blender_script(
                SKILL_ROOT / "modules/3d-physics-qa/scripts/run_physics_gate.py",
                ["--blend", str(scene_blend), "--check-collection", "L30_props"],
                expect_ok=False,
            )

            # Auto-heal drops scaled-parent prop cleanly in world space (gap_m == 0.0, NOT pushed through floor!)
            heal_res = self._run_blender_script(
                SKILL_ROOT / "modules/3d-physics-qa/scripts/run_physics_gate.py",
                ["--blend", str(scene_blend), "--check-collection", "L30_props", "--auto-heal"],
            )
            self.assertTrue(heal_res["ok"], heal_res)
            self.assertEqual(heal_res["grounding"][0]["gap_m"], 0.0)

            # 5) export_engine_pack rejects misspelled --collection, resolves nested child collection,
            #    and preserves valid QUATERNION rotation animation!
            self._run_blender_script(
                SKILL_ROOT / "modules/3d-target-engine/scripts/export_engine_pack.py",
                ["--blend", str(scene_blend), "--collection", "NonExistentCol", "--output", str(engine_glb)],
                expect_ok=False,
            )
            exp_res = self._run_blender_script(
                SKILL_ROOT / "modules/3d-target-engine/scripts/export_engine_pack.py",
                [
                    "--blend",
                    str(scene_blend),
                    "--collection",
                    "L30_props",
                    "--engine",
                    "godot",
                    "--output",
                    str(engine_glb),
                    "--expect-animations",
                ],
            )
            self.assertTrue(exp_res["ok"], exp_res)
            self.assertEqual(exp_res["pre_mesh_count"], 1)
            self.assertGreaterEqual(len(exp_res["round_trip"]["post_actions"]), 1)

            # 6) Direct adversarial Blender assertions: linked duplicates, shape keys, solid-cube camera,
            #    dynamic frame-1 obstacle crossing camera, and cross-layer ownership violation
            adv_script = td_path / "adversarial_checks.py"
            adv_script.write_text(
                f"""
import json, sys
sys.path.insert(0, {str(SKILL_ROOT)!r})
import bmesh, bpy
from _core3d.asset_ops import ensure_collection, evaluated_world_bbox, link_only, normalize_hierarchy
from _core3d.physics_gate import build_world_bvh, check_camera_clearance, check_dynamic_camera_clearance

# 6a. Linked duplicate cubes + Shape Key scaling
bpy.ops.wm.read_factory_settings(use_empty=True)
col = ensure_collection(bpy, 'L30_props')
bm = bmesh.new(); bmesh.ops.create_cube(bm, size=1.0)
shared_me = bpy.data.meshes.new('SharedCube')
bm.to_mesh(shared_me); bm.free()
c1 = bpy.data.objects.new('CubeA', shared_me); c1.location = (-3.0, 0.0, 0.5); col.objects.link(c1)
c2 = bpy.data.objects.new('CubeB', shared_me); c2.location = (3.0, 0.0, 0.5); col.objects.link(c2)
sk_basis = c1.shape_key_add(name='Basis')
sk_tall = c1.shape_key_add(name='Tall')
for v in sk_tall.data:
    if v.co.z > 0:
        v.co.z += 1.0  # morphs cube height from 1.0 -> 2.0
sk_tall.value = 1.0
res_norm = normalize_hierarchy(bpy, [c1, c2], target_height=4.0)
# Verify c1 and c2 stayed distinct on X (not collapsed to coincident!) and shape key scaled to ~4.0m
lo1, hi1 = evaluated_world_bbox(bpy, [c1])
lo2, hi2 = evaluated_world_bbox(bpy, [c2])
cx1 = 0.5 * (lo1.x + hi1.x)
cx2 = 0.5 * (lo2.x + hi2.x)
distinct_ok = abs(cx2 - cx1) > 4.0
morph_h = hi1.z - lo1.z
morph_ok = abs(morph_h - 4.0) < 0.05

# 6b. Camera inside solid 10m cube must FAIL clearance with inside_solid=True
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.mesh.primitive_cube_add(size=10.0, location=(0.0, 0.0, 0.0))
bvh, owners = build_world_bvh(bpy)
solid_res = check_camera_clearance([(0.0, 0.0, 0.0)], bvh, owners, min_clearance_m=1.5)

# 6c. Dynamic obstacle blocking camera at frame 1 then moving far away at frame 10 must FAIL
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.mesh.primitive_cube_add(size=2.0, location=(0.0, 0.0, 0.0))
veh = bpy.context.object; veh.name = 'L40_moving_bus'
veh.location = (0.0, 0.0, 0.0); veh.keyframe_insert(data_path='location', frame=1)
veh.location = (50.0, 0.0, 0.0); veh.keyframe_insert(data_path='location', frame=10)
cd = bpy.data.cameras.new('L60_Cam'); cam = bpy.data.objects.new('L60_Cam', cd)
bpy.context.scene.collection.objects.link(cam); bpy.context.scene.camera = cam
cam.location = (0.0, -1.2, 0.0)  # only 0.2m from bus face at frame 1, 50m away at frame 10
dyn_res = check_dynamic_camera_clearance(bpy, bpy.context.scene, cam, [1, 5, 10], min_clearance_m=1.5)

print(json.dumps({{
    'ok': res_norm['ok'] and distinct_ok and morph_ok and (not solid_res['pass']) and solid_res['inside_solid'] and (not dyn_res['pass']) and dyn_res['worst_frame'] == 1,
    'distinct_x_sep': round(abs(cx2 - cx1), 3),
    'morph_height': round(morph_h, 3),
    'solid_res': solid_res,
    'dyn_res': dyn_res,
}}))
""",
                encoding="utf-8",
            )
            adv_res = self._run_blender_script(adv_script, [])
            self.assertTrue(adv_res["ok"], adv_res)

            # 7) Cross-layer ownership violation fails verify_layers.py
            bad_layer_blend = td_path / "bad_layer.blend"
            bad_layer_script = td_path / "mk_bad_layer.py"
            bad_layer_script.write_text(
                f"""
import json, sys
sys.path.insert(0, {str(SKILL_ROOT)!r})
import bpy
from _core3d.asset_ops import ensure_collection
bpy.ops.wm.read_factory_settings(use_empty=True)
c30 = ensure_collection(bpy, 'L30_props')
c50 = ensure_collection(bpy, 'L50_lighting')
bpy.ops.mesh.primitive_cube_add()
o = bpy.context.object; o.name = 'L30_dual_linked'
for c in list(o.users_collection): c.objects.unlink(o)
c30.objects.link(o); c50.objects.link(o)
bpy.ops.wm.save_as_mainfile(filepath={str(bad_layer_blend)!r})
print(json.dumps({{'ok': True}}))
""",
                encoding="utf-8",
            )
            self._run_blender_script(bad_layer_script, [])
            bad_layer_res = self._run_blender_script(
                SKILL_ROOT / "modules/3d-scene-assembly/scripts/verify_layers.py",
                ["--blend", str(bad_layer_blend)],
                expect_ok=False,
            )
            self.assertFalse(bad_layer_res["ok"])
            self.assertTrue(
                any(v["reason"] == "object_linked_to_multiple_standard_layers" for v in bad_layer_res["layer_violations"])
            )


if __name__ == "__main__":
    unittest.main()
