"""The one-way sync.

A mapping table, not a naming convention. Matching mirrored tasks back to their
source by task name works until two properties on the same street get listed,
and then it silently merges two transactions. Every mirrored task is recorded
against the gid it came from, in a table that survives restarts.

The sync is one way by construction. There is no code path here that reads a
change out of the client project and writes it back, because the client project
is shared with people outside the company and anything they type in it is not
authoritative.
"""

from __future__ import annotations

import json
import os
import sqlite3
import time
from dataclasses import dataclass, field

from .redact import redact

SCHEMA = """
CREATE TABLE IF NOT EXISTS links (
    source_gid TEXT PRIMARY KEY,
    target_gid TEXT NOT NULL UNIQUE,
    content_hash TEXT NOT NULL,
    last_synced REAL NOT NULL,
    held INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    at REAL NOT NULL, created INTEGER, updated INTEGER,
    unchanged INTEGER, held INTEGER, removed INTEGER, mode TEXT
);
CREATE TABLE IF NOT EXISTS holds (
    source_gid TEXT NOT NULL, at REAL NOT NULL, reason TEXT NOT NULL
);
"""


@dataclass
class Plan:
    create: list[tuple[dict, object]] = field(default_factory=list)
    update: list[tuple[dict, object, str]] = field(default_factory=list)
    unchanged: list[str] = field(default_factory=list)
    held: list[tuple[str, list[str]]] = field(default_factory=list)
    remove: list[str] = field(default_factory=list)

    @property
    def writes(self) -> int:
        return len(self.create) + len(self.update) + len(self.remove)


class Links:
    def __init__(self, path: str = "data/scrim.db"):
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        self.db.commit()

    def get(self, source_gid: str) -> sqlite3.Row | None:
        return self.db.execute(
            "SELECT * FROM links WHERE source_gid=?", (source_gid,)
        ).fetchone()

    def all(self) -> list[sqlite3.Row]:
        return self.db.execute("SELECT * FROM links").fetchall()

    def put(self, source_gid: str, target_gid: str, content_hash: str, held: bool) -> None:
        self.db.execute(
            "INSERT INTO links (source_gid, target_gid, content_hash, last_synced, held)"
            " VALUES (?,?,?,?,?)"
            " ON CONFLICT(source_gid) DO UPDATE SET target_gid=excluded.target_gid,"
            " content_hash=excluded.content_hash, last_synced=excluded.last_synced,"
            " held=excluded.held",
            (source_gid, target_gid, content_hash, time.time(), 1 if held else 0),
        )
        self.db.commit()

    def drop(self, source_gid: str) -> None:
        self.db.execute("DELETE FROM links WHERE source_gid=?", (source_gid,))
        self.db.commit()

    def record_hold(self, source_gid: str, reasons: list[str]) -> None:
        self.db.executemany(
            "INSERT INTO holds (source_gid, at, reason) VALUES (?,?,?)",
            [(source_gid, time.time(), r) for r in reasons],
        )
        self.db.commit()

    def holds(self, limit: int = 50) -> list[sqlite3.Row]:
        return self.db.execute(
            "SELECT * FROM holds ORDER BY at DESC LIMIT ?", (limit,)
        ).fetchall()

    def record_run(self, mode: str, counts: dict) -> None:
        self.db.execute(
            "INSERT INTO runs (at, created, updated, unchanged, held, removed, mode)"
            " VALUES (?,?,?,?,?,?,?)",
            (time.time(), counts.get("created", 0), counts.get("updated", 0),
             counts.get("unchanged", 0), counts.get("held", 0),
             counts.get("removed", 0), mode),
        )
        self.db.commit()


def content_hash(r) -> str:
    """A hash of what the mirror should contain, not of the source task.

    Hashing the source would re-push a task every time somebody edits an
    internal-only field, which is most edits. Hashing the redacted output means
    the mirror is only written when something a client can actually see has
    changed.
    """
    import hashlib

    payload = json.dumps(
        {"name": r.name, "notes": r.notes, "completed": r.completed,
         "section": r.section, "fields": sorted(
             (f["gid"], str(f.get("enum_value", {}).get("name")
                            or f.get("number_value")
                            or f.get("text_value")
                            or f.get("date_value")))
             for f in r.custom_fields)},
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode()).hexdigest()[:16]


