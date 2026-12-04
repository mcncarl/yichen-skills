---
name: 3d-physics-qa
description: "Fail-closed 2-layer physics & asset QA gate in Blender: evaluated depsgraph world BVH grounding & camera corridor clearance, QUATERNION rotation trap detection, realistic/scifi/game preset tolerances, and GLB export round-trip integrity."
---

# 3D Physics & Delivery QA Gate (Fail-Closed)

Run this gate before committing to expensive final renders or publishing Web3D/game engine assets. Any Layer 1 hard-invariant failure MUST block delivery until healed or explicitly fixed.

## Two-Layer Invariant Architecture

### Layer 1 — Hard Invariants (Always Fail-Closed)
1. **No Accidental Floating**: downward raycast from object bottom center against evaluated world support BVH must hit within preset `max_ground_gap_m` (auto-heal available via `--auto-heal`).
2. **No Quaternion Rotation Trap**: animated objects and rigged armatures driven by Euler tracks MUST NOT use `rotation_mode == 'QUATERNION'` (prevents sideways walking rigs and silent glTF animation loss).
3. **Camera Corridor Clearance**: build a single world-space `BVHTree` from `depsgraph.object_instances` (capturing evaluated modifiers and geometry-node instances) and verify every sampled camera frame maintains `>= min_camera_clearance_m`.
4. **Zero Per-Frame Python Callbacks**: `bpy.app.handlers.frame_change_pre` and `frame_change_post` must be empty in baked render scenes.
5. **GLB Round-Trip Integrity**: re-import every exported `.glb` into a clean factory Blender scene and confirm mesh count, embedded textures, and animation clips survive intact.

### Layer 2 — Genre Presets (`--preset`)
- `realistic`: `max_ground_gap_m = 0.05`, `min_camera_clearance_m = 1.5`, no hover exemptions.
- `scifi`: `max_ground_gap_m = 0.08`, `min_camera_clearance_m = 1.2`, exempt prefixes `HOVER_`, `DRONE_`, `SHIP_`.
- `game`: `max_ground_gap_m = 0.10`, `min_camera_clearance_m = 0.8`, exempt prefixes `HOVER_`, `PICKUP_`, `VFX_`.

## Usage

```bash
blender --background --factory-startup --python-exit-code 1 \
  --python scripts/run_physics_gate.py -- \
  --blend scene_master.blend --preset realistic --check-collection L30_props [--auto-heal]
```

To also validate an exported GLB in the same pass:

```bash
blender --background --factory-startup --python-exit-code 1 \
  --python scripts/run_physics_gate.py -- \
  --glb export/scene_ready.glb --expect-textures --expect-animations
```
