"""The gate log: what each gate answered, written down between calls.

The gates can be run over several calls - the test gate alone is a minute - so what they
answered is written into .git and the tagging step reads it back. The log is the only
thing a tag trusts, so it is fingerprinted against the commit it describes.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

# The gates can be run over several calls - the test gate alone is a minute - so what
# they answered is written down and the tagging step reads it back. The log lives
# inside .git, which is not part of the tree a release describes.
GATE_LOG_NAME = "tarekeep-gates.json"
GATE_FRESHNESS = timedelta(minutes=30)


def gate_log_path(root: Path) -> Path:
    return root / ".git" / GATE_LOG_NAME


def fingerprint(body: dict[str, object]) -> str:
    """A hash over the recorded facts, so a log edited by hand does not read as green."""
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode("utf-8")).hexdigest()


def write_gate_log(root: Path, *, head: str, results: Sequence[GateResult], now: datetime) -> Path:
    """Record what the gates answered for this commit."""
    body: dict[str, object] = {
        "head": head,
        "recorded_at": now.isoformat(),
        "gates": [
            {"name": result.name, "command": list(result.command), "code": result.code}
            for result in results
        ],
    }
    body["hash"] = fingerprint(body)
    path = gate_log_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(body, indent=2) + "\n", encoding="utf-8")
    return path


def read_gate_log(root: Path) -> dict[str, object] | None:
    path = gate_log_path(root)
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise Refused(f"the gate log is not readable JSON: {exc}") from exc


def require_recorded_gates(
    log: dict[str, object] | None,
    *,
    head: str,
    gates: Sequence[object],
    now: datetime,
) -> None:
    """A tag may only use gates that ran on this commit, just now, and all of them."""
    if log is None:
        raise Refused("no gate log: run the gates before tagging")
    body = dict(log)
    recorded = str(body.pop("hash", ""))
    if fingerprint(body) != recorded:
        raise Refused("the gate log does not match its own hash")
    if str(log.get("head", "")) != head:
        raise Refused(
            f"the gate log was written for {str(log.get('head', ''))[:12]}, "
            f"not the commit being tagged ({head[:12]})"
        )
    try:
        written = datetime.fromisoformat(str(log["recorded_at"]))
    except (KeyError, ValueError) as exc:
        raise Refused("the gate log has no readable timestamp") from exc
    age = now - written
    if age > GATE_FRESHNESS:
        raise Refused(
            f"the gate log is {int(age.total_seconds() // 60)} minutes old; run the gates again"
        )
    entries = {str(entry["name"]): entry for entry in log["gates"]}  # type: ignore[index,union-attr]
    missing = [gate.name for gate in gates if gate.name not in entries]
    if missing:
        raise Refused(f"gates that never ran for this commit: {', '.join(missing)}")
    red = [name for name, entry in entries.items() if int(entry["code"]) != 0]  # type: ignore[index]
    if red:
        raise Refused(f"gates that are red in the log: {', '.join(sorted(red))}")


class Refused(Exception):
    """A release check failed, so no tag was made."""


@dataclass(frozen=True)
class GateResult:
    """One gate, its command, and what it answered."""

    name: str
    command: tuple[str, ...]
    code: int