def differs(r, mirrored: dict) -> list[str]:
    """What the mirror actually holds, against what it should hold."""
    out: list[str] = []
    if (mirrored.get("name") or "") != r.name:
        out.append("name")
    if (mirrored.get("notes") or "") != r.notes:
        out.append("description")
    if bool(mirrored.get("completed")) != bool(r.completed):
        out.append("completed")

    def value(f: dict):
        if f.get("type") == "enum":
            return (f.get("enum_value") or {}).get("name")
        for key in ("number_value", "text_value", "date_value"):
            if key in f:
                return f[key]
        return None

    want = {f["gid"]: value(f) for f in r.custom_fields}
    have = {f["gid"]: value(f) for f in (mirrored.get("custom_fields") or [])}
    for gid, v in want.items():
        if have.get(gid) != v:
            out.append(next((f["name"] for f in r.custom_fields if f["gid"] == gid), gid))
    return out


def build_plan(client, policy: dict, links: Links, verify: bool = True) -> Plan:
    mirror = policy["mirror"]
    source_tasks = client.tasks(mirror["source_project"])
    target_fields = client.custom_fields(mirror["target_project"])

    # Read what the client project actually contains rather than trusting the
    # hash of what we last meant to write.
    #
    # The stored hash only records our own intention. It cannot see a client or
    # an agent editing the shared project directly, and they can: that is the
    # whole point of sharing it. It also cannot see a write that half failed.
    # Either way the mirror would sit wrong forever and every sweep would call
    # it unchanged. Verifying costs one extra page of reads per sync.
    mirrored_by_gid: dict[str, dict] = {}
    if verify:
        mirrored_by_gid = {t["gid"]: t for t in client.tasks(mirror["target_project"])}

    plan = Plan()
    seen: set[str] = set()

    for task in source_tasks:
        seen.add(task["gid"])
        r = redact(task, policy, target_fields)

        if r.blocked:
            # Held, not published with the risky bit stripped out. If the policy
            # cannot decide, a person should, and in the meantime the client
            # sees the previous version rather than a guess.
            plan.held.append((task["gid"], r.held))
            continue

        digest = content_hash(r)
        existing = links.get(task["gid"])
        if existing is None:
            plan.create.append((task, r))
        elif existing["content_hash"] != digest:
            plan.update.append((task, r, existing["target_gid"]))
        elif verify and existing["target_gid"] in mirrored_by_gid and differs(
                r, mirrored_by_gid[existing["target_gid"]]):
            # The source has not moved but the mirror has. Somebody edited the
            # shared project, or a write did not land.
            plan.update.append((task, r, existing["target_gid"]))
        elif verify and existing["target_gid"] not in mirrored_by_gid:
            plan.create.append((task, r))
        else:
            plan.unchanged.append(task["gid"])

    # A property removed from the internal project has to leave the client one
    # too, or clients keep seeing a listing that no longer exists.
    for link in links.all():
        if link["source_gid"] not in seen:
            plan.remove.append(link["source_gid"])

    return plan


def apply(client, policy: dict, links: Links, plan: Plan) -> dict:
    mirror = policy["mirror"]
    target = mirror["target_project"]
    counts = {"created": 0, "updated": 0, "unchanged": len(plan.unchanged),
              "held": len(plan.held), "removed": 0}

    for task, r in plan.create:
        created = client.create_task(target, _payload(r))
        links.put(task["gid"], created["gid"], content_hash(r), held=False)
        counts["created"] += 1

    for task, r, target_gid in plan.update:
        client.update_task(target_gid, _payload(r))
        links.put(task["gid"], target_gid, content_hash(r), held=False)
        counts["updated"] += 1

    for source_gid in plan.remove:
        link = links.get(source_gid)
        if link:
            client.delete_task(link["target_gid"])
            links.drop(source_gid)
            counts["removed"] += 1

    for source_gid, reasons in plan.held:
        links.record_hold(source_gid, reasons)

    links.record_run("apply", counts)
    return counts


def _payload(r) -> dict:
    return {"name": r.name, "notes": r.notes, "completed": r.completed,
            "section": r.section, "custom_fields": r.custom_fields}
