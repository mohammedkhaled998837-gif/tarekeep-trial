"""How much of the pool the customers' money covers."""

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
def depot(tmp_path: Path) -> Path:
    """A hundred crates worth 500.00 with 80.00 of deposit collected."""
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
    assert run(db, "parties", "add", "ACME", "Acme Bakeries") == 0
    assert (
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "100", "--on", "2026-12-01")
        == 0
    )
    assert (
        run(
            db,
            "movements",
            "issue",
            "--type",
            "CRATE",
            "--party",
            "ACME",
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
            "parties",
            "settle",
            "ACME",
            "--amount",
            "80.00",
            "--collected",
            "--on",
            "2026-12-05",
        )
        == 0
    )
    return db


def test_the_two_sides_are_read_together(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    capsys.readouterr()
    assert run(depot, "--json", "reports", "coverage") == 0
    reading = json.loads(capsys.readouterr().out)["coverage"]
    assert reading["pool_value_cents"] == 50000
    assert reading["deposit_owed_cents"] == 5000
    assert reading["cash_held_cents"] == 8000
    assert reading["uncovered_cents"] == 42000
    assert reading["share"] == 0.16


def test_a_past_day_can_be_read(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "--json", "reports", "coverage", "--as-of", "2026-12-02") == 0
    reading = json.loads(capsys.readouterr().out)["coverage"]
    assert reading["cash_held_cents"] == 0
    assert reading["uncovered_cents"] == 50000


def test_the_page_reads_in_words(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "reports", "coverage") == 0
    output = capsys.readouterr().out
    assert "420.00 of the pool is the operator's own" in output
    assert "16% by customer money" in output


def test_a_day_before_the_crates_arrived_reads_an_empty_yard(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The pool side is read on the day too, not from the containers standing today."""
    assert run(depot, "--json", "reports", "coverage", "--as-of", "2026-11-30") == 0
    reading = json.loads(capsys.readouterr().out)["coverage"]
    assert reading["pool_value_cents"] == 0
    assert reading["uncovered_cents"] == 0
    assert reading["share"] == 1.0
