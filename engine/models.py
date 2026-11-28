"""Place-agnostic spatial graph schema validation and normalization."""

from __future__ import annotations

from typing import Any

VALID_TRAVEL_MODES = ("walk", "accessible", "cycle", "shuttle")
VALID_EDGE_STATUSES = ("open", "under_construction", "closed")

DEFAULT_MODE_SPEEDS_MPS = {
    "walk": 1.35,       # ~4.86 km/h comfortable campus walk
    "accessible": 1.05, # ~3.78 km/h step-free / wheelchair pace
    "cycle": 3.80,      # ~13.7 km/h campus cycling
    "shuttle": 5.50,    # ~19.8 km/h campus e-rickshaw / shuttle
}


class PlaceValidationError(ValueError):
    """Raised when a place blueprint JSON fails structural validation."""


def validate_place_data(data: dict[str, Any]) -> dict[str, Any]:
    """Validate and normalize a place blueprint dictionary.

    Any campus, building complex, or indoor/outdoor venue conforming to this
    schema can be loaded by the navigation engine.
    """
    if not isinstance(data, dict):
        raise PlaceValidationError("Place payload must be a JSON object.")

    place = data.get("place")
    if not isinstance(place, dict) or not place.get("id") or not place.get("name"):
        raise PlaceValidationError("`place` object with `id` and `name` is required.")

    bounds = place.get("bounds") or {}
    width = float(bounds.get("width", 1100))
    height = float(bounds.get("height", 720))
    meters_per_unit = float(bounds.get("metersPerUnit", 1.0))
    if width <= 0 or height <= 0 or meters_per_unit <= 0:
        raise PlaceValidationError("`place.bounds` dimensions and metersPerUnit must be > 0.")

    nodes = data.get("nodes")
    edges = data.get("edges")
    if not isinstance(nodes, list) or not nodes:
        raise PlaceValidationError("`nodes` must be a non-empty list.")
    if not isinstance(edges, list):
        raise PlaceValidationError("`edges` must be a list.")

    node_ids: set[str] = set()
    for node in nodes:
        if not isinstance(node, dict) or not node.get("id") or not node.get("label"):
            raise PlaceValidationError("Every node must have an `id` and `label`.")
        if "x" not in node or "y" not in node:
            raise PlaceValidationError(f"Node '{node['id']}' is missing `x`/`y` coordinates.")
        if node["id"] in node_ids:
            raise PlaceValidationError(f"Duplicate node id '{node['id']}'.")
        node_ids.add(node["id"])

    edge_ids: set[str] = set()
    for edge in edges:
        if not isinstance(edge, dict) or not edge.get("id"):
            raise PlaceValidationError("Every edge must have an `id`.")
        if edge["id"] in edge_ids:
            raise PlaceValidationError(f"Duplicate edge id '{edge['id']}'.")
        edge_ids.add(edge["id"])
        u, v = edge.get("from"), edge.get("to")
        if u not in node_ids or v not in node_ids:
            raise PlaceValidationError(
                f"Edge '{edge['id']}' references unknown node(s): '{u}' -> '{v}'."
            )
        status = edge.get("status", "open")
        if status not in VALID_EDGE_STATUSES:
            raise PlaceValidationError(
                f"Edge '{edge['id']}' has invalid status '{status}'."
            )

    events = data.get("events", [])
    if not isinstance(events, list):
        raise PlaceValidationError("`events` must be a list if provided.")

    return data
