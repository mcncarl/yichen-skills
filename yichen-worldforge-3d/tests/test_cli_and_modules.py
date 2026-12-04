"""CLI & self-contained module script tests for `yichen-worldforge-3d` ($0)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parents[1]


class CLIAndModulesTests(unittest.TestCase):
    def _clean_env(self, cfg_dir: str) -> dict:
        env = dict(os.environ)
        env["WORLDFORGE_CONFIG_DIR"] = cfg_dir
        env.pop("WORLDFORGE_STORAGE_ROOT", None)
        env.pop("WORLDFORGE_PROVIDER_DIRS", None)
        env.pop("WORLDFORGE_ROOT", None)
        return env

    def test_cli_and_module_scripts_standalone_and_profile_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            env = self._clean_env(td)

            # Write profile defaults to verify CLI picks them up when options are omitted
            (Path(td) / "profile.json").write_text(
                json.dumps({
                    "defaults": {
                        "fps": 60,
                        "aspect_ratio": "2.39:1",
                        "physics_preset": "scifi",
                        "render_chunk_frames": 120,
                    }
                }),
                encoding="utf-8",
            )

            p_doc = subprocess.run(
                [sys.executable, str(SKILL_ROOT / "modules/3d-director/scripts/doctor.py")],
                cwd=td,
                env=env,
                capture_output=True,
                text=True,
                timeout=20,
            )
            self.assertEqual(p_doc.returncode, 0, p_doc.stderr)
            doc = json.loads(p_doc.stdout)
            self.assertIn("polyhaven", doc["ready_providers"])

            # Pixel budget rejection on distant prop MUST block paid providers when routing in same invocation
            p_bg = subprocess.run(
                [
                    sys.executable,
                    str(SKILL_ROOT / "modules/3d-asset-forge/scripts/forge_probe.py"),
                    "--height-m",
                    "1.7",
                    "--distance-m",
                    "90",
                    "-c",
                    "img2mesh",
                ],
                cwd=td,
                env=env,
                capture_output=True,
                text=True,
                timeout=10,
            )
            bg_out = json.loads(p_bg.stdout)
            self.assertFalse(bg_out["pixel_budget"]["allow_paid_ai"])
            self.assertTrue(bg_out["paid_blocked_by_pixel_budget"])
            # Must NOT select a paid provider
            sel = bg_out["routing"]["selected"]
            if sel is not None:
                self.assertEqual(sel["estimate"]["estimated_usd"], 0.0)

            # Init world spec with omitted flags inherits profile.json defaults (60 fps, 2.39:1, scifi)
            spec_out = Path(td) / "world_spec.json"
            p_sp = subprocess.run(
                [
                    sys.executable,
                    str(SKILL_ROOT / "modules/3d-world-genesis/scripts/init_world_spec.py"),
                    "--project-id",
                    "city-demo",
                    "--out",
                    str(spec_out),
                ],
                cwd=td,
                env=env,
                capture_output=True,
                text=True,
                timeout=10,
            )
            self.assertEqual(p_sp.returncode, 0, p_sp.stderr)
            spec_data = json.loads(spec_out.read_text(encoding="utf-8"))
            self.assertEqual(spec_data["fps"], 60)
            self.assertEqual(spec_data["aspect_ratio"], "2.39:1")
            self.assertEqual(spec_data["physics_preset"], "scifi")

            # Render supervisor honors profile chunk size AND --audit fails closed on empty frame dir
            empty_frames = Path(td) / "empty_frames"
            empty_frames.mkdir()
            p_plan = subprocess.run(
                [
                    sys.executable,
                    str(SKILL_ROOT / "modules/3d-target-cinema/scripts/render_supervisor.py"),
                    "--frames-dir",
                    str(empty_frames),
                    "--start",
                    "1",
                    "--end",
                    "240",
                ],
                cwd=td,
                env=env,
                capture_output=True,
                text=True,
                timeout=10,
            )
            self.assertEqual(p_plan.returncode, 0, p_plan.stderr)
            plan_data = json.loads(p_plan.stdout)
            self.assertEqual(plan_data["chunk_size"], 120)
            self.assertEqual(plan_data["chunk_count"], 2)

            p_audit = subprocess.run(
                [
                    sys.executable,
                    str(SKILL_ROOT / "modules/3d-target-cinema/scripts/render_supervisor.py"),
                    "--frames-dir",
                    str(empty_frames),
                    "--start",
                    "1",
                    "--end",
                    "5",
                    "--audit",
                ],
                cwd=td,
                env=env,
                capture_output=True,
                text=True,
                timeout=10,
            )
            self.assertNotEqual(p_audit.returncode, 0, "Audit mode must fail on missing frames")
            self.assertFalse(json.loads(p_audit.stdout)["ok"])

            # Scaffold Three.js viewer escapes </script> injection AND scales camera.far dynamically
            html_out = Path(td) / "web" / "index.html"
            evil_glb = "./evil</script><script>alert(1)</script>.glb"
            p_web = subprocess.run(
                [
                    sys.executable,
                    str(SKILL_ROOT / "modules/3d-target-webgame/scripts/scaffold_web_viewer.py"),
                    "--glb",
                    evil_glb,
                    "--out",
                    str(html_out),
                ],
                cwd=td,
                env=env,
                capture_output=True,
                text=True,
                timeout=10,
            )
            self.assertEqual(p_web.returncode, 0, p_web.stderr)
            html_text = html_out.read_text(encoding="utf-8")
            self.assertIn("__WF3D_REPORT", html_text)
            self.assertNotIn("evil</script>", html_text)
            self.assertIn("\\u003c/script\\u003e", html_text)
            self.assertIn("camera.far = Math.max(2000, maxDim * 20);", html_text)


if __name__ == "__main__":
    unittest.main()
