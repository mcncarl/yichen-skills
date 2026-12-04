#!/usr/bin/env python3
"""Blender headless fail-closed physics & GLB round-trip QA gate."""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path


def _bootstrap_core3d() -> None:
    env_root = os.environ.get("WORLDFORGE_ROOT")
    if env_root and (Path(env_root) / "_core3d" / "__init__.py").is_file():
        sys.path.insert(0, env_root)
        return
    for parent in Path(__file__).resolve().parents:
        if (parent / "_core3d" / "__init__.py").is_file():
            sys.path.insert(0, str(parent))
            return
    raise RuntimeError("Cannot locate _core3d package; set WORLDFORGE_ROOT.")


_bootstrap_core3d()


def main() -> int:
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    ap = argparse.ArgumentParser(description="Fail-closed 2-layer physics & GLB round-trip gate")
    ap.add_argument("--blend", default=None, help="Path to .blend scene to audit")
    ap.add_argument("--preset", default="realistic", choices=["realistic", "scifi", "game"])
    ap.add_argument("--check-collection", default="L30_props", help="Collection whose meshes are audited recursively")
    ap.add_argument("--skip-grounding", action="store_true", help="Explicitly skip grounding check when no prop layer exists")
    ap.add_argument("--auto-heal", action="store_true", help="Drop floating objects onto support BVH in world space and save")
    ap.add_argument("--glb", default=None, help="Optional GLB file to verify round-trip import")
    ap.add_argument("--min-meshes", type=int, default=1)
    ap.add_argument("--min-armatures", type=int, default=0)
    ap.add_argument("--min-images", type=int, default=None)
    ap.add_argument("--min-actions", type=int, default=None)
    ap.add_argument("--expect-textures", action="store_true")
    ap.add_argument("--expect-animations", action="store_true")
    args = ap.parse_args(argv)

    import bpy
    from _core3d.physics_gate import (
        build_world_bvh,
        check_dynamic_camera_clearance,
        check_grounding,
        check_zero_frame_callbacks,
        collect_collection_objects,
        find_rotation_channel_mismatches,
        get_preset,
        heal_grounding,
        verify_glb_roundtrip,
    )

    preset = get_preset(args.preset)
    report = {"ok": True, "preset": args.preset, "preset_params": preset}

    if args.blend:
        bpy.ops.wm.open_mainfile(filepath=str(Path(args.blend).resolve()))
        cb = check_zero_frame_callbacks(bpy)
        report["callbacks"] = cb
        if not cb["pass"]:
            report["ok"] = False

        # Channel-aware rotation-mode mismatch check across all objects & rigs
        rot_mismatches = find_rotation_channel_mismatches(bpy)
        report["rotation_mismatches"] = rot_mismatches
        if rot_mismatches:
            report["ok"] = False

        # Fail-closed recursive grounding audit on requested collection
        if not args.skip_grounding:
            col = bpy.data.collections.get(args.check_collection)
            grounding_results = []
            if col is None:
                report["ok"] = False
                report["grounding_error"] = f"Target collection not found: {args.check_collection}"
            else:
                target_meshes = collect_collection_objects(col, types=("MESH",))
                if not target_meshes:
                    report["ok"] = False
                    report["grounding_error"] = f"No mesh objects found recursively in collection: {args.check_collection}"
                else:
                    excl = {o.name for o in target_meshes}
                    support_bvh, _ = build_world_bvh(bpy, exclude_names=excl)
                    for obj in target_meshes:
                        res = check_grounding(
                            obj,
                            support_bvh,
                            max_gap_m=preset["max_ground_gap_m"],
                            allow_hover_prefixes=preset["allow_hover_prefixes"],
                            bpy_mod=bpy,
                        )
                        if (not res["pass"]) and args.auto_heal and res.get("gap_m") is not None:
                            res = heal_grounding(bpy, obj, support_bvh, max_gap_m=preset["max_ground_gap_m"])
                            res["healed"] = True
                        grounding_results.append(res)
                        if not res["pass"]:
                            report["ok"] = False
            report["grounding"] = grounding_results

        # Dynamic per-frame camera corridor clearance & solid containment check
        scene = bpy.context.scene
        cam = scene.camera
        if cam is not None:
            step = max(1, (scene.frame_end - scene.frame_start) // 30)
            frames = list(range(scene.frame_start, scene.frame_end + 1, step))
            if scene.frame_end not in frames:
                frames.append(scene.frame_end)
            clr = check_dynamic_camera_clearance(
                bpy, scene, cam, frames, min_clearance_m=preset["min_camera_clearance_m"]
            )
            report["camera_clearance"] = clr
            if not clr["pass"]:
                report["ok"] = False

        if args.auto_heal and report["ok"]:
            bpy.ops.wm.save_mainfile()

    if args.glb:
        rt = verify_glb_roundtrip(
            bpy,
            str(Path(args.glb).resolve()),
            expected_min_meshes=args.min_meshes,
            expect_textures=args.expect_textures,
            expect_animations=args.expect_animations,
            expected_min_armatures=args.min_armatures,
            expected_min_images=args.min_images,
            expected_min_actions=args.min_actions,
        )
        report["glb_roundtrip"] = rt
        if not rt["pass"]:
            report["ok"] = False

    print(json.dumps(report, ensure_ascii=False))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
