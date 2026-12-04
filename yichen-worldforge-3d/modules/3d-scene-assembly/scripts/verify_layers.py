#!/usr/bin/env python3
"""Blender headless script: audit L00-L60 collection isolation, channel-aware rotation modes & zero callbacks."""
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
    ap = argparse.ArgumentParser(description="Verify L00-L60 layer isolation, rotation channels & zero frame callbacks")
    ap.add_argument("--blend", required=True, help="Path to .blend scene to audit")
    args = ap.parse_args(argv)

    import bpy
    from _core3d.compat_bpy import probe_compat_shim
    from _core3d.ir_schema import STANDARD_LAYERS
    from _core3d.physics_gate import (
        check_zero_frame_callbacks,
        find_rotation_channel_mismatches,
    )

    bpy.ops.wm.open_mainfile(filepath=str(Path(args.blend).resolve()))
    cols = {c.name: len(c.all_objects) for c in bpy.data.collections}
    present_layers = [layer for layer in STANDARD_LAYERS if layer in bpy.data.collections]
    cb = check_zero_frame_callbacks(bpy)
    rot_mismatches = find_rotation_channel_mismatches(bpy)

    # Audit one-layer ownership & namespace prefix compliance
    layer_violations = []
    obj_layer_membership = {}
    for layer_name in present_layers:
        col = bpy.data.collections[layer_name]
        prefix = layer_name[:4]  # e.g. "L00_", "L30_"
        for obj in col.all_objects:
            obj_layer_membership.setdefault(obj.name, []).append(layer_name)
            if not obj.name.startswith(prefix):
                layer_violations.append({
                    "object": obj.name,
                    "layer": layer_name,
                    "reason": f"object_name_missing_prefix_{prefix}",
                })
    for obj_name, layers in obj_layer_membership.items():
        unique_layers = sorted(set(layers))
        if len(unique_layers) > 1:
            layer_violations.append({
                "object": obj_name,
                "layers": unique_layers,
                "reason": "object_linked_to_multiple_standard_layers",
            })

    ok = (
        cb["pass"]
        and len(present_layers) >= 1
        and len(layer_violations) == 0
        and len(rot_mismatches) == 0
    )
    print(json.dumps({
        "ok": ok,
        "blend": args.blend,
        "compat": probe_compat_shim(bpy),
        "present_standard_layers": present_layers,
        "collections": cols,
        "callbacks": cb,
        "layer_violations": layer_violations,
        "rotation_mismatches": rot_mismatches,
    }, ensure_ascii=False))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
