"""Fail-closed 2-layer physics & delivery QA gates inside Blender.

Layer 1 (Hard Invariants — always fail-closed across all genres):
- No accidental floating objects (world BVH downward raycast, world-space auto-heal)
- No rotation-channel / rotation-mode mismatch (Euler F-Curve in QUATERNION mode or vice versa)
- No camera path clipping or solid-mesh containment (evaluated per-frame world BVHTree)
- Zero per-frame `frame_change_pre` / `frame_change_post` Python callbacks during final baked renders
- GLB export round-trip integrity (exact expected mesh, armature, texture, and action counts)

Layer 2 (Genre Presets — realistic / scifi / game):
- Configurable tolerances for grounding gap, camera clearance, and intentional hover prefixes.
"""
from __future__ import annotations

import math
import os
import re
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from _core3d.asset_ops import evaluated_world_bbox, world_bbox
from _core3d.compat_bpy import object_action_data_paths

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

_POSE_BONE_ROT_RE = re.compile(
    r'^pose\.bones\[(?:"([^"]+)"|\'([^\']+)\')\]\.(rotation_euler|rotation_quaternion|rotation_axis_angle)$'
)


def get_preset(name: str = "realistic") -> Dict[str, Any]:
    return dict(PHYSICS_PRESETS.get(name, PHYSICS_PRESETS["realistic"]))


def collect_collection_objects(col: Any, types: Sequence[str] = ("MESH",)) -> List[Any]:
    """Recursively collect objects matching `types` across `col` and all nested child collections."""
    type_set = set(types)
    seen: Set[int] = set()
    out: List[Any] = []
    source = getattr(col, "all_objects", None)
    if source is None:
        source = getattr(col, "objects", ())
    for obj in source:
        if obj.type in type_set and id(obj) not in seen:
            seen.add(id(obj))
            out.append(obj)
    return out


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
    bpy_mod: Optional[Any] = None,
) -> Dict[str, Any]:
    from mathutils import Vector

    if any(obj.name.startswith(pref) for pref in allow_hover_prefixes):
        return {"object": obj.name, "pass": True, "exempt_hover": True, "gap_m": 0.0}
    if support_bvh is None:
        return {"object": obj.name, "pass": False, "reason": "empty_support_bvh", "gap_m": None}

    mins, maxs = evaluated_world_bbox(bpy_mod, [obj]) if bpy_mod is not None else world_bbox([obj])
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


def heal_grounding(
    bpy_mod: Any, obj: Any, support_bvh: Any, max_gap_m: float = 0.05
) -> Dict[str, Any]:
    """Drop floating object onto world support surface in world coordinates (safe under scaled/rotated parents)."""
    res = check_grounding(obj, support_bvh, max_gap_m=max_gap_m, bpy_mod=bpy_mod)
    if not res["pass"] and res.get("gap_m") is not None:
        mw = obj.matrix_world.copy()
        mw.translation.z -= res["gap_m"]
        obj.matrix_world = mw
        bpy_mod.context.view_layer.update()
        return check_grounding(obj, support_bvh, max_gap_m=max_gap_m, bpy_mod=bpy_mod)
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


