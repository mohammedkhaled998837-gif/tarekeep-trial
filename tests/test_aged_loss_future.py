"""A write-off cannot be run against a day that has not happened.

Aging the book against a future date charges every lot that will be old by then, which is stock the
customer still has in the yard and may yet bring back. The run is a decision about today, so a
future as-of is refused rather than booked.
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
    assert run(db, "parties", "add", "GOOD", "Good Bakery") == 0
    assert (
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "100", "--on", "2026-03-01")
        == 0
    )
    assert (
        run(
            db,
            "movements",
            "issue",
            "--party",
            "GOOD",
            "--type",
            "CRATE",
            "--quantity",
            "6",
            "--on",
            "2026-04-01",
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_a_future_write_off_is_refused(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "reports", "aged-loss", "--as-of", "2027-06-01", "--apply") != 0
    assert "future" in capsys.readouterr().err


def test_a_write_off_against_today_is_kept(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "reports", "aged-loss", "--apply") == 0
    assert "charged" in capsys.readouterr().out
