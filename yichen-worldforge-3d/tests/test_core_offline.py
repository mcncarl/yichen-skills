"""Offline unit & resilience tests for WorldForge 3D `_core3d` kernel ($0, no Blender required)."""
from __future__ import annotations

import json
import math
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from _core3d.cloud_gpu import get_cloud_preflight_bundle
from _core3d.config import load_config
from _core3d.daemon_runner import (
    atomic_write_json,
    audit_rendered_frames,
    plan_render_chunks,
    spawn_detached_command,
)
from _core3d.hardware import recommend_hardware_tier
from _core3d.ir_schema import (
    build_default_world_spec,
    estimate_screen_space_budget,
    evaluate_camera_smoothness,
    validate_world_spec,
)
from _core3d.providers.base import Capability, CircuitBreaker, ConcurrencyLimiter
from _core3d.providers.registry import ProviderRegistry
from _core3d.storage_guard import evaluate_storage


class ConfigAndHardwareTests(unittest.TestCase):
    def test_isolated_config_defaults_and_profile_override(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            env = {
                "WORLDFORGE_CONFIG_DIR": td,
                "WORLDFORGE_STORAGE_ROOT": "",
                "WORLDFORGE_PROVIDER_DIRS": "",
            }
            with mock.patch.dict(os.environ, env, clear=False):
                os.environ.pop("WORLDFORGE_STORAGE_ROOT", None)
                cfg = load_config()
                self.assertEqual(cfg["provider_priority"][0], "polyhaven")
                self.assertFalse(cfg["_meta"]["profile_exists"])

                # Write custom profile overlay
                (Path(td) / "profile.json").write_text(
                    json.dumps({"provider_priority": ["custom_gw", "polyhaven"], "defaults": {"fps": 60}}),
                    encoding="utf-8",
                )
                cfg2 = load_config()
                self.assertTrue(cfg2["_meta"]["profile_exists"])
                self.assertEqual(cfg2["provider_priority"][0], "custom_gw")
                self.assertEqual(cfg2["defaults"]["fps"], 60)
                self.assertEqual(cfg2["defaults"]["physics_preset"], "realistic")

    def test_hardware_tiers(self) -> None:
        self.assertEqual(recommend_hardware_tier(16.0)["tier"], "lite")
        self.assertTrue(recommend_hardware_tier(24.0)["use_lite_flag"])
        self.assertEqual(recommend_hardware_tier(32.0)["tier"], "standard")
        self.assertEqual(recommend_hardware_tier(48.0)["tier"], "high")
        self.assertEqual(recommend_hardware_tier(64.0)["max_texture_px"], 4096)


class StorageGuardTests(unittest.TestCase):
    def test_auto_tier_and_critical_halt(self) -> None:
        fake_low = {"path": "/internal", "probe_path": "/internal", "total_gb": 500.0, "free_gb": 15.0, "used_pct": 97.0}
        fake_ext = {"path": "/ext_ssd", "probe_path": "/ext_ssd", "total_gb": 2000.0, "free_gb": 1500.0, "used_pct": 25.0}
        with mock.patch("_core3d.storage_guard._volume_stat", return_value=fake_low), mock.patch(
            "_core3d.storage_guard._discover_external_volumes", return_value=[fake_ext]
        ):
            res = evaluate_storage(internal_warn_gb=30.0, critical_halt_gb=10.0)
            self.assertTrue(res["ok"])
            self.assertEqual(res["status"], "TIERED_EXTERNAL")
            self.assertIn("ext_ssd", res["selected_data_root"])

        fake_crit = {"path": "/internal", "probe_path": "/internal", "total_gb": 500.0, "free_gb": 5.0, "used_pct": 99.0}
        with mock.patch("_core3d.storage_guard._volume_stat", return_value=fake_crit), mock.patch(
            "_core3d.storage_guard._discover_external_volumes", return_value=[]
        ):
            res2 = evaluate_storage(internal_warn_gb=30.0, critical_halt_gb=10.0)
            self.assertFalse(res2["ok"])
            self.assertEqual(res2["status"], "HALT_LOW_DISK")


class SchemaBudgetAndSmoothnessTests(unittest.TestCase):
    def test_world_spec_validation(self) -> None:
        spec = build_default_world_spec("city-test", "real_city", ["cinema", "webgame"], "realistic", "2.39:1")
        self.assertTrue(validate_world_spec(spec)["ok"])
        bad = dict(spec, physics_preset="invalid_mode")
        self.assertFalse(validate_world_spec(bad)["ok"])

    def test_screen_space_pixel_budget_gate(self) -> None:
        hero = estimate_screen_space_budget(object_height_m=1.8, min_camera_distance_m=5.0, focal_length_mm=35.0, resolution_y=1080)
        self.assertEqual(hero["tier"], "hero")
        self.assertTrue(hero["allow_paid_ai"])

        bg = estimate_screen_space_budget(object_height_m=1.8, min_camera_distance_m=80.0, focal_length_mm=35.0, resolution_y=1080)
        self.assertEqual(bg["tier"], "background")
        self.assertFalse(bg["allow_paid_ai"])

    def test_camera_smoothness_pass_and_fail(self) -> None:
        smooth_samples = [
            {"yaw": i * 0.004, "pitch": 0.0, "roll": 0.0, "speed": 5.0, "lens": 35.0}
            for i in range(30)
        ]
        res_ok = evaluate_camera_smoothness(smooth_samples, fps=24.0)
        self.assertTrue(res_ok["ok"], res_ok)

        shaky_samples = [
            {
                "yaw": (0.25 if i % 2 == 0 else -0.25),
                "pitch": 0.0,
                "roll": math.radians(12.0 if i % 2 == 0 else -12.0),
                "speed": 2.0 if i % 2 == 0 else 10.0,
                "lens": 28.0 if i % 2 == 0 else 42.0,
            }
            for i in range(12)
        ]
        res_bad = evaluate_camera_smoothness(shaky_samples, fps=24.0)
        self.assertFalse(res_bad["ok"])
        self.assertGreaterEqual(len(res_bad["violations"]), 3)


class ProviderRegistryAndPluginTests(unittest.TestCase):
    def test_circuit_breaker_and_concurrency_limiter(self) -> None:
        cb = CircuitBreaker(failure_threshold=2, cooldown_sec=60.0)
        self.assertFalse(cb.is_open("p1", now=100.0))
        cb.record_failure("p1", "err1", now=100.0)
        self.assertFalse(cb.is_open("p1", now=101.0))
        cb.record_failure("p1", "err2", now=102.0)
        self.assertTrue(cb.is_open("p1", now=120.0))
        self.assertFalse(cb.is_open("p1", now=165.0))

        lim = ConcurrencyLimiter()
        lim.configure("hunyuan3d", Capability.RIG, 1)
        entered = threading.Event()
        release = threading.Event()

        def holder() -> None:
            with lim.acquire("hunyuan3d", Capability.RIG, timeout=2.0):
                entered.set()
                release.wait(timeout=2.0)

        t = threading.Thread(target=holder)
        t.start()
        self.assertTrue(entered.wait(timeout=2.0))
        with self.assertRaises(TimeoutError):
            with lim.acquire("hunyuan3d", Capability.RIG, timeout=0.05):
                pass
        release.set()
        t.join(timeout=2.0)

    def test_external_dropin_plugin_and_fault_isolation(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            pdir = Path(td) / "providers.d"
            pdir.mkdir(parents=True)
            (Path(td) / "profile.json").write_text(
                json.dumps({"provider_priority": ["demo_custom", "polyhaven", "procedural"]}),
                encoding="utf-8",
            )
            (pdir / "demo_custom.py").write_text(
                """
from _core3d.providers.base import Capability, EstimateResult, ProbeResult, ProviderAdapter
class DemoCustom(ProviderAdapter):
    name = "demo_custom"
    cost_tier = "paid"
    capabilities = (Capability.IMG2MESH, Capability.RIG)
    concurrency_limits = {Capability.IMG2MESH: 2}
    def probe(self, live=False):
        return ProbeResult(self.name, True, "ready", self.cost_tier, list(self.capabilities), source=self.source)
    def estimate(self, capability, **kwargs):
        return EstimateResult(self.name, capability, 0.19)
def create_provider(config):
    return DemoCustom(config)
""",
                encoding="utf-8",
            )
            # Broken plugin should warn, never crash registry
            (pdir / "broken_plugin.py").write_text("raise RuntimeError('boom')\n", encoding="utf-8")

            with mock.patch.dict(os.environ, {"WORLDFORGE_CONFIG_DIR": td, "WORLDFORGE_PROVIDER_DIRS": ""}, clear=False):
                cfg = load_config()
                reg = ProviderRegistry(cfg)
                self.assertIn("demo_custom", reg.providers)
                self.assertEqual(reg.providers["demo_custom"].source, "plugin:demo_custom.py")
                self.assertTrue(any("broken_plugin.py" in w for w in reg.plugin_warnings))

                routed = reg.route(Capability.IMG2MESH, allow_paid=True, max_usd=0.50)
                self.assertTrue(routed["ok"])
                self.assertEqual(routed["selected"]["provider"], "demo_custom")

                # Hunyuan strict concurrency limits must be configured automatically
                self.assertEqual(reg.limiter.get_limit("hunyuan3d", Capability.IMG2MESH), 3)
                self.assertEqual(reg.limiter.get_limit("hunyuan3d", Capability.RIG), 1)

                # Free-only HDRI routes cleanly to polyhaven
                hdri = reg.route(Capability.HDRI, allow_paid=False)
                self.assertTrue(hdri["ok"])
                self.assertEqual(hdri["selected"]["provider"], "polyhaven")

    def test_tripo_official_json_low_balance_trip(self) -> None:
        from _core3d.providers.tripo_official import TripoOfficialProvider

        prov = TripoOfficialProvider()
        fake_proc = mock.Mock(stdout='{"balance":10,"currency":"USD"}\n', stderr="")
        with mock.patch("shutil.which", return_value="/usr/local/bin/tripo"), mock.patch(
            "subprocess.run", return_value=fake_proc
        ), mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("TRIPO_API_KEY", None)
            res = prov.probe(live=True)
            self.assertFalse(res.available)
            self.assertEqual(res.status, "low_balance")
            self.assertEqual(res.balance_info, {"credits": 10.0})


class DaemonAndCloudTests(unittest.TestCase):
    def test_chunks_frame_audit_and_detached_atomic_worker(self) -> None:
        self.assertEqual(plan_render_chunks(1, 510, 250), [(1, 250), (251, 500), (501, 510)])
        with tempfile.TemporaryDirectory() as td:
            fdir = Path(td) / "frames"
            fdir.mkdir()
            for idx in (1, 2, 3):
                (fdir / f"frame_{idx:04d}.png").write_bytes(b"PNGDATA")
            self.assertTrue(audit_rendered_frames(fdir, 1, 3)["complete"])
            (fdir / "frame_0004.png").write_bytes(b"")
            audit_bad = audit_rendered_frames(fdir, 1, 4)
            self.assertFalse(audit_bad["complete"])
            self.assertEqual(audit_bad["zero_byte_frames"], [4])

            # Atomic write leaves no .part
            receipt = Path(td) / "receipt.json"
            atomic_write_json(receipt, {"ok": True})
            self.assertTrue(receipt.is_file())
            self.assertFalse(receipt.with_name("receipt.json.part").exists())

            # Real double-fork detached worker
            done_file = Path(td) / "detached_done.json"
            worker = (
                f"import json, os; p={str(done_file)!r}; "
                "open(p+'.part','w').write(json.dumps({'sid': os.getsid(0), 'ok': True})); "
                "os.replace(p+'.part', p)"
            )
            res = spawn_detached_command([sys.executable, "-c", worker])
            self.assertTrue(res["ok"])
            deadline = time.time() + 5.0
            while time.time() < deadline and not done_file.is_file():
                time.sleep(0.05)
            self.assertTrue(done_file.is_file())
            data = json.loads(done_file.read_text(encoding="utf-8"))
            self.assertTrue(data["ok"])
            if os.name == "posix":
                self.assertNotEqual(data["sid"], os.getsid(0))

    def test_cloud_preflight_bundle(self) -> None:
        b = get_cloud_preflight_bundle()
        self.assertIn("WF3D_CLOUD_PROBE", b["script"])
        self.assertIn("libEGL", b["script"])


if __name__ == "__main__":
    unittest.main()
