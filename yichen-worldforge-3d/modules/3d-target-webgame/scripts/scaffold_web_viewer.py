#!/usr/bin/env python3
"""Scaffold a clean Three.js r170 GLB viewer with automated WebGL telemetry (`window.__WF3D_REPORT`)."""
from __future__ import annotations

import argparse
import html
import json
import sys
from pathlib import Path

TEMPLATE = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{title}</title>
  <style>
    html, body {{ margin: 0; width: 100%; height: 100%; overflow: hidden; background: #10141c; color: #e5e7eb; font-family: system-ui, sans-serif; }}
    #hud {{ position: fixed; top: 12px; left: 12px; padding: 8px 12px; border-radius: 8px; background: rgba(16,20,28,0.75); font-size: 12px; backdrop-filter: blur(6px); }}
  </style>
  <script type="importmap">
  {{
    "imports": {{
      "three": "https://unpkg.com/three@0.170.0/build/three.module.js",
      "three/addons/": "https://unpkg.com/three@0.170.0/examples/jsm/"
    }}
  }}
  </script>
</head>
<body>
  <div id="hud">Loading 3D scene...</div>
  <script type="module">
    import * as THREE from 'three';
    import {{ OrbitControls }} from 'three/addons/controls/OrbitControls.js';
    import {{ GLTFLoader }} from 'three/addons/loaders/GLTFLoader.js';

    const report = {{ ready: false, errors: [], meshCount: 0, animationClips: 0, drawCalls: 0, triangles: 0, textures: 0, geometries: 0 }};
    window.__WF3D_REPORT = report;
    window.addEventListener('error', (e) => report.errors.push(e.message || String(e)));

    const renderer = new THREE.WebGLRenderer({{ antialias: true, preserveDrawingBuffer: true }});
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    renderer.setSize(window.innerWidth, window.innerHeight);
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.05;
    document.body.appendChild(renderer.domElement);

    const scene = new THREE.Scene();
    scene.background = new THREE.Color(0x162030);
    scene.add(new THREE.HemisphereLight(0xdbeafe, 0x334155, 1.1));
    const sun = new THREE.DirectionalLight(0xfff4e0, 2.2);
    sun.position.set(18, 28, 16);
    scene.add(sun);

    const camera = new THREE.PerspectiveCamera(45, window.innerWidth / window.innerHeight, 0.1, 2000);
    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;

    let mixer = null;
    const clock = new THREE.Clock();
    const loader = new GLTFLoader();
    loader.load({glb_url_json}, (gltf) => {{
      scene.add(gltf.scene);
      gltf.scene.traverse((obj) => {{ if (obj.isMesh) report.meshCount += 1; }});
      const box = new THREE.Box3().setFromObject(gltf.scene);
      const size = box.getSize(new THREE.Vector3());
      const center = box.getCenter(new THREE.Vector3());
      const maxDim = Math.max(size.x, size.y, size.z, 1);
      camera.near = Math.max(0.05, maxDim / 10000);
      camera.far = Math.max(2000, maxDim * 20);
      camera.updateProjectionMatrix();
      camera.position.set(center.x + maxDim * 1.1, center.y + maxDim * 0.75, center.z + maxDim * 1.4);
      controls.target.copy(center);
      controls.update();

      if (gltf.animations && gltf.animations.length > 0) {{
        report.animationClips = gltf.animations.length;
        mixer = new THREE.AnimationMixer(gltf.scene);
        gltf.animations.forEach((clip) => mixer.clipAction(clip).play());
      }}

      let frames = 0;
      function animate() {{
        requestAnimationFrame(animate);
        const dt = clock.getDelta();
        if (mixer) mixer.update(dt);
        controls.update();
        renderer.render(scene, camera);
        frames += 1;
        if (frames === 5) {{
          report.drawCalls = renderer.info.render.calls;
          report.triangles = renderer.info.render.triangles;
          report.textures = renderer.info.memory.textures;
          report.geometries = renderer.info.memory.geometries;
          report.ready = true;
          document.getElementById('hud').textContent =
            `Meshes: ${{report.meshCount}} | DrawCalls: ${{report.drawCalls}} | Tris: ${{report.triangles}} | Clips: ${{report.animationClips}}`;
        }}
      }}
      animate();
    }}, undefined, (err) => {{
      report.errors.push(String(err));
      report.ready = true;
      document.getElementById('hud').textContent = 'GLB load failed: ' + err;
    }});

    window.addEventListener('resize', () => {{
      camera.aspect = window.innerWidth / window.innerHeight;
      camera.updateProjectionMatrix();
      renderer.setSize(window.innerWidth, window.innerHeight);
    }});
  </script>
</body>
</html>
"""


def _safe_inline_script_json(value: str) -> str:
    """Serialize a string as JS literal safe inside an HTML `<script>` element."""
    return (
        json.dumps(value)
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def main() -> int:
    ap = argparse.ArgumentParser(description="Scaffold Three.js GLB viewer with WebGL QA telemetry")
    ap.add_argument("--glb", required=True, help="Relative or URL path to .glb from the output HTML")
    ap.add_argument("--out", required=True, help="Output index.html path")
    ap.add_argument("--title", default="WorldForge 3D Web Preview")
    args = ap.parse_args()

    out_path = Path(args.out).expanduser()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    rendered = TEMPLATE.format(
        title=html.escape(args.title),
        glb_url_json=_safe_inline_script_json(args.glb),
    )
    out_path.write_text(rendered, encoding="utf-8")
    print(json.dumps({"ok": True, "html": str(out_path), "glb": args.glb}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
