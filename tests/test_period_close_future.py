"""A period that has not started cannot be closed.

Closing a month freezes it: nothing more may be posted into it. Closing one that starts in the
future therefore freezes days that have not happened yet, and every movement dated in that month is
refused when it arrives.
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
    capsys.readouterr()
    return db


def test_a_period_that_has_not_started_is_refused(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "periods", "close", "--from", "2027-01-01", "--to", "2027-01-31") != 0
    assert "has not happened" in capsys.readouterr().err


def test_the_month_in_progress_can_still_be_closed(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "periods", "close", "--from", "2026-12-01", "--to", "2026-12-31") == 0
    assert "closed" in capsys.readouterr().out
