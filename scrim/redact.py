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


def split_description(notes: str, policy: dict) -> tuple[str, list[str]]:
    """Everything above the marker is public. Everything below it is not."""
    conf = policy["description"]
    marker = conf["marker"]
    reasons: list[str] = []

    if marker in notes:
        public = notes.split(marker, 1)[0].strip()
    elif conf.get("strict", True):
        # No marker. Under strict mode this is not "all public", it is
        # "nobody has reviewed this", and those are different.
        reasons.append("description has no internal marker and strict mode is on")
        return conf.get("fallback_notice", ""), reasons
    else:
        public = notes.strip()

    for pattern in conf.get("forbidden_patterns", []):
        if re.search(pattern, public):
            reasons.append(f"public part of the description matches {pattern!r}")
            return conf.get("fallback_notice", ""), reasons

    return public, reasons


def map_custom_fields(
    task: dict, policy: dict, target_fields: list[dict]
) -> tuple[list[dict], list[str], list[str]]:
    """Map the allowed fields onto the target project's own field ids."""
    allowed = {f["source_gid"]: f for f in policy.get("field", [])}
    by_target = {f["gid"]: f for f in target_fields}

    out: list[dict] = []
    dropped: list[str] = []
    held: list[str] = []

    for cf in task.get("custom_fields", []):
        rule = allowed.get(cf["gid"])
        if rule is None:
            dropped.append(f"custom field {cf.get('name', cf['gid'])} is not on the allowlist")
            continue

        target = by_target.get(rule["target_gid"])
        if target is None:
            held.append(
                f"{rule['name']} is allowed but {rule['target_gid']} does not exist "
                "in the client project"
            )
            continue

        if rule["type"] == "enum":
            source_option = (cf.get("enum_value") or {}).get("name")
            if source_option is None:
                continue
            # Match on the option's name, never its id. The same option is a
            # different object in each project and copying the id is how a
            # property ends up marked Settled when it is Withdrawn.
            match = next(
                (o for o in target.get("enum_options", []) if o["name"] == source_option),
                None,
            )
            if match is None:
                held.append(
                    f"{rule['name']} value {source_option!r} has no matching option "
                    "in the client project"
                )
                continue
            out.append({"gid": target["gid"], "name": rule["name"], "type": "enum",
                        "enum_value": {"gid": match["gid"], "name": match["name"]}})

        elif rule["type"] == "number":
            out.append({"gid": target["gid"], "name": rule["name"], "type": "number",
                        "number_value": cf.get("number_value")})
        elif rule["type"] == "date":
            out.append({"gid": target["gid"], "name": rule["name"], "type": "date",
                        "date_value": cf.get("date_value")})
        else:
            out.append({"gid": target["gid"], "name": rule["name"], "type": "text",
                        "text_value": cf.get("text_value")})

    return out, dropped, held


def redact(task: dict, policy: dict, target_fields: list[dict]) -> Redaction:
    mirror = policy["mirror"]
    notes, note_reasons = split_description(task.get("notes", ""), policy)
    fields, dropped, held = map_custom_fields(task, policy, target_fields)

    # Structure that is switched off in the policy. Recorded rather than
    # silently skipped, so `explain` can show what was left behind.
    for key, label, count in (
        ("copy_subtasks", "subtasks", len(task.get("subtasks", []))),
        ("copy_comments", "comments", sum(
            1 for s in task.get("stories", []) if s.get("type") == "comment")),
        ("copy_activity", "activity entries", sum(
            1 for s in task.get("stories", []) if s.get("type") != "comment")),
        ("copy_attachments", "attachments", len(task.get("attachments", []))),
    ):
        if not mirror.get(key, False) and count:
            dropped.append(f"{count} {label}")

    return Redaction(
        name=task["name"] if mirror.get("copy_task_name", True) else "Property update",
        notes=notes,
        completed=task.get("completed", False) if mirror.get("copy_completed_flag") else False,
        section=task.get("section") if mirror.get("copy_sections") else None,
        custom_fields=fields,
        dropped=dropped,
        held=held + note_reasons,
    )
