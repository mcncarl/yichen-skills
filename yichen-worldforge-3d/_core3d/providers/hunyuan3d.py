"""Official Tencent Cloud Hunyuan 3D API adapter + Web portal handoff advisor.

Verified pricing & limits (official Tencent Cloud product 1804):
- New account: manual claim of 100 one-time free credits in Tencent Cloud console (1-year validity, NOT daily refresh).
- Prepaid packs ~0.09-0.10 CNY/credit; postpaid 0.12 CNY/credit; failed runs (incl. moderation) are not billed.
- Strict default concurrency pools:
  - `pro` shared pool = 3 (shared across Pro image-to-3D & text-to-3D)
  - `single` shared pool = 1 (Rapid generation & all post-processing: UV, Rigging, Motion, Retopo, Parts)
- Web portals (3d.hunyuan.tencent.com / hy3d.tencent.ai) require user sign-in before quota inspection.
"""
from __future__ import annotations

import os
from typing import Any, Dict

from _core3d.providers.base import Capability, EstimateResult, ProbeResult, ProviderAdapter

CREDIT_TABLE: Dict[str, float] = {
    "pro_normal": 20.0,
    "pro_lowpoly": 25.0,
    "pro_geometry": 15.0,
    "pro_sketch": 25.0,
    "pbr_addon": 10.0,
    "rapid": 15.0,
    "smart_retopo": 50.0,
    "character_3d": 30.0,
    "parts_3d": 30.0,
    "uv_unwrap": 10.0,
    "rigging": 10.0,
    "text_to_motion": 10.0,
    "format_convert": 5.0,
}


class Hunyuan3DProvider(ProviderAdapter):
    name = "hunyuan3d"
    cost_tier = "hybrid"
    capabilities = (
        Capability.IMG2MESH,
        Capability.TEXT2MESH,
        Capability.RIG,
        Capability.RETARGET,
        Capability.UV_UNWRAP,
        Capability.RETOPO,
    )
    # Shared API quota pools enforced across input types & modes
    quota_pools = {
        "pro": 3,
        "single": 1,
    }
    concurrency_limits = {
        Capability.IMG2MESH: 3,
        Capability.TEXT2MESH: 3,
        Capability.RIG: 1,
        Capability.RETARGET: 1,
        Capability.UV_UNWRAP: 1,
        Capability.RETOPO: 1,
    }

    def resolve_pool_key(self, capability: str, **kwargs: Any) -> str:
        mode = str(kwargs.get("mode") or "pro_normal").lower()
        if capability in (Capability.IMG2MESH, Capability.TEXT2MESH) and mode.startswith("pro_"):
            return "pro"
        return "single"

    def probe(self, live: bool = False) -> ProbeResult:
        has_creds = bool(os.environ.get("TENCENTCLOUD_SECRET_ID") and os.environ.get("TENCENTCLOUD_SECRET_KEY"))
        return ProbeResult(
            provider=self.name,
            available=has_creds,
            status="ready" if has_creds else "missing_credentials",
            cost_tier=self.cost_tier,
            capabilities=list(self.capabilities),
            concurrency_limits=dict(self.quota_pools),
            notes=(
                "Tencent Cloud Hunyuan 3D API credentials detected (Pro shared pool=3, Rapid/post-proc pool=1)."
                if has_creds
                else "Set TENCENTCLOUD_SECRET_ID & TENCENTCLOUD_SECRET_KEY for API (100 one-time free credits claimable in console), or use Web handoff (3d.hunyuan.tencent.com / hy3d.tencent.ai after login)."
            ),
            source=self.source,
        )

    def estimate(self, capability: str, **kwargs: Any) -> EstimateResult:
        mode = str(kwargs.get("mode") or "pro_normal")
        enable_pbr = bool(kwargs.get("enable_pbr", True))
        if capability in (Capability.IMG2MESH, Capability.TEXT2MESH):
            cr = CREDIT_TABLE.get(mode, 20.0)
            if mode.startswith("pro_") and enable_pbr:
                cr += CREDIT_TABLE["pbr_addon"]
        elif capability == Capability.RIG:
            cr = CREDIT_TABLE["rigging"]
        elif capability == Capability.RETARGET:
            cr = CREDIT_TABLE["text_to_motion"]
        elif capability == Capability.UV_UNWRAP:
            cr = CREDIT_TABLE["uv_unwrap"]
        elif capability == Capability.RETOPO:
            cr = CREDIT_TABLE["smart_retopo"]
        else:
            cr = 20.0

        cny_postpaid = round(cr * 0.12, 2)
        usd_approx = round(cny_postpaid / 7.2, 3)
        return EstimateResult(
            provider=self.name,
            capability=capability,
            estimated_usd=usd_approx,
            estimated_cny=cny_postpaid,
            credits=cr,
            unit="task",
            notes=f"Tencent Cloud Hunyuan 3D ({mode}, pbr={enable_pbr}, pool={self.resolve_pool_key(capability, mode=mode)}): {cr:g} credits (~{cny_postpaid} CNY postpaid; failed jobs not billed).",
        )
