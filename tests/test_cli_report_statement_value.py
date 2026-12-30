"""What a period's statements said, added up."""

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
    """Two customers with December statements issued."""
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
    assert run(db, "parties", "add", "NILE", "Nile Grocers") == 0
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
            "movements",
            "issue",
            "--type",
            "CRATE",
            "--party",
            "NILE",
            "--quantity",
            "4",
            "--on",
            "2026-12-03",
        )
        == 0
    )
    assert run(db, "statements", "generate-all", "--from", "2026-12-01", "--to", "2026-12-20") == 0
    return db


def test_the_period_totals_add_up(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    capsys.readouterr()
    assert (
        run(
            depot,
            "--json",
            "reports",
            "statement-value",
            "--from",
            "2026-12-20",
            "--to",
            "2026-12-27",
        )
        == 0
    )
    reading = json.loads(capsys.readouterr().out)
    totals = reading["totals"]
    assert totals["statements"] == 2
    assert totals["charged_cents"] == 7000
    assert totals["closing_cents"] == 7000
    assert totals["opening_cents"] == 0


def test_each_customer_is_read_on_its_own(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run(
            depot,
            "--json",
            "reports",
            "statement-value",
            "--from",
            "2026-12-20",
            "--to",
            "2026-12-27",
        )
        == 0
    )
    rows = json.loads(capsys.readouterr().out)["parties"]
    assert [row["party"] for row in rows] == ["ACME", "NILE"]
    assert rows[0]["closing_cents"] == 5000
    assert rows[1]["closing_cents"] == 2000


def test_a_period_with_no_run_reads_empty(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run(
            depot,
            "--json",
            "reports",
            "statement-value",
            "--from",
            "2026-11-01",
            "--to",
            "2026-11-30",
        )
        == 0
    )
    reading = json.loads(capsys.readouterr().out)
    assert reading["parties"] == []
    assert reading["totals"]["statements"] == 0


def test_the_page_prints_its_totals(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run(depot, "reports", "statement-value", "--from", "2026-12-20", "--to", "2026-12-27") == 0
    )
    output = capsys.readouterr().out
    for label in ("opening", "charged", "refunded", "forfeited", "closing"):
        assert label in output


def test_the_days_cannot_run_backwards(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run(depot, "reports", "statement-value", "--from", "2026-12-27", "--to", "2026-12-20") != 0
    )
    assert "from is after to" in capsys.readouterr().err
