"""Zero-cost offline Blender procedural geometry & shader fallback provider."""
from __future__ import annotations

from typing import Any

from _core3d.hardware import find_blender_binary
from _core3d.providers.base import Capability, EstimateResult, ProbeResult, ProviderAdapter


class ProceduralBlenderProvider(ProviderAdapter):
    name = "procedural"
    cost_tier = "free"
    capabilities = (Capability.PROCEDURAL, Capability.TEXT2MESH, Capability.PBR)
    concurrency_limits = {Capability.PROCEDURAL: 4}

    def probe(self, live: bool = False) -> ProbeResult:
        blender_bin = find_blender_binary(self.config.get("blender_bin"))
        return ProbeResult(
            provider=self.name,
            available=bool(blender_bin),
            status="ready" if blender_bin else "offline",
            cost_tier=self.cost_tier,
            capabilities=list(self.capabilities),
            concurrency_limits=dict(self.concurrency_limits),
            notes=(
                f"Offline BMesh/Geometry Nodes fallback ready ({blender_bin})."
                if blender_bin
                else "Blender binary not found; install Blender 4.2+ or set WORLDFORGE_BLENDER_BIN."
            ),
            source=self.source,
        )

    def estimate(self, capability: str, **kwargs: Any) -> EstimateResult:
        return EstimateResult(
            provider=self.name,
            capability=capability,
            estimated_usd=0.0,
            estimated_cny=0.0,
            credits=0.0,
            unit="mesh",
            notes="100% local offline procedural fallback (zero spend, ideal for background/midground architecture).",
        )
