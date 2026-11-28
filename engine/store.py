"""Persistent SQLite state store for places, road closures, and campus events."""

from __future__ import annotations

from contextlib import closing, contextmanager
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from .models import VALID_EDGE_STATUSES, validate_place_data


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


class NavigationStore:
    """Manages place blueprints and mutable operational state (closures & events)."""

    def __init__(self, places_dir: Path, db_path: Path) -> None:
        self.places_dir = Path(places_dir)
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._places: dict[str, dict[str, Any]] = {}
        self._init_db()
        self.reload_places()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        with closing(sqlite3.connect(self.db_path)) as conn:
            conn.row_factory = sqlite3.Row
            with conn:
                yield conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS custom_places (
                    place_id TEXT PRIMARY KEY,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS edge_overrides (
                    place_id TEXT NOT NULL,
                    edge_id TEXT NOT NULL,
                    status TEXT NOT NULL,
                    closure_reason TEXT NOT NULL DEFAULT '',
                    updated_by TEXT NOT NULL DEFAULT 'Campus Ops',
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (place_id, edge_id)
                );

                CREATE TABLE IF NOT EXISTS events (
                    id TEXT PRIMARY KEY,
                    place_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    node_id TEXT NOT NULL,
                    venue_detail TEXT NOT NULL DEFAULT '',
                    date_time TEXT NOT NULL DEFAULT '',
                    category TEXT NOT NULL DEFAULT 'General',
                    expected_crowd TEXT NOT NULL DEFAULT 'Moderate',
                    notes TEXT NOT NULL DEFAULT '',
                    active INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL
                );
                """
            )

    def reload_places(self) -> None:
        """Load built-in JSON place blueprints and custom imported places."""
        self._places.clear()
        if self.places_dir.exists():
            for path in sorted(self.places_dir.glob("*.json")):
                raw = json.loads(path.read_text(encoding="utf-8"))
                validated = validate_place_data(raw)
                pid = validated["place"]["id"]
                self._places[pid] = validated

        with self._connect() as conn:
            rows = conn.execute("SELECT place_id, payload_json FROM custom_places").fetchall()
            for row in rows:
                raw = json.loads(row["payload_json"])
                validated = validate_place_data(raw)
                self._places[row["place_id"]] = validated

        for pid, place_data in self._places.items():
            self._seed_events_if_empty(pid, place_data.get("events", []))

    def _seed_events_if_empty(self, place_id: str, default_events: list[dict[str, Any]]) -> None:
        if not default_events:
            return
        with self._connect() as conn:
            existing = conn.execute(
                "SELECT COUNT(*) AS cnt FROM events WHERE place_id = ?", (place_id,)
            ).fetchone()["cnt"]
            if existing == 0:
                now = _utc_now_iso()
                for ev in default_events:
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO events
                        (id, place_id, title, node_id, venue_detail, date_time, category, expected_crowd, notes, active, created_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            ev["id"],
                            place_id,
                            ev["title"],
                            ev["node_id"],
                            ev.get("venue_detail", ""),
                            ev.get("date_time", ""),
                            ev.get("category", "Campus Event"),
                            ev.get("expected_crowd", "Moderate"),
                            ev.get("notes", ""),
                            1 if ev.get("active", True) else 0,
                            now,
                        ),
                    )

    def list_places(self) -> list[dict[str, Any]]:
        """Return lightweight summaries of all available places."""
        summaries = []
        for pid, data in self._places.items():
            hydrated = self.get_place(pid)
            edges = hydrated["edges"]
            closed_count = sum(1 for e in edges if e.get("status") == "closed")
            construction_count = sum(1 for e in edges if e.get("status") == "under_construction")
            active_events = sum(1 for ev in hydrated["events"] if ev.get("active"))
            summaries.append(
                {
                    "id": pid,
                    "name": data["place"]["name"],
                    "subtitle": data["place"].get("subtitle", ""),
                    "node_count": len(hydrated["nodes"]),
                    "edge_count": len(edges),
                    "closed_count": closed_count,
                    "construction_count": construction_count,
                    "active_events": active_events,
                }
            )
        return summaries

    def get_place(self, place_id: str) -> dict[str, Any]:
        """Return full place blueprint merged with persisted edge overrides & events."""
        if place_id not in self._places:
            raise KeyError(f"Unknown place '{place_id}'.")

        base = json.loads(json.dumps(self._places[place_id]))
        with self._connect() as conn:
            overrides = {
                row["edge_id"]: dict(row)
                for row in conn.execute(
                    "SELECT edge_id, status, closure_reason, updated_by, updated_at FROM edge_overrides WHERE place_id = ?",
                    (place_id,),
                ).fetchall()
            }
            event_rows = conn.execute(
                "SELECT * FROM events WHERE place_id = ? ORDER BY active DESC, created_at ASC",
                (place_id,),
            ).fetchall()

        for edge in base["edges"]:
            ov = overrides.get(edge["id"])
            if ov:
                edge["status"] = ov["status"]
                edge["closure_reason"] = ov["closure_reason"]
                edge["updated_by"] = ov["updated_by"]
                edge["updated_at"] = ov["updated_at"]
            else:
                edge.setdefault("status", "open")
                edge.setdefault("closure_reason", "")
                edge.setdefault("updated_by", "Default")
                edge.setdefault("updated_at", "")

        base["events"] = [
            {
                "id": row["id"],
                "place_id": row["place_id"],
                "title": row["title"],
                "node_id": row["node_id"],
                "venue_detail": row["venue_detail"],
                "date_time": row["date_time"],
                "category": row["category"],
                "expected_crowd": row["expected_crowd"],
                "notes": row["notes"],
                "active": bool(row["active"]),
                "created_at": row["created_at"],
            }
            for row in event_rows
        ]
        return base

    def import_place(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Validate and persist a custom place blueprint for any location."""
        validated = validate_place_data(payload)
        pid = validated["place"]["id"]
        now = _utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO custom_places (place_id, payload_json, created_at)
                VALUES (?, ?, ?)
                ON CONFLICT(place_id) DO UPDATE SET payload_json = excluded.payload_json
                """,
                (pid, json.dumps(validated), now),
            )
        self._places[pid] = validated
        self._seed_events_if_empty(pid, validated.get("events", []))
        return self.get_place(pid)

    def update_edge_status(
        self,
        place_id: str,
        edge_id: str,
        status: str,
        closure_reason: str = "",
        updated_by: str = "Campus Admin",
    ) -> dict[str, Any]:
        """Flag an edge as open, under_construction, or closed."""
        if status not in VALID_EDGE_STATUSES:
            raise ValueError(f"Invalid status '{status}'. Expected one of {VALID_EDGE_STATUSES}.")
        place = self.get_place(place_id)
        matching = [e for e in place["edges"] if e["id"] == edge_id]
        if not matching:
            raise KeyError(f"Edge '{edge_id}' not found in place '{place_id}'.")

        now = _utc_now_iso()
        reason = closure_reason.strip() if status != "open" else ""
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO edge_overrides (place_id, edge_id, status, closure_reason, updated_by, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(place_id, edge_id) DO UPDATE SET
                    status = excluded.status,
                    closure_reason = excluded.closure_reason,
                    updated_by = excluded.updated_by,
                    updated_at = excluded.updated_at
                """,
                (place_id, edge_id, status, reason, updated_by.strip() or "Campus Admin", now),
            )
        updated_edge = dict(matching[0])
        updated_edge.update(
            {
                "status": status,
                "closure_reason": reason,
                "updated_by": updated_by.strip() or "Campus Admin",
                "updated_at": now,
            }
        )
        return updated_edge

    def create_event(self, place_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Create a new active event bound to a building/node in the given place."""
        place = self.get_place(place_id)
        node_ids = {n["id"] for n in place["nodes"]}
        title = str(payload.get("title", "")).strip()
        node_id = str(payload.get("node_id", "")).strip()
        if not title:
            raise ValueError("Event title is required.")
        if node_id not in node_ids:
            raise ValueError(f"Unknown destination node '{node_id}'.")

        now = _utc_now_iso()
        event_id = payload.get("id") or f"ev_{int(datetime.now(timezone.utc).timestamp() * 1000)}"
        record = {
            "id": str(event_id),
            "place_id": place_id,
            "title": title,
            "node_id": node_id,
            "venue_detail": str(payload.get("venue_detail", "")).strip(),
            "date_time": str(payload.get("date_time", "Today")).strip(),
            "category": str(payload.get("category", "Campus Event")).strip() or "Campus Event",
            "expected_crowd": str(payload.get("expected_crowd", "Moderate")).strip() or "Moderate",
            "notes": str(payload.get("notes", "")).strip(),
            "active": bool(payload.get("active", True)),
            "created_at": now,
        }
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO events
                (id, place_id, title, node_id, venue_detail, date_time, category, expected_crowd, notes, active, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record["id"],
                    record["place_id"],
                    record["title"],
                    record["node_id"],
                    record["venue_detail"],
                    record["date_time"],
                    record["category"],
                    record["expected_crowd"],
                    record["notes"],
                    1 if record["active"] else 0,
                    record["created_at"],
                ),
            )
        return record

    def toggle_event_active(self, place_id: str, event_id: str, active: bool) -> dict[str, Any]:
        """Enable or archive an event."""
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE events SET active = ? WHERE place_id = ? AND id = ?",
                (1 if active else 0, place_id, event_id),
            )
            if cur.rowcount == 0:
                raise KeyError(f"Event '{event_id}' not found in '{place_id}'.")
            row = conn.execute("SELECT * FROM events WHERE id = ?", (event_id,)).fetchone()
        return {
            "id": row["id"],
            "place_id": row["place_id"],
            "title": row["title"],
            "node_id": row["node_id"],
            "venue_detail": row["venue_detail"],
            "date_time": row["date_time"],
            "category": row["category"],
            "expected_crowd": row["expected_crowd"],
            "notes": row["notes"],
            "active": bool(row["active"]),
            "created_at": row["created_at"],
        }

    def delete_event(self, place_id: str, event_id: str) -> None:
        """Delete an event."""
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM events WHERE place_id = ? AND id = ?",
                (place_id, event_id),
            )
            if cur.rowcount == 0:
                raise KeyError(f"Event '{event_id}' not found in '{place_id}'.")