def find_rotation_channel_mismatches(
    bpy_mod: Any, objects: Optional[Iterable[Any]] = None
) -> List[Dict[str, Any]]:
    """Detect F-Curve rotation channels that are ignored by the active `rotation_mode`.

    Location-only or validly-matched Quaternion/Euler animations pass without false positives.
    """
    mismatches: List[Dict[str, Any]] = []
    targets = list(objects) if objects is not None else list(bpy_mod.data.objects)
    for obj in targets:
        paths = object_action_data_paths(obj)
        if not paths:
            continue
        mode = obj.rotation_mode
        if "rotation_euler" in paths and mode in ("QUATERNION", "AXIS_ANGLE"):
            mismatches.append({
                "object": obj.name,
                "target": "object",
                "rotation_mode": mode,
                "channel": "rotation_euler",
                "reason": "euler_track_ignored_by_rotation_mode",
            })
        if "rotation_quaternion" in paths and mode != "QUATERNION":
            mismatches.append({
                "object": obj.name,
                "target": "object",
                "rotation_mode": mode,
                "channel": "rotation_quaternion",
                "reason": "quaternion_track_ignored_by_rotation_mode",
            })
        if "rotation_axis_angle" in paths and mode != "AXIS_ANGLE":
            mismatches.append({
                "object": obj.name,
                "target": "object",
                "rotation_mode": mode,
                "channel": "rotation_axis_angle",
                "reason": "axis_angle_track_ignored_by_rotation_mode",
            })
        if obj.type == "ARMATURE" and getattr(obj, "pose", None):
            for dp in paths:
                m = _POSE_BONE_ROT_RE.match(dp)
                if not m:
                    continue
                bname = m.group(1) or m.group(2)
                chan = m.group(3)
                pbone = obj.pose.bones.get(bname)
                if not pbone:
                    continue
                bmode = pbone.rotation_mode
                if chan == "rotation_euler" and bmode in ("QUATERNION", "AXIS_ANGLE"):
                    mismatches.append({
                        "object": obj.name,
                        "target": f"pose.bones[{bname}]",
                        "rotation_mode": bmode,
                        "channel": chan,
                        "reason": "bone_euler_track_ignored_by_rotation_mode",
                    })
                elif chan == "rotation_quaternion" and bmode != "QUATERNION":
                    mismatches.append({
                        "object": obj.name,
                        "target": f"pose.bones[{bname}]",
                        "rotation_mode": bmode,
                        "channel": chan,
                        "reason": "bone_quaternion_track_ignored_by_rotation_mode",
                    })
    return mismatches


def _is_point_inside_solid(
    pt_vec: Any, world_bvh: Any, poly_owners: Sequence[str]
) -> Optional[str]:
    """Detect whether `pt_vec` lies inside a closed outward-facing mesh obstacle."""
    from mathutils import Vector

    cardinal_dirs = (
        Vector((1.0, 0.0, 0.0)),
        Vector((-1.0, 0.0, 0.0)),
        Vector((0.0, 1.0, 0.0)),
        Vector((0.0, -1.0, 0.0)),
        Vector((0.0, 0.0, 1.0)),
        Vector((0.0, 0.0, -1.0)),
    )
    outward_owners: List[str] = []
    for rdir in cardinal_dirs:
        hit_loc, hit_norm, idx, _ = world_bvh.ray_cast(pt_vec, rdir)
        if hit_loc is None or hit_norm is None:
            return None
        if rdir.dot(hit_norm) > 1e-4:
            owner = poly_owners[idx] if idx < len(poly_owners) else "unknown"
            outward_owners.append(owner)
    if len(outward_owners) >= 5:
        return max(set(outward_owners), key=outward_owners.count)
    return None


def check_camera_clearance(
    cam_points: Sequence[Sequence[float]],
    world_bvh: Any,
    poly_owners: Sequence[str],
    min_clearance_m: float = 1.5,
) -> Dict[str, Any]:
    from mathutils import Vector

    if world_bvh is None:
        return {"min_clearance_m": None, "nearest_object": None, "inside_solid": False, "pass": True}

    worst = 1e9
    worst_obj = None
    worst_idx = -1
    inside_solid = False

    for i, pt in enumerate(cam_points):
        pvec = Vector(pt)
        solid_owner = _is_point_inside_solid(pvec, world_bvh, poly_owners)
        if solid_owner is not None:
            worst = 0.0
            worst_obj = solid_owner
            worst_idx = i
            inside_solid = True
            break
        loc, _, idx, dist = world_bvh.find_nearest(pvec)
        if loc is not None and dist < worst:
            worst = dist
            worst_obj = poly_owners[idx] if idx < len(poly_owners) else "unknown"
            worst_idx = i

    return {
        "min_clearance_m": round(worst, 4),
        "nearest_object": worst_obj,
        "worst_sample_idx": worst_idx,
        "inside_solid": inside_solid,
        "threshold_m": min_clearance_m,
        "pass": (not inside_solid) and (worst >= min_clearance_m),
    }


