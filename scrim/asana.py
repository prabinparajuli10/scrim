"""A local stand-in for the Asana API, and the client that talks to it.

The stub reproduces the behaviours that shape a real integration:

  Pagination is cursor based (`offset`), not page numbers, and the cursor is
  opaque. Code that assumes it can jump to page 3 does not work against Asana.

  Fields are opt-in. Ask for a task and you get a gid and a name; everything
  else needs `opt_fields`, and forgetting it is why a sync silently writes empty
  descriptions.

  Rate limiting is per minute with a `Retry-After` header, and the limit differs
  between free and paid workspaces.

  Custom field enum options have different gids in different projects, which is
  the single most common way an Asana mirror corrupts data.
"""

from __future__ import annotations

import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .workspace import build

TOKEN = "demo-pat"
PAGE = 5
STATE_PATH = os.environ.get("ASANA_STUB_STATE", "data/asana_state.json")

# Asana allows 150 requests a minute on free plans, 1500 on paid. Compressed
# here to the same rate over a shorter window so the behaviour is visible in a
# demo that finishes quickly.
RATE_WINDOW = 10.0
RATE_LIMIT = 25


class _State:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.ws = self._load()
        self.calls: list[float] = []
        self.next_gid = 5000

    def _load(self) -> dict:
        if os.path.exists(STATE_PATH):
            try:
                with open(STATE_PATH, encoding="utf-8") as fh:
                    return json.load(fh)
            except (OSError, ValueError):
                pass
        return build()

    def save(self) -> None:
        os.makedirs(os.path.dirname(STATE_PATH) or ".", exist_ok=True)
        with open(STATE_PATH, "w", encoding="utf-8") as fh:
            json.dump(self.ws, fh, indent=2)


STATE = _State()


def project(gid: str) -> dict | None:
    for p in STATE.ws.values():
        if p["gid"] == gid:
            return p
    return None


