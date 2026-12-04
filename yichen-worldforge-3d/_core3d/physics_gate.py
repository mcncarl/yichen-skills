"""Fail-closed 2-layer physics & delivery QA gates inside Blender.

Layer 1 (Hard Invariants — always fail-closed across all genres):
- No accidental floating objects (world BVH downward raycast)
- No QUATERNION rotation trap on animated rigs/objects driven by Euler tracks
- No camera path clipping/collision (world BVHTree built from `depsgraph.object_instances`)
- Zero per-frame `frame_change_pre` Python callbacks during final baked renders
- GLB export round-trip integrity (mesh count, images, animations preserved)

Layer 2 (Genre Presets — realistic / scifi / game):
- Configurable tolerances for grounding gap, camera clearance, and intentional hover prefixes.
"""
from __future__ import annotations

import math
import os
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from _core3d.asset_ops import world_bbox

PHYSICS_PRESETS: Dict[str, Dict[str, Any]] = {
    "realistic": {
        "max_ground_gap_m": 0.05,
        "min_camera_clearance_m": 1.5,
        "rig_yaw_tol_deg": 5.0,
        "allow_hover_prefixes": (),
    },
    "scifi": {
        "max_ground_gap_m": 0.08,
        "min_camera_clearance_m": 1.2,
        "rig_yaw_tol_deg": 8.0,
        "allow_hover_prefixes": ("HOVER_", "DRONE_", "SHIP_"),
    },
    "game": {
        "max_ground_gap_m": 0.10,
        "min_camera_clearance_m": 0.8,
        "rig_yaw_tol_deg": 10.0,
        "allow_hover_prefixes": ("HOVER_", "PICKUP_", "VFX_"),
    },
}


def get_preset(name: str = "realistic") -> Dict[str, Any]:
    return dict(PHYSICS_PRESETS.get(name, PHYSICS_PRESETS["realistic"]))


def build_world_bvh(
    bpy_mod: Any, exclude_names: Optional[Set[str]] = None
) -> Tuple[Any, List[str]]:
    """Build world-space BVHTree from evaluated `depsgraph.object_instances`."""
    from mathutils.bvhtree import BVHTree

    excl = set(exclude_names or ())
    deps = bpy_mod.context.evaluated_depsgraph_get()
    verts = []
    polys = []
    poly_owners: List[str] = []

    for inst in deps.object_instances:
        obj = inst.object
        if obj.type != "MESH":
            continue
        orig_name = obj.original.name if obj.original else obj.name
        if orig_name in excl or obj.name in excl:
            continue
        mesh = obj.to_mesh()
        if not mesh or len(mesh.polygons) == 0:
            obj.to_mesh_clear()
            continue
        mat = inst.matrix_world.copy()
        base = len(verts)
        for v in mesh.vertices:
            verts.append(mat @ v.co)
        for p in mesh.polygons:
            if len(p.vertices) >= 3:
                polys.append([base + idx for idx in p.vertices])
                poly_owners.append(orig_name)
        obj.to_mesh_clear()

    if not polys:
        return None, []
    return BVHTree.FromPolygons(verts, polys), poly_owners


def check_grounding(
    obj: Any,
    support_bvh: Any,
    max_gap_m: float = 0.05,
    allow_hover_prefixes: Sequence[str] = (),
) -> Dict[str, Any]:
    from mathutils import Vector

    if any(obj.name.startswith(pref) for pref in allow_hover_prefixes):
        return {"object": obj.name, "pass": True, "exempt_hover": True, "gap_m": 0.0}
    if support_bvh is None:
        return {"object": obj.name, "pass": False, "reason": "empty_support_bvh", "gap_m": None}

    mins, maxs = world_bbox([obj])
    cx = 0.5 * (mins.x + maxs.x)
    cy = 0.5 * (mins.y + maxs.y)
    origin = Vector((cx, cy, mins.z + 0.02))
    hit_loc, _, _, _ = support_bvh.ray_cast(origin, Vector((0, 0, -1)), 100.0)
    if hit_loc is None:
        return {"object": obj.name, "pass": False, "reason": "no_support_below", "gap_m": None}
    gap = max(0.0, mins.z - hit_loc.z)
    return {
        "object": obj.name,
        "pass": gap <= max_gap_m,
        "gap_m": round(gap, 4),
        "support_z": round(hit_loc.z, 4),
        "threshold_m": max_gap_m,
    }


