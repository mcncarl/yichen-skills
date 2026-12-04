"""Official Meshy REST API adapter (BYOK)."""
from __future__ import annotations

import os
from typing import Any

from _core3d.providers.base import Capability, EstimateResult, ProbeResult, ProviderAdapter


class MeshyOfficialProvider(ProviderAdapter):
    name = "meshy_official"
    cost_tier = "paid"
    capabilities = (Capability.IMG2MESH, Capability.TEXT2MESH, Capability.RIG, Capability.RETARGET, Capability.RETOPO)
    concurrency_limits = {Capability.IMG2MESH: 3, Capability.TEXT2MESH: 3, Capability.RIG: 2}

    def probe(self, live: bool = False) -> ProbeResult:
        has_key = bool(os.environ.get("MESHY_API_KEY"))
        return ProbeResult(
            provider=self.name,
            available=has_key,
            status="ready" if has_key else "missing_credentials",
            cost_tier=self.cost_tier,
            capabilities=list(self.capabilities),
            concurrency_limits=dict(self.concurrency_limits),
            notes=(
                "MESHY_API_KEY detected."
                if has_key
                else "Set MESHY_API_KEY to use Meshy official REST API directly."
            ),
            source=self.source,
        )

    def estimate(self, capability: str, **kwargs: Any) -> EstimateResult:
        costs = {
            Capability.IMG2MESH: 0.35,
            Capability.TEXT2MESH: 0.30,
            Capability.RIG: 0.15,
            Capability.RETARGET: 0.10,
            Capability.RETOPO: 0.15,
        }
        usd = costs.get(capability, 0.35)
        return EstimateResult(
            provider=self.name,
            capability=capability,
            estimated_usd=usd,
            unit="task",
            notes="Estimated Meshy official API cost (varies with texture/remesh quality).",
        )
