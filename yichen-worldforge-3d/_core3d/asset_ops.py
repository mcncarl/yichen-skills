"""Blender asset normalization, anti-plastic cleanup, and hero studio inspection.

Captures real production traps:
- Dirty importer parents (scale=0.01, -90deg Z rotation, floating offsets)
- Stray `Icosphere*` helper meshes bundled inside AI-rigged GLBs
- `rotation_mode = 'QUATERNION'` on imported GLTF objects causing silent animation drop
  when Euler keyframes are inserted and re-exported to GLB
- Unrealistic low roughness (<0.25) making AI props look like wet plastic
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Tuple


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


def remove_stray_helper_meshes(bpy_mod: Any, objects: Iterable[Any]) -> List[str]:
    removed: List[str] = []
    for obj in list(objects):
        if obj.type == "MESH" and obj.name.startswith("Icosphere"):
            removed.append(obj.name)
            bpy_mod.data.objects.remove(obj, do_unlink=True)
    return removed


def clamp_plastic_roughness(meshes: Iterable[Any], min_roughness: float = 0.25, target_roughness: float = 0.45) -> int:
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


def normalize_meshes(
    bpy_mod: Any,
    meshes: List[Any],
    target_height: Optional[float] = None,
    ground_origin: bool = True,
    force_xyz_rotation: bool = True,
    fix_plastic_roughness: bool = True,
) -> Dict[str, Any]:
    """Detach dirty parents, bake world transforms, unify XYZ rotation, ground to Z=0."""
    from mathutils import Matrix

    mesh_list = [o for o in meshes if o.type == "MESH"]
    if not mesh_list:
        return {"ok": False, "error": "No mesh objects supplied"}

    # 1. Detach from dirty parents preserving world transform
    for obj in mesh_list:
        mw = obj.matrix_world.copy()
        obj.parent = None
        obj.matrix_world = mw
    bpy_mod.context.view_layer.update()

    # 2. Bake world matrix into mesh data & reset object transform + rotation_mode
    for obj in mesh_list:
        mw = obj.matrix_world.copy()
        obj.data.transform(mw)
        obj.matrix_world = Matrix.Identity(4)
        if force_xyz_rotation:
            obj.rotation_mode = "XYZ"
    bpy_mod.context.view_layer.update()

    # 3. Optional uniform scaling & base-center grounding at (0, 0, 0)
    mins, maxs = world_bbox(mesh_list)
    cur_h = max(maxs.z - mins.z, 1e-6)
    scale_factor = (target_height / cur_h) if (target_height and target_height > 0) else 1.0
    cx = 0.5 * (mins.x + maxs.x) if ground_origin else 0.0
    cy = 0.5 * (mins.y + maxs.y) if ground_origin else 0.0
    mz = mins.z if ground_origin else 0.0

    xform = Matrix.Scale(scale_factor, 4) @ Matrix.Translation((-cx, -cy, -mz))
    for obj in mesh_list:
        obj.data.transform(xform)

    clamped_mats = clamp_plastic_roughness(mesh_list) if fix_plastic_roughness else 0
    bpy_mod.context.view_layer.update()

    nmins, nmaxs = world_bbox(mesh_list)
    final_h = nmaxs.z - nmins.z
    grounded_ok = (abs(nmins.z) < 1e-4) if ground_origin else True
    height_ok = (abs(final_h - target_height) < 1e-3) if (target_height and target_height > 0) else True
    scale_ok = all(all(abs(v - 1.0) < 1e-4 for v in o.scale) for o in mesh_list)
    rot_ok = all(o.rotation_mode == "XYZ" for o in mesh_list) if force_xyz_rotation else True

    return {
        "ok": grounded_ok and height_ok and scale_ok and rot_ok,
        "mesh_count": len(mesh_list),
        "min_z": round(nmins.z, 6),
        "height": round(final_h, 6),
        "scales": [[round(v, 4) for v in o.scale] for o in mesh_list],
        "rotation_modes": [o.rotation_mode for o in mesh_list],
        "clamped_plastic_materials": clamped_mats,
    }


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
    lo, hi = world_bbox(meshes)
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
