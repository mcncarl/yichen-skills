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


def main() -> int:
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    ap = argparse.ArgumentParser(description="Export standardized engine GLB with mandatory round-trip gate")
    ap.add_argument("--blend", required=True, help="Input .blend scene")
    ap.add_argument("--output", required=True, help="Output .glb path")
    ap.add_argument("--engine", default="godot", choices=["godot", "unity", "unreal"])
    ap.add_argument("--collection", default=None, help="Optional single collection to export")
    ap.add_argument("--expect-textures", action="store_true")
    ap.add_argument("--expect-animations", action="store_true")
    args = ap.parse_args(argv)

    import bpy
    from _core3d.physics_gate import verify_glb_roundtrip

    bpy.ops.wm.open_mainfile(filepath=str(Path(args.blend).resolve()))
    if args.collection and args.collection in bpy.data.collections:
        export_objs = [o for o in bpy.data.collections[args.collection].objects if o.type in ("MESH", "ARMATURE")]
    else:
        export_objs = [o for o in bpy.context.scene.objects if o.type in ("MESH", "ARMATURE")]

    mesh_objs = [o for o in export_objs if o.type == "MESH"]
    # Safeguard: ensure XYZ rotation mode before GLB export to prevent silent animation drops
    for o in export_objs:
        if o.rotation_mode == "QUATERNION":
            eul = o.rotation_quaternion.to_euler("XYZ")
            o.rotation_mode = "XYZ"
            o.rotation_euler = eul

    for o in bpy.context.scene.objects:
        o.select_set(o in export_objs)
    if export_objs:
        bpy.context.view_layer.objects.active = export_objs[0]

    out_path = Path(args.output).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    meta = ENGINE_META[args.engine]

    bpy.ops.export_scene.gltf(
        filepath=str(out_path),
        export_format="GLB",
        use_selection=True,
        export_yup=meta["export_yup"],
        export_animations=True,
        export_texcoords=True,
        export_normals=True,
        export_materials="EXPORT",
    )

    rt = verify_glb_roundtrip(
        bpy,
        str(out_path),
        expected_min_meshes=len(mesh_objs),
        expect_textures=args.expect_textures,
        expect_animations=args.expect_animations,
    )
    report = {
        "ok": bool(rt.get("pass")),
        "engine": args.engine,
        "engine_conventions": meta,
        "pre_mesh_count": len(mesh_objs),
        "round_trip": rt,
    }
    print(json.dumps(report, ensure_ascii=False))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
