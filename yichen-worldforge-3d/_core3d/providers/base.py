"""Universal Provider interfaces, capability tags, circuit breaker, and shared-pool concurrency limiter."""
from __future__ import annotations

import threading
import time
from abc import ABC, abstractmethod
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, Iterator, List, Optional, Tuple


class Capability:
    IMG2MESH = "img2mesh"
    TEXT2MESH = "text2mesh"
    RIG = "rig"
    RETARGET = "retarget"
    UV_UNWRAP = "uv_unwrap"
    RETOPO = "retopo"
    HDRI = "hdri"
    PBR = "pbr"
    CC0_MODEL = "cc0_model"
    PROCEDURAL = "procedural"
    TTS = "tts"
    MUSIC = "music"
    SFX = "sfx"
    WORLD_3DGS = "world_3dgs"


@dataclass
class ProbeResult:
    provider: str
    available: bool
    status: str  # "ready", "missing_credentials", "auth_required", "low_balance", "offline", "error"
    cost_tier: str  # "free", "paid", "hybrid", "local_gpu"
    capabilities: List[str] = field(default_factory=list)
    balance_info: Optional[Dict[str, Any]] = None
    concurrency_limits: Dict[str, int] = field(default_factory=dict)
    notes: str = ""
    source: str = "builtin"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class EstimateResult:
    provider: str
    capability: str
    estimated_usd: float
    estimated_cny: Optional[float] = None
    credits: Optional[float] = None
    unit: str = "task"
    notes: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class CircuitBreaker:
    """Trips after consecutive failures or auth/quota exhaustion, cooling down automatically."""

    def __init__(self, failure_threshold: int = 3, cooldown_sec: float = 300.0) -> None:
        self.failure_threshold = failure_threshold
        self.cooldown_sec = cooldown_sec
        self._failures: Dict[str, int] = {}
        self._open_until: Dict[str, float] = {}
        self._reasons: Dict[str, str] = {}
        self._lock = threading.Lock()

    def is_open(self, provider_name: str, now: Optional[float] = None) -> bool:
        t = time.monotonic() if now is None else now
        with self._lock:
            until = self._open_until.get(provider_name, 0.0)
            if until > t:
                return True
            if until > 0.0:
                self._open_until.pop(provider_name, None)
                self._failures.pop(provider_name, None)
                self._reasons.pop(provider_name, None)
            return False

    def record_success(self, provider_name: str) -> None:
        with self._lock:
            self._failures.pop(provider_name, None)
            self._open_until.pop(provider_name, None)
            self._reasons.pop(provider_name, None)

    def record_failure(
        self, provider_name: str, reason: str, immediate_trip: bool = False, now: Optional[float] = None
    ) -> bool:
        t = time.monotonic() if now is None else now
        with self._lock:
            count = self._failures.get(provider_name, 0) + 1
            self._failures[provider_name] = count
            self._reasons[provider_name] = reason
            if immediate_trip or count >= self.failure_threshold:
                self._open_until[provider_name] = t + self.cooldown_sec
                return True
            return False

    def status(self, provider_name: str, now: Optional[float] = None) -> Dict[str, Any]:
        tripped = self.is_open(provider_name, now=now)
        with self._lock:
            return {
                "open": tripped,
                "failures": self._failures.get(provider_name, 0),
                "reason": self._reasons.get(provider_name),
            }


class ConcurrencyLimiter:
    """Enforces strict per-provider, per-pool/capability concurrency caps (e.g., Hunyuan Pro=3, Rapid/Post=1)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._semaphores: Dict[Tuple[str, str], threading.BoundedSemaphore] = {}
        self._limits: Dict[Tuple[str, str], int] = {}

    def configure(self, provider_name: str, pool_or_capability: str, max_concurrent: int) -> None:
        if max_concurrent < 1:
            raise ValueError("max_concurrent must be >= 1")
        key = (provider_name, pool_or_capability)
        with self._lock:
            self._limits[key] = max_concurrent
            self._semaphores[key] = threading.BoundedSemaphore(max_concurrent)

    def get_limit(self, provider_name: str, pool_or_capability: str, default: int = 4) -> int:
        with self._lock:
            return self._limits.get((provider_name, pool_or_capability), default)

    @contextmanager
    def acquire(self, provider_name: str, pool_or_capability: str, timeout: float = 30.0) -> Iterator[None]:
        key = (provider_name, pool_or_capability)
        with self._lock:
            sem = self._semaphores.get(key)
        if sem is None:
            yield
            return
        ok = sem.acquire(timeout=timeout)
        if not ok:
            raise TimeoutError(f"Concurrency limit reached for {provider_name}:{pool_or_capability}")
        try:
            yield
        finally:
            sem.release()


class ProviderAdapter(ABC):
    name: str = "unnamed"
    cost_tier: str = "free"  # "free", "paid", "hybrid", "local_gpu"
    capabilities: Tuple[str, ...] = ()
    concurrency_limits: Dict[str, int] = {}
    quota_pools: Dict[str, int] = {}
    source: str = "builtin"

    def __init__(self, config: Optional[Dict[str, Any]] = None) -> None:
        self.config = config or {}

    def supports(self, capability: str) -> bool:
        return capability in self.capabilities

    def resolve_pool_key(self, capability: str, **kwargs: Any) -> str:
        """Map `(capability, kwargs)` to a concurrency quota pool key (defaults to `capability`)."""
        return capability

    @abstractmethod
    def probe(self, live: bool = False) -> ProbeResult:
        """Zero-cost availability probe. Must NEVER spend paid credits."""

    @abstractmethod
    def estimate(self, capability: str, **kwargs: Any) -> EstimateResult:
        """Return transparent zero-cost price/credit estimate before execution."""
