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


def _is_real_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))


def _is_positive_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _parse_aspect_ratio(aspect: Any) -> Optional[Tuple[float, float]]:
    if not isinstance(aspect, str) or ":" not in aspect:
        return None
    parts = aspect.split(":")
    if len(parts) != 2:
        return None
    try:
        w = float(parts[0].strip())
        h = float(parts[1].strip())
    except ValueError:
        return None
    if not (math.isfinite(w) and math.isfinite(h) and w > 0.0 and h > 0.0):
        return None
    return (w, h)


def build_default_world_spec(
    project_id: str,
    world_type: str = "real_city",
    target_outputs: Optional[Sequence[str]] = None,
    physics_preset: str = "realistic",
    aspect_ratio: str = "16:9",
    fps: int = 24,
    max_spend_usd: float = 0.0,
    hero_min_px: int = 250,
    mid_min_px: int = 100,
) -> Dict[str, Any]:
    if aspect_ratio in ASPECT_PRESETS:
        res = ASPECT_PRESETS[aspect_ratio]
    else:
        parsed = _parse_aspect_ratio(aspect_ratio)
        if parsed is not None:
            aw, ah = parsed
            height = 1080
            width = max(2, int(round((height * (aw / ah)) / 2.0)) * 2)
            res = (width, height)
        else:
            res = (0, 0)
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
            "max_spend_usd": max_spend_usd if isinstance(max_spend_usd, bool) else float(max_spend_usd),
            "hero_min_px": hero_min_px,
            "mid_min_px": mid_min_px,
            "provider_mode": "free_first" if (_is_real_number(max_spend_usd) and float(max_spend_usd) <= 0) else "hybrid",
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

    fps = spec.get("fps")
    if not _is_real_number(fps) or float(fps) <= 0.0:
        errors.append(f"Invalid fps={fps!r}; must be a positive finite number")

    budget = spec.get("budget")
    if not isinstance(budget, dict):
        errors.append("budget must be an object")
    else:
        max_spend = budget.get("max_spend_usd")
        if not _is_real_number(max_spend) or float(max_spend) < 0.0:
            errors.append(f"Invalid budget.max_spend_usd={max_spend!r}; must be finite and >= 0")

    res = spec.get("resolution")
    width_ok = isinstance(res, dict) and _is_positive_int(res.get("width"))
    height_ok = isinstance(res, dict) and _is_positive_int(res.get("height"))
    if not (width_ok and height_ok):
        errors.append("resolution must specify positive integer width and height")

    aspect = spec.get("aspect_ratio")
    parsed_aspect = _parse_aspect_ratio(aspect)
    if parsed_aspect is None:
        errors.append(f"Invalid aspect_ratio={aspect!r}; expected 'W:H' with positive dimensions")
    elif width_ok and height_ok:
        aw, ah = parsed_aspect
        expected_ratio = aw / ah
        actual_ratio = float(res["width"]) / float(res["height"])
        if abs(actual_ratio - expected_ratio) / expected_ratio > 0.03:
            errors.append(
                f"aspect_ratio={aspect} ({expected_ratio:.3f}) disagrees with resolution {res['width']}x{res['height']} ({actual_ratio:.3f})"
            )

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
        recommendation = f"REJECT paid AI hero generation: projected <{mid_min_px}px; downgrade to procedural mesh or instanced low-poly."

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
            "hero_min_px": hero_min_px,
            "mid_min_px": mid_min_px,
        },
    }


def _look_vector(yaw_rad: float, pitch_rad: float) -> Tuple[float, float, float]:
    cp = math.cos(pitch_rad)
    return (math.sin(yaw_rad) * cp, math.cos(yaw_rad) * cp, math.sin(pitch_rad))


def _angle_deg(a: Tuple[float, float, float], b: Tuple[float, float, float]) -> float:
    dot = max(-1.0, min(1.0, a[0] * b[0] + a[1] * b[1] + a[2] * b[2]))
    cross = (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])
    cross_norm = math.sqrt(cross[0] ** 2 + cross[1] ** 2 + cross[2] ** 2)
    return math.degrees(math.atan2(cross_norm, dot))


def _angular_velocity_vec_deg_s(
    a: Tuple[float, float, float], b: Tuple[float, float, float], fps: float
) -> Tuple[float, float, float]:
    """Compute exact 3D angular velocity vector (deg/s) using true `atan2(|a x b|, a . b)` angle."""
    cross = (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])
    cross_norm = math.sqrt(cross[0] ** 2 + cross[1] ** 2 + cross[2] ** 2)
    dot = max(-1.0, min(1.0, a[0] * b[0] + a[1] * b[1] + a[2] * b[2]))
    theta_deg = math.degrees(math.atan2(cross_norm, dot))
    if theta_deg < 1e-7:
        return (0.0, 0.0, 0.0)
    if cross_norm > 1e-7:
        scale = (theta_deg * fps) / cross_norm
        return (cross[0] * scale, cross[1] * scale, cross[2] * scale)
    # Antiparallel (180-degree instantaneous flip): pick a deterministic unit axis orthogonal to `a`
    xy_norm = math.hypot(a[0], a[1])
    if xy_norm > 1e-6:
        axis = (-a[1] / xy_norm, a[0] / xy_norm, 0.0)
    else:
        yz_norm = math.hypot(a[1], a[2])
        axis = (0.0, -a[2] / max(yz_norm, 1e-9), a[1] / max(yz_norm, 1e-9))
    mag = 180.0 * fps
    return (axis[0] * mag, axis[1] * mag, axis[2] * mag)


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
    if not _is_real_number(fps) or float(fps) <= 0.0:
        return {"ok": False, "error": f"Invalid fps={fps!r}; must be > 0"}

    fw = [_look_vector(float(s["yaw"]), float(s["pitch"])) for s in samples]
    omega = [0.0] + [_angle_deg(fw[i - 1], fw[i]) * fps for i in range(1, n)]
    wv: List[Tuple[float, float, float]] = [(0.0, 0.0, 0.0)] + [
        _angular_velocity_vec_deg_s(fw[i - 1], fw[i], fps) for i in range(1, n)
    ]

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
