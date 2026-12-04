#!/usr/bin/env python3
"""Blender headless game-engine exporter (Godot / Unity / Unreal) with mandatory round-trip gate."""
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

ENGINE_META = {
    "godot": {"collision_suffix": "-colonly", "export_yup": True},
    "unity": {"collision_prefix": "COL_", "export_yup": True},
    "unreal": {"collision_prefix": "UCX_", "export_yup": True},
}


def _collect_referenced_images(mesh_objs):
    seen = set()
    for obj in mesh_objs:
        if not obj.data:
            continue
        for mat in obj.data.materials:
            if not mat or not mat.use_nodes or not mat.node_tree:
                continue
            for node in mat.node_tree.nodes:
                img = getattr(node, "image", None)
                if img is not None and img.size[0] > 0:
                    seen.add(img.name)
    return seen


def main() -> int:
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    ap = argparse.ArgumentParser(description="Export standardized engine GLB with mandatory round-trip gate")
    ap.add_argument("--blend", required=True, help="Input .blend scene")
    ap.add_argument("--output", required=True, help="Output .glb path")
    ap.add_argument("--engine", default="godot", choices=["godot", "unity", "unreal"])
    ap.add_argument("--collection", default=None, help="Optional collection to export recursively (fails if missing)")
    ap.add_argument("--expect-textures", action="store_true")
    ap.add_argument("--expect-animations", action="store_true")
    args = ap.parse_args(argv)

    import bpy
    from _core3d.compat_bpy import object_action_data_paths, object_actions
    from _core3d.physics_gate import collect_collection_objects, verify_glb_roundtrip

    bpy.ops.wm.open_mainfile(filepath=str(Path(args.blend).resolve()))
    if args.collection is not None:
        if args.collection not in bpy.data.collections:
            print(json.dumps({"ok": False, "error": f"Collection not found: {args.collection}"}, ensure_ascii=False))
            return 1
        export_objs = collect_collection_objects(bpy.data.collections[args.collection], types=("MESH", "ARMATURE"))
        if not export_objs:
            print(json.dumps({"ok": False, "error": f"No exportable objects in collection: {args.collection}"}, ensure_ascii=False))
            return 1
    else:
        export_objs = [o for o in bpy.context.scene.objects if o.type in ("MESH", "ARMATURE")]
        if not export_objs:
            print(json.dumps({"ok": False, "error": "No exportable MESH or ARMATURE objects in scene"}, ensure_ascii=False))
            return 1

    mesh_objs = [o for o in export_objs if o.type == "MESH"]
    arm_objs = [o for o in export_objs if o.type == "ARMATURE"]

    # Channel-aware rotation safeguard: ONLY repair Euler-track-in-QUATERNION mismatches.
    # Never destroy valid existing `rotation_quaternion` F-Curve tracks!
    for o in export_objs:
        paths = object_action_data_paths(o)
        if o.rotation_mode == "QUATERNION" and "rotation_euler" in paths and "rotation_quaternion" not in paths:
            eul = o.rotation_quaternion.to_euler("XYZ")
            o.rotation_mode = "XYZ"
            o.rotation_euler = eul

    pre_images = _collect_referenced_images(mesh_objs)
    pre_action_ids = {id(act) for o in export_objs for act in object_actions(o)}

    for o in bpy.context.scene.objects:
        o.select_set(o in export_objs)
    bpy.context.view_layer.objects.active = export_objs[0]

    out_path = Path(args.output).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    meta = ENGINE_META[args.engine]

    bpy.ops.export_scene.gltf(
        filepath=str(out_path),
        export_format="GLB",
        use_selection=True,
        export_yup=meta["export_yup"],
        export_skins=True,
        export_animations=True,
        export_texcoords=True,
        export_normals=True,
        export_materials="EXPORT",
    )

    expected_imgs = max(len(pre_images), 1 if args.expect_textures else 0)
    expected_acts = max(len(pre_action_ids), 1 if args.expect_animations else 0)
    rt = verify_glb_roundtrip(
        bpy,
        str(out_path),
        expected_min_meshes=len(mesh_objs),
        expected_min_armatures=len(arm_objs),
        expected_min_images=expected_imgs,
        expected_min_actions=expected_acts,
    )
    report = {
        "ok": bool(rt.get("pass")),
        "engine": args.engine,
        "engine_conventions": meta,
        "collection": args.collection,
        "pre_mesh_count": len(mesh_objs),
        "pre_armature_count": len(arm_objs),
        "pre_images_count": len(pre_images),
        "pre_actions_count": len(pre_action_ids),
        "round_trip": rt,
    }
    print(json.dumps(report, ensure_ascii=False))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
