"""Customers charged less than the list rate."""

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
    """Crates at the list price, trays agreed at a pound less."""
    db = tmp_path / "ledger.sqlite"
    assert entrypoint(["--db", str(db), "actors", "add", SIGNER, "--role", "supervisor"]) == 0
    for code, name, deposit in (
        ("CRATE", "Bakery crate", "5.00"),
        ("TRAY", "Bakery tray", "6.00"),
    ):
        assert (
            run(
                db,
                "types",
                "add",
                code,
                name,
                "--tracking",
                "pooled",
                "--deposit",
                deposit,
                "--from",
                "2026-01-01",
            )
            == 0
        )
    assert run(db, "parties", "add", "GOOD", "Good Bakery") == 0
    assert (
        run(
            db,
            "parties",
            "rate",
            "GOOD",
            "TRAY",
            "--deposit",
            "5.00",
            "--from",
            "2026-01-01",
        )
        == 0
    )
    for code, quantity in (("CRATE", "100"), ("TRAY", "40")):
        assert (
            run(
                db,
                "movements",
                "intake",
                "--type",
                code,
                "--quantity",
                quantity,
                "--on",
                "2026-12-01",
            )
            == 0
        )
    for code, quantity in (("CRATE", "10"), ("TRAY", "20")):
        assert (
            run(
                db,
                "movements",
                "issue",
                "--party",
                "GOOD",
                "--type",
                code,
                "--quantity",
                quantity,
                "--on",
                "2026-12-02",
            )
            == 0
        )
    capsys.readouterr()
    return db


def test_only_the_discounted_line_is_read(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "--json", "reports", "rate-discount") == 0
    reading = json.loads(capsys.readouterr().out)
    assert reading["count"] == 1
    assert reading["gap_cents"] == 2000
    line = reading["lines"][0]
    assert line["party"] == "GOOD"
    assert line["type"] == "TRAY"
    assert line["quantity"] == 20
    assert line["rate_cents"] == 500
    assert line["list_cents"] == 600


def test_a_book_at_list_prices_reads_empty(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "reports", "rate-discount", "--on", "2026-01-02") == 0
    assert "nothing is out below the list rate" in capsys.readouterr().out


def test_the_quantity_is_the_one_that_stood_on_the_day(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A lot given back in December was still held at the discount in November."""
    assert (
        run(
            depot,
            "movements",
            "return",
            "--party",
            "GOOD",
            "--type",
            "TRAY",
            "--quantity",
            "20",
            "--on",
            "2026-12-20",
        )
        == 0
    )
    capsys.readouterr()
    assert run(depot, "--json", "reports", "rate-discount", "--on", "2026-12-15") == 0
    early = json.loads(capsys.readouterr().out)
    assert early["lines"][0]["quantity"] == 20
    assert early["gap_cents"] == 2000
    assert run(depot, "--json", "reports", "rate-discount", "--on", "2026-12-24") == 0
    assert json.loads(capsys.readouterr().out)["count"] == 0


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "discounts.csv"
    assert run(depot, "--json", "reports", "rate-discount", "--out", str(target)) == 0
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 2
