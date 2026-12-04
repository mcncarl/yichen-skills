---
name: 3d-target-engine
description: "Game engine export presets for Godot 4, Unity, and Unreal: GLB-first PBR roughness preservation, engine-specific collision naming (`-colonly` / `UCX_`), welded LOD checks, XYZ rotation unification, and automated factory-scene round-trip verification."
---

# 3D Target: Game Engine Export (Godot 4 / Unity / Unreal)

Export clean, ready-to-import 3D assets and level packs without broken scales, missing roughness maps, or dropped animations.

## Engine Preset Matrix

| Target Engine | Format | Coordinate Convention | Collision Naming | Key Safeguard |
|---|---|---|---|---|
| **Godot 4** | `.glb` (glTF 2.0) | Y-up (`export_yup=True`), meters | `<MeshName>-colonly` (static collider) | Native glTF import preserves full Principled BSDF PBR + animations |
| **Unity** | `.glb` (glTFast) / `.fbx` fallback | Y-up, meters | Dedicated convex `COL_<MeshName>` | Prefer `.glb` with glTFast; FBX often drops roughness/metallic map links |
| **Unreal 5** | `.glb` (Interchange) / `.fbx` | Meters -> Unreal cm handled on import | `UCX_<MeshName>_00` convex hulls | Ensure all meshes have `rotation_mode='XYZ'` and applied scale `[1,1,1]` |

## Standardized Export Command

```bash
blender --background --factory-startup --python-exit-code 1 \
  --python scripts/export_engine_pack.py -- \
  --blend scene_master.blend --engine godot --output ./export/level_godot.glb
```

## Mandatory Post-Export Round-Trip Gate

Every export automatically reloads the produced `.glb` into a blank factory Blender scene (`verify_glb_roundtrip`) and fails closed if:
- Output file is missing or corrupt (`<= 512 bytes`)
- Any selected mesh vanished (`post_mesh_count < pre_mesh_count`)
- Expected textures or animation clips were silently dropped (e.g. from `QUATERNION` rotation mismatch)
