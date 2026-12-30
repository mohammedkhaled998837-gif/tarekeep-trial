"""Customers whose cash is worth more than the stock they hold."""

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
    """One customer paid up with stock out, one paid for stock it never took."""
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
    for code, quantity in (("GOOD", "10"), ("SPOT", "2")):
        assert (
            run(
                db,
                "movements",
                "issue",
                "--party",
                code,
                "--type",
                "CRATE",
                "--quantity",
                quantity,
                "--on",
                "2026-12-02",
            )
            == 0
        )
    assert run(db, "parties", "settle", "GOOD", "--amount", "50.00", "--collected") == 0
    assert run(db, "parties", "settle", "SPOT", "--amount", "100.00", "--collected") == 0
    capsys.readouterr()
    return db


def test_only_the_customer_in_credit_is_read(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "party-credit") == 0
    reading = json.loads(capsys.readouterr().out)
    assert reading["count"] == 1
    assert reading["excess_cents"] == 9000
    party = reading["parties"][0]
    assert party["party"] == "SPOT"
    assert party["cash_cents"] == 10000
    assert party["owed_cents"] == 1000


def test_a_book_where_nobody_is_ahead_reads_empty(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "reports", "party-credit", "--on", "2026-12-01") == 0
    assert "no customer is in credit" in capsys.readouterr().out


def test_the_stock_read_is_the_one_that_stood_on_the_day(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Crates given back in December leave November's deposit still owing."""
    assert (
        run(
            depot,
            "movements",
            "return",
            "--party",
            "GOOD",
            "--type",
            "CRATE",
            "--quantity",
            "10",
            "--on",
            "2026-12-27",
        )
        == 0
    )
    capsys.readouterr()
    assert run(depot, "--json", "reports", "party-credit", "--on", "2026-12-26") == 0
    assert json.loads(capsys.readouterr().out)["count"] == 0
    assert run(depot, "--json", "reports", "party-credit", "--on", "2026-12-27") == 0
    late = json.loads(capsys.readouterr().out)
    assert [row["party"] for row in late["parties"]] == ["SPOT", "GOOD"]
    assert late["parties"][1]["owed_cents"] == 0


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "credit.csv"
    assert run(depot, "--json", "reports", "party-credit", "--out", str(target)) == 0
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 2
