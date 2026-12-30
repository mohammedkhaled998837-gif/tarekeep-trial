"""The brief a rep reads before walking into a customer."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tarekeep.cli.main import entrypoint

AT = "2026-12-27T09:00:00+00:00"
SIGNER = "Nadia Fouad"


def run(db: Path, *args: str) -> int:
    return entrypoint(["--db", str(db), "--at", AT, "--actor", SIGNER, *args])


def on_day(db: Path, day: str, *args: str) -> int:
    return entrypoint(["--db", str(db), "--at", f"{day}T09:00:00+00:00", "--actor", SIGNER, *args])


@pytest.fixture
def depot(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Path:
    """A bakery holding stock, owing on it, with a promise running out."""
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
            "10",
            "--on",
            "2026-11-05",
        )
        == 0
    )
    assert run(db, "parties", "settle", "GOOD", "--amount", "30.00", "--collected") == 0
    assert (
        run(
            db,
            "reservations",
            "add",
            "GOOD",
            "CRATE",
            "--quantity",
            "4",
            "--pickup",
            "2027-01-02",
            "--hold-until",
            "2027-01-04",
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_the_brief_sums_the_account_and_the_warnings(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    target = tmp_path / "brief.html"
    assert (
        run(depot, "--json", "letters", "visit-brief", "--party", "GOOD", "--out", str(target)) == 0
    )
    reading = json.loads(capsys.readouterr().out)
    assert reading["stock_cents"] == 5000
    assert reading["cash_cents"] == 3000
    assert reading["balance_cents"] == -2000
    assert reading["promises_due"] == 1
    assert reading["late_lots"] == 1
    page = target.read_text(encoding="utf-8")
    assert "20.00 owed to us" in page
    assert "CRATE" in page


def test_a_customer_with_nothing_out_still_reads(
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
            "2026-11-20",
        )
        == 0
    )
    capsys.readouterr()
    target = tmp_path / "clean.html"
    assert (
        run(
            depot,
            "--json",
            "letters",
            "visit-brief",
            "--party",
            "GOOD",
            "--on",
            "2026-11-25",
            "--out",
            str(target),
        )
        == 0
    )
    reading = json.loads(capsys.readouterr().out)
    assert reading["stock_cents"] == 0
    assert reading["late_lots"] == 0
    assert "Nothing of ours is out with them today" in target.read_text(encoding="utf-8")
