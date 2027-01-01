"""The documented commands actually run.

A README that shows a command nobody can execute is a lie waiting to be found.
This test takes every ``tarekeep`` line out of the fenced blocks in README.md,
points them at a fresh database, and requires each one to succeed in the order
the README lists them.
"""

from __future__ import annotations

import shlex
from pathlib import Path

import pytest

from tarekeep.cli.main import entrypoint
from tarekeep.clock import FixedClock, from_timestamp
from tarekeep.store import Database

PROJECT_ROOT = Path(__file__).resolve().parent.parent
AT = "2026-12-27T09:00:00+00:00"


def documented_commands() -> list[list[str]]:
    """Every tarekeep invocation in the README's fenced code blocks."""
    text = (PROJECT_ROOT / "README.md").read_text(encoding="utf-8")
    commands: list[list[str]] = []
    in_block = False
    joined = ""
    for raw in text.splitlines():
        line = raw.rstrip()
        if line.startswith("```"):
            in_block = not in_block
            continue
        if not in_block:
            continue
        if line.endswith("\\"):
            joined += line[:-1] + " "
            continue
        candidate = (joined + line).strip()
        joined = ""
        if not candidate.startswith("tarekeep "):
            continue
        commands.append(shlex.split(candidate))
    return commands


def test_readme_has_runnable_commands() -> None:
    commands = documented_commands()
    assert len(commands) >= 5
    assert all(part[0] == "tarekeep" for part in commands)


def with_fresh_ledger(command: list[str], ledger: Path) -> list[str]:
    """Point a documented command at the test's database, keeping its flags."""
    arguments: list[str] = []
    for part in command[1:]:
        if part == "pool.sqlite":
            arguments.append(str(ledger))
        else:
            arguments.append(part)
    return ["--at", AT, *arguments]


def test_every_documented_command_succeeds(tmp_path: Path) -> None:
    ledger = tmp_path / "pool.sqlite"
    for command in documented_commands():
        status = entrypoint(with_fresh_ledger(command, ledger))
        assert status == 0, f"documented command failed: {' '.join(command)}"


def test_the_documented_ledger_is_created_and_holds_the_example(tmp_path: Path) -> None:
    ledger = tmp_path / "pool.sqlite"
    for command in documented_commands():
        entrypoint(with_fresh_ledger(command, ledger))
    assert ledger.exists()
    database = Database.open(ledger, FixedClock(from_timestamp(AT)))
    try:
        assert database.connection.execute("SELECT count(*) FROM movements").fetchone()[0] == 5
        payment = database.connection.execute(
            "SELECT amount_cents FROM settlements WHERE payout_run_id IS NOT NULL"
        ).fetchone()
        assert payment[0] == 18000
    finally:
        database.close()


@pytest.mark.parametrize("expected", ["KEG50", "ACME"])
def test_readme_mentions_the_example_records(expected: str) -> None:
    text = (PROJECT_ROOT / "README.md").read_text(encoding="utf-8")
    assert expected in text
