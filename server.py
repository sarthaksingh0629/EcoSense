"""EcoSense Smart Waste IoT - HTTP Server, REST API & Live SSE Stream."""

from __future__ import annotations

import json
import mimetypes
import os
import queue
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import db

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PUBLIC_DIR = os.path.join(BASE_DIR, "public")
PORT = int(os.environ.get("PORT", "8080"))

# Connected SSE subscriber queues
_subscribers_lock = threading.Lock()
_subscribers: set[queue.Queue[str]] = set()


def broadcast_event(event_name: str, data: object) -> None:
    payload = f"event: {event_name}\ndata: {json.dumps(data)}\n\n"
    with _subscribers_lock:
        dead: list[queue.Queue[str]] = []
        for q in _subscribers:
            try:
                q.put_nowait(payload)
            except queue.Full:
                dead.append(q)
        for q in dead:
            _subscribers.discard(q)


def telemetry_simulator_loop(stop_event: threading.Event) -> None:
    """Periodically simulates live IoT sensor frames and broadcasts via SSE."""
    while not stop_event.wait(5.0):
        try:
            updated = db.simulate_step()
            if updated:
                broadcast_event("telemetry", {"nodes": updated, "ts": db.utc_iso()})
        except Exception as exc:
            print(f"[simulator] error: {exc}")


class EcoSenseHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: object) -> None:
        # Keep console output clean
        return

    def _send_json(self, status: int, body: object) -> None:
        raw = json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _read_json_body(self) -> dict:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8"))

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)

        if path == "/api/health":
            self._send_json(HTTPStatus.OK, {"status": "ok", "db": db.DB_PATH})
            return

        if path == "/api/nodes":
            self._send_json(HTTPStatus.OK, {"nodes": db.list_nodes()})
            return

        if path == "/api/stream":
            self._handle_sse()
            return

        if path.startswith("/api/nodes/"):
            parts = [p for p in path.split("/") if p]
            # /api/nodes/<id>
            if len(parts) == 3:
                node = db.get_node(parts[2])
                if not node:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Node not found"})
                    return
                self._send_json(HTTPStatus.OK, {"node": node})
                return

            # /api/nodes/<id>/history
            if len(parts) == 4 and parts[3] == "history":
                range_key = qs.get("range", ["12h"])[0]
                points = db.get_history(parts[2], range_key)
                self._send_json(HTTPStatus.OK, {"node_id": parts[2], "range": range_key, "points": points})
                return

            # /api/nodes/<id>/logs
            if len(parts) == 4 and parts[3] == "logs":
                page = int(qs.get("page", ["1"])[0])
                limit = int(qs.get("limit", ["5"])[0])
                severity = qs.get("severity", ["ALL"])[0]
                self._send_json(HTTPStatus.OK, db.get_logs(parts[2], page=page, limit=limit, severity=severity))
                return

            # /api/nodes/<id>/logs/export
            if len(parts) == 5 and parts[3] == "logs" and parts[4] == "export":
                logs = db.get_logs(parts[2], page=1, limit=50, severity="ALL")
                raw = json.dumps(logs["items"], indent=2).encode("utf-8")
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Disposition", f'attachment; filename="{parts[2]}-telemetry-logs.json"')
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return

        self._serve_static(path)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/api/telemetry":
            try:
                body = self._read_json_body()
            except json.JSONDecodeError:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid JSON"})
                return
            updated = db.ingest_telemetry(body)
            if not updated:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Unknown node_id"})
                return
            broadcast_event("telemetry", {"nodes": [updated], "ts": db.utc_iso()})
            self._send_json(HTTPStatus.OK, {"node": updated})
            return

        if path.startswith("/api/nodes/"):
            parts = [p for p in path.split("/") if p]
            # POST /api/nodes/<id>/logs/<log_id>/ack
            if len(parts) == 6 and parts[3] == "logs" and parts[5] == "ack":
                try:
                    log_id = int(parts[4])
                except ValueError:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid log ID"})
                    return
                row = db.acknowledge_log(parts[2], log_id)
                if not row:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Log entry not found"})
                    return
                broadcast_event("log_update", {"node_id": parts[2], "log": row})
                self._send_json(HTTPStatus.OK, {"log": row})
                return

            # POST /api/nodes/<id>/actions/<action>
            if len(parts) == 5 and parts[3] == "actions":
                result = db.trigger_action(parts[2], parts[4])
                if not result:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Node or action not found"})
                    return
                broadcast_event("telemetry", {"nodes": [result["node"]], "ts": result["timestamp"]})
                broadcast_event("action", {"node_id": parts[2], "action": parts[4], "ts": result["timestamp"]})
                self._send_json(HTTPStatus.OK, result)
                return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Endpoint not found"})

    def _handle_sse(self) -> None:
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.end_headers()

        q: queue.Queue[str] = queue.Queue(maxsize=32)
        with _subscribers_lock:
            _subscribers.add(q)

        try:
            # Send initial snapshot immediately
            init_payload = f"event: telemetry\ndata: {json.dumps({'nodes': db.list_nodes(), 'ts': db.utc_iso()})}\n\n"
            self.wfile.write(init_payload.encode("utf-8"))
            self.wfile.flush()

            while True:
                try:
                    msg = q.get(timeout=15.0)
                    self.wfile.write(msg.encode("utf-8"))
                    self.wfile.flush()
                except queue.Empty:
                    self.wfile.write(b": keepalive\n\n")
                    self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            with _subscribers_lock:
                _subscribers.discard(q)

    def _serve_static(self, req_path: str) -> None:
        rel = "index.html" if req_path in ("", "/") else req_path.lstrip("/")
        safe_path = os.path.normpath(os.path.join(PUBLIC_DIR, rel))
        if not safe_path.startswith(os.path.abspath(PUBLIC_DIR)) or not os.path.isfile(safe_path):
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})
            return

        mime, _ = mimetypes.guess_type(safe_path)
        with open(safe_path, "rb") as f:
            data = f.read()

        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", mime or "application/octet-stream")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def run_server() -> None:
    db.init_db()
    stop_event = threading.Event()
    sim_thread = threading.Thread(target=telemetry_simulator_loop, args=(stop_event,), daemon=True)
    sim_thread.start()

    server = ThreadingHTTPServer(("127.0.0.1", PORT), EcoSenseHandler)
    print(f"EcoSense Smart Waste IoT server running at http://127.0.0.1:{PORT}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop_event.set()
        server.server_close()


if __name__ == "__main__":
    run_server()
