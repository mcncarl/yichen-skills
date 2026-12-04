---
name: 3d-target-cinema
description: "Cinema & promotional 3D video delivery: C2 smooth camera verification, beat-synced audio timeline, chunked double-fork detached rendering with disk watermarks, Linux cloud GPU 10-second EGL/Vulkan preflight, EXR multi-pass, and 3-pack MP4 delivery (<30 MB mobile)."
---

# 3D Target: Cinema & Video Delivery

Turn a validated layered `.blend` into broadcast-grade cinema video without crashes, shaky cameras, or filled disks.

## Step 1 — Camera Smoothness Pre-Flight (Before Rendering)

Export sampled camera frames (`[{yaw, pitch, roll, speed, lens}, ...]`) and verify C2 smoothness before burning render hours:

```bash
python3 scripts/check_camera_smooth.py camera_track.json --fps 24
```

Target thresholds: `roll_max <= 8°`, `roll_swings <= 2`, `lens_swings <= 1` (prevents nauseating zoom pumping), `turn_acc_max <= 90°/s²`, `speed_acc_max <= 15 m/s²`.

## Step 2 — Chunked Crash-Safe Detached Rendering

Never run a 1,500-frame Blender command inline inside an interactive agent shell (risking process kill on shell timeout and progressive EEVEE RAM growth). Use the supervisor:

```bash
# Plan chunks & check 30 GB / 10 GB disk watermarks
python3 scripts/render_supervisor.py \
  --frames-dir ./render/frames --start 1 --end 1488 --chunk-size 250

# Enforce strict pre-encoding completeness gate (exits non-zero if any frame is missing, zero-byte, or .part)
python3 scripts/render_supervisor.py \
  --frames-dir ./render/frames --start 1 --end 1488 --audit
```

Built-in protections:
1. **Disk Watermark Guard**: refuses to start below `10 GB` free; recommends external volume auto-tiering below `30 GB`.
2. **200–300 Frame Chunks**: restarts a clean Blender process per chunk to prevent GPU/RAM bloat.
3. **Double-Fork `setsid` Detached Daemon**: survives parent shell termination cleanly.
4. **Disk Truth Encoding**: final FFmpeg encoding verifies actual frame completeness (`0` missing, `0` zero-byte, `0` leftover `.part`) rather than trusting historical job exit codes.

## Step 3 — Linux Cloud GPU 10-Second Preflight (Optional)

Before uploading multi-GB packed `.blend` archives to remote Linux GPU instances, generate and run the 10-second probe:

```bash
python3 scripts/render_supervisor.py --emit-cloud-preflight ./wf3d_cloud_preflight.sh
```

If headless EEVEE fails due to missing `libEGL`/`libvulkan`, switch to Cycles CUDA/OptiX before transferring assets.

## Step 4 — Three-Pack Video Delivery

For every final cut (composing natively in the Gate 0 aspect ratio — `2.39:1` / `16:9` / `9:16`, never hard-cropping), deliver three variants:
1. **Clean Master** (`*_master.mp4`, high bitrate, zero overlays — suitable for editing/AE compositing).
2. **Subtitled Release** (`*_subtitled.mp4`, clean outlined subtitles only, zero debug boxes/timecodes).
3. **Mobile Shareable** (`*_mobile.mp4`, H.264/AAC target `< 30 MB` for instant messaging preview).
