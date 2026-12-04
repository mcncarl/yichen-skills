#!/usr/bin/env python3
"""Blender headless script: normalize imported GLB/GLTF (static or rigged), inspect & export clean GLB.

Usage:
  blender --background --factory-startup --python-exit-code 1 \
    --python normalize_asset.py -- --input in.glb --output out.glb [--target-height 1.7] [--inspect-prefix qa/hero]
"""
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


def _parse_args() -> argparse.Namespace:
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    ap = argparse.ArgumentParser(description="Normalize 3D asset inside Blender and export clean GLB")
    ap.add_argument("--input", required=True, help="Input .glb/.gltf file")
    ap.add_argument("--output", required=True, help="Output normalized .glb file")
    ap.add_argument("--target-height", type=float, default=None, help="Uniformly scale asset to target height (m)")
    ap.add_argument("--inspect-prefix", default=None, help="Optional prefix for studio *_body.png / *_face.png")
    ap.add_argument("--facing", default="-Y", choices=["+X", "-X", "+Y", "-Y"], help="Front facing axis for inspect")
    return ap.parse_args(argv)


def main() -> int:
    args = _parse_args()
    import bpy
    from _core3d.asset_ops import (
        ensure_collection,
        link_only,
        normalize_hierarchy,
        remove_stray_helper_meshes,
        render_studio_inspect,
    )
    from _core3d.physics_gate import verify_glb_roundtrip

    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(Path(args.input).resolve()))

    removed_helpers = remove_stray_helper_meshes(bpy, list(bpy.data.objects), strict_rig_only=True)
    pre_armatures = [o for o in bpy.data.objects if o.type == "ARMATURE"]
    pre_images = [i for i in bpy.data.images if i.size[0] > 0]
    pre_actions = list(bpy.data.actions)

    norm = normalize_hierarchy(bpy, list(bpy.data.objects), target_height=args.target_height)

    export_objs = [o for o in bpy.data.objects if o.type in ("MESH", "ARMATURE")]
    meshes = [o for o in export_objs if o.type == "MESH"]
    col = ensure_collection(bpy, "L30_normalized_asset")
    for obj in export_objs:
        link_only(obj, col)

    out_path = Path(args.output).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    for o in bpy.context.scene.objects:
        o.select_set(o in export_objs)
    if export_objs:
        bpy.context.view_layer.objects.active = export_objs[0]

    bpy.ops.export_scene.gltf(
        filepath=str(out_path),
        export_format="GLB",
        use_selection=True,
        export_yup=True,
        export_skins=True,
        export_animations=True,
        export_texcoords=True,
        export_normals=True,
        export_materials="EXPORT",
    )

    inspect_res = None
    if args.inspect_prefix and meshes:
        Path(args.inspect_prefix).parent.mkdir(parents=True, exist_ok=True)
        inspect_res = render_studio_inspect(bpy, meshes, args.inspect_prefix, facing=args.facing)

    rt = verify_glb_roundtrip(
        bpy,
        str(out_path),
        expected_min_meshes=len(meshes),
        expected_min_armatures=len(pre_armatures),
        expected_min_images=len(pre_images),
        expected_min_actions=len(pre_actions),
    )
    report = {
        "ok": bool(norm.get("ok") and rt.get("pass")),
        "removed_helpers": removed_helpers,
        "normalization": norm,
        "inspect": inspect_res,
        "round_trip": rt,
    }
    print(json.dumps(report, ensure_ascii=False))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
