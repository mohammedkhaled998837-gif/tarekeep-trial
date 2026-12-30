"""The page that offers a customer their money back."""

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
    """A bakery that paid in, took stock, brought it back and is owed the money."""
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
    assert (
        run(
            db,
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
    assert run(db, "parties", "settle", "GOOD", "--amount", "50.00", "--collected") == 0
    capsys.readouterr()
    return db


def test_the_money_and_the_wait_are_written(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    target = tmp_path / "offer.html"
    assert (
        run(depot, "--json", "letters", "refund-offer", "--party", "GOOD", "--out", str(target))
        == 0
    )
    reading = json.loads(capsys.readouterr().out)
    assert reading["party"] == "GOOD"
    assert reading["held_cents"] == 5000
    page = target.read_text(encoding="utf-8")
    assert "50.00" in page
    assert "Good Bakery" in page


def test_a_customer_holding_stock_gets_no_offer(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    assert (
        run(
            depot,
            "movements",
            "issue",
            "--party",
            "GOOD",
            "--type",
            "CRATE",
            "--quantity",
            "2",
            "--on",
            "2026-12-06",
        )
        == 0
    )
    capsys.readouterr()
    assert (
        run(
            depot,
            "letters",
            "refund-offer",
            "--party",
            "GOOD",
            "--out",
            str(tmp_path / "none.html"),
        )
        != 0
    )
    assert "waiting to go back" in capsys.readouterr().err
