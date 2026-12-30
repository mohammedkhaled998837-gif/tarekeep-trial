"""The page that puts one customer's account on a single sheet."""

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
    """A bakery holding ten crates and forty pounds of cash against them."""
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
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "100", "--on", "2026-12-01")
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
            "10",
            "--on",
            "2026-12-02",
        )
        == 0
    )
    assert run(db, "parties", "settle", "GOOD", "--amount", "40.00", "--collected") == 0
    capsys.readouterr()
    return db


def test_the_account_is_summed_on_one_page(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    target = tmp_path / "account.html"
    assert (
        run(depot, "--json", "letters", "balance-note", "--party", "GOOD", "--out", str(target))
        == 0
    )
    reading = json.loads(capsys.readouterr().out)
    assert reading["owed_cents"] == 5000
    assert reading["cash_cents"] == 4000
    assert reading["standing_cents"] == -1000
    page = target.read_text(encoding="utf-8")
    assert "Good Bakery" in page
    assert "10.00 owed to us" in page


def test_a_customer_with_nothing_out_reads_a_cash_balance(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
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
            "2026-12-05",
        )
        == 0
    )
    capsys.readouterr()
    target = tmp_path / "clean.html"
    assert (
        run(depot, "--json", "letters", "balance-note", "--party", "GOOD", "--out", str(target))
        == 0
    )
    reading = json.loads(capsys.readouterr().out)
    assert reading["owed_cents"] == 0
    assert reading["standing_cents"] == 4000
    assert "in your favour" in target.read_text(encoding="utf-8")


def test_a_page_dated_before_the_crates_came_back_still_owes_them(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """The page reads the stock the customer held on the day it is dated."""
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
            "2026-12-20",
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
            "balance-note",
            "--party",
            "GOOD",
            "--on",
            "2026-12-10",
            "--out",
            str(target),
        )
        == 0
    )
    reading = json.loads(capsys.readouterr().out)
    assert reading["owed_cents"] == 5000
    assert "<td>CRATE</td><td>10</td><td>50.00</td>" in target.read_text(encoding="utf-8")
