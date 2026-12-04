# `yichen-worldforge-3d` — Yichen WorldForge 3D

Universal, fault-tolerant 3D production Skill suite and pure-stdlib Python kernel (`_core3d`) for AI coding agents across **Blender 4.2/5.x cinema worlds**, **Three.js / WebGPU interactive Web3D**, and **Godot 4 / Unity / Unreal game engine packs**.

## Install

```bash
npx skills add mcncarl/yichen-skills --skill yichen-worldforge-3d
```

## Zero-Key Quickstart ($0 Out of the Box)

Run a full environment, hardware tier, storage watermark, and zero-key provider check without configuring any paid API:

```bash
cd yichen-worldforge-3d
python3 modules/3d-director/scripts/doctor.py --live
python3 -m _core3d.cli providers -c hdri --free-only --live
python3 -m unittest discover -s tests -p "test_*.py" -v
```

## Included 8 Modules (Zero Nested `SKILL.md`)

1. `modules/3d-director/GUIDE.md` — Host doctor, Gate 0 5-dimension contract, 3-stage director review gates
2. `modules/3d-world-genesis/GUIDE.md` — Unified `SpatialIR` (`terrain.npz`, `water.geojson`, `network.json`, `parcels.json`) & `world_spec.json`
3. `modules/3d-asset-forge/GUIDE.md` — Screen-space pixel budget gate, multi-provider routing, Blender transform/`XYZ`/roughness normalization
4. `modules/3d-scene-assembly/GUIDE.md` — 7-layer namespace isolation (`L00`–`L60`) + zero-callback native keyframe baking
5. `modules/3d-physics-qa/GUIDE.md` — Fail-closed depsgraph world BVH grounding/clearance, `QUATERNION` trap guard, GLB round-trip gate
6. `modules/3d-target-cinema/GUIDE.md` — C2 smooth camera metrics, chunked double-fork detached rendering, Linux GPU 10s EGL/Vulkan preflight, 3-pack MP4
7. `modules/3d-target-webgame/GUIDE.md` — Three.js r170 GLB viewer scaffolding + `window.__WF3D_REPORT` WebGL telemetry QA
8. `modules/3d-target-engine/GUIDE.md` — Godot 4 / Unity / Unreal GLB export presets with mandatory factory-scene round-trip check

## Universal Built-in Providers & Private Local Plugin Overlay

Built-in universal providers only (no personal gateways, no hardcoded paths or credentials):
- **Free Zero-Key**: `polyhaven` (CC0 HDRIs, PBR textures, 3D props via `api.polyhaven.com`), `procedural` (offline Blender BMesh / Geometry Nodes)
- **Official BYOK / Web Handoff**: `hunyuan3d` (Tencent Cloud official API with strict 1–3 concurrency caps + Web portal guidance), `tripo_official`, `meshy_official`, `scenario_mcp` (optional), `local_oss` (self-hosted ComfyUI / Hunyuan3D-2 / TRELLIS)

To mount a personal aggregator CLI, corporate API gateway, or custom external storage root without modifying repository files, place local config/plugins outside Git in:

```text
~/.config/worldforge-3d/
├── profile.json           # Provider priority, external storage root, default framing/physics preset
└── providers.d/
    └── custom_provider.py # Auto-discovered ProviderAdapter plugin
```

See [references/provider-plugin-guide.md](./references/provider-plugin-guide.md) and [references/pitfalls.md](./references/pitfalls.md).

## License & Commercial Authorization

Governed by this repository's [Personal Learning and Non-Commercial Use License](../LICENSE). Personal learning and non-commercial workflow use are free; commercial use requires prior explicit written authorization (see the repository [README](../README.md) / [中文说明](../README.zh.md)).
