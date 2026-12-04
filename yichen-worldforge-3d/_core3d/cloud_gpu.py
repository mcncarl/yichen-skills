"""Generic Linux cloud GPU 10-second graphics-stack preflight probe generator.

Before uploading multi-GB .blend archives to any Linux cloud GPU box (AutoDL, RunPod, Lambda, etc.),
run the generated probe to verify whether headless EEVEE (EGL/Vulkan) is supported or whether
the instance is compute-only and must switch to Cycles CUDA/OptiX.
"""
from __future__ import annotations

from typing import Dict

CLOUD_PREFLIGHT_SCRIPT = """#!/usr/bin/env bash
set -euo pipefail
echo "=== WorldForge 3D Cloud GPU Preflight (10s) ==="
command -v nvidia-smi >/dev/null && nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader || echo "NO_NVIDIA_SMI"
command -v blender >/dev/null && blender --version | head -n 1 || echo "NO_BLENDER"
ldconfig -p 2>/dev/null | grep -E "libEGL|libvulkan|libGL.so" | head -n 8 || echo "NO_EGL_VULKAN_LIBS"
if command -v blender >/dev/null; then
  blender --background --factory-startup --python-expr "
import bpy, json
scene = bpy.context.scene
engines = [e.identifier for e in scene.render.bl_rna.properties['engine'].enum_items]
eevee = 'BLENDER_EEVEE_NEXT' if 'BLENDER_EEVEE_NEXT' in engines else ('BLENDER_EEVEE' if 'BLENDER_EEVEE' in engines else engines[0])
eevee_ok = False
eevee_err = None
try:
    scene.render.engine = eevee
    scene.render.resolution_x = 64
    scene.render.resolution_y = 64
    scene.render.filepath = '/tmp/wf3d_eevee_probe.png'
    bpy.ops.render.render(write_still=True)
    eevee_ok = True
except Exception as exc:
    eevee_err = str(exc)
print('WF3D_CLOUD_PROBE', json.dumps({'eevee_engine': eevee, 'eevee_ok': eevee_ok, 'eevee_err': eevee_err, 'recommended': eevee if eevee_ok else 'CYCLES'}))
"
fi
"""


def get_cloud_preflight_bundle() -> Dict[str, str]:
    return {
        "filename": "wf3d_cloud_preflight.sh",
        "script": CLOUD_PREFLIGHT_SCRIPT,
        "usage": "scp wf3d_cloud_preflight.sh <host>:/tmp/ && ssh <host> 'bash /tmp/wf3d_cloud_preflight.sh'",
    }
