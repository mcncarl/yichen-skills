---
name: yichen-worldforge-3d
description: "Yichen WorldForge 3D — universal 3D production suite for Blender 4.2/5.x, Three.js Web3D, and Godot/Unity/Unreal: Gate 0 5-dimension planning, SpatialIR city/world genesis, multi-provider asset forging (Poly Haven CC0, Tencent Cloud Hunyuan 3D, Tripo, Meshy, Scenario, local OSS, custom local plugins), L00-L60 parallel assembly, fail-closed physics QA, and crash-safe chunked rendering."
---

# Yichen WorldForge 3D (`yichen-worldforge-3d`)

Use this unified Skill for end-to-end 3D production: kilometer-scale real-world or stylized 3D city films, interactive Web3D/Three.js worlds, Godot/Unity/Unreal level packs, and hero 3D prop/character pipelines.

## Mandatory Startup Sequence

1. **Always start with `modules/3d-director/GUIDE.md`**: run the zero-cost environment, hardware, storage watermark, and provider doctor first:
   ```bash
   python3 modules/3d-director/scripts/doctor.py --live
   ```
2. **Lock Gate 0 (5 dimensions)** before any generation or scene building:
   - Subject & detail tier (`hero >= 250px`, `midground 100–249px`, `background < 100px` procedural only)
   - Target delivery (`cinema`, `webgame`, `godot` / `unity` / `unreal`, `ae_passes`)
   - 3D provider & spend ceiling (zero-key Poly Haven CC0 + Blender Procedural first; explicit confirmation before any paid call)
   - Framing & delivery specs (`2.39:1` / `16:9` / `9:16` native composition, resolution, FPS, 3-pack MP4)
   - Physics preset (`realistic` / `scifi` / `game`)
3. **Never spend paid credits** without explicit user confirmation and passing the screen-space pixel budget gate:
   ```bash
   python3 modules/3d-asset-forge/scripts/forge_probe.py --height-m 1.75 --distance-m 12 --focal-mm 35 --res-y 1080
   ```
4. **Private Local Overlay (Out of Repo)**: user-specific provider plugins (e.g., personal CLI aggregators or corporate gateways) and machine storage roots live strictly outside Git in `~/.config/worldforge-3d/` (`profile.json` + `providers.d/*.py`) and are discovered automatically.

## Module Routing Table

| Module | Purpose | Guide |
|---|---|---|
| `3d-director` | Environment doctor, Gate 0 5-dimension contract, 3-stage director review gates, routing | `modules/3d-director/GUIDE.md` |
| `3d-world-genesis` | Compile real-world GIS (OSM/DEM) or procedural/studio maps into unified `SpatialIR` & `world_spec.json` | `modules/3d-world-genesis/GUIDE.md` |
| `3d-asset-forge` | Screen-space pixel budget gate, multi-provider capability routing, Blender normalization & turnaround QA | `modules/3d-asset-forge/GUIDE.md` |
| `3d-scene-assembly` | 7-layer namespace isolation (`L00_terrain`..`L60_camera`) for parallel builds + zero-callback native baking | `modules/3d-scene-assembly/GUIDE.md` |
| `3d-physics-qa` | Fail-closed world BVH grounding & camera clearance, QUATERNION trap detection, GLB round-trip gate | `modules/3d-physics-qa/GUIDE.md` |
| `3d-target-cinema` | C2 smooth camera metrics, chunked detached rendering, disk watermarks, Linux GPU 10s preflight, 3-pack MP4 | `modules/3d-target-cinema/GUIDE.md` |
| `3d-target-webgame` | Three.js / WebGPU viewer scaffolding with `renderer.info` telemetry, glTF budgets, browser WebGL QA | `modules/3d-target-webgame/GUIDE.md` |
| `3d-target-engine` | Godot 4 / Unity / Unreal export presets (`-colonly`/`UCX_`), roughness preservation, round-trip gate | `modules/3d-target-engine/GUIDE.md` |

## Shared References & Core CLI

- Public technical pitfall catalog & automated checks: `references/pitfalls.md`
- Custom private provider plugin contract: `references/provider-plugin-guide.md`
- Generic profile template: `references/profile.example.json`
- Core CLI (from this skill root): `python3 -m _core3d.cli doctor|providers|storage|budget|init-spec|smooth`
