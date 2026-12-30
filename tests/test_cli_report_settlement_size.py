"""How large a payment each customer makes."""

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
    """One customer paying in hundreds, one in tens."""
    db = tmp_path / "ledger.sqlite"
    assert entrypoint(["--db", str(db), "actors", "add", SIGNER, "--role", "supervisor"]) == 0
    assert run(db, "parties", "add", "BIG", "Big Bakery") == 0
    assert run(db, "parties", "add", "SMALL", "Small Bakery") == 0
    assert (
        run(
            db,
            "parties",
            "settle",
            "BIG",
            "--amount",
            "200.00",
            "--collected",
            "--on",
            "2026-12-02",
        )
        == 0
    )
    for day in ("2026-12-03", "2026-12-04"):
        assert (
            run(db, "parties", "settle", "SMALL", "--amount", "10.00", "--collected", "--on", day)
            == 0
        )
    capsys.readouterr()
    return db


def test_the_largest_average_is_read_first(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "--json", "reports", "settlement-size") == 0
    reading = json.loads(capsys.readouterr().out)
    assert [row["party"] for row in reading["parties"]] == ["BIG", "SMALL"]
    assert reading["parties"][0]["average_cents"] == 20000
    assert reading["parties"][1]["receipts"] == 2
    assert reading["parties"][1]["smallest_cents"] == 1000
    assert reading["total_cents"] == 22000


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "sizes.csv"
    assert run(depot, "--json", "reports", "settlement-size", "--out", str(target)) == 0
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 3


def test_a_refund_is_not_a_receipt_of_the_customers_money(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Sizes are about money paid in, so money handed back does not count."""
    assert (
        run(
            depot,
            "parties",
            "settle",
            "BIG",
            "--amount",
            "50.00",
            "--refunded",
            "--on",
            "2026-12-10",
        )
        == 0
    )
    capsys.readouterr()
    assert run(depot, "--json", "reports", "settlement-size") == 0
    reading = json.loads(capsys.readouterr().out)
    big = reading["parties"][0]
    assert big["party"] == "BIG"
    assert big["receipts"] == 1
    assert big["average_cents"] == 20000
    assert reading["total_cents"] == 22000
