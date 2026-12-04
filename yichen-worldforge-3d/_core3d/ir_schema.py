"""SpatialIR & world_spec.json contracts, pixel budget gate, and camera C2 smoothness metrics."""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

REQUIRED_WORLD_SPEC_KEYS = (
    "project_id",
    "world_type",
    "target_outputs",
    "physics_preset",
    "aspect_ratio",
    "resolution",
    "fps",
    "budget",
    "layers",
)

VALID_WORLD_TYPES = ("real_city", "procedural_world", "studio_stage", "game_level")
VALID_TARGETS = ("cinema", "webgame", "godot", "unity", "unreal", "ae_passes")
VALID_PHYSICS_PRESETS = ("realistic", "scifi", "game")
STANDARD_LAYERS = (
    "L00_terrain",
    "L10_infrastructure",
    "L20_architecture",
    "L30_props",
    "L40_actors",
    "L50_lighting",
    "L60_camera",
)

ASPECT_PRESETS: Dict[str, Tuple[int, int]] = {
    "2.39:1": (1920, 804),
    "16:9": (1920, 1080),
    "9:16": (1080, 1920),
    "1:1": (1080, 1080),
}


def build_default_world_spec(
    project_id: str,
    world_type: str = "real_city",
    target_outputs: Optional[Sequence[str]] = None,
    physics_preset: str = "realistic",
    aspect_ratio: str = "16:9",
    fps: int = 24,
    max_spend_usd: float = 0.0,
) -> Dict[str, Any]:
    res = ASPECT_PRESETS.get(aspect_ratio, (1920, 1080))
    return {
        "schema_version": "1.0",
        "project_id": project_id,
        "world_type": world_type,
        "target_outputs": list(target_outputs or ["cinema"]),
        "physics_preset": physics_preset,
        "aspect_ratio": aspect_ratio,
        "resolution": {"width": res[0], "height": res[1]},
        "fps": fps,
        "budget": {
            "max_spend_usd": float(max_spend_usd),
            "hero_min_px": 250,
            "mid_min_px": 100,
            "provider_mode": "free_first" if max_spend_usd <= 0 else "hybrid",
        },
        "spatial_ir": {
            "crs": "local_meters_z_up",
            "terrain_file": "spatial_ir/terrain.npz",
            "water_file": "spatial_ir/water.geojson",
            "network_file": "spatial_ir/network.json",
            "parcels_file": "spatial_ir/parcels.json",
        },
        "layers": {layer: {"owner": None, "status": "pending"} for layer in STANDARD_LAYERS},
    }


def validate_world_spec(spec: Dict[str, Any]) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []

    for key in REQUIRED_WORLD_SPEC_KEYS:
        if key not in spec:
            errors.append(f"Missing required key: {key}")

    if spec.get("world_type") not in VALID_WORLD_TYPES:
        errors.append(f"Invalid world_type={spec.get('world_type')}; expected one of {VALID_WORLD_TYPES}")

    if spec.get("physics_preset") not in VALID_PHYSICS_PRESETS:
        errors.append(f"Invalid physics_preset={spec.get('physics_preset')}; expected one of {VALID_PHYSICS_PRESETS}")

    targets = spec.get("target_outputs", [])
    if not isinstance(targets, list) or not targets:
        errors.append("target_outputs must be a non-empty list")
    else:
        for t in targets:
            if t not in VALID_TARGETS:
                errors.append(f"Invalid target_output={t}; expected one of {VALID_TARGETS}")

    res = spec.get("resolution", {})
    if not isinstance(res, dict) or res.get("width", 0) <= 0 or res.get("height", 0) <= 0:
        errors.append("resolution must specify positive width and height")

    layers = spec.get("layers", {})
    if isinstance(layers, dict):
        for req_layer in STANDARD_LAYERS:
            if req_layer not in layers:
                warnings.append(f"Standard layer missing: {req_layer}")
    else:
        errors.append("layers must be an object mapping layer prefixes to metadata")

    return {"ok": len(errors) == 0, "errors": errors, "warnings": warnings}


def estimate_screen_space_budget(
    object_height_m: float,
    min_camera_distance_m: float,
    focal_length_mm: float = 35.0,
    sensor_height_mm: float = 24.0,
    resolution_y: int = 1080,
    hero_min_px: int = 250,
    mid_min_px: int = 100,
) -> Dict[str, Any]:
    """Screen-Space Pixel Budget Gate: block paid Hero AI models that appear tiny on screen."""
    if min_camera_distance_m <= 0 or object_height_m <= 0 or focal_length_mm <= 0 or sensor_height_mm <= 0:
        raise ValueError("Dimensions, distance, focal_length_mm, and sensor_height_mm must be > 0")

    vfov_rad = 2.0 * math.atan(sensor_height_mm / (2.0 * focal_length_mm))
    visible_height_m = 2.0 * min_camera_distance_m * math.tan(vfov_rad / 2.0)
    fraction = object_height_m / max(visible_height_m, 1e-6)
    projected_px = round(fraction * resolution_y, 1)

    if projected_px >= hero_min_px:
        tier = "hero"
        allow_paid_ai = True
        recommendation = "Approve dedicated hero 3D asset (AI generation + rigging/high-res PBR justified)."
    elif projected_px >= mid_min_px:
        tier = "midground"
        allow_paid_ai = True
        recommendation = "Use lightweight/medium LOD asset or Poly Haven CC0 prop; avoid expensive hero rig."
    else:
        tier = "background"
        allow_paid_ai = False
        recommendation = "REJECT paid AI hero generation: projected <100px; downgrade to procedural mesh or instanced low-poly."

    return {
        "projected_height_px": projected_px,
        "screen_fraction": round(fraction, 4),
        "tier": tier,
        "allow_paid_ai": allow_paid_ai,
        "recommendation": recommendation,
        "inputs": {
            "object_height_m": object_height_m,
            "min_camera_distance_m": min_camera_distance_m,
            "focal_length_mm": focal_length_mm,
            "resolution_y": resolution_y,
        },
    }


