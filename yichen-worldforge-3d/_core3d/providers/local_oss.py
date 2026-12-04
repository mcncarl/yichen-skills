"""Optional self-hosted open-source local GPU hook (ComfyUI / Hunyuan3D-2 / TRELLIS)."""
from __future__ import annotations

import os
import urllib.request
from typing import Any

from _core3d.providers.base import Capability, EstimateResult, ProbeResult, ProviderAdapter


class LocalOSSProvider(ProviderAdapter):
    name = "local_oss"
    cost_tier = "local_gpu"
    capabilities = (Capability.IMG2MESH, Capability.TEXT2MESH, Capability.UV_UNWRAP)
    concurrency_limits = {Capability.IMG2MESH: 1, Capability.TEXT2MESH: 1}

    def probe(self, live: bool = False) -> ProbeResult:
        endpoint = self.config.get("endpoint") or os.environ.get("WORLDFORGE_LOCAL_3D_URL")
        if not endpoint:
            return ProbeResult(
                provider=self.name,
                available=False,
                status="offline",
                cost_tier=self.cost_tier,
                capabilities=list(self.capabilities),
                concurrency_limits=dict(self.concurrency_limits),
                notes="Set WORLDFORGE_LOCAL_3D_URL (e.g. http://127.0.0.1:8188) to route to self-hosted ComfyUI/Hunyuan3D-2/TRELLIS.",
                source=self.source,
            )
        if not live:
            return ProbeResult(
                provider=self.name,
                available=True,
                status="ready",
                cost_tier=self.cost_tier,
                capabilities=list(self.capabilities),
                concurrency_limits=dict(self.concurrency_limits),
                notes=f"Self-hosted endpoint configured: {endpoint}",
                source=self.source,
            )
        try:
            with urllib.request.urlopen(endpoint, timeout=4.0) as resp:
                ok = 200 <= resp.status < 500
                return ProbeResult(
                    provider=self.name,
                    available=ok,
                    status="ready" if ok else "offline",
                    cost_tier=self.cost_tier,
                    capabilities=list(self.capabilities),
                    concurrency_limits=dict(self.concurrency_limits),
                    notes=f"Self-hosted endpoint {endpoint} responded HTTP {resp.status}.",
                    source=self.source,
                )
        except Exception as exc:
            return ProbeResult(
                provider=self.name,
                available=False,
                status="offline",
                cost_tier=self.cost_tier,
                capabilities=list(self.capabilities),
                concurrency_limits=dict(self.concurrency_limits),
                notes=f"Self-hosted endpoint {endpoint} unreachable: {exc}",
                source=self.source,
            )

    def estimate(self, capability: str, **kwargs: Any) -> EstimateResult:
        return EstimateResult(
            provider=self.name,
            capability=capability,
            estimated_usd=0.0,
            estimated_cny=0.0,
            credits=0.0,
            unit="local_gpu_job",
            notes="Zero API fee (uses local GPU compute).",
        )