class Handler(BaseHTTPRequestHandler):
    def _json(self, code: int, payload: dict, headers: dict | None = None) -> None:
        body = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _authorised(self) -> bool:
        return self.headers.get("Authorization") == f"Bearer {TOKEN}"

    def _throttled(self) -> bool:
        now = time.time()
        with STATE.lock:
            STATE.calls = [t for t in STATE.calls if now - t < RATE_WINDOW]
            STATE.calls.append(now)
            over = len(STATE.calls) > RATE_LIMIT
        if over:
            self._json(429, {"errors": [{"message": "Too Many Requests"}]},
                       {"Retry-After": "2"})
            return True
        return False

    def _body(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}").get("data", {})

    def log_message(self, *_a) -> None:
        pass

    def do_GET(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        query = urllib.parse.parse_qs(parsed.query)
        if not self._authorised():
            self._json(401, {"errors": [{"message": "Not Authorized"}]})
            return
        if self._throttled():
            return

        parts = parsed.path.strip("/").split("/")

        # /api/1.0/projects/{gid}/tasks
        if len(parts) == 5 and parts[2] == "projects" and parts[4] == "tasks":
            p = project(parts[3])
            if p is None:
                self._json(404, {"errors": [{"message": "project not found"}]})
                return
            fields = set((query.get("opt_fields") or [""])[0].split(","))
            offset = int((query.get("offset") or ["0"])[0])
            limit = int((query.get("limit") or [str(PAGE)])[0])

            rows = p["tasks"][offset:offset + limit]
            # Opt-in fields. Without opt_fields you get the bare minimum, which
            # is exactly what Asana does and exactly what catches people out.
            out = [_project_task(t, fields) for t in rows]
            nxt = offset + limit
            self._json(200, {
                "data": out,
                "next_page": ({"offset": str(nxt), "path": parsed.path}
                              if nxt < len(p["tasks"]) else None),
            })
            return

        # /api/1.0/projects/{gid}
        if len(parts) == 4 and parts[2] == "projects":
            p = project(parts[3])
            self._json(200 if p else 404, {"data": p} if p else
                       {"errors": [{"message": "project not found"}]})
            return

        self._json(404, {"errors": [{"message": "no such endpoint"}]})

    def do_POST(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        if not self._authorised():
            self._json(401, {"errors": [{"message": "Not Authorized"}]})
            return
        if self._throttled():
            return

        parts = parsed.path.strip("/").split("/")
        data = self._body()

        if len(parts) == 3 and parts[2] == "tasks":
            target = project(data.get("projects", [None])[0])
            if target is None:
                self._json(400, {"errors": [{"message": "unknown project"}]})
                return
            with STATE.lock:
                STATE.next_gid += 1
                gid = f"mir_{STATE.next_gid}"
                task = {"gid": gid, **{k: v for k, v in data.items() if k != "projects"}}
                target["tasks"].append(task)
                STATE.save()
            self._json(201, {"data": task})
            return

        self._json(404, {"errors": [{"message": "no such endpoint"}]})

    def do_PUT(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        if not self._authorised():
            self._json(401, {"errors": [{"message": "Not Authorized"}]})
            return
        if self._throttled():
            return
        parts = parsed.path.strip("/").split("/")
        data = self._body()
        if len(parts) == 4 and parts[2] == "tasks":
            with STATE.lock:
                for p in STATE.ws.values():
                    for t in p["tasks"]:
                        if t["gid"] == parts[3]:
                            t.update(data)
                            STATE.save()
                            self._json(200, {"data": t})
                            return
            self._json(404, {"errors": [{"message": "task not found"}]})
            return
        self._json(404, {"errors": [{"message": "no such endpoint"}]})

    def do_DELETE(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        if not self._authorised():
            self._json(401, {"errors": [{"message": "Not Authorized"}]})
            return
        parts = parsed.path.strip("/").split("/")
        if len(parts) == 4 and parts[2] == "tasks":
            with STATE.lock:
                for p in STATE.ws.values():
                    before = len(p["tasks"])
                    p["tasks"] = [t for t in p["tasks"] if t["gid"] != parts[3]]
                    if len(p["tasks"]) != before:
                        STATE.save()
                        self._json(200, {"data": {}})
                        return
            self._json(404, {"errors": [{"message": "task not found"}]})
            return
        self._json(404, {"errors": [{"message": "no such endpoint"}]})


def _project_task(task: dict, fields: set[str]) -> dict:
    out = {"gid": task["gid"], "name": task["name"]}
    for f in fields:
        f = f.strip()
        if f and f in task:
            out[f] = task[f]
    return out


def start(port: int = 8800) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def reset() -> None:
    if os.path.exists(STATE_PATH):
        os.remove(STATE_PATH)
    global STATE
    STATE = _State()


# ---------------------------------------------------------------------------


class AsanaError(Exception):
    def __init__(self, status: int, body: str):
        super().__init__(f"asana returned {status}: {body[:200]}")
        self.status = status


class Client:
    """Follows `next_page.offset` rather than counting pages, and always asks
    for the fields it needs. Both are the difference between a sync that works
    on twelve tasks and one that works on twelve hundred."""

    OPT_FIELDS = ("name,notes,completed,custom_fields,subtasks,stories,"
                  "attachments,section")

    def __init__(self, base_url: str = "http://127.0.0.1:8800",
                 token: str = TOKEN, verbose: bool = False):
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.verbose = verbose
        self.requests = 0
        self.retries = 0

    def _call(self, method: str, path: str, payload: dict | None = None) -> dict:
        delay = 0.5
        for attempt in range(5):
            req = urllib.request.Request(
                self.base_url + path,
                data=json.dumps({"data": payload}).encode() if payload is not None else None,
                method=method,
            )
            req.add_header("Authorization", f"Bearer {self.token}")
            req.add_header("Content-Type", "application/json")
            self.requests += 1
            try:
                with urllib.request.urlopen(req, timeout=15) as resp:
                    return json.loads(resp.read().decode() or "{}")
            except urllib.error.HTTPError as exc:
                body = exc.read().decode()
                if exc.code == 429 and attempt < 4:
                    wait = float(exc.headers.get("Retry-After") or delay)
                    self.retries += 1
                    if self.verbose:
                        print(f"    429, waiting {wait:.1f}s")
                    time.sleep(wait)
                    delay *= 2
                    continue
                raise AsanaError(exc.code, body) from exc
            except (urllib.error.URLError, ConnectionError, TimeoutError) as exc:
                if attempt < 4:
                    self.retries += 1
                    time.sleep(delay)
                    delay *= 2
                    continue
                raise AsanaError(599, str(exc)) from exc
        raise AsanaError(599, "retries exhausted")

    def tasks(self, project_gid: str) -> list[dict]:
        out: list[dict] = []
        path = f"/api/1.0/projects/{project_gid}/tasks?opt_fields={self.OPT_FIELDS}"
        while True:
            payload = self._call("GET", path)
            out.extend(payload.get("data", []))
            nxt = payload.get("next_page")
            if not nxt:
                return out
            path = (f"/api/1.0/projects/{project_gid}/tasks"
                    f"?opt_fields={self.OPT_FIELDS}&offset={nxt['offset']}")

    def custom_fields(self, project_gid: str) -> list[dict]:
        payload = self._call("GET", f"/api/1.0/projects/{project_gid}")
        return payload.get("data", {}).get("custom_field_settings", [])

    def create_task(self, project_gid: str, payload: dict) -> dict:
        return self._call("POST", "/api/1.0/tasks",
                          {**payload, "projects": [project_gid]})["data"]

    def update_task(self, task_gid: str, payload: dict) -> dict:
        return self._call("PUT", f"/api/1.0/tasks/{task_gid}", payload)["data"]

    def delete_task(self, task_gid: str) -> None:
        self._call("DELETE", f"/api/1.0/tasks/{task_gid}")
