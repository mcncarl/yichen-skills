"""Unified black-box CLI for WorldForge 3D (`python3 -m _core3d.cli <cmd>`).

Always emits compact JSON on stdout so AI agents can consume results without reading source code.
Omitted CLI flags honor `~/.config/worldforge-3d/profile.json` defaults while explicit flags win.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from _core3d import __version__
from _core3d.config import load_config
from _core3d.hardware import profile_host
from _core3d.ir_schema import (
    build_default_world_spec,
    estimate_screen_space_budget,
    evaluate_camera_smoothness,
    validate_world_spec,
)
from _core3d.providers.registry import ProviderRegistry
from _core3d.storage_guard import evaluate_storage


def _emit(payload: Dict[str, Any], exit_code: int = 0) -> int:
    print(json.dumps(payload, ensure_ascii=False))
    return exit_code


def cmd_doctor(args: argparse.Namespace) -> int:
    cfg = load_config()
    hw = profile_host(cfg.get("blender_bin"))
    st_cfg = cfg["storage"]
    storage = evaluate_storage(
        configured_root=st_cfg.get("storage_root"),
        internal_warn_gb=float(st_cfg.get("internal_warn_gb", 30.0)),
        critical_halt_gb=float(st_cfg.get("critical_halt_gb", 10.0)),
        auto_discover_external=bool(st_cfg.get("auto_discover_external", True)),
    )
    reg = ProviderRegistry(cfg)
    probes = {k: v.to_dict() for k, v in reg.probe_all(live=args.live).items()}
    ready_providers = [k for k, v in probes.items() if v["available"]]
    payload = {
        "ok": storage["ok"] and len(ready_providers) > 0,
        "version": __version__,
        "config_meta": cfg.get("_meta"),
        "hardware": hw,
        "storage": storage,
        "ready_providers": ready_providers,
        "providers": probes,
        "plugin_warnings": reg.plugin_warnings,
    }
    return _emit(payload, 0 if payload["ok"] else 1)


def cmd_providers(args: argparse.Namespace) -> int:
    cfg = load_config()
    reg = ProviderRegistry(cfg)
    if args.capability:
        kwargs: Dict[str, Any] = {}
        if args.mode:
            kwargs["mode"] = args.mode
        routed = reg.route(
            capability=args.capability,
            allow_paid=not args.free_only,
            max_usd=args.max_usd,
            live_probe=args.live,
            **kwargs,
        )
        return _emit(routed, 0 if routed["ok"] else 1)
    probes = {k: v.to_dict() for k, v in reg.probe_all(live=args.live).items()}
    return _emit({
        "ok": True,
        "priority": reg.ordered_names(),
        "providers": probes,
        "plugin_warnings": reg.plugin_warnings,
    })


def cmd_storage(args: argparse.Namespace) -> int:
    cfg = load_config()
    st_cfg = cfg["storage"]
    res = evaluate_storage(
        project_root=Path(args.project_root).expanduser() if args.project_root else None,
        configured_root=args.storage_root or st_cfg.get("storage_root"),
        internal_warn_gb=float(st_cfg.get("internal_warn_gb", 30.0)),
        critical_halt_gb=float(st_cfg.get("critical_halt_gb", 10.0)),
        auto_discover_external=bool(st_cfg.get("auto_discover_external", True)),
    )
    return _emit(res, 0 if res["ok"] else 1)


def cmd_budget(args: argparse.Namespace) -> int:
    cfg = load_config()
    defs = cfg.get("defaults", {})
    res = estimate_screen_space_budget(
        object_height_m=args.height_m,
        min_camera_distance_m=args.distance_m,
        focal_length_mm=args.focal_mm,
        resolution_y=args.res_y,
        hero_min_px=int(defs.get("pixel_budget_hero_px", 250)),
        mid_min_px=int(defs.get("pixel_budget_mid_px", 100)),
    )
    return _emit(res, 0)


def cmd_init_spec(args: argparse.Namespace) -> int:
    cfg = load_config()
    defs = cfg.get("defaults", {})
    physics = args.physics if args.physics is not None else str(defs.get("physics_preset", "realistic"))
    aspect = args.aspect if args.aspect is not None else str(defs.get("aspect_ratio", "16:9"))
    fps = args.fps if args.fps is not None else int(defs.get("fps", 24))
    spec = build_default_world_spec(
        project_id=args.project_id,
        world_type=args.world_type,
        target_outputs=args.targets.split(","),
        physics_preset=physics,
        aspect_ratio=aspect,
        fps=fps,
        max_spend_usd=args.max_usd,
        hero_min_px=int(defs.get("pixel_budget_hero_px", 250)),
        mid_min_px=int(defs.get("pixel_budget_mid_px", 100)),
    )
    check = validate_world_spec(spec)
    if not check["ok"]:
        return _emit({"ok": False, "validation": check}, 1)
    if args.out:
        out_path = Path(args.out).expanduser()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(spec, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return _emit({"ok": True, "written": str(out_path), "spec": spec})
    return _emit({"ok": True, "spec": spec})


def cmd_smooth(args: argparse.Namespace) -> int:
    cfg = load_config()
    defs = cfg.get("defaults", {})
    fps = args.fps if args.fps is not None else float(defs.get("fps", 24.0))
    samples = json.loads(Path(args.samples_json).read_text(encoding="utf-8"))
    res = evaluate_camera_smoothness(samples, fps=fps)
    return _emit(res, 0 if res["ok"] else 1)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="wf3d", description="WorldForge 3D shared kernel CLI")
    sub = p.add_subparsers(dest="command", required=True)

    p_doc = sub.add_parser("doctor", help="Inspect host hardware, Blender, disk watermarks, and providers ($0)")
    p_doc.add_argument("--live", action="store_true", help="Perform live zero-cost network/CLI probes")
    p_doc.set_defaults(func=cmd_doctor)

    p_prov = sub.add_parser("providers", help="List or route 3D providers by capability ($0)")
    p_prov.add_argument("--capability", "-c", help="Capability to route (img2mesh, rig, hdri, pbr, procedural, etc.)")
    p_prov.add_argument("--mode", default=None, help="Optional provider mode (e.g. pro_normal, rapid)")
    p_prov.add_argument("--free-only", action="store_true", help="Restrict routing to $0 free providers")
    p_prov.add_argument("--max-usd", type=float, default=None, help="Maximum estimated USD per task")
    p_prov.add_argument("--live", action="store_true", help="Perform live zero-cost probes")
    p_prov.set_defaults(func=cmd_providers)

    p_st = sub.add_parser("storage", help="Check 3-tier disk watermarks and selected data root")
    p_st.add_argument("--project-root", default=None)
    p_st.add_argument("--storage-root", default=None)
    p_st.set_defaults(func=cmd_storage)

    p_bg = sub.add_parser("budget", help="Screen-space pixel budget gate before paid 3D asset generation")
    p_bg.add_argument("--height-m", type=float, required=True, help="Real-world object height in meters")
    p_bg.add_argument("--distance-m", type=float, required=True, help="Closest camera distance in meters")
    p_bg.add_argument("--focal-mm", type=float, default=35.0, help="Camera focal length in mm")
    p_bg.add_argument("--res-y", type=int, default=1080, help="Target vertical resolution in pixels")
    p_bg.set_defaults(func=cmd_budget)

    p_sp = sub.add_parser("init-spec", help="Generate and validate a Gate 0 world_spec.json contract")
    p_sp.add_argument("--project-id", required=True)
    p_sp.add_argument("--world-type", default="real_city")
    p_sp.add_argument("--targets", default="cinema")
    p_sp.add_argument("--physics", default=None, help="Override profile default physics preset")
    p_sp.add_argument("--aspect", default=None, help="Override profile default aspect ratio")
    p_sp.add_argument("--fps", type=int, default=None, help="Override profile default FPS")
    p_sp.add_argument("--max-usd", type=float, default=0.0)
    p_sp.add_argument("--out", default=None)
    p_sp.set_defaults(func=cmd_init_spec)

    p_sm = sub.add_parser("smooth", help="Evaluate C2 camera smoothness from sampled trajectory JSON")
    p_sm.add_argument("samples_json", help="Path to JSON array of {yaw, pitch, roll, speed, lens}")
    p_sm.add_argument("--fps", type=float, default=None, help="Override profile default FPS")
    p_sm.set_defaults(func=cmd_smooth)

    return p


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
