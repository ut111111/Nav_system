"""HTTP server and REST API for the Place-Agnostic Campus Navigation System."""

from __future__ import annotations

import json
import mimetypes
import os
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from engine.models import PlaceValidationError
from engine.router import find_shortest_route
from engine.store import NavigationStore

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
PLACES_DIR = BASE_DIR / "data" / "places"
DB_PATH = BASE_DIR / "data" / "nav_state.db"


class NavRequestHandler(BaseHTTPRequestHandler):
    """Handles REST API endpoints and static asset delivery."""

    store: NavigationStore

    def log_message(self, format: str, *args: Any) -> None:
        # Clean concise server log
        print(f"[nav-server] {self.address_string()} - {format % args}")

    def _send_json(self, status: int, payload: Any) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _read_json_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("Request body must be a JSON object.")
        return data

    def _serve_static(self, rel_path: str) -> None:
        clean = rel_path.lstrip("/") or "index.html"
        target = (STATIC_DIR / clean).resolve()
        if not str(target).startswith(str(STATIC_DIR.resolve())) or not target.is_file():
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "File not found."})
            return

        mime_type, _ = mimetypes.guess_type(str(target))
        content = target.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", f"{mime_type or 'application/octet-stream'}; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        try:
            if path == "/api/health":
                self._send_json(HTTPStatus.OK, {"status": "ok"})
                return

            if path == "/api/places":
                self._send_json(HTTPStatus.OK, {"places": self.store.list_places()})
                return

            if path.startswith("/api/places/"):
                place_id = unquote(path.removeprefix("/api/places/")).strip("/")
                if "/" not in place_id and place_id:
                    place = self.store.get_place(place_id)
                    self._send_json(HTTPStatus.OK, place)
                    return

            if path == "/api/route":
                qs = parse_qs(parsed.query)
                place_id = (qs.get("place_id") or ["nit_kurukshetra"])[0]
                origin = (qs.get("from") or [""])[0]
                destination = (qs.get("to") or [""])[0]
                mode = (qs.get("mode") or ["walk"])[0]
                avoid_con = (qs.get("avoid_construction") or ["false"])[0].lower() == "true"

                if not origin or not destination:
                    self._send_json(
                        HTTPStatus.BAD_REQUEST,
                        {"error": "Both `from` and `to` query parameters are required."},
                    )
                    return

                place = self.store.get_place(place_id)
                route = find_shortest_route(
                    place,
                    origin_id=origin,
                    destination_id=destination,
                    mode=mode,
                    avoid_construction=avoid_con,
                )
                self._send_json(HTTPStatus.OK, route)
                return

            if path.startswith("/api/"):
                self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Unknown endpoint {path}"})
                return

            self._serve_static(path)
        except KeyError as exc:
            self._send_json(HTTPStatus.NOT_FOUND, {"error": str(exc)})
        except ValueError as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
        except Exception as exc:
            self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(exc)})

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        try:
            body = self._read_json_body()

            if path == "/api/places/import":
                imported = self.store.import_place(body)
                self._send_json(HTTPStatus.CREATED, imported)
                return

            if path == "/api/events":
                place_id = str(body.get("place_id") or "nit_kurukshetra")
                created = self.store.create_event(place_id, body)
                self._send_json(HTTPStatus.CREATED, created)
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Unknown endpoint {path}"})
        except (KeyError,) as exc:
            self._send_json(HTTPStatus.NOT_FOUND, {"error": str(exc)})
        except (ValueError, PlaceValidationError, json.JSONDecodeError) as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
        except Exception as exc:
            self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(exc)})

    def do_PATCH(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        try:
            body = self._read_json_body()

            if path.startswith("/api/edges/") and path.endswith("/status"):
                edge_id = unquote(path.removeprefix("/api/edges/").removesuffix("/status")).strip("/")
                place_id = str(body.get("place_id") or "nit_kurukshetra")
                status = str(body.get("status") or "")
                reason = str(body.get("closure_reason") or "")
                updated_by = str(body.get("updated_by") or "Campus Ops")
                updated = self.store.update_edge_status(place_id, edge_id, status, reason, updated_by)
                self._send_json(HTTPStatus.OK, updated)
                return

            if path.startswith("/api/events/"):
                event_id = unquote(path.removeprefix("/api/events/")).strip("/")
                place_id = str(body.get("place_id") or "nit_kurukshetra")
                active = bool(body.get("active", True))
                updated = self.store.toggle_event_active(place_id, event_id, active)
                self._send_json(HTTPStatus.OK, updated)
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Unknown endpoint {path}"})
        except KeyError as exc:
            self._send_json(HTTPStatus.NOT_FOUND, {"error": str(exc)})
        except (ValueError, json.JSONDecodeError) as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
        except Exception as exc:
            self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(exc)})

    def do_DELETE(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        try:
            if path.startswith("/api/events/"):
                qs = parse_qs(parsed.query)
                place_id = (qs.get("place_id") or ["nit_kurukshetra"])[0]
                event_id = unquote(path.removeprefix("/api/events/")).strip("/")
                self.store.delete_event(place_id, event_id)
                self._send_json(HTTPStatus.OK, {"deleted": event_id})
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Unknown endpoint {path}"})
        except KeyError as exc:
            self._send_json(HTTPStatus.NOT_FOUND, {"error": str(exc)})


def create_server(host: str = "127.0.0.1", port: int = 8080, db_path: Path | None = None) -> ThreadingHTTPServer:
    """Create configured ThreadingHTTPServer instance."""
    store = NavigationStore(places_dir=PLACES_DIR, db_path=db_path or DB_PATH)

    class BoundHandler(NavRequestHandler):
        pass

    BoundHandler.store = store
    return ThreadingHTTPServer((host, port), BoundHandler)


def main() -> None:
    host = os.environ.get("NAV_HOST", "127.0.0.1")
    port = int(os.environ.get("NAV_PORT", "8080"))
    server = create_server(host=host, port=port)
    print(f"NIT Kurukshetra Intelligent Navigation System running at http://{host}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down server...")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
