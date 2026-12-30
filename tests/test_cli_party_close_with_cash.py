"""Closing an account the depot still owes money against."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tarekeep.cli.main import entrypoint

AT = "2026-12-27T09:00:00+00:00"
SIGNER = "Nadia Fouad"


def run(db: Path, *args: str) -> int:
    return entrypoint(["--db", str(db), "--at", AT, "--actor", SIGNER, *args])


@pytest.fixture
def depot(tmp_path: Path) -> Path:
    """One customer that paid a deposit and gave the crates back, one that never paid."""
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
    assert run(db, "parties", "add", "PAID", "Paid Bakery") == 0
    assert run(db, "parties", "add", "FREE", "Free Bakery") == 0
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
            "PAID",
            "--type",
            "CRATE",
            "--quantity",
            "4",
            "--on",
            "2026-12-02",
        )
        == 0
    )
    assert (
        run(
            db,
            "parties",
            "settle",
            "PAID",
            "--amount",
            "20.00",
            "--collected",
            "--on",
            "2026-12-02",
        )
        == 0
    )
    assert (
        run(
            db,
            "movements",
            "return",
            "--party",
            "PAID",
            "--type",
            "CRATE",
            "--quantity",
            "4",
            "--on",
            "2026-12-05",
        )
        == 0
    )
    return db


def test_a_party_holding_cash_cannot_be_switched_off(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The money is a reason to keep the account open, the same as stock is."""
    capsys.readouterr()
    assert run(depot, "parties", "deactivate", "PAID") != 0
    assert "party.still_holding_cash" in capsys.readouterr().err


def test_a_party_with_nothing_against_it_still_closes(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "parties", "deactivate", "FREE") == 0
    assert "inactive" in capsys.readouterr().out


def test_the_merge_door_refuses_the_same_cash(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Merging a party away and switching it off both have to answer for the money."""
    capsys.readouterr()
    assert run(depot, "--json", "parties", "merge", "PAID", "FREE", "--confirm") != 0
    assert "party.merge_has_balance" in capsys.readouterr().err
    assert run(depot, "--json", "reports", "refund-ready") == 0
    assert json.loads(capsys.readouterr().out)["count"] == 1
