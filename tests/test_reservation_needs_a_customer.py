"""A promise is made to a customer, not to a carrier.

The capacity a promise holds is the customers' stock, and a haulier is not buying any of it. A
reservation for a carrier takes stock out of the free pool for a party with no deposit behind it.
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


def test_a_carrier_cannot_be_promised_stock(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "reservations",
            "add",
            "HAUL",
            "CRATE",
            "--quantity",
            "2",
            "--pickup",
            "2026-12-30",
        )
        != 0
    )
    assert "promise cannot be made" in capsys.readouterr().err


def test_a_customer_is_still_promised_stock(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "reservations",
            "add",
            "GOOD",
            "CRATE",
            "--quantity",
            "2",
            "--pickup",
            "2026-12-30",
        )
        == 0
    )
    assert "free after this promise" in capsys.readouterr().out
