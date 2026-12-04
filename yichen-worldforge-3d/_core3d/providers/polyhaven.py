"""Poly Haven CC0 zero-key provider (`api.polyhaven.com`) for HDRIs, PBR textures, and 3D props."""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional

from _core3d.providers.base import Capability, EstimateResult, ProbeResult, ProviderAdapter

API_BASE = "https://api.polyhaven.com"
USER_AGENT = "YichenWorldForge3D/0.1 (+https://github.com/mcncarl/yichen-skills)"


def _get_json(url: str, timeout: float = 12.0) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


class PolyHavenProvider(ProviderAdapter):
    name = "polyhaven"
    cost_tier = "free"
    capabilities = (Capability.HDRI, Capability.PBR, Capability.CC0_MODEL)
    concurrency_limits = {Capability.HDRI: 4, Capability.PBR: 4, Capability.CC0_MODEL: 4}

    def probe(self, live: bool = False) -> ProbeResult:
        if not live:
            return ProbeResult(
                provider=self.name,
                available=True,
                status="ready",
                cost_tier=self.cost_tier,
                capabilities=list(self.capabilities),
                concurrency_limits=dict(self.concurrency_limits),
                notes="100% CC0 free public REST API (zero API key, commercial-safe). Pass live=True to verify network.",
                source=self.source,
            )
        try:
            data = _get_json(f"{API_BASE}/types", timeout=8.0)
            ok = isinstance(data, list) and "hdris" in data
            return ProbeResult(
                provider=self.name,
                available=ok,
                status="ready" if ok else "error",
                cost_tier=self.cost_tier,
                capabilities=list(self.capabilities),
                concurrency_limits=dict(self.concurrency_limits),
                notes=f"Live api.polyhaven.com OK (types={data})" if ok else f"Unexpected response: {data}",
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
                notes=f"Network probe failed: {exc}",
                source=self.source,
            )

    def estimate(self, capability: str, **kwargs: Any) -> EstimateResult:
        return EstimateResult(
            provider=self.name,
            capability=capability,
            estimated_usd=0.0,
            estimated_cny=0.0,
            credits=0.0,
            unit="asset",
            notes="CC0 public domain (free, no attribution required).",
        )

    def search_assets(
        self, asset_type: str = "models", category: Optional[str] = None, limit: int = 10
    ) -> List[Dict[str, Any]]:
        url = f"{API_BASE}/assets?t={asset_type}"
        if category:
            url += f"&c={category}"
        data = _get_json(url)
        rows = []
        for asset_id, meta in data.items():
            rows.append({
                "id": asset_id,
                "name": meta.get("name", asset_id),
                "categories": meta.get("categories", []),
                "tags": meta.get("tags", []),
                "download_count": meta.get("download_count", 0),
            })
        rows.sort(key=lambda r: r["download_count"], reverse=True)
        return rows[:limit]

    def download_file(self, url: str, dest: Path) -> Path:
        dest.parent.mkdir(parents=True, exist_ok=True)
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        part = dest.with_name(dest.name + ".part")
        with urllib.request.urlopen(req, timeout=45.0) as resp, open(part, "wb") as fh:
            fh.write(resp.read())
        part.replace(dest)
        return dest

    def fetch_hdri(self, asset_id: str, out_dir: Path, resolution: str = "1k") -> Dict[str, Any]:
        files = _get_json(f"{API_BASE}/files/{asset_id}")
        hdri_info = files["hdri"][resolution]["hdr"]
        dest = out_dir / f"{asset_id}_{resolution}.hdr"
        self.download_file(hdri_info["url"], dest)
        return {"asset_id": asset_id, "type": "hdri", "resolution": resolution, "path": str(dest)}

    def fetch_model_gltf(self, asset_id: str, out_dir: Path, resolution: str = "1k") -> Dict[str, Any]:
        files = _get_json(f"{API_BASE}/files/{asset_id}")
        gltf_spec = files["gltf"][resolution]["gltf"]
        model_dir = out_dir / asset_id
        main_path = model_dir / f"{asset_id}_{resolution}.gltf"
        self.download_file(gltf_spec["url"], main_path)
        included: List[str] = []
        for rel_path, meta in (gltf_spec.get("include") or {}).items():
            sub_dest = model_dir / rel_path
            self.download_file(meta["url"], sub_dest)
            included.append(str(sub_dest))
        return {
            "asset_id": asset_id,
            "type": "model",
            "resolution": resolution,
            "gltf_path": str(main_path),
            "included_files": included,
        }
