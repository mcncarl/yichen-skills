"""Capability-based provider registry with automatic external drop-in plugin discovery.

Built-in universal providers are always registered first. Then any Python plugin files in
`~/.config/worldforge-3d/providers.d/*.py` (or `WORLDFORGE_PROVIDER_DIRS`) are dynamically loaded
without touching this repository.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from _core3d.config import get_provider_plugin_dirs, load_config
from _core3d.providers.base import (
    CircuitBreaker,
    ConcurrencyLimiter,
    ProbeResult,
    ProviderAdapter,
)
from _core3d.providers.hunyuan3d import Hunyuan3DProvider
from _core3d.providers.local_oss import LocalOSSProvider
from _core3d.providers.meshy_official import MeshyOfficialProvider
from _core3d.providers.polyhaven import PolyHavenProvider
from _core3d.providers.procedural import ProceduralBlenderProvider
from _core3d.providers.scenario_mcp import ScenarioMCPProvider
from _core3d.providers.tripo_official import TripoOfficialProvider


class ProviderRegistry:
    def __init__(self, config: Optional[Dict[str, Any]] = None) -> None:
        self.config = config if config is not None else load_config()
        self.providers: Dict[str, ProviderAdapter] = {}
        self.plugin_warnings: List[str] = []
        self.breaker = CircuitBreaker()
        self.limiter = ConcurrencyLimiter()
        self._register_builtins()
        self._load_external_plugins()

    def register(self, adapter: ProviderAdapter) -> None:
        self.providers[adapter.name] = adapter
        for cap, limit in (adapter.concurrency_limits or {}).items():
            self.limiter.configure(adapter.name, cap, limit)

    def _provider_cfg(self, name: str) -> Dict[str, Any]:
        return dict(self.config.get("providers", {}).get(name, {}))

    def _register_builtins(self) -> None:
        builtin_classes = (
            PolyHavenProvider,
            ProceduralBlenderProvider,
            Hunyuan3DProvider,
            TripoOfficialProvider,
            MeshyOfficialProvider,
            ScenarioMCPProvider,
            LocalOSSProvider,
        )
        for cls in builtin_classes:
            inst = cls(config=self._provider_cfg(cls.name))
            inst.source = "builtin"
            self.register(inst)

    def _load_external_plugins(self) -> None:
        for plugin_dir in get_provider_plugin_dirs():
            if not plugin_dir.is_dir():
                continue
            for py_file in sorted(plugin_dir.glob("*.py")):
                if py_file.name.startswith("_"):
                    continue
                self._load_single_plugin(py_file)

    def _load_single_plugin(self, py_file: Path) -> None:
        mod_name = f"wf3d_ext_provider_{py_file.stem}"
        try:
            spec = importlib.util.spec_from_file_location(mod_name, str(py_file))
            if spec is None or spec.loader is None:
                self.plugin_warnings.append(f"Skipped invalid plugin spec: {py_file}")
                return
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)

            loaded: List[ProviderAdapter] = []
            if hasattr(mod, "register_providers") and callable(mod.register_providers):
                res = mod.register_providers(self.config)
                if isinstance(res, list):
                    loaded.extend(res)
            elif hasattr(mod, "create_provider") and callable(mod.create_provider):
                res = mod.create_provider(self.config)
                if res is not None:
                    loaded.append(res)
            else:
                self.plugin_warnings.append(
                    f"Plugin {py_file.name} missing register_providers(config) or create_provider(config)"
                )
                return

            for adapter in loaded:
                if not isinstance(adapter, ProviderAdapter):
                    self.plugin_warnings.append(f"Plugin {py_file.name} returned non-ProviderAdapter: {type(adapter)}")
                    continue
                adapter.source = f"plugin:{py_file.name}"
                self.register(adapter)
        except Exception as exc:
            self.plugin_warnings.append(f"Failed loading plugin {py_file.name}: {exc}")

    def ordered_names(self) -> List[str]:
        priority = list(self.config.get("provider_priority") or [])
        ordered: List[str] = [n for n in priority if n in self.providers]
        for name in self.providers:
            if name not in ordered:
                ordered.append(name)
        return ordered

    def probe_all(self, live: bool = False) -> Dict[str, ProbeResult]:
        out: Dict[str, ProbeResult] = {}
        for name in self.ordered_names():
            adapter = self.providers[name]
            try:
                res = adapter.probe(live=live)
            except Exception as exc:
                res = ProbeResult(
                    provider=name,
                    available=False,
                    status="error",
                    cost_tier=adapter.cost_tier,
                    capabilities=list(adapter.capabilities),
                    notes=f"Probe exception: {exc}",
                    source=adapter.source,
                )
            out[name] = res
        return out

    def route(
        self,
        capability: str,
        allow_paid: bool = True,
        max_usd: Optional[float] = None,
        live_probe: bool = False,
        **estimate_kwargs: Any,
    ) -> Dict[str, Any]:
        """Select highest-priority healthy provider for a capability with automatic fallback chain."""
        candidates: List[Dict[str, Any]] = []
        selected: Optional[Dict[str, Any]] = None

        for name in self.ordered_names():
            adapter = self.providers[name]
            if not adapter.supports(capability):
                continue
            if self.breaker.is_open(name):
                candidates.append({"provider": name, "eligible": False, "reason": "circuit_breaker_open"})
                continue
            est = adapter.estimate(capability, **estimate_kwargs)
            if (not allow_paid) and est.estimated_usd > 0:
                candidates.append({"provider": name, "eligible": False, "reason": "paid_disallowed", "estimate": est.to_dict()})
                continue
            if max_usd is not None and est.estimated_usd > max_usd:
                candidates.append({"provider": name, "eligible": False, "reason": f"exceeds_max_usd_{max_usd}", "estimate": est.to_dict()})
                continue

            probe = adapter.probe(live=live_probe)
            entry = {
                "provider": name,
                "source": adapter.source,
                "eligible": probe.available,
                "status": probe.status,
                "estimate": est.to_dict(),
                "concurrency_limit": self.limiter.get_limit(name, capability),
                "notes": probe.notes,
            }
            candidates.append(entry)
            if probe.available and selected is None:
                selected = entry

        return {
            "ok": selected is not None,
            "capability": capability,
            "selected": selected,
            "fallback_chain": candidates,
            "plugin_warnings": list(self.plugin_warnings),
        }
