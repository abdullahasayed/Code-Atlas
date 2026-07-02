"""Orbit HTTP server: wires the router, storage, auth, and models together.

Architecture in one breath: `main()` loads config and hands a JsonStore to
`build_router()`, which registers closure handlers for each endpoint; the
`OrbitHandler` class adapts Python's stdlib HTTP server to that router,
translating exceptions from the model layer into proper status codes.
"""
from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from shared.config import Config, load_config

from .auth import AuthError, TokenAuth
from .models import InvalidTransition, Task, ValidationError
from .router import Router
from .storage import JsonStore, StorageError


def build_router(store: JsonStore) -> Router:
    """Register every API endpoint against a shared JsonStore."""
    router = Router()

    def list_tasks(params, query, body):
        status = (query.get("status") or [None])[0]
        project = (query.get("project") or [None])[0]
        return 200, [t.to_dict() for t in store.list_tasks(status, project)]

    def create_task(params, query, body):
        task = Task.from_dict(body)
        store.upsert_task(task)
        return 201, task.to_dict()

    def get_task(params, query, body):
        task = store.get_task(params["id"])
        if task is None:
            return 404, {"error": f"no task {params['id']}"}
        return 200, task.to_dict()

    def update_status(params, query, body):
        task = store.get_task(params["id"])
        if task is None:
            return 404, {"error": f"no task {params['id']}"}
        task.transition(body.get("status", ""))
        store.upsert_task(task)
        return 200, task.to_dict()

    def delete_task(params, query, body):
        if not store.delete_task(params["id"]):
            return 404, {"error": f"no task {params['id']}"}
        return 200, {"deleted": params["id"]}

    def list_projects(params, query, body):
        return 200, [p.to_dict() for p in store.list_projects()]

    def board_stats(params, query, body):
        return 200, store.stats()

    router.add("GET", "/api/tasks", list_tasks)
    router.add("POST", "/api/tasks", create_task)
    router.add("GET", "/api/tasks/{id}", get_task)
    router.add("POST", "/api/tasks/{id}/status", update_status)
    router.add("DELETE", "/api/tasks/{id}", delete_task)
    router.add("GET", "/api/projects", list_projects)
    router.add("GET", "/api/stats", board_stats)
    return router


class OrbitHandler(BaseHTTPRequestHandler):
    """Adapts stdlib HTTP requests to Router dispatch.

    Class attributes `router`, `auth`, and `config` are attached by
    `serve()` before the server starts.
    """

    router: Router
    auth: TokenAuth
    config: Config

    # ---------------------------------------------------------- plumbing
    def _send_json(self, status: int, payload) -> None:
        data = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(data)

    def _read_body(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length == 0:
            return {}
        try:
            return json.loads(self.rfile.read(length))
        except json.JSONDecodeError:
            raise ValidationError("request body is not valid JSON")

    def _check_auth(self) -> None:
        if self.config.auth_disabled:
            return
        header = self.headers.get("Authorization") or ""
        if not header.startswith("Bearer "):
            raise AuthError("missing bearer token")
        self.auth.verify(header.removeprefix("Bearer "))

    # ---------------------------------------------------------- dispatch
    def _handle(self, method: str) -> None:
        url = urlparse(self.path)
        handler, params = self.router.dispatch(method, url.path)
        if handler is None:
            allowed = self.router.allowed_methods(url.path)
            if allowed:
                self._send_json(405, {"error": "method not allowed",
                                      "allowed": allowed})
            else:
                self._send_json(404, {"error": f"no route for {url.path}"})
            return
        try:
            self._check_auth()
            status, payload = handler(params, parse_qs(url.query),
                                      self._read_body())
            self._send_json(status, payload)
        except AuthError as e:
            self._send_json(401, {"error": str(e)})
        except InvalidTransition as e:
            self._send_json(409, {"error": str(e)})
        except ValidationError as e:
            self._send_json(400, {"error": str(e)})
        except StorageError as e:
            self._send_json(500, {"error": str(e)})

    def do_GET(self):     # noqa: N802  (stdlib naming)
        self._handle("GET")

    def do_POST(self):    # noqa: N802
        self._handle("POST")

    def do_DELETE(self):  # noqa: N802
        self._handle("DELETE")

    def log_message(self, fmt, *args):
        pass   # keep the sample quiet; real apps would log properly


def serve(config: Config | None = None) -> None:
    """Build everything and block serving requests until interrupted."""
    cfg = config or load_config()
    store = JsonStore(cfg.data_file)
    OrbitHandler.router = build_router(store)
    OrbitHandler.auth = TokenAuth(cfg.auth_secret)
    OrbitHandler.config = cfg
    server = ThreadingHTTPServer((cfg.host, cfg.port), OrbitHandler)
    print(f"Orbit serving on http://{cfg.host}:{cfg.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.shutdown()


if __name__ == "__main__":
    serve()
