"""Issuing stock to an account that was switched off."""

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
    """A closed account and a crate type with stock on site."""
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
    assert run(db, "parties", "add", "GONE", "Gone Bakery") == 0
    assert (
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "100", "--on", "2026-12-01")
        == 0
    )
    assert run(db, "parties", "deactivate", "GONE") == 0
    capsys.readouterr()
    return db


def test_stock_cannot_be_issued_to_a_closed_account(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A switched-off account takes no stock, the same way it takes no promise."""
    assert (
        run(
            depot,
            "movements",
            "issue",
            "--party",
            "GONE",
            "--type",
            "CRATE",
            "--quantity",
            "2",
            "--on",
            "2026-12-05",
        )
        != 0
    )
    assert "party.inactive" in capsys.readouterr().err
    assert (
        run(
            depot,
            "reservations",
            "add",
            "GONE",
            "CRATE",
            "--quantity",
            "2",
            "--pickup",
            "2027-01-05",
        )
        != 0
    )
    assert "party.inactive" in capsys.readouterr().err
