"""Host hardware & toolchain profiler for adaptive 3D quality tiers."""
from __future__ import annotations

import os
import platform
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, Optional


def detect_ram_gb() -> Optional[float]:
    sys_name = platform.system()
    if sys_name == "Darwin":
        try:
            out = subprocess.check_output(["sysctl", "-n", "hw.memsize"], text=True, timeout=3).strip()
            return round(int(out) / (1024**3), 1)
        except Exception:
            return None
    if sys_name == "Linux":
        try:
            for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
                if line.startswith("MemTotal:"):
                    kb = int(line.split()[1])
                    return round(kb / (1024**2), 1)
        except Exception:
            return None
    if hasattr(os, "sysconf"):
        try:
            pages = os.sysconf("SC_PHYS_PAGES")
            page_size = os.sysconf("SC_PAGE_SIZE")
            return round((pages * page_size) / (1024**3), 1)
        except Exception:
            return None
    return None


def detect_cpu_brand() -> str:
    if platform.system() == "Darwin":
        try:
            return subprocess.check_output(
                ["sysctl", "-n", "machdep.cpu.brand_string"], text=True, timeout=3
            ).strip()
        except Exception:
            pass
    return platform.processor() or platform.machine()


def find_blender_binary(explicit: Optional[str] = None) -> Optional[str]:
    candidates = []
    if explicit:
        candidates.append(explicit)
    env_bin = os.environ.get("WORLDFORGE_BLENDER_BIN")
    if env_bin:
        candidates.append(env_bin)
    path_bin = shutil.which("blender")
    if path_bin:
        candidates.append(path_bin)
    if platform.system() == "Darwin":
        candidates.extend([
            "/Applications/Blender.app/Contents/MacOS/Blender",
            str(Path.home() / "Applications/Blender.app/Contents/MacOS/Blender"),
        ])
    for cand in candidates:
        if cand and os.path.isfile(cand) and os.access(cand, os.X_OK):
            return cand
    return None


def probe_blender_version(blender_bin: Optional[str]) -> Optional[str]:
    if not blender_bin:
        return None
    try:
        out = subprocess.check_output([blender_bin, "--version"], text=True, timeout=8)
        first = out.splitlines()[0].strip() if out else ""
        return first or None
    except Exception:
        return None


def recommend_hardware_tier(ram_gb: Optional[float]) -> Dict[str, Any]:
    if ram_gb is None:
        return {
            "tier": "standard",
            "max_texture_px": 2048,
            "shadow_pool_mb": 512,
            "use_lite_flag": False,
            "eevee_samples_preview": 16,
            "eevee_samples_final": 48,
        }
    if ram_gb <= 24.0:
        return {
            "tier": "lite",
            "max_texture_px": 1024,
            "shadow_pool_mb": 256,
            "use_lite_flag": True,
            "eevee_samples_preview": 12,
            "eevee_samples_final": 32,
        }
    if ram_gb < 48.0:
        return {
            "tier": "standard",
            "max_texture_px": 2048,
            "shadow_pool_mb": 512,
            "use_lite_flag": False,
            "eevee_samples_preview": 16,
            "eevee_samples_final": 48,
        }
    return {
        "tier": "high",
        "max_texture_px": 4096,
        "shadow_pool_mb": 1024,
        "use_lite_flag": False,
        "eevee_samples_preview": 16,
        "eevee_samples_final": 64,
    }


def profile_host(explicit_blender: Optional[str] = None) -> Dict[str, Any]:
    ram_gb = detect_ram_gb()
    blender_bin = find_blender_binary(explicit_blender)
    return {
        "os": platform.system(),
        "arch": platform.machine(),
        "cpu": detect_cpu_brand(),
        "cpu_cores": os.cpu_count() or 1,
        "ram_gb": ram_gb,
        "profile": recommend_hardware_tier(ram_gb),
        "tools": {
            "blender_bin": blender_bin,
            "blender_version": probe_blender_version(blender_bin),
            "ffmpeg": shutil.which("ffmpeg"),
            "ffprobe": shutil.which("ffprobe"),
            "node": shutil.which("node"),
            "gltf_transform": shutil.which("gltf-transform"),
        },
    }
