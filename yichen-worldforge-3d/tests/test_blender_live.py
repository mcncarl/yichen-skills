"""Live headless Blender E2E tests for `yichen-worldforge-3d` ($0)."""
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
    def _run_blender_script(self, script_path: Path, extra_args: list[str]) -> dict:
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
        self.assertEqual(proc.returncode, 0, f"Blender failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}")
        self.assertTrue(lines, f"No JSON line emitted:\n{proc.stdout}")
        return json.loads(lines[-1])

    def test_full_blender_compat_normalize_physics_and_engine_export(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            raw_glb = td_path / "dirty_raw.glb"
            clean_glb = td_path / "clean_norm.glb"
            scene_blend = td_path / "master_scene.blend"
            engine_glb = td_path / "godot_export.glb"

            setup_script = td_path / "setup_fixture.py"
            setup_script.write_text(
                f"""
import json, math, sys
sys.path.insert(0, {str(SKILL_ROOT)!r})
import bmesh, bpy
from mathutils import Euler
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
make_cube('Icosphere.001', (20.0, 20.0, 20.0), (0, 0, 0), c_raw, rough=0.5)
for o in bpy.context.scene.objects:
    o.select_set(True)
bpy.ops.export_scene.gltf(filepath={str(raw_glb)!r}, export_format='GLB', use_selection=True)

bpy.ops.wm.read_factory_settings(use_empty=True)
c00 = ensure_collection(bpy, 'L00_terrain')
c30 = ensure_collection(bpy, 'L30_props')
c60 = ensure_collection(bpy, 'L60_camera')
make_cube('L00_ground', (60.0, 60.0, 1.0), (0, 0, -0.5), c00, rough=0.7)
sign = make_cube('L30_floating_sign', (2.0, 0.3, 1.0), (0, 0, 3.0), c30, rough=0.5)
sign.rotation_mode = 'XYZ'
for f in (1, 10):
    sign.rotation_euler = Euler((0, 0, math.radians((f - 1) * 10)), 'XYZ')
    sign.keyframe_insert(data_path='rotation_euler', frame=f)

cd = bpy.data.cameras.new('L60_MainCam')
cam = bpy.data.objects.new('L60_MainCam', cd)
c60.objects.link(cam)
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
            self.assertIn(setup_res["compat"]["resolved_eevee_engine"], ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT"))

            norm_res = self._run_blender_script(
                SKILL_ROOT / "modules/3d-asset-forge/scripts/normalize_asset.py",
                ["--input", str(raw_glb), "--output", str(clean_glb), "--target-height", "1.8"],
            )
            self.assertTrue(norm_res["ok"], norm_res)
            self.assertTrue(any(n.startswith("Icosphere") for n in norm_res["removed_helpers"]))
            self.assertAlmostEqual(norm_res["normalization"]["height"], 1.8, places=2)
            self.assertAlmostEqual(norm_res["normalization"]["min_z"], 0.0, places=3)
            self.assertEqual(norm_res["normalization"]["rotation_modes"], ["XYZ"])

            layer_res = self._run_blender_script(
                SKILL_ROOT / "modules/3d-scene-assembly/scripts/verify_layers.py",
                ["--blend", str(scene_blend)],
            )
            self.assertTrue(layer_res["ok"], layer_res)

            env = dict(os.environ, WORLDFORGE_ROOT=str(SKILL_ROOT))
            fail_proc = subprocess.run(
                [
                    BLENDER_BIN,
                    "--background",
                    "--factory-startup",
                    "--python-exit-code",
                    "1",
                    "--python",
                    str(SKILL_ROOT / "modules/3d-physics-qa/scripts/run_physics_gate.py"),
                    "--",
                    "--blend",
                    str(scene_blend),
                    "--preset",
                    "realistic",
                    "--check-collection",
                    "L30_props",
                ],
                capture_output=True,
                text=True,
                timeout=90,
                env=env,
            )
            self.assertNotEqual(fail_proc.returncode, 0, "Expected fail-closed gate to reject floating sign")

            heal_res = self._run_blender_script(
                SKILL_ROOT / "modules/3d-physics-qa/scripts/run_physics_gate.py",
                [
                    "--blend",
                    str(scene_blend),
                    "--preset",
                    "realistic",
                    "--check-collection",
                    "L30_props",
                    "--auto-heal",
                ],
            )
            self.assertTrue(heal_res["ok"], heal_res)
            self.assertEqual(heal_res["grounding"][0]["gap_m"], 0.0)

            exp_res = self._run_blender_script(
                SKILL_ROOT / "modules/3d-target-engine/scripts/export_engine_pack.py",
                [
                    "--blend",
                    str(scene_blend),
                    "--engine",
                    "godot",
                    "--output",
                    str(engine_glb),
                    "--expect-animations",
                ],
            )
            self.assertTrue(exp_res["ok"], exp_res)
            self.assertGreaterEqual(len(exp_res["round_trip"]["post_actions"]), 1)


if __name__ == "__main__":
    unittest.main()
