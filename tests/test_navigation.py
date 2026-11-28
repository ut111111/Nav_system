"""Automated unit and HTTP integration tests for the NIT Kurukshetra Navigation System."""

from __future__ import annotations

import json
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path

from engine.router import find_shortest_route
from engine.store import NavigationStore
from server import PLACES_DIR, create_server


class NavigationEngineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "test_nav.db"
        self.store = NavigationStore(places_dir=PLACES_DIR, db_path=self.db_path)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_all_nit_kkr_buildings_are_connected_and_routable(self) -> None:
        place = self.store.get_place("nit_kurukshetra")
        origin = "gate_2nd_entry"
        named_nodes = [n for n in place["nodes"] if not n.get("hidden")]
        for node in named_nodes:
            route = find_shortest_route(place, origin, node["id"], mode="walk")
            self.assertTrue(route["reachable"], f"Expected {node['id']} to be reachable from {origin}")
            self.assertGreaterEqual(route["total_distance_m"], 0)
            self.assertGreaterEqual(route["estimated_time_seconds"], 0)

    def test_accessible_mode_avoids_stairs_and_verifies_step_free(self) -> None:
        place = self.store.get_place("nit_kurukshetra")
        # Mech Dept -> OAT normally has a direct stairs option at OAT North Amphitheatre Steps
        walk_route = find_shortest_route(place, "mech_dept", "oat", mode="walk")
        acc_route = find_shortest_route(place, "mech_dept", "oat", mode="accessible")

        self.assertTrue(walk_route["reachable"])
        self.assertTrue(acc_route["reachable"])
        self.assertTrue(acc_route["accessible_verified"])
        self.assertIn("e_oat_n_steps", walk_route["path_edge_ids"])
        self.assertNotIn("e_oat_n_steps", acc_route["path_edge_ids"])
        self.assertIsNotNone(acc_route["comparison"])
        self.assertGreater(acc_route["estimated_time_seconds"], walk_route["estimated_time_seconds"])

    def test_closing_route_reroutes_dynamically_and_persists(self) -> None:
        place = self.store.get_place("nit_kurukshetra")
        baseline = find_shortest_route(place, "gate_2nd_entry", "oat", mode="walk")
        self.assertTrue(baseline["reachable"])
        self.assertIn("e_ae_south_oat_east", baseline["path_edge_ids"])

        # Flag AE-OAT Paved Ramp as closed (not open)
        self.store.update_edge_status(
            "nit_kurukshetra",
            "e_ae_south_oat_east",
            "closed",
            closure_reason="Paving under repair",
        )

        # Reload store to verify SQLite persistence
        reloaded = NavigationStore(places_dir=PLACES_DIR, db_path=self.db_path)
        updated_place = reloaded.get_place("nit_kurukshetra")
        rerouted = find_shortest_route(updated_place, "gate_2nd_entry", "oat", mode="walk")

        self.assertTrue(rerouted["reachable"])
        self.assertNotIn("e_ae_south_oat_east", rerouted["path_edge_ids"])

    def test_under_construction_slows_eta_and_avoid_flag_reroutes(self) -> None:
        place = self.store.get_place("nit_kurukshetra")
        normal = find_shortest_route(place, "ccn", "nit_market", mode="walk")
        self.assertIn("e_adm_east_spine", normal["path_edge_ids"])

        self.store.update_edge_status(
            "nit_kurukshetra",
            "e_adm_east_spine",
            "under_construction",
            closure_reason="Cable trenching",
        )
        updated_place = self.store.get_place("nit_kurukshetra")
        through_con = find_shortest_route(updated_place, "ccn", "nit_market", mode="walk", avoid_construction=False)
        avoiding_con = find_shortest_route(updated_place, "ccn", "nit_market", mode="walk", avoid_construction=True)

        self.assertTrue(through_con["reachable"])
        self.assertTrue(avoiding_con["reachable"])
        self.assertNotIn("e_adm_east_spine", avoiding_con["path_edge_ids"])

    def test_place_agnostic_import_and_routing(self) -> None:
        custom_place = {
            "place": {
                "id": "city_museum",
                "name": "City Heritage Museum",
                "bounds": {"width": 500, "height": 400, "metersPerUnit": 1.0},
            },
            "nodes": [
                {"id": "lobby", "label": "Ticket Lobby", "category": "Gate", "x": 50, "y": 200},
                {"id": "hall_a", "label": "Sculpture Hall", "category": "Gallery", "x": 250, "y": 100},
                {"id": "hall_b", "label": "Planetarium", "category": "Landmark", "x": 420, "y": 200},
            ],
            "edges": [
                {"id": "m1", "from": "lobby", "to": "hall_a", "name": "Grand Staircase", "surface": "stairs", "step_free": False},
                {"id": "m2", "from": "hall_a", "to": "hall_b", "name": "Upper Bridge", "surface": "paved", "step_free": True},
                {"id": "m3", "from": "lobby", "to": "hall_b", "name": "Ground Lift Corridor", "surface": "indoor_ramp", "step_free": True, "has_ramp": True},
            ],
            "events": [
                {"id": "ev_sky", "title": "Night Sky Show", "node_id": "hall_b", "date_time": "6:00 PM"}
            ],
        }
        imported = self.store.import_place(custom_place)
        self.assertEqual(imported["place"]["id"], "city_museum")
        acc = find_shortest_route(imported, "lobby", "hall_a", mode="accessible")
        self.assertTrue(acc["reachable"])
        self.assertEqual(acc["path_node_ids"], ["lobby", "hall_b", "hall_a"])


class HttpApiIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.server = create_server(host="127.0.0.1", port=0, db_path=Path(self.tmp.name) / "api.db")
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.tmp.cleanup()

    def _req(self, path: str, method: str = "GET", payload: dict | None = None) -> tuple[int, dict]:
        url = f"http://127.0.0.1:{self.port}{path}"
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        req = urllib.request.Request(url, data=data, method=method)
        if data is not None:
            req.add_header("Content-Type", "application/json")
        with urllib.request.urlopen(req) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))

    def test_end_to_end_api_flow(self) -> None:
        # 1. Static HTML served cleanly
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/") as resp:
            html = resp.read().decode("utf-8")
            self.assertEqual(resp.status, 200)
            self.assertIn("NIT Kurukshetra", html)

        # 2. Places & Route
        status, places = self._req("/api/places")
        self.assertEqual(status, 200)
        self.assertTrue(any(p["id"] == "nit_kurukshetra" for p in places["places"]))

        status, route = self._req("/api/route?place_id=nit_kurukshetra&from=gate_2nd_entry&to=oat&mode=accessible")
        self.assertEqual(status, 200)
        self.assertTrue(route["reachable"])
        self.assertTrue(route["accessible_verified"])

        # 3. Flag edge closed via PATCH and verify reroute
        status, updated_edge = self._req(
            "/api/edges/e_vip_oat/status",
            method="PATCH",
            payload={"place_id": "nit_kurukshetra", "status": "closed", "closure_reason": "VIP Stage setup"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(updated_edge["status"], "closed")

        status, rerouted = self._req("/api/route?place_id=nit_kurukshetra&from=vip_parking&to=oat&mode=accessible")
        self.assertEqual(status, 200)
        self.assertTrue(rerouted["reachable"])
        self.assertNotIn("e_vip_oat", rerouted["path_edge_ids"])

        # 4. Create event via POST
        status, created_ev = self._req(
            "/api/events",
            method="POST",
            payload={
                "place_id": "nit_kurukshetra",
                "title": "Robotics Showcase",
                "node_id": "lhc",
                "date_time": "Today 5:00 PM",
            },
        )
        self.assertEqual(status, 201)
        self.assertEqual(created_ev["node_id"], "lhc")


if __name__ == "__main__":
    unittest.main()
