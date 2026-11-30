"""Validate, evaluate, and retime synthetic two-dimensional robot paths."""

from copy import deepcopy
import math


SCENE_KEYS = {
    "scene_id", "workspace", "robot_radius", "max_speed", "start", "goal",
    "obstacles", "candidates",
}


def _exact_keys(value, keys, location):
    if not isinstance(value, dict) or set(value) != keys:
        raise ValueError(f"{location} must contain exactly {sorted(keys)}")


def _number(value, location):
    if type(value) not in (int, float):
        raise ValueError(f"{location} must be a finite number, excluding bool")
    try:
        converted = float(value)
    except OverflowError:
        raise ValueError(f"{location} exceeds the finite numeric range") from None
    if not math.isfinite(converted):
        raise ValueError(f"{location} must be finite")
    return converted


def _coordinates(value, location):
    if not isinstance(value, list) or len(value) != 2:
        raise ValueError(f"{location} must be a two-number list")
    return tuple(_number(item, f"{location}[{index}]") for index, item in enumerate(value))


def _identifier(value, location):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{location} must be a nonempty string")


def _validate_candidate(candidate, location="candidate"):
    _exact_keys(candidate, {"id", "points"}, location)
    _identifier(candidate["id"], f"{location}.id")
    points = candidate["points"]
    if not isinstance(points, list) or len(points) < 2:
        raise ValueError(f"{location}.points must contain at least two points")
    previous_time = None
    for index, point in enumerate(points):
        point_location = f"{location}.points[{index}]"
        _exact_keys(point, {"x", "y", "t"}, point_location)
        for field in ("x", "y", "t"):
            _number(point[field], f"{point_location}.{field}")
        current_time = float(point["t"])
        if previous_time is not None and current_time <= previous_time:
            raise ValueError(f"{location} times must be strictly increasing")
        previous_time = current_time


def validate_scene(scene):
    """Raise ValueError for malformed scene data without changing the input."""
    _exact_keys(scene, SCENE_KEYS, "scene")
    _identifier(scene["scene_id"], "scene.scene_id")
    workspace = scene["workspace"]
    if not isinstance(workspace, list) or len(workspace) != 4:
        raise ValueError("scene.workspace must be [xmin, xmax, ymin, ymax]")
    xmin, xmax, ymin, ymax = [
        _number(value, f"scene.workspace[{index}]")
        for index, value in enumerate(workspace)
    ]
    if xmin >= xmax or ymin >= ymax:
        raise ValueError("scene.workspace bounds must have positive width and height")
    if _number(scene["robot_radius"], "scene.robot_radius") < 0:
        raise ValueError("scene.robot_radius must be nonnegative")
    if _number(scene["max_speed"], "scene.max_speed") <= 0:
        raise ValueError("scene.max_speed must be positive")
    _coordinates(scene["start"], "scene.start")
    _coordinates(scene["goal"], "scene.goal")
    if not isinstance(scene["obstacles"], list):
        raise ValueError("scene.obstacles must be a list")
    for index, obstacle in enumerate(scene["obstacles"]):
        location = f"scene.obstacles[{index}]"
        _exact_keys(obstacle, {"center", "radius"}, location)
        _coordinates(obstacle["center"], f"{location}.center")
        if _number(obstacle["radius"], f"{location}.radius") < 0:
            raise ValueError(f"{location}.radius must be nonnegative")
    candidates = scene["candidates"]
    if not isinstance(candidates, list) or not candidates:
        raise ValueError("scene.candidates must be a nonempty list")
    identifiers = set()
    for index, candidate in enumerate(candidates):
        _validate_candidate(candidate, f"scene.candidates[{index}]")
        if candidate["id"] in identifiers:
            raise ValueError("candidate IDs must be unique")
        identifiers.add(candidate["id"])


def _segment_length(first, second):
    length = math.hypot(second["x"] - first["x"], second["y"] - first["y"])
    if not math.isfinite(length):
        raise ValueError("segment length exceeds the finite numeric range")
    return length


