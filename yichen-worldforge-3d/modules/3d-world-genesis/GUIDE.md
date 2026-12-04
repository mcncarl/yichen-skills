---
name: 3d-world-genesis
description: "Compile real-world GIS (OSM Overpass + DEM elevation + river/basin walls) or procedural/stylized/studio maps into a unified SpatialIR (`terrain.npz`, `water.geojson`, `network.json`, `parcels.json`) and validated `world_spec.json`."
---

# 3D World Genesis (`SpatialIR` Compiler)

Compile every world — real city, sci-fi megastructure, stylized island, or studio stage — into one shared **Spatial Intermediate Representation (`SpatialIR`)** so all downstream skills (buildings, traffic, crowds, physics QA, camera clearance) work identically.

## Unified SpatialIR Contract

All coordinates use **local right-handed meters, Z-up**, origin `(0, 0, 0)` near the focal landmark:

```text
<project_data_root>/
├── world_spec.json             # Declarative single source of truth (Gate 0 lock)
└── spatial_ir/
    ├── terrain.npz             # Regular elevation grid (X, Y, Z meters) + bounds metadata
    ├── water.geojson           # River/lake polygons + water_z elevation
    ├── network.json            # Connected road/walkway/rail graph (nodes + directed edges + widths)
    └── parcels.json            # Buildable footprints (polygon, ground_z, height_m, zone/style tag)
```

## Quick Scaffold Command

```bash
python3 scripts/init_world_spec.py \
  --project-id demo-city \
  --world-type real_city \
  --targets cinema,webgame \
  --physics realistic \
  --aspect 2.39:1 \
  --fps 24 \
  --max-usd 0 \
  --out ./world_spec.json
```

## Critical World-Base Invariants

1. **No Fake Ocean Horizon**: for inland cities or mountain valleys, extend outer basin terrain / ridge silhouette walls beyond the camera far clip so distant low angles never show a flat ocean void.
2. **Continuous Road & Walkway Topology**: every vehicle or pedestrian spline MUST trace connected edges in `network.json` — never spawn actors on disconnected dead-end stubs that cause mid-shot teleportation.
3. **Terrain-Anchored Parcel Z**: compute each parcel's `ground_z` by sampling `terrain.npz` under the footprint (using minimum corner Z for sloped-hill foundations so stilts/basements anchor cleanly into terrain instead of hovering).
4. **External Storage Routing**: check `python3 -m _core3d.cli storage` before downloading multi-GB GIS/DEM tiles; write large caches to `selected_data_root`.
5. **Reproducible Provenance**: record exact bounding box, CRS transform, and source timestamps inside `world_spec.json` so rebuilding terrain never drifts coordinates relative to existing hero layers.
