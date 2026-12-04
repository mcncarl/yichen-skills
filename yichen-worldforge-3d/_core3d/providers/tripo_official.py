"""Official Tripo3D REST API / CLI adapter (BYOK + live CLI auth & per-task balance check)."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from typing import Any, Optional, Tuple

from _core3d.providers.base import Capability, EstimateResult, ProbeResult, ProviderAdapter


class TripoOfficialProvider(ProviderAdapter):
    name = "tripo_official"
    cost_tier = "paid"
    capabilities = (Capability.IMG2MESH, Capability.TEXT2MESH, Capability.RIG, Capability.RETARGET)
    concurrency_limits = {Capability.IMG2MESH: 3, Capability.TEXT2MESH: 3, Capability.RIG: 2}

    def _probe_cli_balance(self, cli_path: str) -> Tuple[bool, Optional[float], str]:
        try:
            proc = subprocess.run([cli_path, "balance"], capture_output=True, text=True, timeout=12)
            stdout = (proc.stdout or "").strip()
            stderr = (proc.stderr or "").strip()
            if proc.returncode != 0:
                msg = (stderr or stdout or f"tripo CLI exited {proc.returncode}").splitlines()[0]
                return False, None, f"tripo CLI auth/balance failed (rc={proc.returncode}): {msg}"
            if stdout.startswith("{"):
                try:
                    data = json.loads(stdout)
                    if isinstance(data, dict) and "balance" in data:
                        return True, float(data["balance"]), "ok"
                except (ValueError, TypeError):
                    pass
            combined = stdout + "\n" + stderr
            m = re.search(r"(\d+(?:\.\d+)?)\s*(?:credits|balance)", combined, re.IGNORECASE)
            if not m:
                m = re.search(r'"?balance"?\s*[:=]\s*(\d+(?:\.\d+)?)', combined, re.IGNORECASE)
            if m:
                return True, float(m.group(1)), "ok"
            return False, None, "Could not parse numeric balance from `tripo balance` output."
        except Exception as exc:
            return False, None, f"tripo CLI probe error: {exc}"

    def probe(self, live: bool = False) -> ProbeResult:
        has_env_key = bool(os.environ.get("TRIPO_API_KEY"))
        cli_path = shutil.which("tripo")
        if not has_env_key and not cli_path:
            return ProbeResult(
                provider=self.name,
                available=False,
                status="missing_credentials",
                cost_tier=self.cost_tier,
                capabilities=list(self.capabilities),
                concurrency_limits=dict(self.concurrency_limits),
                notes="Set TRIPO_API_KEY or install & sign in with official `tripo` CLI. Note: Tripo Studio free web tier blocks GLB export.",
                source=self.source,
            )

        bal: Optional[float] = None
        if live and cli_path:
            cli_ok, bal, cli_err = self._probe_cli_balance(cli_path)
            if not cli_ok and not has_env_key:
                return ProbeResult(
                    provider=self.name,
                    available=False,
                    status="auth_required",
                    cost_tier=self.cost_tier,
                    capabilities=list(self.capabilities),
                    concurrency_limits=dict(self.concurrency_limits),
                    notes=cli_err,
                    source=self.source,
                )
            if bal is not None and bal <= 0.0:
                return ProbeResult(
                    provider=self.name,
                    available=False,
                    status="low_balance",
                    cost_tier=self.cost_tier,
                    capabilities=list(self.capabilities),
                    balance_info={"credits": bal},
                    concurrency_limits=dict(self.concurrency_limits),
                    notes="Official Tripo CLI has 0 credits remaining; tripping fallback.",
                    source=self.source,
                )

        return ProbeResult(
            provider=self.name,
            available=True,
            status="ready",
            cost_tier=self.cost_tier,
            capabilities=list(self.capabilities),
            balance_info={"credits": bal} if bal is not None else None,
            concurrency_limits=dict(self.concurrency_limits),
            notes=(
                f"Official Tripo3D CLI ready ({bal:g} credits; task-level sufficiency checked during routing)."
                if bal is not None
                else "Official Tripo3D API/CLI detected."
            ),
            source=self.source,
        )

    def estimate(self, capability: str, **kwargs: Any) -> EstimateResult:
        costs = {
            Capability.IMG2MESH: (0.30, 30.0),
            Capability.TEXT2MESH: (0.25, 25.0),
            Capability.RIG: (0.25, 25.0),
            Capability.RETARGET: (0.10, 10.0),
        }
        usd, cr = costs.get(capability, (0.30, 30.0))
        return EstimateResult(
            provider=self.name,
            capability=capability,
            estimated_usd=usd,
            credits=cr,
            unit="task",
            notes="Approximate official Tripo3D API credit cost; compared against observed balance during routing.",
        )
