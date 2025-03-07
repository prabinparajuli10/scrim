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
