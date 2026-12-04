"""Optional Scenario MCP adapter with valid JSON-RPC initialize handshake & 401 OAuth detection."""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any, Optional

from _core3d.providers.base import Capability, EstimateResult, ProbeResult, ProviderAdapter

DEFAULT_SCENARIO_MCP_URL = "https://mcp.scenario.com/mcp"


def _parse_mcp_jsonrpc_body(raw_text: str) -> Optional[dict]:
    text = raw_text.strip()
    if not text:
        return None
    if text.startswith("{"):
        try:
            obj = json.loads(text)
            return obj if isinstance(obj, dict) else None
        except json.JSONDecodeError:
            return None
    # Handle text/event-stream responses (`data: {...}`)
    for line in text.splitlines():
        if line.startswith("data:"):
            payload = line[5:].strip()
            if payload.startswith("{"):
                try:
                    obj = json.loads(payload)
                    if isinstance(obj, dict):
                        return obj
                except json.JSONDecodeError:
                    continue
    return None


class ScenarioMCPProvider(ProviderAdapter):
    name = "scenario_mcp"
    cost_tier = "paid"
    capabilities = (Capability.IMG2MESH, Capability.TEXT2MESH, Capability.RIG, Capability.WORLD_3DGS)
    concurrency_limits = {Capability.IMG2MESH: 2, Capability.RIG: 2, Capability.WORLD_3DGS: 1}

    def probe(self, live: bool = False) -> ProbeResult:
        url = self.config.get("mcp_url") or os.environ.get("SCENARIO_MCP_URL") or DEFAULT_SCENARIO_MCP_URL
        has_api_key = bool(os.environ.get("SCENARIO_API_KEY") and os.environ.get("SCENARIO_API_SECRET"))
        if has_api_key:
            return ProbeResult(
                provider=self.name,
                available=True,
                status="ready",
                cost_tier=self.cost_tier,
                capabilities=list(self.capabilities),
                concurrency_limits=dict(self.concurrency_limits),
                notes="Scenario API key/secret environment variables detected.",
                source=self.source,
            )
        if not live:
            return ProbeResult(
                provider=self.name,
                available=False,
                status="auth_required",
                cost_tier=self.cost_tier,
                capabilities=list(self.capabilities),
                concurrency_limits=dict(self.concurrency_limits),
                notes=f"Optional MCP endpoint ({url}). Sign in via host MCP OAuth or set SCENARIO_API_KEY/SCENARIO_API_SECRET. Use max 2 concurrent calls to avoid ECONNRESET.",
                source=self.source,
            )
        init_payload = json.dumps({
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "yichen-worldforge-3d", "version": "0.1.0"},
            },
        }).encode("utf-8")
        try:
            req = urllib.request.Request(
                url,
                data=init_payload,
                headers={"Content-Type": "application/json", "Accept": "application/json, text/event-stream"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=8.0) as resp:
                body = resp.read(65536).decode("utf-8", errors="replace")
                rpc = _parse_mcp_jsonrpc_body(body)
                ok = (
                    resp.status == 200
                    and isinstance(rpc, dict)
                    and "error" not in rpc
                    and isinstance(rpc.get("result"), dict)
                )
                note = (
                    f"Scenario MCP initialize OK (protocol={rpc['result'].get('protocolVersion')})."
                    if ok
                    else f"Scenario MCP initialize rejected or malformed (HTTP {resp.status}, rpc={rpc})."
                )
                return ProbeResult(
                    provider=self.name,
                    available=ok,
                    status="ready" if ok else "error",
                    cost_tier=self.cost_tier,
                    capabilities=list(self.capabilities),
                    concurrency_limits=dict(self.concurrency_limits),
                    notes=note,
                    source=self.source,
                )
        except urllib.error.HTTPError as exc:
            status = "auth_required" if exc.code == 401 else "error"
            return ProbeResult(
                provider=self.name,
                available=False,
                status=status,
                cost_tier=self.cost_tier,
                capabilities=list(self.capabilities),
                concurrency_limits=dict(self.concurrency_limits),
                notes=f"Scenario MCP returned HTTP {exc.code} (host OAuth login required; safe to auto-fallback).",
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
                notes=f"Scenario MCP unreachable: {exc}",
                source=self.source,
            )

    def estimate(self, capability: str, **kwargs: Any) -> EstimateResult:
        cu_map = {
            Capability.IMG2MESH: 90.0,
            Capability.TEXT2MESH: 90.0,
            Capability.RIG: 70.0,
            Capability.WORLD_3DGS: 150.0,
        }
        cu = cu_map.get(capability, 90.0)
        return EstimateResult(
            provider=self.name,
            capability=capability,
            estimated_usd=round(cu * 0.005, 3),
            credits=cu,
            unit="CU",
            notes="Scenario Creative Units estimate (check active subscription expiry before batch runs).",
        )
