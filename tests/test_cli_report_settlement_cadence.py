"""How often each customer actually pays."""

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
    """One customer paying weekly, one paying twice a quarter, one single receipt."""
    db = tmp_path / "ledger.sqlite"
    assert entrypoint(["--db", str(db), "actors", "add", SIGNER, "--role", "supervisor"]) == 0
    assert run(db, "parties", "add", "WEEKLY", "Weekly Bakery") == 0
    assert run(db, "parties", "add", "RARE", "Rare Bakery") == 0
    assert run(db, "parties", "add", "ONCE", "Once Bakery") == 0
    for day in ("2026-12-01", "2026-12-08", "2026-12-15"):
        assert (
            run(db, "parties", "settle", "WEEKLY", "--amount", "20.00", "--collected", "--on", day)
            == 0
        )
    for day in ("2026-11-01", "2026-12-20"):
        assert (
            run(db, "parties", "settle", "RARE", "--amount", "30.00", "--collected", "--on", day)
            == 0
        )
    assert (
        run(
            db,
            "parties",
            "settle",
            "ONCE",
            "--amount",
            "10.00",
            "--collected",
            "--on",
            "2026-12-10",
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_the_slowest_payer_is_read_first(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "--json", "reports", "settlement-cadence") == 0
    reading = json.loads(capsys.readouterr().out)
    assert [row["party"] for row in reading["parties"]] == ["RARE", "WEEKLY"]
    assert reading["parties"][0]["average_gap_days"] == 49.0
    assert reading["parties"][1]["average_gap_days"] == 7.0
    assert reading["parties"][1]["receipts"] == 3
    assert reading["count"] == 2


def test_a_higher_minimum_drops_the_thin_record(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "settlement-cadence", "--minimum", "3") == 0
    assert [row["party"] for row in json.loads(capsys.readouterr().out)["parties"]] == ["WEEKLY"]


def test_a_receipt_taken_later_is_not_on_an_earlier_page(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A page about the pace of paying reads the receipts taken by its day."""
    assert run(depot, "--json", "reports", "settlement-cadence", "--as-of", "2026-12-16") == 0
    early = json.loads(capsys.readouterr().out)
    assert [row["party"] for row in early["parties"]] == ["WEEKLY"]
    assert early["parties"][0]["receipts"] == 3
    assert run(depot, "--json", "reports", "settlement-cadence", "--as-of", "2026-12-24") == 0
    late = json.loads(capsys.readouterr().out)
    assert [row["party"] for row in late["parties"]] == ["RARE", "WEEKLY"]
    assert late["parties"][0]["receipts"] == 2


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "cadence.csv"
    assert run(depot, "--json", "reports", "settlement-cadence", "--out", str(target)) == 0
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 3


def test_a_refund_is_not_a_receipt_the_customer_brought(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Pace is about money the customer paid in, so money handed back does not count."""
    assert (
        run(
            depot,
            "parties",
            "settle",
            "RARE",
            "--amount",
            "30.00",
            "--refunded",
            "--on",
            "2026-12-21",
        )
        == 0
    )
    capsys.readouterr()
    assert run(depot, "--json", "reports", "settlement-cadence") == 0
    reading = json.loads(capsys.readouterr().out)
    assert [row["party"] for row in reading["parties"]] == ["RARE", "WEEKLY"]
    assert reading["parties"][0]["receipts"] == 2
    assert reading["parties"][0]["average_gap_days"] == 49.0
