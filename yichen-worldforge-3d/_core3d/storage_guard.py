"""Generic 3-tier disk watermark guard with external-volume auto-tiering.

Rules:
- Never hardcodes personal drive labels.
- Priority for large project data/render caches:
  1. Explicit `storage_root` (from env `WORLDFORGE_STORAGE_ROOT` or user profile JSON),
     ONLY if its backing mount is actually mounted and writable (never silently falling back
     to `/Volumes` or the system disk when an external drive is disconnected).
  2. Internal volume (when free >= `internal_warn_gb`, default 30 GB).
  3. Auto-discovered mounted, writable external volume (`/Volumes/*` on macOS,
     `/mnt/*` or `/media/*` on Linux) with largest free space >= `internal_warn_gb`.
- Halts fail-closed (`status = "HALT_LOW_DISK"`) if selected volume has < `critical_halt_gb` (default 10 GB).
"""
from __future__ import annotations

import os
import platform
import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


def _volume_stat(path: Path) -> Optional[Dict[str, Any]]:
    try:
        probe_path = path
        while not probe_path.exists() and probe_path.parent != probe_path:
            probe_path = probe_path.parent
        usage = shutil.disk_usage(probe_path)
        return {
            "path": str(path),
            "probe_path": str(probe_path),
            "total_gb": round(usage.total / (1024**3), 1),
            "free_gb": round(usage.free / (1024**3), 1),
            "used_pct": round((usage.used / max(usage.total, 1)) * 100.0, 1),
        }
    except OSError:
        return None


def _validate_configured_storage_root(
    raw_path: str, home_dev: Optional[int]
) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
    """Verify configured storage root sits on a real, mounted, writable volume."""
    path = Path(raw_path).expanduser()
    sys_name = platform.system()
    parts = path.parts

    # Guard against disconnected external mounts (macOS /Volumes/<name>, Linux /mnt/<name> or /media/<name>)
    if sys_name == "Darwin" and len(parts) >= 2 and parts[0] == "/" and parts[1] == "Volumes":
        if len(parts) < 3:
            return False, "configured_root_is_volumes_container", None
        mount_root = Path("/Volumes") / parts[2]
        if not mount_root.is_dir():
            return False, "configured_external_volume_not_mounted", None
        try:
            st = os.stat(mount_root)
            if home_dev is not None and st.st_dev == home_dev:
                return False, "configured_external_volume_shares_system_disk", None
        except OSError:
            return False, "configured_external_volume_unreadable", None
    elif sys_name == "Linux" and len(parts) >= 2 and parts[0] == "/" and parts[1] in ("mnt", "media"):
        if len(parts) < 3:
            return False, "configured_root_is_mount_container", None
        mount_root = Path("/") / parts[1] / parts[2]
        if not mount_root.is_dir():
            return False, "configured_external_volume_not_mounted", None
        try:
            st = os.stat(mount_root)
            if (not os.path.ismount(mount_root)) and (home_dev is not None and st.st_dev == home_dev):
                return False, "configured_external_volume_not_mounted", None
        except OSError:
            return False, "configured_external_volume_unreadable", None

    # Locate deepest existing ancestor; reject falling back to bare root/mount container
    anc = path
    while not anc.exists() and anc.parent != anc:
        anc = anc.parent
    if not anc.is_dir():
        return False, "configured_root_ancestor_not_directory", None
    if anc in (Path("/"), Path("/Volumes"), Path("/mnt"), Path("/media")) and path != anc:
        return False, "configured_root_parent_not_mounted", None
    if not os.access(anc, os.W_OK):
        return False, "configured_root_not_writable", None

    stat = _volume_stat(path)
    if stat is None:
        return False, "configured_root_stat_failed", None
    return True, "ok", stat


