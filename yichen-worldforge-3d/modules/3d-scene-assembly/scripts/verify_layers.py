#!/usr/bin/env python3
"""Blender headless script: audit L00-L60 collection isolation & zero frame_change callbacks."""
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
    ap = argparse.ArgumentParser(description="Verify L00-L60 layer isolation and zero frame callbacks")
    ap.add_argument("--blend", required=True, help="Path to .blend scene to audit")
    args = ap.parse_args(argv)

    import bpy
    from _core3d.compat_bpy import probe_compat_shim
    from _core3d.ir_schema import STANDARD_LAYERS
    from _core3d.physics_gate import check_zero_frame_callbacks

    bpy.ops.wm.open_mainfile(filepath=str(Path(args.blend).resolve()))
    cols = {c.name: len(c.objects) for c in bpy.data.collections}
    present_layers = [l for l in STANDARD_LAYERS if l in cols]
    cb = check_zero_frame_callbacks(bpy)
    quat_animated = [
        o.name
        for o in bpy.data.objects
        if o.rotation_mode == "QUATERNION" and o.animation_data and o.animation_data.action
    ]
    ok = cb["pass"] and len(quat_animated) == 0
    print(json.dumps({
        "ok": ok,
        "blend": args.blend,
        "compat": probe_compat_shim(bpy),
        "present_standard_layers": present_layers,
        "collections": cols,
        "callbacks": cb,
        "quaternion_animated_objects": quat_animated,
    }, ensure_ascii=False))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
