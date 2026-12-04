---
name: 3d-target-webgame
description: "Interactive Web3D & Three.js / WebGPU delivery pipeline: scaffold clean Three.js GLB viewers with ACES Filmic tone mapping and renderer.info telemetry, enforce glTF draw-call & byte budgets, and verify live rendering with headless browser WebGL QA."
---

# 3D Target: Web3D & Interactive Games

Deliver normalized, physics-verified `.glb` worlds straight into interactive browser experiences with measurable GPU budgets.

## Step 1 — Web3D Asset Budgets

Before shipping any `.glb` to browsers, inspect budgets (ideally with `@gltf-transform/cli inspect`):
- **Single Hero Showcase**: `<= 5 MB` compressed GLB, `<= 100k` triangles, `<= 30` draw calls.
- **Interactive City / World Slice**: `<= 15 MB` initial payload, `<= 250k` visible triangles, `<= 100` draw calls (merge static instanced meshes via `InstancedMesh`), textures capped at `1024px–2048px`.
- Verify `extensionsRequired` matches the target runtime (e.g., attach `DRACOLoader` or `MeshoptDecoder` if compressed).

## Step 2 — Scaffold Clean Three.js Viewer with Telemetry Hook

Generate a production-clean Three.js r170+ viewer exposing `window.__WF3D_REPORT` for automated QA:

```bash
python3 scripts/scaffold_web_viewer.py \
  --glb ./export/scene_ready.glb \
  --out ./web/index.html \
  --title "WorldForge 3D Preview"
```

The generated viewer includes:
- `ACESFilmicToneMapping`, `SRGBColorSpace`, OrbitControls, automatic bounding-box camera framing, and `AnimationMixer` playback for embedded glTF animations.
- Live `window.__WF3D_REPORT` JSON telemetry (`ready`, `errors`, `meshCount`, `animationClips`, `drawCalls`, `triangles`, `textures`, `geometries`).

## Step 3 — Mandatory Browser WebGL Visual & Telemetry QA

Never declare a Web3D page finished from static HTML checks alone:
1. Serve the build directory over local HTTP (`python3 -m http.server`) and open in an automated headless browser.
2. Wait for `window.__WF3D_REPORT.ready === true`.
3. Assert `errors.length === 0`, `meshCount >= 1`, `drawCalls <= budget`, and capture a screenshot to visually confirm lighting, scale, ground contact, and absence of black/pink missing-texture artifacts.