def _discover_external_volumes() -> List[Dict[str, Any]]:
    sys_name = platform.system()
    roots: List[Path] = []
    if sys_name == "Darwin":
        vol_dir = Path("/Volumes")
        if vol_dir.is_dir():
            for child in sorted(vol_dir.iterdir()):
                if child.is_symlink() or not child.is_dir():
                    continue
                if child.name.startswith(".") or child.name.lower().startswith("macintosh hd"):
                    continue
                roots.append(child)
    elif sys_name == "Linux":
        for base in (Path("/mnt"), Path("/media")):
            if base.is_dir():
                for child in sorted(base.iterdir()):
                    if child.is_dir() and not child.name.startswith("."):
                        roots.append(child)

    found: List[Dict[str, Any]] = []
    try:
        home_dev = os.stat(Path.home()).st_dev
    except OSError:
        home_dev = None
    for r in roots:
        try:
            st = os.stat(r)
            if home_dev is not None and st.st_dev == home_dev:
                continue
        except OSError:
            continue
        if not os.access(r, os.W_OK):
            continue
        info = _volume_stat(r)
        if info and info["total_gb"] >= 20.0:
            found.append(info)
    found.sort(key=lambda item: item["free_gb"], reverse=True)
    return found


def evaluate_storage(
    project_root: Optional[Path] = None,
    configured_root: Optional[str] = None,
    internal_warn_gb: float = 30.0,
    critical_halt_gb: float = 10.0,
    auto_discover_external: bool = True,
) -> Dict[str, Any]:
    internal_anchor = project_root or Path.home()
    internal_stat = _volume_stat(internal_anchor)
    internal_free = internal_stat["free_gb"] if internal_stat else 0.0

    try:
        home_dev = os.stat(Path.home()).st_dev
    except OSError:
        home_dev = None

    configured_stat: Optional[Dict[str, Any]] = None
    configured_error: Optional[str] = None
    if configured_root:
        cfg_ok, cfg_reason, cfg_stat = _validate_configured_storage_root(configured_root, home_dev)
        if cfg_ok:
            configured_stat = cfg_stat
        else:
            configured_error = cfg_reason

    external_vols = _discover_external_volumes() if auto_discover_external else []

    selected_path: Optional[str] = None
    selected_free = 0.0
    status = "OK"
    reason = "internal_sufficient"

    # 1. Explicit configured storage root takes precedence ONLY when verified mounted, writable & healthy
    if configured_stat and configured_stat["free_gb"] >= critical_halt_gb:
        selected_path = configured_stat["path"]
        selected_free = configured_stat["free_gb"]
        if internal_free < internal_warn_gb:
            status = "TIERED_EXTERNAL"
            reason = f"configured_storage_root_selected_internal_low_{internal_free}GB"
        else:
            status = "CONFIGURED_ROOT"
            reason = "configured_storage_root_selected"
    # 2. Otherwise use internal volume if above warning watermark
    elif internal_free >= internal_warn_gb:
        selected_path = str(internal_anchor)
        selected_free = internal_free
        status = "OK"
        reason = "internal_sufficient" if not configured_error else f"internal_sufficient_after_{configured_error}"
    # 3. Internal is below warn threshold -> auto-tier to largest healthy mounted external volume
    elif external_vols and external_vols[0]["free_gb"] >= internal_warn_gb:
        best = external_vols[0]
        selected_path = str(Path(best["path"]) / "worldforge-3d-data")
        selected_free = best["free_gb"]
        status = "TIERED_EXTERNAL"
        reason = f"internal_free_{internal_free}GB_below_{internal_warn_gb}GB_auto_tiered"
    # 4. Fallback to internal if still above critical halt threshold
    elif internal_free >= critical_halt_gb:
        selected_path = str(internal_anchor)
        selected_free = internal_free
        status = "WARN_LOW_DISK"
        reason = f"internal_free_{internal_free}GB_below_{internal_warn_gb}GB_no_external_found"
    else:
        status = "HALT_LOW_DISK"
        reason = f"critical_low_disk_free_{internal_free}GB_below_{critical_halt_gb}GB"

    return {
        "ok": status != "HALT_LOW_DISK",
        "status": status,
        "reason": reason,
        "thresholds": {
            "internal_warn_gb": internal_warn_gb,
            "critical_halt_gb": critical_halt_gb,
        },
        "internal": internal_stat,
        "configured": configured_stat,
        "configured_error": configured_error,
        "discovered_external_count": len(external_vols),
        "selected_data_root": selected_path,
        "selected_free_gb": selected_free,
    }
