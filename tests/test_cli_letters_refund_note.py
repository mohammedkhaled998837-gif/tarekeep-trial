"""The note that goes with money handed back."""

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
    """A bakery paid in, then handed back part of it."""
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
            "20",
            "--on",
            "2026-12-02",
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
            "100.00",
            "--collected",
            "--method",
            "cash",
            "--on",
            "2026-12-03",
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
            "40.00",
            "--refunded",
            "--note",
            "Advance credit",
            "--method",
            "transfer",
            "--on",
            "2026-12-10",
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_the_refund_and_the_balance_are_written(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    target = tmp_path / "refund.html"
    assert (
        run(depot, "--json", "letters", "refund-note", "--party", "GOOD", "--out", str(target)) == 0
    )
    reading = json.loads(capsys.readouterr().out)
    assert reading["refund"]["amount_cents"] == 4000
    assert reading["refund"]["method"] == "transfer"
    assert reading["held_cents"] == 6000
    page = target.read_text(encoding="utf-8")
    assert "40.00" in page
    assert "60.00" in page
    assert "100.00" in page
    assert "transfer" in page


def test_a_customer_never_refunded_is_refused(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    assert (
        run(
            depot,
            "letters",
            "refund-note",
            "--party",
            "GOOD",
            "--on",
            "2026-12-05",
            "--out",
            str(tmp_path / "early.html"),
        )
        != 0
    )
    assert "no refund is recorded" in capsys.readouterr().err
