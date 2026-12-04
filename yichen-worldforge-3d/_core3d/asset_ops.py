"""Blender asset normalization, anti-plastic cleanup, and hero studio inspection.

Captures real production traps:
- Dirty importer empty parents (scale=0.01, -90deg Z rotation, floating offsets)
- Rigged / skinned characters (must preserve armature hierarchy, skin weights, and skeletal actions)
- Linked/shared mesh data blocks (must make single-user before baking per-object transforms)
- Shape keys / morph targets (must transform with `shape_keys=True`)
- Stray un-textured `Icosphere*` rig helper spheres (without deleting legitimate Icosphere props)
- `rotation_mode = 'QUATERNION'` trap (unify to `XYZ` without breaking existing quaternion tracks)
- Unrealistic low roughness (<0.25) making AI props look like wet plastic
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Tuple

from _core3d.compat_bpy import object_action_data_paths


def ensure_collection(bpy_mod: Any, name: str) -> Any:
    if name in bpy_mod.data.collections:
        return bpy_mod.data.collections[name]
    col = bpy_mod.data.collections.new(name)
    bpy_mod.context.scene.collection.children.link(col)
    return col


def link_only(obj: Any, col: Any) -> None:
    for existing in list(obj.users_collection):
        existing.objects.unlink(obj)
    col.objects.link(obj)


def world_bbox(objs: Iterable[Any]) -> Tuple[Any, Any]:
    from mathutils import Vector

    mins = Vector((1e18, 1e18, 1e18))
    maxs = Vector((-1e18, -1e18, -1e18))
    found = False
    for obj in objs:
        if obj.type != "MESH":
            continue
        found = True
        for corner in obj.bound_box:
            w = obj.matrix_world @ Vector(corner)
            mins.x = min(mins.x, w.x)
            mins.y = min(mins.y, w.y)
            mins.z = min(mins.z, w.z)
            maxs.x = max(maxs.x, w.x)
            maxs.y = max(maxs.y, w.y)
            maxs.z = max(maxs.z, w.z)
    if not found:
        return Vector((0.0, 0.0, 0.0)), Vector((0.0, 0.0, 0.0))
    return mins, maxs


def evaluated_world_bbox(bpy_mod: Any, objs: Iterable[Any]) -> Tuple[Any, Any]:
    """Compute world bounding box from evaluated depsgraph (captures shape keys & armature pose)."""
    from mathutils import Vector

    obj_list = [o for o in objs if o.type == "MESH"]
    if not obj_list:
        return Vector((0.0, 0.0, 0.0)), Vector((0.0, 0.0, 0.0))

    bpy_mod.context.view_layer.update()
    deps = bpy_mod.context.evaluated_depsgraph_get()
    mins = Vector((1e18, 1e18, 1e18))
    maxs = Vector((-1e18, -1e18, -1e18))
    found = False
    for obj in obj_list:
        ev = obj.evaluated_get(deps)
        me = ev.to_mesh()
        if not me or len(me.vertices) == 0:
            ev.to_mesh_clear()
            continue
        mw = ev.matrix_world
        for v in me.vertices:
            w = mw @ v.co
            found = True
            if w.x < mins.x:
                mins.x = w.x
            if w.y < mins.y:
                mins.y = w.y
            if w.z < mins.z:
                mins.z = w.z
            if w.x > maxs.x:
                maxs.x = w.x
            if w.y > maxs.y:
                maxs.y = w.y
            if w.z > maxs.z:
                maxs.z = w.z
        ev.to_mesh_clear()
    if not found:
        return world_bbox(obj_list)
    return mins, maxs


def _is_rigged_mesh(obj: Any) -> bool:
    if obj.type != "MESH":
        return False
    if obj.parent and obj.parent.type == "ARMATURE":
        return True
    if hasattr(obj, "find_armature") and obj.find_armature() is not None:
        return True
    for mod in getattr(obj, "modifiers", ()):
        if mod.type == "ARMATURE" and getattr(mod, "object", None) is not None:
            return True
    return False


def remove_stray_helper_meshes(
    bpy_mod: Any, objects: Iterable[Any], strict_rig_only: bool = True
) -> List[str]:
    """Remove stray AI-rigger `Icosphere*` helper spheres without deleting legitimate props."""
    obj_list = list(objects)
    has_armature = any(o.type == "ARMATURE" for o in obj_list)
    removed: List[str] = []
    for obj in obj_list:
        if obj.type != "MESH" or not obj.name.startswith("Icosphere"):
            continue
        if strict_rig_only:
            if not has_armature:
                continue
            if _is_rigged_mesh(obj):
                continue
            if len(obj.data.materials) > 0 or len(obj.vertex_groups) > 0:
                continue
            if len(obj.children) > 0 or object_action_data_paths(obj):
                continue
        removed.append(obj.name)
        bpy_mod.data.objects.remove(obj, do_unlink=True)
    return removed


def clamp_plastic_roughness(
    meshes: Iterable[Any], min_roughness: float = 0.25, target_roughness: float = 0.45
) -> int:
    clamped = 0
    for obj in meshes:
        if obj.type != "MESH" or not obj.data:
            continue
        for mat in obj.data.materials:
            if not mat or not mat.use_nodes:
                continue
            for node in mat.node_tree.nodes:
                if node.type == "BSDF_PRINCIPLED":
                    r = node.inputs.get("Roughness")
                    if r and not r.is_linked and r.default_value < min_roughness:
                        r.default_value = target_roughness
                        clamped += 1
    return clamped


def _unwrap_static_empty_roots(bpy_mod: Any, objects: List[Any]) -> List[str]:
    """Detach children from un-animated EMPTY wrapper roots keeping world transforms."""
    removed_empties: List[str] = []
    live_set = set(objects)
    while True:
        progressed = False
        for obj in list(live_set):
            if obj.type != "EMPTY":
                continue
            if obj.parent is not None or object_action_data_paths(obj):
                continue
            children = list(obj.children)
            for child in children:
                mw = child.matrix_world.copy()
                child.parent = None
                child.matrix_world = mw
            bpy_mod.context.view_layer.update()
            removed_empties.append(obj.name)
            live_set.discard(obj)
            bpy_mod.data.objects.remove(obj, do_unlink=True)
            progressed = True
        if not progressed:
            break
    return removed_empties


def normalize_hierarchy(
    bpy_mod: Any,
    objects: Iterable[Any],
    target_height: Optional[float] = None,
    ground_origin: bool = True,
    force_xyz_rotation: bool = True,
    fix_plastic_roughness: bool = True,
) -> Dict[str, Any]:
    """Normalize static props or rigged character hierarchies cleanly without losing skins or animations."""
    from mathutils import Matrix

    obj_list = list(objects)
    removed_empties = _unwrap_static_empty_roots(bpy_mod, obj_list)
    bpy_mod.context.view_layer.update()
    # Refresh surviving objects list
    surviving = [o for o in bpy_mod.data.objects if o.type in ("MESH", "ARMATURE")]
    mesh_list = [o for o in surviving if o.type == "MESH"]
    armature_list = [o for o in surviving if o.type == "ARMATURE"]
    if not mesh_list:
        return {"ok": False, "error": "No mesh objects supplied"}

    # Step 1: Bake static unrigged standalone meshes (single-user + shape_keys=True)
    baked_static: List[Any] = []
    for obj in mesh_list:
        paths = object_action_data_paths(obj)
        has_transform_anim = any(
            p in ("location", "scale", "rotation_quaternion", "rotation_euler") for p in paths
        )
        if _is_rigged_mesh(obj) or obj.parent is not None or len(obj.children) > 0 or has_transform_anim:
            continue
        if obj.data.users > 1:
            obj.data = obj.data.copy()
        mw = obj.matrix_world.copy()
        obj.data.transform(mw, shape_keys=True)
        obj.matrix_world = Matrix.Identity(4)
        if force_xyz_rotation and "rotation_quaternion" not in paths:
            obj.rotation_mode = "XYZ"
        baked_static.append(obj)
    bpy_mod.context.view_layer.update()

    # Step 2: Measure global evaluated world bbox across all meshes (incl. shape keys & rig pose)
    mins, maxs = evaluated_world_bbox(bpy_mod, mesh_list)
    cur_h = max(maxs.z - mins.z, 1e-6)
    scale_factor = (target_height / cur_h) if (target_height and target_height > 0) else 1.0
    cx = 0.5 * (mins.x + maxs.x) if ground_origin else 0.0
    cy = 0.5 * (mins.y + maxs.y) if ground_origin else 0.0
    mz = mins.z if ground_origin else 0.0
    xform = Matrix.Scale(scale_factor, 4) @ Matrix.Translation((-cx, -cy, -mz))

    # Step 3: Apply grounding/scaling transform
    baked_set = set(baked_static)
    for obj in baked_static:
        obj.data.transform(xform, shape_keys=True)

    # Apply root transform to armatures and any unbaked top-level roots (e.g., rigged/animated roots)
    for root in surviving:
        if root in baked_set:
            continue
        if root.parent is not None:
            continue
        paths = object_action_data_paths(root)
        new_mw = xform @ root.matrix_world
        if force_xyz_rotation and root.rotation_mode == "QUATERNION" and "rotation_quaternion" not in paths:
            root.rotation_mode = "XYZ"
        root.matrix_world = new_mw

    clamped_mats = clamp_plastic_roughness(mesh_list) if fix_plastic_roughness else 0
    bpy_mod.context.view_layer.update()

    nmins, nmaxs = evaluated_world_bbox(bpy_mod, mesh_list)
    final_h = nmaxs.z - nmins.z
    grounded_ok = (abs(nmins.z) < 1e-3) if ground_origin else True
    height_ok = (abs(final_h - target_height) < 1e-2) if (target_height and target_height > 0) else True
    static_scale_ok = all(all(abs(v - 1.0) < 1e-4 for v in o.scale) for o in baked_static)
    rot_ok = all(
        (o.rotation_mode == "XYZ") or ("rotation_quaternion" in object_action_data_paths(o))
        for o in baked_static
    ) if force_xyz_rotation else True

    return {
        "ok": grounded_ok and height_ok and static_scale_ok and rot_ok,
        "mesh_count": len(mesh_list),
        "armature_count": len(armature_list),
        "baked_static_count": len(baked_static),
        "removed_empty_wrappers": removed_empties,
        "min_z": round(nmins.z, 6),
        "height": round(final_h, 6),
        "scales": [[round(v, 4) for v in o.scale] for o in mesh_list],
        "rotation_modes": [o.rotation_mode for o in mesh_list],
        "clamped_plastic_materials": clamped_mats,
    }


def normalize_meshes(
    bpy_mod: Any,
    meshes: List[Any],
    target_height: Optional[float] = None,
    ground_origin: bool = True,
    force_xyz_rotation: bool = True,
    fix_plastic_roughness: bool = True,
) -> Dict[str, Any]:
    """Backward-compatible entry point delegating to `normalize_hierarchy`."""
    return normalize_hierarchy(
        bpy_mod,
        objects=list(bpy_mod.data.objects) if meshes else [],
        target_height=target_height,
        ground_origin=ground_origin,
        force_xyz_rotation=force_xyz_rotation,
        fix_plastic_roughness=fix_plastic_roughness,
    )


def render_studio_inspect(
    bpy_mod: Any,
    meshes: List[Any],
    out_prefix: str,
    facing: str = "-Y",
) -> Dict[str, Any]:
    """Render soft three-point studio body + close-up face inspection stills."""
    from mathutils import Vector
    from _core3d.compat_bpy import resolve_eevee_engine

    scene = bpy_mod.context.scene
    lo, hi = evaluated_world_bbox(bpy_mod, meshes)
    h = max(hi.z - lo.z, 0.25)
    centre = (lo + hi) * 0.5

    facing_map = {
        "+X": Vector((1, 0, 0)),
        "-X": Vector((-1, 0, 0)),
        "+Y": Vector((0, 1, 0)),
        "-Y": Vector((0, -1, 0)),
    }
    fd = facing_map.get(facing, Vector((0, -1, 0)))
    side = fd.cross(Vector((0, 0, 1)))

    world = bpy_mod.data.worlds.new("__wf3d_inspect_world") if scene.world is None else scene.world
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.32, 0.33, 0.35, 1.0)
        bg.inputs[1].default_value = 0.8

    for name, offset, energy in (
        ("__wf3d_key", fd * 3 + side * 2 + Vector((0, 0, 2)), 600),
        ("__wf3d_fill", fd * 3 - side * 3, 250),
        ("__wf3d_rim", -fd * 3 + Vector((0, 0, 3)), 400),
    ):
        ld = bpy_mod.data.lights.new(name, "AREA")
        ld.energy = energy * max(h, 0.5) ** 2
        ld.size = 2.0
        lobj = bpy_mod.data.objects.new(name, ld)
        scene.collection.objects.link(lobj)
        lobj.location = centre + offset * max(h, 0.5)
        lobj.rotation_euler = (centre - lobj.location).to_track_quat("-Z", "Y").to_euler()

    cd = bpy_mod.data.cameras.new("__wf3d_inspect_cam")
    cam = bpy_mod.data.objects.new("__wf3d_inspect_cam", cd)
    scene.collection.objects.link(cam)
    scene.camera = cam
    scene.render.engine = resolve_eevee_engine(bpy_mod)
    if hasattr(scene.eevee, "taa_render_samples"):
        scene.eevee.taa_render_samples = 16
    scene.view_settings.view_transform = "AgX"

    outputs: Dict[str, str] = {}
    head_tgt = Vector((centre.x, centre.y, hi.z - 0.08 * h))
    for tag, tgt, dist, lens, res in (
        ("body", centre, 2.6 * h, 50.0, (600, 900)),
        ("face", head_tgt, 0.55 * h, 85.0, (700, 700)),
    ):
        cd.lens = lens
        cam.location = tgt + fd * dist
        cam.rotation_euler = (tgt - cam.location).to_track_quat("-Z", "Y").to_euler()
        scene.render.resolution_x, scene.render.resolution_y = res
        out_path = f"{out_prefix}_{tag}.png"
        scene.render.filepath = out_path
        bpy_mod.ops.render.render(write_still=True)
        outputs[tag] = out_path

    return {"ok": True, "facing": facing, "height": round(h, 4), "renders": outputs}
