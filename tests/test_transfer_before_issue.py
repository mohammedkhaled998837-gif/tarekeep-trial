"""Custody cannot move before the party took the stock.

A transfer carries the deposit with the containers, so one dated before the issue that put the stock
with the sender moves liability out of a party that was never charged for it, and leaves the issue
that follows describing stock that has already gone somewhere else.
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
    """Ten crates out with a bakery from the tenth of December."""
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
    assert run(db, "parties", "add", "SPOT", "Corner Shop") == 0
    assert (
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "100", "--on", "2026-12-01")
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
            "10",
            "--on",
            "2026-12-10",
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_a_transfer_before_the_issue_is_refused(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "movements",
            "transfer",
            "--from",
            "GOOD",
            "--to",
            "SPOT",
            "--type",
            "CRATE",
            "--quantity",
            "5",
            "--on",
            "2026-12-05",
        )
        != 0
    )
    assert "could come back on" in capsys.readouterr().err


def test_a_transfer_after_the_issue_is_kept(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "movements",
            "transfer",
            "--from",
            "GOOD",
            "--to",
            "SPOT",
            "--type",
            "CRATE",
            "--quantity",
            "5",
            "--on",
            "2026-12-12",
        )
        == 0
    )
    assert "transfer" in capsys.readouterr().out
