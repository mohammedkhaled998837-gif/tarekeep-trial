"""A statement is a customer's deposit account, so only a customer gets one.

A statement sent to a carrier is a page describing a deposit book the carrier does not have, and it
lands in the delivery queue as work somebody has to do.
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


def test_a_carrier_gets_no_statement(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run(
            depot,
            "statements",
            "generate",
            "--party",
            "HAUL",
            "--from",
            "2026-12-01",
            "--to",
            "2026-12-31",
        )
        != 0
    )
    assert "no deposit account" in capsys.readouterr().err


def test_a_customer_still_gets_one(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run(
            depot,
            "statements",
            "generate",
            "--party",
            "GOOD",
            "--from",
            "2026-12-01",
            "--to",
            "2026-12-31",
        )
        == 0
    )
    assert "GOOD" in capsys.readouterr().out
