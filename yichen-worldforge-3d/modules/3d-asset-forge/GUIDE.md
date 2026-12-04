---
name: 3d-asset-forge
description: "Screen-space pixel budget gate, capability-based multi-provider 3D asset routing (Poly Haven CC0, Hunyuan 3D, Tripo, Meshy, Scenario, local OSS, user plugins), Blender transform/rotation/roughness normalization, and studio body/face QA renders."
---

# 3D Asset Forge (Budget Gate -> Routing -> Normalization)

Prevent wasted credits and broken imported GLBs by enforcing three mandatory steps for every external or generated 3D asset.

## Step 1 — Screen-Space Pixel Budget Gate (Before Any Spend)

Calculate projected vertical pixel height at the closest camera approach:

```bash
python3 scripts/forge_probe.py --height-m 1.75 --distance-m 12.0 --focal-mm 35 --res-y 1080
```

- `>= 250 px` (**hero**): dedicated hero model + rigging + high-res PBR justified.
- `100–249 px` (**midground**): prefer Poly Haven CC0 or lightweight medium-LOD asset; skip costly hero rigging.
- `< 100 px` (**background**): **REJECT paid AI hero generation** — downgrade to procedural BMesh or instanced low-poly.

## Step 2 — Capability-Based Provider Routing ($0 Probe First)

Route by capability tag (`img2mesh`, `text2mesh`, `rig`, `retarget`, `hdri`, `pbr`, `cc0_model`, `procedural`):

```bash
python3 scripts/forge_probe.py --capability img2mesh --max-usd 0.50 --live
python3 scripts/forge_probe.py --capability hdri --free-only --live
```

Key channel safeguards:
- **Poly Haven (`polyhaven`)**: 100% CC0 free, zero API key; first choice for real-world HDRI skies, seamless PBR textures, and common natural/urban props.
- **Tencent Hunyuan 3D (`hunyuan3d`)**: official API offers 100 one-time claimable new-account credits (not daily refresh); enforce strict concurrency caps (`Pro=3`, `Rapid & post-processing=1`); Web portals require user login before viewing workspace quotas.
- **Tripo / Meshy / Scenario**: check balance/OAuth status via `probe()`; never rely on Tripo Studio free web tier (blocks GLB export); fall back cleanly on HTTP 401 or `ECONNRESET`.
- **User Private Plugins**: any custom CLI/gateway in `~/.config/worldforge-3d/providers.d/` is automatically discovered and ranked according to `~/.config/worldforge-3d/profile.json`.

## Step 3 — Mandatory Blender Normalization & Turnaround Inspection

Every downloaded or AI-generated `.glb`/`.gltf` MUST pass `normalize_asset.py` before entering a master scene:

```bash
blender --background --factory-startup --python-exit-code 1 \
  --python scripts/normalize_asset.py -- \
  --input raw_asset.glb --output clean_asset.glb --target-height 1.75 --inspect-prefix ./qa/hero
```

What `normalize_asset.py` enforces automatically:
1. Removes stray `Icosphere*` helper meshes left by AI riggers.
2. Detaches dirty importer parent empties (`scale=0.01`, `-90°` Z rotation, floating offsets) while preserving world transform, then bakes transform into mesh data.
3. Grounds base center cleanly to `(0, 0, 0)` with uniform `scale = [1, 1, 1]`.
4. **Forces `rotation_mode = 'XYZ'`** on meshes so later Euler keyframe animations are never silently dropped by Blender's glTF exporter.
5. Clamps unrealistic scalar `Roughness < 0.25` to `0.45` to eliminate wet-plastic shine.
6. Optionally renders soft three-point studio `*_body.png` and `*_face.png` stills for visual QA.
