"""Offline unit & adversarial regression tests for `yichen-worldforge-3d` `_core3d` kernel ($0)."""
from __future__ import annotations

import io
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
from _core3d.providers.base import Capability, CircuitBreaker, ConcurrencyLimiter, EstimateResult, ProbeResult, ProviderAdapter
from _core3d.providers.polyhaven import PolyHavenProvider, _resolve_contained_path, _validate_asset_id
from _core3d.providers.registry import ProviderRegistry
from _core3d.providers.scenario_mcp import ScenarioMCPProvider
from _core3d.providers.tripo_official import TripoOfficialProvider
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

    def test_disconnected_configured_external_volume_rejected(self) -> None:
        fake_low = {"path": "/internal", "probe_path": "/internal", "total_gb": 500.0, "free_gb": 15.0, "used_pct": 97.0}
        disconnected = "/Volumes/WF3D_NonExistent_Drive_999/worldforge-data"
        with mock.patch("_core3d.storage_guard._volume_stat", return_value=fake_low), mock.patch(
            "_core3d.storage_guard._discover_external_volumes", return_value=[]
        ):
            res = evaluate_storage(
                configured_root=disconnected,
                internal_warn_gb=30.0,
                critical_halt_gb=10.0,
                auto_discover_external=True,
            )
            self.assertIsNone(res["configured"])
            self.assertIsNotNone(res["configured_error"])
            self.assertNotEqual(res["selected_data_root"], disconnected)
            self.assertEqual(res["status"], "WARN_LOW_DISK")


class SchemaBudgetAndSmoothnessTests(unittest.TestCase):
    def test_world_spec_validation_and_invalid_delivery_params(self) -> None:
        spec = build_default_world_spec("city-test", "real_city", ["cinema", "webgame"], "realistic", "2.39:1")
        self.assertTrue(validate_world_spec(spec)["ok"])

        # Custom aspect ratio like 4:3 computes matching resolution and passes
        spec_43 = build_default_world_spec("retro-test", "real_city", ["cinema"], "realistic", "4:3")
        self.assertTrue(validate_world_spec(spec_43)["ok"], validate_world_spec(spec_43))
        self.assertEqual(spec_43["resolution"], {"width": 1440, "height": 1080})

        # Invalid physics_preset
        self.assertFalse(validate_world_spec(dict(spec, physics_preset="invalid_mode"))["ok"])
        # Zero FPS or boolean FPS
        self.assertFalse(validate_world_spec(dict(spec, fps=0))["ok"])
        self.assertFalse(validate_world_spec(dict(spec, fps=True))["ok"])
        # Negative or NaN spend ceiling
        bad_budget = dict(spec, budget={"max_spend_usd": -1.0})
        self.assertFalse(validate_world_spec(bad_budget)["ok"])
        bad_nan = dict(spec, budget={"max_spend_usd": float("nan")})
        self.assertFalse(validate_world_spec(bad_nan)["ok"])
        # Mismatched aspect_ratio vs resolution (4:3 claimed with 1920x1080)
        bad_aspect = dict(spec, aspect_ratio="4:3", resolution={"width": 1920, "height": 1080})
        self.assertFalse(validate_world_spec(bad_aspect)["ok"])

    def test_screen_space_pixel_budget_gate(self) -> None:
        hero = estimate_screen_space_budget(object_height_m=1.8, min_camera_distance_m=5.0, focal_length_mm=35.0, resolution_y=1080)
        self.assertEqual(hero["tier"], "hero")
        self.assertTrue(hero["allow_paid_ai"])

        bg = estimate_screen_space_budget(object_height_m=1.8, min_camera_distance_m=80.0, focal_length_mm=35.0, resolution_y=1080)
        self.assertEqual(bg["tier"], "background")
        self.assertFalse(bg["allow_paid_ai"])

    def test_camera_smoothness_pass_shaky_and_180_antiparallel_flip(self) -> None:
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

        # Exact 180-degree antiparallel snap (0, 0, 180, 180) must NOT report 0 angular acceleration
        flip_samples = [
            {"yaw": 0.0, "pitch": 0.0, "roll": 0.0, "speed": 0.0, "lens": 35.0},
            {"yaw": 0.0, "pitch": 0.0, "roll": 0.0, "speed": 0.0, "lens": 35.0},
            {"yaw": math.pi, "pitch": 0.0, "roll": 0.0, "speed": 0.0, "lens": 35.0},
            {"yaw": math.pi, "pitch": 0.0, "roll": 0.0, "speed": 0.0, "lens": 35.0},
        ]
        res_flip = evaluate_camera_smoothness(flip_samples, fps=24.0)
        self.assertFalse(res_flip["ok"], res_flip)
        self.assertGreater(res_flip["metrics"]["turn_acc_max_deg_s2"], 1000.0)


