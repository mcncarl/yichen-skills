"""Layered configuration loader for WorldForge 3D.

Precedence (lowest -> highest):
1. Built-in generic defaults
2. User profile JSON (`$WORLDFORGE_CONFIG_DIR/profile.json` or `~/.config/worldforge-3d/profile.json`)
3. Environment variable overrides (`WORLDFORGE_STORAGE_ROOT`, `WORLDFORGE_PROVIDER_DIRS`, `WORLDFORGE_BLENDER_BIN`)
"""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path
from typing import Any, Dict, List

DEFAULT_CONFIG: Dict[str, Any] = {
    "provider_priority": [
        "polyhaven",
        "hunyuan3d",
        "tripo_official",
        "meshy_official",
        "scenario_mcp",
        "local_oss",
        "procedural",
    ],
    "storage": {
        "storage_root": None,
        "internal_warn_gb": 30.0,
        "critical_halt_gb": 10.0,
        "auto_discover_external": True,
    },
    "defaults": {
        "physics_preset": "realistic",
        "aspect_ratio": "16:9",
        "fps": 24,
        "render_chunk_frames": 250,
        "pixel_budget_hero_px": 250,
        "pixel_budget_mid_px": 100,
    },
    "providers": {},
}


def get_config_dir() -> Path:
    env_dir = os.environ.get("WORLDFORGE_CONFIG_DIR")
    if env_dir:
        return Path(env_dir).expanduser()
    xdg = os.environ.get("XDG_CONFIG_HOME")
    if xdg:
        return Path(xdg).expanduser() / "worldforge-3d"
    return Path.home() / ".config" / "worldforge-3d"


def get_provider_plugin_dirs() -> List[Path]:
    dirs: List[Path] = []
    env_dirs = os.environ.get("WORLDFORGE_PROVIDER_DIRS", "")
    if env_dirs.strip():
        for part in env_dirs.split(os.pathsep):
            p = part.strip()
            if p:
                dirs.append(Path(p).expanduser())
    default_d = get_config_dir() / "providers.d"
    if default_d not in dirs:
        dirs.append(default_d)
    return dirs


def _deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    out = copy.deepcopy(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def load_config() -> Dict[str, Any]:
    cfg = copy.deepcopy(DEFAULT_CONFIG)
    cfg_dir = get_config_dir()
    profile_path = cfg_dir / "profile.json"
    loaded_from: List[str] = ["defaults"]

    if profile_path.is_file():
        try:
            user_data = json.loads(profile_path.read_text(encoding="utf-8"))
            if isinstance(user_data, dict):
                cfg = _deep_merge(cfg, user_data)
                loaded_from.append(str(profile_path))
        except (OSError, json.JSONDecodeError) as exc:
            cfg["_config_warning"] = f"Failed to parse {profile_path}: {exc}"

    env_storage = os.environ.get("WORLDFORGE_STORAGE_ROOT")
    if env_storage:
        cfg["storage"]["storage_root"] = str(Path(env_storage).expanduser())
        loaded_from.append("env:WORLDFORGE_STORAGE_ROOT")

    env_blender = os.environ.get("WORLDFORGE_BLENDER_BIN")
    if env_blender:
        cfg["blender_bin"] = str(Path(env_blender).expanduser())
        loaded_from.append("env:WORLDFORGE_BLENDER_BIN")

    cfg["_meta"] = {
        "config_dir": str(cfg_dir),
        "profile_exists": profile_path.is_file(),
        "loaded_from": loaded_from,
    }
    return cfg