def _look_vector(yaw_rad: float, pitch_rad: float) -> Tuple[float, float, float]:
    cp = math.cos(pitch_rad)
    return (math.sin(yaw_rad) * cp, math.cos(yaw_rad) * cp, math.sin(pitch_rad))


def _angle_deg(a: Tuple[float, float, float], b: Tuple[float, float, float]) -> float:
    dot = max(-1.0, min(1.0, a[0] * b[0] + a[1] * b[1] + a[2] * b[2]))
    return math.degrees(math.acos(dot))


def _direction_reversals(values: Sequence[float], fps: float, rate_floor: float) -> int:
    rates = [(b - a) * fps for a, b in zip(values, values[1:])]
    sig = [r for r in rates if abs(r) > rate_floor]
    return sum(1 for a, b in zip(sig, sig[1:]) if a * b < 0)


def evaluate_camera_smoothness(
    samples: Sequence[Dict[str, Any]],
    fps: float = 24.0,
    max_roll_deg: float = 8.0,
    max_turn_acc_deg_s2: float = 90.0,
    max_speed_acc_m_s2: float = 15.0,
    max_roll_swings: int = 2,
    max_lens_swings: int = 1,
) -> Dict[str, Any]:
    """Evaluate C2 camera smoothness from sampled trajectory frames.

    Each sample dict expects: `yaw` (rad), `pitch` (rad), `roll` (rad), `speed` (m/s), `lens` (mm).
    """
    n = len(samples)
    if n < 3:
        return {"ok": False, "error": "At least 3 camera samples are required"}

    fw = [_look_vector(float(s["yaw"]), float(s["pitch"])) for s in samples]
    omega = [0.0] + [_angle_deg(fw[i - 1], fw[i]) * fps for i in range(1, n)]

    wv: List[Tuple[float, float, float]] = [(0.0, 0.0, 0.0)]
    for i in range(1, n):
        a, b = fw[i - 1], fw[i]
        cross = (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])
        wv.append((math.degrees(cross[0]) * fps, math.degrees(cross[1]) * fps, math.degrees(cross[2]) * fps))

    alpha = [0.0, 0.0] + [math.dist(wv[i - 1], wv[i]) * fps for i in range(2, n)]
    roll_deg = [math.degrees(float(s.get("roll", 0.0))) for s in samples]
    speeds = [float(s.get("speed", 0.0)) for s in samples]
    speed_acc = [0.0] + [abs(speeds[i] - speeds[i - 1]) * fps for i in range(1, n)]
    lenses = [float(s.get("lens", 35.0)) for s in samples]

    roll_swings = _direction_reversals(roll_deg, fps, rate_floor=1.0)
    lens_swings = _direction_reversals(lenses, fps, rate_floor=0.2)
    roll_max = round(max(abs(r) for r in roll_deg), 2)
    turn_max = round(max(omega), 2)
    turn_acc_max = round(max(alpha), 2)
    speed_acc_max = round(max(speed_acc), 2)

    violations: List[str] = []
    if roll_max > max_roll_deg:
        violations.append(f"roll_max {roll_max}deg > {max_roll_deg}deg")
    if roll_swings > max_roll_swings:
        violations.append(f"roll_swings {roll_swings} > {max_roll_swings}")
    if lens_swings > max_lens_swings:
        violations.append(f"lens_swings {lens_swings} > {max_lens_swings}")
    if turn_acc_max > max_turn_acc_deg_s2:
        violations.append(f"turn_acc_max {turn_acc_max}deg/s^2 > {max_turn_acc_deg_s2}deg/s^2")
    if speed_acc_max > max_speed_acc_m_s2:
        violations.append(f"speed_acc_max {speed_acc_max}m/s^2 > {max_speed_acc_m_s2}m/s^2")

    return {
        "ok": len(violations) == 0,
        "sample_count": n,
        "fps": fps,
        "metrics": {
            "roll_swings": roll_swings,
            "roll_max_deg": roll_max,
            "turn_max_deg_s": turn_max,
            "turn_acc_max_deg_s2": turn_acc_max,
            "speed_acc_max_m_s2": speed_acc_max,
            "lens_swings": lens_swings,
        },
        "violations": violations,
    }
