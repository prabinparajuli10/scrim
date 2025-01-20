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


