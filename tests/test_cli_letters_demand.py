"""The letter that asks a customer for the deposit their stock carries."""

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
    """One customer holding four crates since November."""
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
    assert (
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "100", "--on", "2026-11-01")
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
            "4",
            "--on",
            "2026-11-05",
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_the_letter_names_the_stock_and_the_money(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = depot.parent / "demand.html"
    assert run(depot, "--json", "letters", "demand", "--party", "GOOD", "--out", str(target)) == 0
    reading = json.loads(capsys.readouterr().out)
    assert reading["written"] == str(target)
    assert reading["lots"] == 1
    assert reading["value_cents"] == 2000
    body = target.read_text(encoding="utf-8")
    assert "<!doctype html>" in body
    assert "Good Bakery (GOOD)" in body
    assert "CRATE" in body
    assert "20.00" in body


def test_a_customer_holding_nothing_gets_a_short_letter(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "parties", "add", "CLEAR", "Clear Bakery") == 0
    target = depot.parent / "clear.html"
    assert run(depot, "letters", "demand", "--party", "CLEAR", "--out", str(target)) == 0
    body = target.read_text(encoding="utf-8")
    assert "Nothing is outstanding on this account." in body
    capsys.readouterr()


def test_a_letter_dated_before_a_return_still_demands_the_stock(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """The demand names the lots the customer held on the day it is dated."""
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
            "4",
            "--on",
            "2026-11-20",
        )
        == 0
    )
    capsys.readouterr()
    target = tmp_path / "dated.html"
    assert (
        run(
            depot,
            "--json",
            "letters",
            "demand",
            "--party",
            "GOOD",
            "--on",
            "2026-11-10",
            "--out",
            str(target),
        )
        == 0
    )
    reading = json.loads(capsys.readouterr().out)
    assert reading["lots"] == 1
    assert reading["value_cents"] == 2000
    assert "CRATE" in target.read_text(encoding="utf-8")
