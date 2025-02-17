"""Turning an internal task into the version a client may see.

Every function here is pure: task in, redacted task out, plus the reasons. That
matters because it makes the interesting question testable without an Asana
workspace. "Would this task leak anything" is answered by calling a function,
not by running a sync and looking.

The general rule throughout: when the policy is unclear about something, hold it
back. A field nobody has decided about is not evidence that publishing it is
safe.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass
class Redaction:
    """What crossed, what did not, and why."""

    name: str
    notes: str
    completed: bool
    section: str | None
    custom_fields: list[dict] = field(default_factory=list)
    dropped: list[str] = field(default_factory=list)
    held: list[str] = field(default_factory=list)

    @property
    def blocked(self) -> bool:
        """True when something was withheld that the policy expected to publish."""
        return bool(self.held)


