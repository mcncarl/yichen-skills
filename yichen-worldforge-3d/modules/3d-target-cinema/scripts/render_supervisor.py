#!/usr/bin/env python3
"""Chunked render planner, disk watermark gate, frame auditor, and cloud preflight exporter."""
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
from _core3d.cloud_gpu import get_cloud_preflight_bundle  # noqa: E402
from _core3d.config import load_config  # noqa: E402
from _core3d.daemon_runner import audit_rendered_frames, plan_render_chunks  # noqa: E402
from _core3d.storage_guard import evaluate_storage  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description="Chunked render supervisor, frame audit & cloud preflight")
    ap.add_argument("--frames-dir", default=None, help="Directory holding rendered frame_XXXX.png files")
    ap.add_argument("--start", type=int, default=1)
    ap.add_argument("--end", type=int, default=100)
    ap.add_argument("--chunk-size", type=int, default=None, help="Override profile default render_chunk_frames")
    ap.add_argument(
        "--audit",
        "--require-complete",
        dest="audit_mode",
        action="store_true",
        help="Enforce pre-encoding frame completeness (exit non-zero if any frame is missing, zero-byte, or .part)",
    )
    ap.add_argument("--emit-cloud-preflight", default=None, help="Write Linux cloud GPU 10s preflight shell script")
    args = ap.parse_args()

    if args.emit_cloud_preflight:
        bundle = get_cloud_preflight_bundle()
        dest = Path(args.emit_cloud_preflight).expanduser()
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(bundle["script"], encoding="utf-8")
        os.chmod(dest, 0o755)
        print(json.dumps({"ok": True, "written": str(dest), "usage": bundle["usage"]}, ensure_ascii=False))
        return 0

    cfg = load_config()
    st_cfg = cfg["storage"]
    defs = cfg.get("defaults", {})
    chunk_size = args.chunk_size if args.chunk_size is not None else int(defs.get("render_chunk_frames", 250))

    storage = evaluate_storage(
        project_root=Path(args.frames_dir).expanduser() if args.frames_dir else None,
        configured_root=st_cfg.get("storage_root"),
        internal_warn_gb=float(st_cfg.get("internal_warn_gb", 30.0)),
        critical_halt_gb=float(st_cfg.get("critical_halt_gb", 10.0)),
        auto_discover_external=bool(st_cfg.get("auto_discover_external", True)),
    )
    chunks = plan_render_chunks(args.start, args.end, chunk_size)
    audit = (
        audit_rendered_frames(Path(args.frames_dir).expanduser(), args.start, args.end)
        if args.frames_dir
        else None
    )

    ok = bool(storage["ok"])
    mode = "audit" if args.audit_mode else "plan"
    if args.audit_mode:
        if audit is None:
            ok = False
        else:
            ok = ok and bool(audit["complete"])

    out = {
        "ok": ok,
        "mode": mode,
        "storage": storage,
        "chunk_size": chunk_size,
        "chunk_count": len(chunks),
        "chunks": chunks,
        "frame_audit": audit,
    }
    print(json.dumps(out, ensure_ascii=False))
    return 0 if out["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
