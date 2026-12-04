---
name: 3d-scene-assembly
description: "Declarative 7-layer Blender scene assembly (`L00_terrain` through `L60_camera`) with strict namespace isolation for parallel multi-agent builds and zero-callback native keyframe baking."
---

# 3D Scene Assembly (Layered Parallelism & Full Baking)

Assemble complex worlds cleanly without agents overwriting each other's lighting, fog, crowds, or hero props.

## Seven-Layer Namespace Contract

Each builder script (or parallel subagent/swarm worker) owns **strictly one collection prefix** and may only create, update, or purge objects inside its own layer:

| Layer Collection | Prefix | Ownership Scope |
|---|---|---|
| `L00_terrain` | `L00_` | Terrain heightfield, basin horizon wall, water planes |
| `L10_infrastructure` | `L10_` | Bridges, roads, walkways, rail tracks, quay walls |
| `L20_architecture` | `L20_` | Landmarks, procedural city blocks, parapets, rooftop units, signage |
| `L30_props` | `L30_` | Normalized CC0/AI street props, trees, boats, benches, seasonal decor |
| `L40_actors` | `L40_` | Rigged pedestrians, vehicles, animated hero characters (all `rotation_mode='XYZ'`) |
| `L50_lighting` | `L50_` | World HDRI shader, sun/moon key lights, practical lamps, atmospheric volume |
| `L60_camera` | `L60_` | Baked C2 smooth camera rig, DOF focus targets, framing guides |

## Mandatory Assembly Rules

1. **Idempotent Layer Rebuild**: every layer script wipes only its own `LXX_*` collection before rebuilding — never call global `bpy.data.objects.clear()` or mutate `L50_lighting` fog density from a prop script.
2. **Full Native Keyframe Baking**:
   - Bake all camera motion, vehicle paths, pedestrian gait cycles, and animated props into native Blender F-Curves / NLA / Actions (`action.slots` compatible in Blender 5.x).
   - **Zero `frame_change_pre` or `frame_change_post` Python handlers** in the saved render-ready `.blend`. Removing per-frame Python callbacks unlocks ~5 fps EEVEE throughput on modern unified-memory workstations and guarantees deterministic cloud GPU renders.
3. **Compatibility Shim Mandatory**: use `_core3d.compat_bpy.resolve_eevee_engine(bpy)` and `set_bsdf_input(...)` so scripts run unchanged across Blender 4.2, 5.2, and 5.3+.
4. **Pack External Media Before Transfer**: run `bpy.ops.file.pack_all()` before shipping a `.blend` to a remote GPU worker.

## Verification Command

Verify layer hygiene and zero frame callbacks on any `.blend` file:

```bash
blender --background --factory-startup --python-exit-code 1 \
  --python scripts/verify_layers.py -- --blend scene_master.blend
```
