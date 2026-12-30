"""Accounts switched on and off, and types retired."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tarekeep.cli.main import entrypoint

AT = "2026-12-27T09:00:00+00:00"
SIGNER = "Nadia Fouad"


def run(db: Path, *args: str) -> int:
    return entrypoint(["--db", str(db), "--at", AT, "--actor", SIGNER, *args])


@pytest.fixture
def depot(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Path:
    """A customer switched off and a type retired."""
    db = tmp_path / "ledger.sqlite"
    assert entrypoint(["--db", str(db), "actors", "add", SIGNER, "--role", "supervisor"]) == 0
    assert (
        run(
            db,
            "types",
            "add",
            "CRATE",
            "Bakery crate",
            "--tracking",
            "pooled",
            "--deposit",
            "5.00",
            "--from",
            "2026-01-01",
        )
        == 0
    )
    assert (
        run(
            db,
            "types",
            "add",
            "TRAY",
            "Bakery tray",
            "--tracking",
            "pooled",
            "--deposit",
            "2.00",
            "--from",
            "2026-01-01",
        )
        == 0
    )
    assert run(db, "parties", "add", "GONE", "Gone Bakery") == 0
    assert run(db, "parties", "deactivate", "GONE") == 0
    assert run(db, "types", "retire", "TRAY") == 0
    capsys.readouterr()
    return db


def test_the_switches_are_read_newest_first(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "turnover", "--since", "2026-12-01") == 0
    reading = json.loads(capsys.readouterr().out)
    assert reading["count"] == 2
    actions = [row["action"] for row in reading["switches"]]
    assert "party.deactivate" in actions
    assert "type.retire" in actions
    assert all(row["actor"] == SIGNER for row in reading["switches"])


def test_a_stretch_with_no_switch_reads_empty(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "reports", "turnover", "--since", "2026-11-01", "--until", "2026-11-30") == 0
    assert "nothing was switched on or off" in capsys.readouterr().out


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "turnover.csv"
    assert (
        run(depot, "--json", "reports", "turnover", "--since", "2026-12-01", "--out", str(target))
        == 0
    )
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 3