class ProviderRegistryAndPluginTests(unittest.TestCase):
    def test_circuit_breaker_and_hunyuan_shared_pools(self) -> None:
        cb = CircuitBreaker(failure_threshold=2, cooldown_sec=60.0)
        self.assertFalse(cb.is_open("p1", now=100.0))
        cb.record_failure("p1", "err1", now=100.0)
        self.assertFalse(cb.is_open("p1", now=101.0))
        cb.record_failure("p1", "err2", now=102.0)
        self.assertTrue(cb.is_open("p1", now=120.0))
        self.assertFalse(cb.is_open("p1", now=165.0))

        with tempfile.TemporaryDirectory() as td, mock.patch.dict(
            os.environ, {"WORLDFORGE_CONFIG_DIR": td, "WORLDFORGE_PROVIDER_DIRS": ""}, clear=False
        ):
            reg = ProviderRegistry(load_config())
            # Hunyuan Pro image + text share 3-slot 'pro' pool; rapid & rig share 1-slot 'single' pool
            hy = reg.providers["hunyuan3d"]
            self.assertEqual(hy.resolve_pool_key(Capability.IMG2MESH, mode="pro_normal"), "pro")
            self.assertEqual(hy.resolve_pool_key(Capability.TEXT2MESH, mode="pro_normal"), "pro")
            self.assertEqual(hy.resolve_pool_key(Capability.IMG2MESH, mode="rapid"), "single")
            self.assertEqual(hy.resolve_pool_key(Capability.RIG), "single")
            self.assertEqual(reg.limiter.get_limit("hunyuan3d", "pro"), 3)
            self.assertEqual(reg.limiter.get_limit("hunyuan3d", "single"), 1)

            # Verify 3 shared slots across img2mesh + text2mesh block a 4th concurrent call
            with reg.acquire_slot("hunyuan3d", Capability.IMG2MESH, mode="pro_normal", timeout=1.0), \
                 reg.acquire_slot("hunyuan3d", Capability.IMG2MESH, mode="pro_normal", timeout=1.0), \
                 reg.acquire_slot("hunyuan3d", Capability.TEXT2MESH, mode="pro_normal", timeout=1.0):
                with self.assertRaises(TimeoutError):
                    with reg.acquire_slot("hunyuan3d", Capability.TEXT2MESH, mode="pro_normal", timeout=0.05):
                        pass

            # Verify rapid mode acquires single-slot pool and blocks concurrent rig
            entered = threading.Event()
            release = threading.Event()

            def holder() -> None:
                with reg.acquire_slot("hunyuan3d", Capability.IMG2MESH, mode="rapid", timeout=2.0):
                    entered.set()
                    release.wait(timeout=2.0)

            t = threading.Thread(target=holder)
            t.start()
            self.assertTrue(entered.wait(timeout=2.0))
            with self.assertRaises(TimeoutError):
                with reg.acquire_slot("hunyuan3d", Capability.RIG, timeout=0.05):
                    pass
            release.set()
            t.join(timeout=2.0)

    def test_external_plugin_isolation_during_discovery_and_routing(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            pdir = Path(td) / "providers.d"
            pdir.mkdir(parents=True)
            (Path(td) / "profile.json").write_text(
                json.dumps({"provider_priority": ["throwing_gw", "demo_custom", "polyhaven", "procedural"]}),
                encoding="utf-8",
            )
            (pdir / "throwing_gw.py").write_text(
                """
from _core3d.providers.base import Capability, ProviderAdapter
class ThrowingGW(ProviderAdapter):
    name = "throwing_gw"
    cost_tier = "paid"
    capabilities = (Capability.IMG2MESH,)
    def probe(self, live=False):
        raise RuntimeError("probe crashed")
    def estimate(self, capability, **kwargs):
        raise RuntimeError("estimate crashed")
def create_provider(config):
    return ThrowingGW(config)
""",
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
            (pdir / "broken_plugin.py").write_text("raise RuntimeError('boom')\n", encoding="utf-8")

            with mock.patch.dict(os.environ, {"WORLDFORGE_CONFIG_DIR": td, "WORLDFORGE_PROVIDER_DIRS": ""}, clear=False):
                cfg = load_config()
                reg = ProviderRegistry(cfg)
                self.assertIn("demo_custom", reg.providers)
                self.assertTrue(any("broken_plugin.py" in w for w in reg.plugin_warnings))

                # throwing_gw raises during estimate(), must be isolated so demo_custom is selected
                routed = reg.route(Capability.IMG2MESH, allow_paid=True, max_usd=0.50)
                self.assertTrue(routed["ok"], routed)
                self.assertEqual(routed["selected"]["provider"], "demo_custom")
                self.assertEqual(routed["fallback_chain"][0]["reason"], "estimate_exception")

    def test_tripo_auth_failure_and_task_specific_credit_routing(self) -> None:
        prov = TripoOfficialProvider()

        # 1) Signed-out CLI returning nonzero exit code must be unavailable (auth_required)
        failed_proc = mock.Mock(returncode=1, stdout="", stderr="Error: login required")
        with mock.patch("shutil.which", return_value="/usr/local/bin/tripo"), mock.patch(
            "subprocess.run", return_value=failed_proc
        ), mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("TRIPO_API_KEY", None)
            res = prov.probe(live=True)
            self.assertFalse(res.available)
            self.assertEqual(res.status, "auth_required")

        # 2) 15 credits: allows 10-credit retarget, rejects 30-credit img2mesh during routing
        ok_15 = mock.Mock(returncode=0, stdout='{"balance":15,"currency":"USD"}\n', stderr="")
        with tempfile.TemporaryDirectory() as td, mock.patch("shutil.which", return_value="/usr/local/bin/tripo"), \
             mock.patch("subprocess.run", return_value=ok_15), mock.patch.dict(
                 os.environ, {"WORLDFORGE_CONFIG_DIR": td, "WORLDFORGE_PROVIDER_DIRS": ""}, clear=False
             ):
            os.environ.pop("TRIPO_API_KEY", None)
            reg = ProviderRegistry(load_config())
            r_retarget = reg.route(Capability.RETARGET, allow_paid=True, live_probe=True)
            self.assertTrue(r_retarget["ok"], r_retarget)
            self.assertEqual(r_retarget["selected"]["provider"], "tripo_official")

            r_img = reg.route(Capability.IMG2MESH, allow_paid=True, live_probe=True)
            tripo_entries = [c for c in r_img["fallback_chain"] if c["provider"] == "tripo_official"]
            self.assertEqual(len(tripo_entries), 1)
            self.assertFalse(tripo_entries[0]["eligible"])
            self.assertEqual(tripo_entries[0]["status"], "low_balance")

    def test_scenario_mcp_handshake_validation(self) -> None:
        prov = ScenarioMCPProvider()

        class _FakeResp:
            def __init__(self, body: bytes, status: int = 200) -> None:
                self._buf = io.BytesIO(body)
                self.status = status

            def read(self, n: int = -1) -> bytes:
                return self._buf.read(n)

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("SCENARIO_API_KEY", None)
            os.environ.pop("SCENARIO_API_SECRET", None)
            # HTTP 200 with JSON-RPC error must NOT be treated as ready
            with mock.patch("urllib.request.urlopen", return_value=_FakeResp(b'{"jsonrpc":"2.0","id":1,"error":{"code":-32602,"message":"bad params"}}')):
                bad = prov.probe(live=True)
                self.assertFalse(bad.available)
                self.assertEqual(bad.status, "error")

            # Valid JSON-RPC initialize result marks ready
            with mock.patch("urllib.request.urlopen", return_value=_FakeResp(b'{"jsonrpc":"2.0","id":1,"result":{"protocolVersion":"2024-11-05"}}')):
                good = prov.probe(live=True)
                self.assertTrue(good.available)
                self.assertEqual(good.status, "ready")

    def test_polyhaven_path_traversal_blocked_and_streaming_download(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td) / "out"
            base.mkdir()
            with self.assertRaises(ValueError):
                _validate_asset_id("../etc/passwd")
            with self.assertRaises(ValueError):
                _resolve_contained_path(base, "../escape.bin")
            with self.assertRaises(ValueError):
                _resolve_contained_path(base, "/tmp/absolute.bin")

            # Malicious manifest include entry must abort before writing anything
            ph = PolyHavenProvider()
            evil_manifest = {
                "gltf": {
                    "1k": {
                        "gltf": {
                            "url": "https://example.com/a.gltf",
                            "include": {"../../pwned.txt": {"url": "https://example.com/pwned.txt"}},
                        }
                    }
                }
            }
            with mock.patch("_core3d.providers.polyhaven._get_json", return_value=evil_manifest):
                with self.assertRaises(ValueError):
                    ph.fetch_model_gltf("valid_rock", base, "1k")

            # Verify streaming chunked download writes file cleanly
            class _StreamResp(io.BytesIO):
                def __enter__(self):
                    return self

                def __exit__(self, *args):
                    return False

            dest = base / "streamed.bin"
            payload = b"ABCD" * 1024
            with mock.patch("urllib.request.urlopen", return_value=_StreamResp(payload)):
                ph.download_file("https://example.com/streamed.bin", dest, chunk_bytes=256)
            self.assertEqual(dest.read_bytes(), payload)


class DaemonAndCloudTests(unittest.TestCase):
    def test_chunks_frame_audit_and_detached_worker_success_and_failure(self) -> None:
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

            receipt = Path(td) / "receipt.json"
            atomic_write_json(receipt, {"ok": True})
            self.assertTrue(receipt.is_file())
            self.assertFalse(receipt.with_name("receipt.json.part").exists())

            # Nonexistent executable MUST fail closed with ok=False
            bad_launch = spawn_detached_command(["/nonexistent_wf3d_binary_999"])
            self.assertFalse(bad_launch["ok"], bad_launch)
            self.assertIsNotNone(bad_launch.get("error"))

            # Real detached worker returns ok=True, real PID, and detaches sid
            done_file = Path(td) / "detached_done.json"
            worker = (
                f"import json, os; p={str(done_file)!r}; "
                "open(p+'.part','w').write(json.dumps({'sid': os.getsid(0), 'pid': os.getpid(), 'ok': True})); "
                "os.replace(p+'.part', p)"
            )
            res = spawn_detached_command([sys.executable, "-c", worker])
            self.assertTrue(res["ok"], res)
            self.assertIsInstance(res.get("pid"), int)
            deadline = time.time() + 5.0
            while time.time() < deadline and not done_file.is_file():
                time.sleep(0.05)
            self.assertTrue(done_file.is_file())
            data = json.loads(done_file.read_text(encoding="utf-8"))
            self.assertTrue(data["ok"])
            self.assertEqual(data["pid"], res["pid"])
            if os.name == "posix":
                self.assertNotEqual(data["sid"], os.getsid(0))

    def test_cloud_preflight_bundle(self) -> None:
        b = get_cloud_preflight_bundle()
        self.assertIn("WF3D_CLOUD_PROBE", b["script"])
        self.assertIn("libEGL", b["script"])


if __name__ == "__main__":
    unittest.main()
