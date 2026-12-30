"""Deposit money moves for a customer, not for a carrier.

A receipt written against a carrier puts cash on a deposit account that has no stock behind it, and
the cash position the reports read then includes money nobody owes anything against.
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


def test_a_carrier_cannot_settle_deposit(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "parties", "settle", "HAUL", "--amount", "10.00", "--collected") != 0
    assert "deposit money does not move" in capsys.readouterr().err


def test_a_customer_can(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "parties", "settle", "GOOD", "--amount", "10.00", "--collected") == 0
    assert "10.00" in capsys.readouterr().out
