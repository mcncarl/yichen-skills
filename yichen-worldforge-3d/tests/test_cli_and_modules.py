"""CLI & self-contained module script execution tests for `yichen-worldforge-3d` ($0)."""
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

    def test_cli_and_module_scripts_standalone(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            env = self._clean_env(td)

            # Run doctor script from an unrelated working directory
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

            # Screen-space pixel budget rejection on distant prop
            p_bg = subprocess.run(
                [
                    sys.executable,
                    str(SKILL_ROOT / "modules/3d-asset-forge/scripts/forge_probe.py"),
                    "--height-m",
                    "1.7",
                    "--distance-m",
                    "90",
                ],
                cwd=td,
                env=env,
                capture_output=True,
                text=True,
                timeout=10,
            )
            self.assertEqual(p_bg.returncode, 0, p_bg.stderr)
            self.assertFalse(json.loads(p_bg.stdout)["pixel_budget"]["allow_paid_ai"])

            # Init world spec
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
            self.assertTrue(spec_out.is_file())

            # Scaffold Three.js viewer
            html_out = Path(td) / "web" / "index.html"
            p_web = subprocess.run(
                [
                    sys.executable,
                    str(SKILL_ROOT / "modules/3d-target-webgame/scripts/scaffold_web_viewer.py"),
                    "--glb",
                    "./scene.glb",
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
            self.assertIn("__WF3D_REPORT", html_out.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
