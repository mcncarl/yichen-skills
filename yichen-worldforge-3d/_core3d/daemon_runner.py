"""Crash-safe detached daemon launcher, atomic file writes, and chunked render planning."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple


def atomic_write_bytes(target_path: Path, data: bytes) -> Path:
    target_path.parent.mkdir(parents=True, exist_ok=True)
    part_path = target_path.with_name(target_path.name + ".part")
    with open(part_path, "wb") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(part_path, target_path)
    return target_path


def atomic_write_json(target_path: Path, payload: Any) -> Path:
    raw = json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")
    return atomic_write_bytes(target_path, raw)


def plan_render_chunks(frame_start: int, frame_end: int, chunk_size: int = 250) -> List[Tuple[int, int]]:
    if frame_end < frame_start:
        raise ValueError("frame_end must be >= frame_start")
    if chunk_size <= 0:
        raise ValueError("chunk_size must be > 0")
    chunks: List[Tuple[int, int]] = []
    cur = frame_start
    while cur <= frame_end:
        nxt = min(frame_end, cur + chunk_size - 1)
        chunks.append((cur, nxt))
        cur = nxt + 1
    return chunks


def audit_rendered_frames(
    frames_dir: Path, frame_start: int, frame_end: int, pattern_prefix: str = "frame_"
) -> Dict[str, Any]:
    """Verify frame completeness directly on disk rather than trusting prior exit codes."""
    expected = list(range(frame_start, frame_end + 1))
    present: List[int] = []
    zero_byte: List[int] = []
    leftover_parts = [p.name for p in frames_dir.glob("*.part")] if frames_dir.is_dir() else []

    for idx in expected:
        matched = None
        for fmt in (f"{pattern_prefix}{idx:04d}.png", f"{pattern_prefix}{idx:05d}.png", f"{pattern_prefix}{idx}.png"):
            cand = frames_dir / fmt
            if cand.is_file():
                matched = cand
                break
        if matched is not None:
            if matched.stat().st_size > 0:
                present.append(idx)
            else:
                zero_byte.append(idx)

    missing = sorted(set(expected) - set(present))
    return {
        "complete": len(missing) == 0 and len(zero_byte) == 0 and len(leftover_parts) == 0,
        "expected_count": len(expected),
        "present_count": len(present),
        "missing_count": len(missing),
        "missing_sample": missing[:10],
        "zero_byte_frames": zero_byte[:10],
        "leftover_part_files": leftover_parts[:10],
    }


def spawn_detached_command(
    cmd: Sequence[str], log_path: Optional[Path] = None, cwd: Optional[Path] = None
) -> Dict[str, Any]:
    """Double-fork + setsid detached launcher that verifies actual child startup before returning."""
    cmd_list = [str(c) for c in cmd]
    log_str = str(log_path) if log_path else None
    cwd_str = str(cwd) if cwd else None

    if os.name != "posix":
        creationflags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(
            subprocess, "CREATE_NEW_PROCESS_GROUP", 0
        )
        try:
            out_fh = open(log_str, "ab") if log_str else subprocess.DEVNULL
            proc = subprocess.Popen(
                cmd_list,
                cwd=cwd_str,
                stdin=subprocess.DEVNULL,
                stdout=out_fh,
                stderr=subprocess.STDOUT if log_str else subprocess.DEVNULL,
                creationflags=creationflags,
            )
            return {"ok": True, "mode": "windows_detached", "pid": proc.pid, "cmd": cmd_list}
        except Exception as exc:
            return {"ok": False, "mode": "windows_detached", "pid": None, "error": str(exc), "cmd": cmd_list}

    launcher = f"""
import json, os, subprocess, sys
r_fd, w_fd = os.pipe()
pid = os.fork()
if pid > 0:
    os.close(w_fd)
    chunks = []
    while True:
        buf = os.read(r_fd, 4096)
        if not buf:
            break
        chunks.append(buf)
    os.close(r_fd)
    try:
        os.waitpid(pid, 0)
    except ChildProcessError:
        pass
    raw = b"".join(chunks).decode("utf-8", errors="replace").strip()
    if not raw:
        print(json.dumps({{"ok": False, "pid": None, "error": "detached grandchild exited without status"}}))
        sys.exit(1)
    print(raw)
    data = json.loads(raw)
    sys.exit(0 if data.get("ok") else 1)

os.close(r_fd)
os.setsid()
pid2 = os.fork()
if pid2 > 0:
    os.close(w_fd)
    os._exit(0)

log_path = {log_str!r}
try:
    out_fd = open(log_path, "ab") if log_path else subprocess.DEVNULL
    child = subprocess.Popen(
        {cmd_list!r},
        cwd={cwd_str!r},
        stdin=subprocess.DEVNULL,
        stdout=out_fd,
        stderr=subprocess.STDOUT if log_path else subprocess.DEVNULL,
        start_new_session=True,
        close_fds=True,
    )
    if out_fd is not subprocess.DEVNULL:
        out_fd.close()
    payload = json.dumps({{"ok": True, "pid": child.pid, "error": None}}).encode("utf-8")
    os.write(w_fd, payload)
    os.close(w_fd)
    os._exit(0)
except Exception as exc:
    payload = json.dumps({{"ok": False, "pid": None, "error": f"{{type(exc).__name__}}: {{exc}}"}}).encode("utf-8")
    try:
        os.write(w_fd, payload)
        os.close(w_fd)
    except OSError:
        pass
    os._exit(1)
"""
    t0 = time.perf_counter()
    proc = subprocess.run([sys.executable, "-c", launcher], capture_output=True, text=True, timeout=15)
    receipt: Dict[str, Any] = {}
    if proc.stdout.strip():
        try:
            receipt = json.loads(proc.stdout.strip().splitlines()[-1])
        except json.JSONDecodeError:
            receipt = {}
    ok = proc.returncode == 0 and bool(receipt.get("ok"))
    return {
        "ok": ok,
        "mode": "posix_double_fork_setsid",
        "pid": receipt.get("pid"),
        "error": receipt.get("error") or (proc.stderr.strip() or None if not ok else None),
        "launcher_exit": proc.returncode,
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 1),
        "stderr": proc.stderr.strip(),
        "cmd": cmd_list,
        "log_path": log_str,
    }
