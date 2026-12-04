#!/usr/bin/env python3
"""Zero-cost pixel budget gate + capability-based provider routing probe."""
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
from _core3d.config import load_config  # noqa: E402
from _core3d.ir_schema import estimate_screen_space_budget  # noqa: E402
from _core3d.providers.registry import ProviderRegistry  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description="Screen-space pixel budget gate & provider router ($0)")
    ap.add_argument("--height-m", type=float, default=None, help="Object real height in meters")
    ap.add_argument("--distance-m", type=float, default=None, help="Minimum camera distance in meters")
    ap.add_argument("--focal-mm", type=float, default=35.0, help="Camera focal length in mm")
    ap.add_argument("--res-y", type=int, default=1080, help="Target vertical resolution in px")
    ap.add_argument("--capability", "-c", default=None, help="Capability to route (img2mesh, rig, hdri, pbr, ...)")
    ap.add_argument("--free-only", action="store_true", help="Restrict routing to $0 free providers")
    ap.add_argument("--max-usd", type=float, default=None, help="Per-task USD ceiling")
    ap.add_argument("--live", action="store_true", help="Perform live $0 probes")
    args = ap.parse_args()

    out = {"ok": True}
    if args.height_m is not None and args.distance_m is not None:
        out["pixel_budget"] = estimate_screen_space_budget(
            object_height_m=args.height_m,
            min_camera_distance_m=args.distance_m,
            focal_length_mm=args.focal_mm,
            resolution_y=args.res_y,
        )
    if args.capability:
        reg = ProviderRegistry(load_config())
        routed = reg.route(
            capability=args.capability,
            allow_paid=not args.free_only,
            max_usd=args.max_usd,
            live_probe=args.live,
        )
        out["routing"] = routed
        out["ok"] = out["ok"] and routed["ok"]
    if "pixel_budget" not in out and "routing" not in out:
        reg = ProviderRegistry(load_config())
        out["providers"] = {k: v.to_dict() for k, v in reg.probe_all(live=args.live).items()}

    print(json.dumps(out, ensure_ascii=False))
    return 0 if out["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
