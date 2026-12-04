# External Provider Plugin Guide

WorldForge 3D ships only universal, open-ecosystem providers in the public repository. To plug in a **personal CLI aggregator, corporate API gateway, or custom local GPU cluster** without touching this git repository, place a Python plugin file in:

```text
~/.config/worldforge-3d/providers.d/<your_provider>.py
```

(Or set `WORLDFORGE_PROVIDER_DIRS=/path/to/dir1:/path/to/dir2`.)

## Minimal Plugin Contract

Export either `create_provider(config: dict) -> ProviderAdapter` or `register_providers(config: dict) -> list[ProviderAdapter]`:

```python
from typing import Any
from _core3d.providers.base import Capability, EstimateResult, ProbeResult, ProviderAdapter


class CustomGatewayProvider(ProviderAdapter):
    name = "my_custom_gateway"
    cost_tier = "paid"
    capabilities = (Capability.IMG2MESH, Capability.RIG, Capability.RETARGET)
    concurrency_limits = {Capability.IMG2MESH: 3, Capability.RIG: 2}

    def probe(self, live: bool = False) -> ProbeResult:
        # IMPORTANT: probe() must ALWAYS be $0 (never spend credits).
        return ProbeResult(
            provider=self.name,
            available=True,
            status="ready",
            cost_tier=self.cost_tier,
            capabilities=list(self.capabilities),
            concurrency_limits=dict(self.concurrency_limits),
            notes="Custom local gateway ready.",
            source=self.source,
        )

    def estimate(self, capability: str, **kwargs: Any) -> EstimateResult:
        return EstimateResult(
            provider=self.name,
            capability=capability,
            estimated_usd=0.20,
            unit="task",
            notes="Estimated cost via custom gateway.",
        )


def create_provider(config: dict) -> ProviderAdapter:
    return CustomGatewayProvider(config.get("providers", {}).get("my_custom_gateway", {}))
```

## Controlling Priority Order

Add your custom provider name to `~/.config/worldforge-3d/profile.json`:

```json
{
  "provider_priority": [
    "my_custom_gateway",
    "polyhaven",
    "hunyuan3d",
    "tripo_official",
    "meshy_official",
    "procedural"
  ]
}
```

Verify discovery with zero spend:

```bash
python3 -m _core3d.cli providers --live
```