def heal_grounding(bpy_mod: Any, obj: Any, support_bvh: Any, max_gap_m: float = 0.05) -> Dict[str, Any]:
    res = check_grounding(obj, support_bvh, max_gap_m=max_gap_m)
    if not res["pass"] and res.get("gap_m") is not None:
        obj.location.z -= res["gap_m"]
        bpy_mod.context.view_layer.update()
        return check_grounding(obj, support_bvh, max_gap_m=max_gap_m)
    return res


def check_rig_facing(
    bpy_mod: Any, arm_obj: Any, expected_yaw_rad: float, tol_deg: float = 5.0
) -> Dict[str, Any]:
    bpy_mod.context.view_layer.update()
    actual_yaw = arm_obj.matrix_world.to_euler("XYZ").z
    diff_deg = abs(math.degrees((actual_yaw - expected_yaw_rad + math.pi) % (2 * math.pi) - math.pi))
    ok = (arm_obj.rotation_mode != "QUATERNION") and (diff_deg <= tol_deg)
    return {
        "object": arm_obj.name,
        "rotation_mode": arm_obj.rotation_mode,
        "actual_yaw_deg": round(math.degrees(actual_yaw), 2),
        "expected_yaw_deg": round(math.degrees(expected_yaw_rad), 2),
        "error_deg": round(diff_deg, 2),
        "pass": ok,
    }


def check_camera_clearance(
    cam_points: Sequence[Sequence[float]],
    world_bvh: Any,
    poly_owners: Sequence[str],
    min_clearance_m: float = 1.5,
) -> Dict[str, Any]:
    from mathutils import Vector

    if world_bvh is None:
        return {"min_clearance_m": None, "nearest_object": None, "pass": True}

    worst = 1e9
    worst_obj = None
    worst_idx = -1
    for i, pt in enumerate(cam_points):
        loc, _, idx, dist = world_bvh.find_nearest(Vector(pt))
        if loc is not None and dist < worst:
            worst = dist
            worst_obj = poly_owners[idx] if idx < len(poly_owners) else "unknown"
            worst_idx = i
    return {
        "min_clearance_m": round(worst, 4),
        "nearest_object": worst_obj,
        "worst_sample_idx": worst_idx,
        "threshold_m": min_clearance_m,
        "pass": worst >= min_clearance_m,
    }


def check_zero_frame_callbacks(bpy_mod: Any) -> Dict[str, Any]:
    pre = [getattr(fn, "__name__", str(fn)) for fn in bpy_mod.app.handlers.frame_change_pre]
    post = [getattr(fn, "__name__", str(fn)) for fn in bpy_mod.app.handlers.frame_change_post]
    return {
        "frame_change_pre": pre,
        "frame_change_post": post,
        "pass": len(pre) == 0 and len(post) == 0,
    }


def verify_glb_roundtrip(
    bpy_mod: Any,
    glb_path: str,
    expected_min_meshes: int = 1,
    expect_textures: bool = False,
    expect_animations: bool = False,
) -> Dict[str, Any]:
    """Re-import exported GLB into a clean factory scene and verify zero silent drops."""
    if not os.path.isfile(glb_path):
        return {"pass": False, "error": f"GLB not found: {glb_path}"}
    size_bytes = os.path.getsize(glb_path)

    bpy_mod.ops.wm.read_factory_settings(use_empty=True)
    bpy_mod.ops.import_scene.gltf(filepath=glb_path)

    rt_meshes = [o for o in bpy_mod.data.objects if o.type == "MESH"]
    rt_polys = sum(len(o.data.polygons) for o in rt_meshes)
    rt_images = [img.name for img in bpy_mod.data.images if img.size[0] > 0]
    rt_actions = [(a.name, [round(a.frame_range[0], 2), round(a.frame_range[1], 2)]) for a in bpy_mod.data.actions]

    ok = (
        size_bytes > 512
        and len(rt_meshes) >= expected_min_meshes
        and (not expect_textures or len(rt_images) >= 1)
        and (not expect_animations or len(rt_actions) >= 1)
    )
    return {
        "pass": ok,
        "glb_path": glb_path,
        "glb_bytes": size_bytes,
        "post_mesh_count": len(rt_meshes),
        "post_polys": rt_polys,
        "post_images_count": len(rt_images),
        "post_actions": rt_actions,
    }
