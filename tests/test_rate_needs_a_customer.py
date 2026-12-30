"""An agreed rate is a customer's price, so a carrier has none.

A rate agreed with a carrier sits in the append-only price history for a party that never takes
stock, and the discount report counts it as a concession the depot made.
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
    capsys.readouterr()
    return db


def test_a_carrier_cannot_be_given_a_rate(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run(depot, "parties", "rate", "HAUL", "CRATE", "--deposit", "4.00", "--from", "2026-12-01")
        != 0
    )
    assert "no deposit is agreed" in capsys.readouterr().err


def test_a_customer_can(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run(depot, "parties", "rate", "GOOD", "CRATE", "--deposit", "4.00", "--from", "2026-12-01")
        == 0
    )
    assert "4.00" in capsys.readouterr().out
