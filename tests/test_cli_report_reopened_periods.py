"""Periods that were closed and then opened again."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tarekeep.cli.main import entrypoint

AT = "2026-12-27T09:00:00+00:00"
SIGNER = "Nadia Fouad"
AUDITOR = "Omar Said"


def run(db: Path, *args: str) -> int:
    return entrypoint(["--db", str(db), "--at", AT, "--actor", SIGNER, *args])


def audit_as(db: Path, *args: str) -> int:
    return entrypoint(["--db", str(db), "--at", AT, "--actor", AUDITOR, *args])


@pytest.fixture
def depot(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Path:
    """One period left closed, one reopened for a late docket."""
    db = tmp_path / "ledger.sqlite"
    assert entrypoint(["--db", str(db), "actors", "add", SIGNER, "--role", "supervisor"]) == 0
    assert run(db, "actors", "add", AUDITOR, "--role", "supervisor") == 0
    assert run(db, "periods", "close", "--from", "2026-10-01", "--to", "2026-10-31") == 0
    assert run(db, "periods", "close", "--from", "2026-11-01", "--to", "2026-11-30") == 0
    capsys.readouterr()
    assert run(db, "--json", "periods", "list") == 0
    closed = json.loads(capsys.readouterr().out)["periods"]
    november = next(item for item in closed if item["period_start"] == "2026-11-01")["id"]
    assert (
        audit_as(db, "periods", "reopen", november, "--reason", "late docket from the depot") == 0
    )
    capsys.readouterr()
    return db


def test_the_lifted_close_is_the_one_read(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "--json", "reports", "reopened-periods") == 0
    reading = json.loads(capsys.readouterr().out)
    assert reading["count"] == 1
    period = reading["periods"][0]
    assert period["start"] == "2026-11-01"
    assert period["end"] == "2026-11-30"
    assert period["reopened_by"] == AUDITOR
    assert period["reason"] == "late docket from the depot"


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "reopens.csv"
    assert run(depot, "--json", "reports", "reopened-periods", "--out", str(target)) == 0
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 2
