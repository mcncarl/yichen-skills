---
name: 3d-director
description: "Front-door 3D project orchestrator: run zero-cost hardware/storage/provider doctor, lock the Gate 0 5-dimension project contract (detail tier, targets, provider budget, aspect/resolution, physics preset), enforce 3-stage director gates, and route work across specialized 3D modules."
---

# 3D Director (Orchestrator & Gate 0)

Always enter every new 3D project through this skill before generating assets or writing Blender/Three.js code.

## Step 1 — Zero-Cost Environment & Provider Doctor

Run the black-box doctor script first (spends `$0`):

```bash
python3 scripts/doctor.py --live
```

Check four items from the JSON receipt before proceeding:
1. **Hardware tier**: `lite` (`<=24 GB` RAM -> 1K textures, 256 MB shadow pool), `standard`, or `high` (`>=48 GB` -> 4K textures, full baked throughput).
2. **Blender compatibility**: confirm Blender 4.2+ or 5.x binary is present; never hardcode `BLENDER_EEVEE_NEXT`.
3. **Storage watermark**: if internal free disk `< 30 GB`, route all `data/`, `assets/`, `blender/`, and `render/` outputs to `storage.selected_data_root`; if `HALT_LOW_DISK` (`< 10 GB`), stop and ask the user to free space or attach an external volume.
4. **Discovered providers**: note ready free providers (`polyhaven`, `procedural`), BYOK official providers (`hunyuan3d`, `tripo_official`, `meshy_official`, `scenario_mcp`, `local_oss`), and any user-local drop-in plugins loaded from `~/.config/worldforge-3d/providers.d/`.

## Step 2 — Gate 0 Five-Dimension Project Contract

Present a concise, structured Gate 0 card to the user and get explicit sign-off **before spending any paid credits or building full scenes**:

1. **Subject & Detail Tier**:
   - Close-up hero (`>=250 px` on screen): dedicated sculpted/AI hero model + high-res PBR + rig if animated.
   - Midground (`100–249 px`): medium LOD / Poly Haven CC0 props / modular facade detail.
   - Background (`<100 px`): procedural BMesh/instanced geometry only — never burn paid AI credits.
2. **Delivery Targets**: `cinema` (Blender video/stills + optional AE passes), `webgame` (Three.js/WebGPU), and/or `godot` / `unity` / `unreal` engine pack.
3. **3D Provider & Budget Cap**: show free zero-key options (`Poly Haven CC0`, `Blender Procedural`, `Tencent Cloud Hunyuan 3D` 100 one-time new-account console credits / Web portal after login) vs paid official/plugin options with per-task cost estimates, and lock `max_spend_usd`.
4. **Framing & Delivery Specs**: lock aspect ratio (`2.39:1` / `16:9` / `9:16` — compose natively, never hard-crop), resolution, FPS (`24`/`30`/`60`), and 3-pack video delivery (clean master, subtitled release, `<30 MB` mobile shareable).
5. **Physics Preset**: `realistic` (strict gravity & clearance), `scifi` (exempt `HOVER_`/`DRONE_`/`SHIP_` prefixes), or `game` (game-ready clearances + `PICKUP_`/`VFX_`).

Persist the approved contract into `world_spec.json` using `3d-world-genesis/scripts/init_world_spec.py`.

## Step 3 — Three-Stage Director Review Gates

Never jump straight from prompt to final render. Gate the workflow in three checkpoints:
- **Gate 1 (Greybox & Camera Previs)**: verify `SpatialIR` scale, camera trajectory C2 smoothness (`3d-target-cinema`), and screen-space pixel budget (`3d-asset-forge`) on fast clay/EEVEE previs.
- **Gate 2 (Hero Asset & Layered Assembly)**: normalize every external asset (`rotation_mode='XYZ'`, grounded Z=0, anti-plastic roughness) and assemble layers `L00`–`L60` with zero per-frame callbacks (`3d-scene-assembly`).
- **Gate 3 (Fail-Closed QA & Delivery)**: pass `3d-physics-qa` (BVH grounding/clearance, rig yaw, GLB round-trip) before launching detached chunked renders or WebGL/engine exports.

## Routing Map

- World terrain/GIS/city base -> `3d-world-genesis`
- Asset sourcing, pixel budget lock, normalization -> `3d-asset-forge`
- Parallel layered Blender scene assembly & baking -> `3d-scene-assembly`
- Physics invariants & GLB round-trip gate -> `3d-physics-qa`
- Cinema rendering, audio sync, MP4 packaging -> `3d-target-cinema`
- Three.js / WebGPU interactive app & WebGL QA -> `3d-target-webgame`
- Godot / Unity / Unreal export presets -> `3d-target-engine`
