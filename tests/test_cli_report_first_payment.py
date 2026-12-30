"""How long a customer went before paying anything at all."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tarekeep.cli.main import entrypoint

AT = "2026-03-20T09:00:00+00:00"
SIGNER = "Nadia Fouad"


def run(db: Path, *args: str) -> int:
    return entrypoint(["--db", str(db), "--at", AT, "--actor", SIGNER, *args])


@pytest.fixture
def depot(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Path:
    """One customer who paid after ten days, one who never paid."""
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
            "10.00",
            "--from",
            "2026-01-01",
        )
        == 0
    )
    assert run(db, "parties", "add", "GOOD", "Good Bakery") == 0
    assert run(db, "parties", "add", "SLOW", "Slow Cafe") == 0
    assert (
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "100", "--on", "2026-01-02")
        == 0
    )
    assert (
        run(
            db,
            "movements",
            "issue",
            "--party",
            "GOOD",
            "--type",
            "CRATE",
            "--quantity",
            "5",
            "--on",
            "2026-01-10",
        )
        == 0
    )
    assert (
        run(
            db,
            "movements",
            "issue",
            "--party",
            "SLOW",
            "--type",
            "CRATE",
            "--quantity",
            "2",
            "--on",
            "2026-01-12",
        )
        == 0
    )
    assert (
        run(
            db,
            "parties",
            "settle",
            "GOOD",
            "--amount",
            "50.00",
            "--collected",
            "--on",
            "2026-01-20",
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_the_wait_before_the_first_money_is_measured_from_the_first_issue(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "first-payment") == 0
    reading = json.loads(capsys.readouterr().out)
    rows = {row["party"]: row for row in reading["rows"]}
    assert rows["GOOD"]["days"] == 10
    assert rows["GOOD"]["first_issue_on"] == "2026-01-10"
    assert rows["SLOW"]["days"] is None
    assert reading["never_paid"] == 1


def test_the_ones_who_never_paid_come_first(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "first-payment") == 0
    reading = json.loads(capsys.readouterr().out)
    assert reading["rows"][0]["party"] == "SLOW"


def test_the_page_totals_the_ones_who_paid(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "reports", "first-payment") == 0
    out = capsys.readouterr().out
    assert "1 customer(s) have never paid anything" in out
    assert "1 customer(s) paid, 10 day(s) on average" in out


def test_the_rows_can_be_written_to_csv(
    depot: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "first-payment.csv"
    assert run(depot, "reports", "first-payment", "--out", str(target)) == 0
    body = target.read_text(encoding="utf-8")
    assert "party,name,first_issue,first_paid,days" in body
    assert "GOOD,Good Bakery,2026-01-10,2026-01-20,10" in body


def test_a_corrected_first_receipt_leaves_the_customer_unpaid(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A receipt taken back did not stay with the depot, so it is not the first payment."""
    assert run(depot, "--json", "parties", "settlements", "GOOD") == 0
    settlement = json.loads(capsys.readouterr().out)["settlements"][0]["id"]
    assert run(depot, "parties", "reverse-settlement", settlement, "--reason", "typed twice") == 0
    capsys.readouterr()
    assert run(depot, "--json", "reports", "first-payment") == 0
    rows = {row["party"]: row for row in json.loads(capsys.readouterr().out)["rows"]}
    assert rows["GOOD"]["first_paid_on"] is None
    assert rows["GOOD"]["days"] is None
