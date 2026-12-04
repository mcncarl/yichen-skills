"""Blender 4.2 / 5.2 / 5.3 dynamic compatibility shim.

Never hardcodes `BLENDER_EEVEE_NEXT` (removed/reverted to `BLENDER_EEVEE` in Blender 5.2)
or legacy Principled BSDF socket names or legacy `Action.fcurves` (replaced by slotted
`Action.layers -> strips -> channelbags -> fcurves` in Blender 5.x).
"""
from __future__ import annotations

from typing import Any, Dict, Iterator, List, Set


def resolve_eevee_engine(bpy_mod: Any) -> str:
    scene = bpy_mod.context.scene
    engines = [e.identifier for e in scene.render.bl_rna.properties["engine"].enum_items]
    for preferred in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"):
        if preferred in engines:
            return preferred
    return engines[0]


def set_bsdf_input(bsdf_node: Any, logical_name: str, value: Any) -> bool:
    aliases = {
        "Specular": ("Specular IOR Level", "Specular"),
        "Emission Color": ("Emission Color", "Emission"),
        "Coat Weight": ("Coat Weight", "Clearcoat"),
        "Subsurface Weight": ("Subsurface Weight", "Subsurface"),
    }
    candidates = aliases.get(logical_name, (logical_name,))
    for name in candidates:
        if name in bsdf_node.inputs:
            bsdf_node.inputs[name].default_value = value
            return True
    return False


def iter_action_fcurves(action: Any) -> Iterator[Any]:
    """Yield F-Curves from a Blender Action across 4.x (`fcurves`) and 5.x (`layers/channelbags`)."""
    if action is None:
        return
    if hasattr(action, "fcurves"):
        for fc in action.fcurves:
            yield fc
        return
    if hasattr(action, "layers"):
        for layer in action.layers:
            for strip in getattr(layer, "strips", ()):
                for bag in getattr(strip, "channelbags", ()):
                    for fc in getattr(bag, "fcurves", ()):
                        yield fc


def object_actions(obj: Any) -> List[Any]:
    """Collect active Action and any NLA strip Actions attached to an object."""
    anim = getattr(obj, "animation_data", None)
    if not anim:
        return []
    seen = set()
    acts: List[Any] = []
    if anim.action is not None:
        seen.add(id(anim.action))
        acts.append(anim.action)
    for track in getattr(anim, "nla_tracks", ()):
        for strip in getattr(track, "strips", ()):
            act = getattr(strip, "action", None)
            if act is not None and id(act) not in seen:
                seen.add(id(act))
                acts.append(act)
    return acts


def object_action_data_paths(obj: Any) -> Set[str]:
    """Return all F-Curve `data_path` strings driving `obj` (active action + NLA strips)."""
    paths: Set[str] = set()
    for act in object_actions(obj):
        for fc in iter_action_fcurves(act):
            dp = getattr(fc, "data_path", None)
            if dp:
                paths.add(dp)
    return paths


def probe_compat_shim(bpy_mod: Any) -> Dict[str, Any]:
    scene = bpy_mod.context.scene
    engines: List[str] = [e.identifier for e in scene.render.bl_rna.properties["engine"].enum_items]
    eevee_id = resolve_eevee_engine(bpy_mod)

    mat = bpy_mod.data.materials.new("__wf3d_shim_probe")
    mat.use_nodes = True
    bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    sockets = [s.name for s in bsdf.inputs]

    act = bpy_mod.data.actions.new("__wf3d_shim_act")
    has_slots = hasattr(act, "slots")
    slot_type = type(act.slots).__name__ if has_slots else None

    bpy_mod.data.actions.remove(act)
    bpy_mod.data.materials.remove(mat)

    gltf_props: List[str] = []
    try:
        op_rna = bpy_mod.ops.export_scene.gltf.get_rna_type()
        gltf_props = [p.identifier for p in op_rna.properties]
    except Exception:
        pass

    return {
        "blender_version": list(bpy_mod.app.version),
        "blender_version_string": bpy_mod.app.version_string,
        "available_engines": engines,
        "resolved_eevee_engine": eevee_id,
        "has_specular_ior_level": "Specular IOR Level" in sockets,
        "has_emission_color": "Emission Color" in sockets,
        "has_action_slots": has_slots,
        "action_slots_type": slot_type,
        "supports_gltf_draco": "export_draco_mesh_compression_enable" in gltf_props,
        "supports_gltf_meshopt": any("meshopt" in p for p in gltf_props),
    }
