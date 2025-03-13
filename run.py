#!/usr/bin/env python3
"""Scrim, the redacting mirror.

    python run.py plan                 what would cross, without writing
    python run.py explain task_1000    one task, field by field
    python run.py sync                 write the mirror
    python run.py sync                 again, to show nothing is rewritten
    python run.py holds                tasks held back, and why
    python run.py reset

One way only. Nothing in here reads the client project and writes back to the
internal one.
"""

from __future__ import annotations

import argparse
import os
import sys
import tomllib

from scrim import asana, mirror
from scrim.redact import redact

POLICY = os.environ.get("SCRIM_POLICY", "policy.toml")
DB = os.environ.get("SCRIM_DB", "data/scrim.db")
PORT = int(os.environ.get("SCRIM_PORT", "8800"))
BASE = os.environ.get("SCRIM_ASANA", f"http://127.0.0.1:{PORT}")
LIVE = "SCRIM_ASANA" in os.environ

BOLD, DIM, RESET = "\033[1m", "\033[2m", "\033[0m"
RED, AMBER, GREEN = "\033[31m", "\033[33m", "\033[32m"


def load_policy() -> dict:
    with open(POLICY, "rb") as fh:
        return tomllib.load(fh)


def connect(verbose: bool = False):
    server = None if LIVE else asana.start(PORT)
    token = os.environ.get("SCRIM_TOKEN", asana.TOKEN)
    return asana.Client(BASE, token, verbose), server


def cmd_plan(args) -> int:
    policy = load_policy()
    client, server = connect(args.verbose)
    links = mirror.Links(DB)
    try:
        plan = mirror.build_plan(client, policy, links)
    finally:
        if server:
            server.shutdown()

    print(f"\n{BOLD}plan{RESET}\n")
    for task, r in plan.create:
        print(f"  {GREEN}+{RESET} {task['name']}")
        print(f"      {DIM}{len(r.custom_fields)} field(s), "
              f"{len(r.dropped)} thing(s) left behind{RESET}")
    for task, _r, _gid in plan.update:
        print(f"  {AMBER}~{RESET} {task['name']}")
    for gid in plan.remove:
        print(f"  {RED}-{RESET} {gid} no longer in the internal project")
    for gid, reasons in plan.held:
        print(f"  {RED}!{RESET} {gid} held: {reasons[0]}")

    print(f"\n  {len(plan.create)} to create, {len(plan.update)} to update, "
          f"{len(plan.unchanged)} unchanged, {len(plan.held)} held, "
          f"{len(plan.remove)} to remove")
    if plan.writes:
        print(f"\n  nothing written. `python run.py sync` to apply.")
    return 0


def cmd_explain(args) -> int:
    """One task, showing exactly what crosses and what does not.

    This is the command to run in front of the client. The question they are
    really asking is "can you promise my sellers' numbers stay private", and
    the answer is more convincing as a list than as a paragraph.
    """
    policy = load_policy()
    client, server = connect()
    try:
        source = client.tasks(policy["mirror"]["source_project"])
        target_fields = client.custom_fields(policy["mirror"]["target_project"])
    finally:
        if server:
            server.shutdown()

    task = next((t for t in source if t["gid"] == args.gid), None)
    if task is None:
        print(f"no task {args.gid}")
        return 1

    r = redact(task, policy, target_fields)

    print(f"\n{BOLD}{task['name']}{RESET}  {DIM}{task['gid']}{RESET}")
    print(f"\n{GREEN}crosses into the client project{RESET}")
    print(f"  {'name':<18}{r.name}")
    print(f"  {'section':<18}{r.section}")
    print(f"  {'completed':<18}{r.completed}")
    for f in r.custom_fields:
        value = (f.get("enum_value", {}).get("name") if f["type"] == "enum"
                 else f.get("number_value") or f.get("text_value") or f.get("date_value"))
        print(f"  {f['name']:<18}{value}")
    print(f"\n  description:")
    for line in (r.notes or "(withheld)").splitlines():
        print(f"    {line}")

    print(f"\n{RED}stays internal{RESET}")
    for d in r.dropped:
        print(f"  {d}")
    if r.held:
        print(f"\n{AMBER}held, needs a person{RESET}")
        for h in r.held:
            print(f"  {h}")
    return 0


def cmd_sync(args) -> int:
    policy = load_policy()
    client, server = connect(args.verbose)
    links = mirror.Links(DB)
    try:
        plan = mirror.build_plan(client, policy, links)
        counts = mirror.apply(client, policy, links, plan)
    finally:
        if server:
            server.shutdown()

    print(f"\n{BOLD}sync{RESET}\n")
    for k in ("created", "updated", "unchanged", "held", "removed"):
        print(f"  {k:<12}{counts[k]:>4}")
    print(f"\n  {DIM}{client.requests} request(s), {client.retries} retried{RESET}")

    if counts["held"]:
        print(f"\n  {AMBER}{counts['held']} task(s) held back. "
              f"`python run.py holds` to see why.{RESET}")
    return 0


def cmd_holds(_args) -> int:
    links = mirror.Links(DB)
    rows = links.holds()
    if not rows:
        print("\nnothing held")
        return 0
    print(f"\n{BOLD}held back{RESET}\n")
    seen = set()
    for row in rows:
        key = (row["source_gid"], row["reason"])
        if key in seen:
            continue
        seen.add(key)
        print(f"  {row['source_gid']:<14}{row['reason']}")
    print(f"\n  {DIM}A held task keeps its previous version in the client project.")
    print(f"  Nothing is published with the risky part stripped out and hoped for.{RESET}")
    return 0


def cmd_reset(_args) -> int:
    asana.reset()
    n = 0
    for path in (DB, DB + "-wal", DB + "-shm"):
        if os.path.exists(path):
            os.remove(path)
            n += 1
    print(f"reset, removed {n} file(s)")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="run.py", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    pl = sub.add_parser("plan", help="dry run")
    pl.add_argument("-v", "--verbose", action="store_true")
    pl.set_defaults(func=cmd_plan)

    ex = sub.add_parser("explain", help="one task, field by field")
    ex.add_argument("gid")
    ex.set_defaults(func=cmd_explain)

    sy = sub.add_parser("sync", help="write the mirror")
    sy.add_argument("-v", "--verbose", action="store_true")
    sy.set_defaults(func=cmd_sync)

    sub.add_parser("holds", help="what was held back").set_defaults(func=cmd_holds)
    sub.add_parser("reset", help="start over").set_defaults(func=cmd_reset)

    args = p.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