def _segment_distance(first, second, center):
    length = _segment_length(first, second)
    if length == 0:
        return math.hypot(first["x"] - center[0], first["y"] - center[1])
    unit_x = (second["x"] - first["x"]) / length
    unit_y = (second["y"] - first["y"]) / length
    projection = (center[0] - first["x"]) * unit_x + (center[1] - first["y"]) * unit_y
    along_segment = max(0.0, min(length, projection))
    closest_x = first["x"] + along_segment * unit_x
    closest_y = first["y"] + along_segment * unit_y
    return math.hypot(center[0] - closest_x, center[1] - closest_y)


def evaluate_candidate(scene, candidate):
    """Check every straight segment against footprint, circle, and speed limits.

    Segment indices are zero-based. Circle contact counts as a collision.
    Touching the rectangular workspace boundary with the footprint is allowed.
    """
    validate_scene(scene)
    _validate_candidate(candidate)
    radius = scene["robot_radius"]
    xmin, xmax, ymin, ymax = scene["workspace"]
    points = candidate["points"]
    violations = []
    speeds = []
    lengths = []
    endpoints = ((0, points[0], scene["start"], "start"),
                 (len(points) - 2, points[-1], scene["goal"], "goal"))
    for segment, point, expected, label in endpoints:
        if [point["x"], point["y"]] != expected:
            violations.append({"code": "start_goal", "segment": segment,
                               "detail": f"{label} must equal {expected}"})
    for segment, (first, second) in enumerate(zip(points, points[1:])):
        length = _segment_length(first, second)
        duration = second["t"] - first["t"]
        speed = length / duration
        if not math.isfinite(duration) or not math.isfinite(speed):
            raise ValueError("segment duration or speed exceeds the finite numeric range")
        lengths.append(length)
        speeds.append(speed)
        inside = all(
            xmin + radius <= point["x"] <= xmax - radius
            and ymin + radius <= point["y"] <= ymax - radius
            for point in (first, second)
        )
        if not inside:
            violations.append({"code": "workspace", "segment": segment,
                               "detail": "robot footprint extends outside the workspace"})
        for obstacle_index, obstacle in enumerate(scene["obstacles"]):
            clearance_limit = radius + obstacle["radius"]
            if not math.isfinite(clearance_limit):
                raise ValueError("inflated obstacle radius exceeds the finite numeric range")
            distance = _segment_distance(first, second, obstacle["center"])
            if distance <= clearance_limit:
                violations.append({"code": "collision", "segment": segment,
                                   "detail": f"segment contacts inflated obstacle {obstacle_index}"})
        if speed > scene["max_speed"]:
            violations.append({"code": "speed", "segment": segment,
                               "detail": f"speed {speed:.6g} exceeds {scene['max_speed']:.6g}"})
    try:
        length = math.fsum(lengths)
    except OverflowError:
        raise ValueError("total path length exceeds the finite numeric range") from None
    duration = points[-1]["t"] - points[0]["t"]
    if not math.isfinite(duration):
        raise ValueError("total duration exceeds the finite numeric range")
    return {"candidate_id": candidate["id"], "passed": not violations,
            "violations": violations, "max_speed_observed": max(speeds),
            "duration": float(duration), "length": length}


def retime_candidate(scene, candidate):
    """Return a copy with segment durations extended for a 1% speed margin.

    Geometry and the candidate ID stay identical. The caller decides whether
    geometric violations make a candidate unsuitable for retiming.
    """
    validate_scene(scene)
    _validate_candidate(candidate)
    result = deepcopy(candidate)
    result["points"][0]["t"] = float(candidate["points"][0]["t"])
    for index, (first, second) in enumerate(zip(candidate["points"], candidate["points"][1:]), 1):
        old_duration = second["t"] - first["t"]
        required_duration = _segment_length(first, second) / scene["max_speed"] * 1.01
        duration = max(old_duration, required_duration)
        previous_time = result["points"][index - 1]["t"]
        next_time = previous_time + duration
        if next_time - previous_time < duration:
            next_time = math.nextafter(next_time, math.inf)
        if not math.isfinite(duration) or not math.isfinite(next_time):
            raise ValueError("retimed duration exceeds the finite numeric range")
        result["points"][index]["t"] = float(next_time)
    return result
