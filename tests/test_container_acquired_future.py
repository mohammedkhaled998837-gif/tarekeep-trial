"""A container cannot be acquired on a day that has not happened.

The acquisition date is the day the stock arrived, and it decides the age every later report
measures from. A container registered as acquired next spring sits in the pool now with a date that
says it is not here yet, and the ageing reports read it as new stock for months.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tarekeep.cli.main import entrypoint

AT = "2026-12-27T09:00:00+00:00"
SIGNER = "Nadia Fouad"


def run(db: Path, *args: str) -> int:
    return entrypoint(["--db", str(db), "--at", AT, "--actor", SIGNER, *args])


@pytest.fixture
def depot(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Path:
    db = tmp_path / "ledger.sqlite"
    assert entrypoint(["--db", str(db), "actors", "add", SIGNER, "--role", "supervisor"]) == 0
    assert (
        run(
            db,
            "types",
            "add",
            "KEG",
            "Beer keg",
            "--tracking",
            "serial",
            "--deposit",
            "30.00",
            "--from",
            "2026-01-01",
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_a_future_acquisition_is_refused(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run(depot, "containers", "register", "KEG-1", "--type", "KEG", "--acquired", "2027-05-01")
        != 0
    )
    assert "has not happened" in capsys.readouterr().err


def test_a_past_acquisition_is_kept(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run(depot, "containers", "register", "KEG-2", "--type", "KEG", "--acquired", "2026-06-01")
        == 0
    )
    assert "KEG-2" in capsys.readouterr().out
