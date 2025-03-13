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


