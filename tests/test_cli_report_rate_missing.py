"""Customers holding stock at a price nobody agreed with them."""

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
    """One customer on an agreed rate, one on the list price."""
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
    assert run(db, "parties", "add", "AGREED", "Agreed Bakery") == 0
    assert run(db, "parties", "add", "LIST", "List Bakery") == 0
    assert (
        run(db, "parties", "rate", "AGREED", "CRATE", "--deposit", "4.00", "--from", "2026-02-01")
        == 0
    )
    assert (
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "100", "--on", "2026-12-01")
        == 0
    )
    for party, quantity in (("AGREED", "4"), ("LIST", "6")):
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
                quantity,
                "--on",
                "2026-12-05",
            )
            == 0
        )
    capsys.readouterr()
    return db


def test_the_holding_with_no_agreement_is_the_one_read(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "rate-missing") == 0
    reading = json.loads(capsys.readouterr().out)
    assert reading["count"] == 1
    assert reading["holdings"][0]["party"] == "LIST"
    assert reading["holdings"][0]["quantity"] == 6
    assert reading["holdings"][0]["value_cents"] == 3000


def test_a_day_before_the_lots_went_out_reads_nothing(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The report reads the lots as they stood, so a day with none out has nothing missing."""
    assert run(depot, "--json", "reports", "rate-missing", "--as-of", "2026-11-30") == 0
    assert json.loads(capsys.readouterr().out)["count"] == 0


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "missing.csv"
    assert run(depot, "--json", "reports", "rate-missing", "--out", str(target)) == 0
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 2
