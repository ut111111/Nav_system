"""Intelligent shortest-path, ETA, accessibility, and closure-aware routing engine."""

from __future__ import annotations

import heapq
import math
from typing import Any

from .models import DEFAULT_MODE_SPEEDS_MPS, VALID_TRAVEL_MODES


def _euclidean_meters(a: dict[str, Any], b: dict[str, Any], meters_per_unit: float) -> float:
    dx = float(a["x"]) - float(b["x"])
    dy = float(a["y"]) - float(b["y"])
    return math.hypot(dx, dy) * meters_per_unit


def _bearing_degrees(a: dict[str, Any], b: dict[str, Any]) -> float:
    # Screen coordinates: +x east, +y south
    dx = float(b["x"]) - float(a["x"])
    dy = float(b["y"]) - float(a["y"])
    angle = math.degrees(math.atan2(dx, -dy))
    return (angle + 360.0) % 360.0


def _compass_direction(deg: float) -> str:
    dirs = ["north", "northeast", "east", "southeast", "south", "southwest", "west", "northwest"]
    idx = int((deg + 22.5) // 45) % 8
    return dirs[idx]


def _turn_phrase(prev_bearing: float | None, next_bearing: float) -> str:
    if prev_bearing is None:
        return f"Head {_compass_direction(next_bearing)}"
    diff = (next_bearing - prev_bearing + 540.0) % 360.0 - 180.0
    if abs(diff) < 28:
        return "Continue straight"
    if 28 <= diff < 68:
        return "Bear right"
    if 68 <= diff <= 125:
        return "Turn right"
    if diff > 125:
        return "Turn sharp right"
    if -68 < diff <= -28:
        return "Bear left"
    if -125 <= diff <= -68:
        return "Turn left"
    return "Turn sharp left"


def _format_duration(seconds: float) -> str:
    mins = max(1, round(seconds / 60.0)) if seconds > 0 else 0
    if mins < 60:
        return f"{mins} min"
    hrs, rem = divmod(mins, 60)
    return f"{hrs} hr {rem} min" if rem else f"{hrs} hr"


def _edge_is_usable(edge: dict[str, Any], mode: str, avoid_construction: bool) -> bool:
    status = edge.get("status", "open")
    if status == "closed":
        return False
    if avoid_construction and status == "under_construction":
        return False

    surface = edge.get("surface", "paved")
    allowed_modes = edge.get("allowed_modes")
    if allowed_modes and mode not in allowed_modes:
        return False

    if mode == "accessible":
        if not edge.get("step_free", True) or surface == "stairs":
            return False
        if status == "under_construction" and not edge.get("accessible_during_work", False):
            # Construction corridors typically narrow sidewalks / block wheelchair clearance
            return False
    elif mode == "cycle":
        if surface == "stairs" or edge.get("indoor", False):
            return False
    elif mode == "shuttle":
        if not edge.get("motorable", False):
            return False

    return True


def _edge_travel_seconds(
    edge: dict[str, Any],
    distance_m: float,
    mode: str,
    speed_mps: float,
) -> tuple[float, float]:
    """Return (actual_travel_seconds, routing_cost_seconds)."""
    surface = edge.get("surface", "paved")
    status = edge.get("status", "open")

    # Surface speed multiplier
    surface_factor = {
        "paved": 1.0,
        "indoor_ramp": 0.95,
        "cobbled": 0.88 if mode != "accessible" else 0.72,
        "gravel": 0.85 if mode != "accessible" else 0.55,
        "stairs": 0.68,
    }.get(surface, 1.0)

    # Construction slows down passage
    construction_factor = 0.65 if status == "under_construction" else 1.0

    effective_speed = max(0.35, speed_mps * surface_factor * construction_factor)
    actual_seconds = distance_m / effective_speed

    # Routing cost adds subtle preference penalties (e.g., accessible prefers ramps/paved)
    cost = actual_seconds
    if mode == "accessible":
        if surface in ("gravel", "cobbled"):
            cost *= 1.35
        if edge.get("has_ramp"):
            cost *= 0.96
    if status == "under_construction":
        cost *= 1.45

    return actual_seconds, cost


def find_shortest_route(
    place: dict[str, Any],
    origin_id: str,
    destination_id: str,
    mode: str = "walk",
    avoid_construction: bool = False,
) -> dict[str, Any]:
    """Compute shortest closure-aware, mode-aware route using A* / Dijkstra."""
    if mode not in VALID_TRAVEL_MODES:
        raise ValueError(f"Unsupported mode '{mode}'. Choose from {VALID_TRAVEL_MODES}.")

    nodes_by_id = {n["id"]: n for n in place["nodes"]}
    if origin_id not in nodes_by_id:
        raise KeyError(f"Unknown origin node '{origin_id}'.")
    if destination_id not in nodes_by_id:
        raise KeyError(f"Unknown destination node '{destination_id}'.")

    bounds = place["place"].get("bounds", {})
    meters_per_unit = float(bounds.get("metersPerUnit", 1.0))
    mode_speeds = {**DEFAULT_MODE_SPEEDS_MPS, **place["place"].get("modeSpeedsMps", {})}
    speed_mps = float(mode_speeds.get(mode, DEFAULT_MODE_SPEEDS_MPS["walk"]))

    if origin_id == destination_id:
        node = nodes_by_id[origin_id]
        return {
            "reachable": True,
            "origin": node,
            "destination": node,
            "mode": mode,
            "total_distance_m": 0,
            "estimated_time_seconds": 0,
            "estimated_time_text": "0 min",
            "accessible_verified": bool(node.get("accessible_entrance", True)),
            "path_node_ids": [origin_id],
            "path_edge_ids": [],
            "coordinates": [{"x": node["x"], "y": node["y"], "id": node["id"]}],
            "steps": [
                {
                    "instruction": f"You are already at {node['label']}.",
                    "distance_m": 0,
                    "time_seconds": 0,
                    "edge_id": None,
                    "accessibility_note": "Step-free arrival" if node.get("accessible_entrance", True) else "Check entrance stairs",
                    "status": "open",
                }
            ],
            "warnings": [],
            "comparison": None,
        }

    # Build adjacency list respecting closures and mode rules
    adj: dict[str, list[tuple[str, dict[str, Any], float, float, float]]] = {
        nid: [] for nid in nodes_by_id
    }
    closed_edges: list[dict[str, Any]] = []
    construction_edges: list[dict[str, Any]] = []

    for edge in place["edges"]:
        if edge.get("status") == "closed":
            closed_edges.append(edge)
        elif edge.get("status") == "under_construction":
            construction_edges.append(edge)

        if not _edge_is_usable(edge, mode, avoid_construction):
            continue

        u, v = edge["from"], edge["to"]
        dist_m = float(edge.get("distance_m") or _euclidean_meters(nodes_by_id[u], nodes_by_id[v], meters_per_unit))
        actual_sec, cost_sec = _edge_travel_seconds(edge, dist_m, mode, speed_mps)

        adj[u].append((v, edge, dist_m, actual_sec, cost_sec))
        if not edge.get("one_way", False):
            adj[v].append((u, edge, dist_m, actual_sec, cost_sec))

    dest_node = nodes_by_id[destination_id]
    # A* priority queue: (f_score, g_cost, node_id)
    pq: list[tuple[float, float, str]] = [(0.0, 0.0, origin_id)]
    g_cost: dict[str, float] = {origin_id: 0.0}
    came_from: dict[str, tuple[str, dict[str, Any], float, float]] = {}
    visited: set[str] = set()

    while pq:
        _, curr_g, curr = heapq.heappop(pq)
        if curr in visited:
            continue
        visited.add(curr)

        if curr == destination_id:
            break

        for nxt, edge, dist_m, actual_sec, cost_sec in adj[curr]:
            new_g = curr_g + cost_sec
            if new_g < g_cost.get(nxt, float("inf")):
                g_cost[nxt] = new_g
                came_from[nxt] = (curr, edge, dist_m, actual_sec)
                h = _euclidean_meters(nodes_by_id[nxt], dest_node, meters_per_unit) / max(speed_mps, 1.0)
                heapq.heappush(pq, (new_g + h * 0.8, new_g, nxt))

    if destination_id not in came_from:
        warnings = []
        if mode == "accessible":
            warnings.append("No step-free / wheelchair-accessible route is currently open to this destination.")
        if mode == "shuttle":
            warnings.append("Campus shuttle only runs on motorable roads; try Walk or Accessible mode for inner walkways.")
        if closed_edges:
            warnings.append(
                f"{len(closed_edges)} path segment(s) are currently marked Closed / Under Construction."
            )
        return {
            "reachable": False,
            "origin": nodes_by_id[origin_id],
            "destination": dest_node,
            "mode": mode,
            "total_distance_m": None,
            "estimated_time_seconds": None,
            "estimated_time_text": "Blocked",
            "accessible_verified": False,
            "path_node_ids": [],
            "path_edge_ids": [],
            "coordinates": [],
            "steps": [],
            "warnings": warnings or ["No connected open route found between these locations."],
            "comparison": None,
        }

    # Reconstruct path
    segments: list[tuple[str, str, dict[str, Any], float, float]] = []
    cur = destination_id
    while cur != origin_id:
        prev, edge, dist_m, actual_sec = came_from[cur]
        segments.append((prev, cur, edge, dist_m, actual_sec))
        cur = prev
    segments.reverse()

    path_node_ids = [origin_id] + [seg[1] for seg in segments]
    path_edge_ids = [seg[2]["id"] for seg in segments]
    coordinates = [
        {"x": nodes_by_id[nid]["x"], "y": nodes_by_id[nid]["y"], "id": nid}
        for nid in path_node_ids
    ]

    total_distance_m = sum(seg[3] for seg in segments)
    # Add realistic intersection / building-entry buffer (~6s per turn/segment beyond first)
    junction_overhead_s = max(0, len(segments) - 1) * 5.0
    total_time_s = sum(seg[4] for seg in segments) + junction_overhead_s

    steps = []
    warnings = []
    prev_bearing: float | None = None
    all_step_free = bool(dest_node.get("accessible_entrance", True))

    for idx, (u, v, edge, dist_m, actual_sec) in enumerate(segments):
        bearing = _bearing_degrees(nodes_by_id[u], nodes_by_id[v])
        turn = _turn_phrase(prev_bearing, bearing)
        prev_bearing = bearing
        road_name = edge.get("name") or f"Path to {nodes_by_id[v]['label']}"
        target_label = nodes_by_id[v]["label"]

        if idx == len(segments) - 1:
            instruction = f"{turn} onto {road_name} to reach {target_label}"
        else:
            instruction = f"{turn} onto {road_name} toward {target_label}"

        step_free = bool(edge.get("step_free", True)) and edge.get("surface") != "stairs"
        if not step_free:
            all_step_free = False

        acc_parts = []
        if edge.get("surface") == "stairs":
            acc_parts.append("Includes stairs")
        elif step_free:
            acc_parts.append("Step-free")
        if edge.get("has_ramp"):
            acc_parts.append("Ramp equipped")
        if edge.get("lit_at_night", True):
            acc_parts.append("Lit path")

        status = edge.get("status", "open")
        if status == "under_construction":
            reason = edge.get("closure_reason") or "Active maintenance work"
            warnings.append(f"Caution on {road_name}: Under construction ({reason}).")

        steps.append(
            {
                "instruction": instruction,
                "edge_id": edge["id"],
                "road_name": road_name,
                "from_label": nodes_by_id[u]["label"],
                "to_label": target_label,
                "distance_m": round(dist_m),
                "time_seconds": round(actual_sec),
                "time_text": _format_duration(actual_sec),
                "surface": edge.get("surface", "paved"),
                "step_free": step_free,
                "has_ramp": bool(edge.get("has_ramp", False)),
                "accessibility_note": " • ".join(acc_parts),
                "status": status,
                "closure_reason": edge.get("closure_reason", ""),
            }
        )

    if mode == "accessible" and not dest_node.get("accessible_entrance", True):
        warnings.append(
            f"Note: {dest_node['label']} entrance has limited step-free metadata; check nearest ramp."
        )

    # Compare against standard walk if accessible mode took a different path
    comparison = None
    if mode == "accessible":
        walk_route = find_shortest_route(place, origin_id, destination_id, mode="walk", avoid_construction=avoid_construction)
        if walk_route["reachable"] and walk_route["path_edge_ids"] != path_edge_ids:
            delta_m = round(total_distance_m - walk_route["total_distance_m"])
            comparison = {
                "baseline_mode": "walk",
                "baseline_distance_m": walk_route["total_distance_m"],
                "baseline_time_text": walk_route["estimated_time_text"],
                "detour_m": max(0, delta_m),
                "reason": "Avoided stairs/non-step-free segments for full wheelchair & ramp accessibility.",
            }

    return {
        "reachable": True,
        "origin": nodes_by_id[origin_id],
        "destination": dest_node,
        "mode": mode,
        "total_distance_m": round(total_distance_m),
        "estimated_time_seconds": round(total_time_s),
        "estimated_time_text": _format_duration(total_time_s),
        "accessible_verified": all_step_free,
        "path_node_ids": path_node_ids,
        "path_edge_ids": path_edge_ids,
        "coordinates": coordinates,
        "steps": steps,
        "warnings": warnings,
        "comparison": comparison,
    }