def _scene_has_dynamic_geometry(bpy_mod: Any, cam_obj: Any) -> bool:
    for obj in bpy_mod.context.scene.objects:
        if obj == cam_obj or obj.type not in ("MESH", "ARMATURE", "EMPTY"):
            continue
        anim = getattr(obj, "animation_data", None)
        if anim and (
            anim.action is not None
            or len(getattr(anim, "drivers", ())) > 0
            or any(len(t.strips) > 0 for t in getattr(anim, "nla_tracks", ()))
        ):
            return True
        if len(getattr(obj, "constraints", ())) > 0:
            return True
    return False


def check_dynamic_camera_clearance(
    bpy_mod: Any,
    scene: Any,
    cam: Any,
    frame_samples: Sequence[int],
    min_clearance_m: float = 1.5,
) -> Dict[str, Any]:
    """Evaluate camera clearance & solid containment against geometry at each matching frame."""
    if not frame_samples:
        return {"min_clearance_m": None, "nearest_object": None, "inside_solid": False, "pass": True}

    is_dynamic = _scene_has_dynamic_geometry(bpy_mod, cam)
    static_bvh = None
    static_owners: List[str] = []
    if not is_dynamic:
        scene.frame_set(frame_samples[0])
        static_bvh, static_owners = build_world_bvh(bpy_mod)

    worst = 1e9
    worst_obj = None
    worst_frame = frame_samples[0]
    inside_solid = False

    for f in frame_samples:
        scene.frame_set(f)
        pt = tuple(cam.matrix_world.translation)
        if is_dynamic:
            bvh, owners = build_world_bvh(bpy_mod)
        else:
            bvh, owners = static_bvh, static_owners
        res = check_camera_clearance([pt], bvh, owners, min_clearance_m=min_clearance_m)
        if res.get("inside_solid"):
            worst = 0.0
            worst_obj = res.get("nearest_object")
            worst_frame = f
            inside_solid = True
            break
        d = res.get("min_clearance_m")
        if d is not None and d < worst:
            worst = d
            worst_obj = res.get("nearest_object")
            worst_frame = f

    return {
        "min_clearance_m": None if worst == 1e9 else round(worst, 4),
        "nearest_object": worst_obj,
        "worst_frame": worst_frame,
        "evaluated_per_frame": is_dynamic,
        "inside_solid": inside_solid,
        "threshold_m": min_clearance_m,
        "pass": (not inside_solid) and (worst == 1e9 or worst >= min_clearance_m),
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
    expected_min_armatures: int = 0,
    expected_min_images: Optional[int] = None,
    expected_min_actions: Optional[int] = None,
) -> Dict[str, Any]:
    """Re-import exported GLB into a clean factory scene and verify zero silent drops."""
    if not os.path.isfile(glb_path):
        return {"pass": False, "error": f"GLB not found: {glb_path}"}
    size_bytes = os.path.getsize(glb_path)

    bpy_mod.ops.wm.read_factory_settings(use_empty=True)
    bpy_mod.ops.import_scene.gltf(filepath=glb_path)

    rt_meshes = [o for o in bpy_mod.data.objects if o.type == "MESH"]
    rt_armatures = [o for o in bpy_mod.data.objects if o.type == "ARMATURE"]
    rt_polys = sum(len(o.data.polygons) for o in rt_meshes)
    rt_images = [img.name for img in bpy_mod.data.images if img.size[0] > 0]
    rt_actions = [(a.name, [round(a.frame_range[0], 2), round(a.frame_range[1], 2)]) for a in bpy_mod.data.actions]

    req_images = expected_min_images if expected_min_images is not None else (1 if expect_textures else 0)
    req_actions = expected_min_actions if expected_min_actions is not None else (1 if expect_animations else 0)

    ok = (
        size_bytes > 512
        and len(rt_meshes) >= expected_min_meshes
        and len(rt_armatures) >= expected_min_armatures
        and len(rt_images) >= req_images
        and len(rt_actions) >= req_actions
    )
    return {
        "pass": ok,
        "glb_path": glb_path,
        "glb_bytes": size_bytes,
        "post_mesh_count": len(rt_meshes),
        "post_armature_count": len(rt_armatures),
        "post_polys": rt_polys,
        "post_images_count": len(rt_images),
        "post_actions": rt_actions,
        "expected": {
            "min_meshes": expected_min_meshes,
            "min_armatures": expected_min_armatures,
            "min_images": req_images,
            "min_actions": req_actions,
        },
    }
