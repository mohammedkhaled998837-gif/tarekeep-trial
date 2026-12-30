"""Stock only goes out to a customer.

A carrier or another depot can hold containers, but the deposit book is the customers'. Issuing to a
carrier opens a deposit against a party that is not buying anything, and the exposure report then
counts a haulier as a customer.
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
    assert run(db, "parties", "add", "HAUL", "Haul Co", "--role", "carrier") == 0
    assert (
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "100", "--on", "2026-12-01")
        == 0
    )
    capsys.readouterr()
    return db


def test_a_carrier_cannot_be_issued_stock(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run(
            depot,
            "movements",
            "issue",
            "--party",
            "HAUL",
            "--type",
            "CRATE",
            "--quantity",
            "5",
            "--on",
            "2026-12-03",
        )
        != 0
    )
    assert "cannot be issued to it" in capsys.readouterr().err


def test_a_customer_is_still_served(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run(
            depot,
            "movements",
            "issue",
            "--party",
            "GOOD",
            "--type",
            "CRATE",
            "--quantity",
            "5",
            "--on",
            "2026-12-03",
        )
        == 0
    )
    assert "issue" in capsys.readouterr().out
