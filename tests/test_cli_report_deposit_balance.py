"""What each customer has paid in and taken back out."""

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
def depot(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Path:
    """One customer with cash held, one handed everything back."""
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
    assert run(db, "parties", "add", "HOLDS", "Holds Bakery") == 0
    assert run(db, "parties", "add", "CLEAR", "Clear Bakery") == 0
    assert (
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "100", "--on", "2026-11-01")
        == 0
    )
    for party in ("HOLDS", "CLEAR"):
        assert (
            run(
                db,
                "movements",
                "issue",
                "--party",
                party,
                "--type",
                "CRATE",
                "--quantity",
                "4",
                "--on",
                "2026-11-02",
            )
            == 0
        )
        assert (
            run(
                db,
                "parties",
                "settle",
                party,
                "--amount",
                "20.00",
                "--collected",
                "--on",
                "2026-11-02",
            )
            == 0
        )
    assert (
        run(
            db,
            "parties",
            "settle",
            "CLEAR",
            "--amount",
            "20.00",
            "--refunded",
            "--note",
            "Advance against stock still out",
            "--on",
            "2026-12-01",
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_the_largest_balance_is_read_first(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "--json", "reports", "deposit-balance") == 0
    reading = json.loads(capsys.readouterr().out)
    assert [row["party"] for row in reading["parties"]] == ["HOLDS", "CLEAR"]
    assert reading["parties"][0]["held_cents"] == 2000
    assert reading["parties"][1]["held_cents"] == 0
    assert reading["held_cents"] == 2000


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "balance.csv"
    assert run(depot, "--json", "reports", "deposit-balance", "--out", str(target)) == 0
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 3
