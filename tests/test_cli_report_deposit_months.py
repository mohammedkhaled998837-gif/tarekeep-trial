"""What the book owed at each month end, split by container type."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tarekeep.cli.main import entrypoint

AT = "2026-04-20T09:00:00+00:00"
SIGNER = "Nadia Fouad"


def run(db: Path, *args: str) -> int:
    return entrypoint(["--db", str(db), "--at", AT, "--actor", SIGNER, *args])


@pytest.fixture
def depot(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Path:
    """Ten crates out in January, five of them back in March."""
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
    assert (
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "50", "--on", "2026-01-02")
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
            "2026-01-05",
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
            "5",
            "--on",
            "2026-03-05",
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_each_month_end_reads_what_was_owed_then(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "deposit-months", "--months", "4") == 0
    reading = json.loads(capsys.readouterr().out)
    rows = {(row["month"], row["type"]): row for row in reading["rows"]}
    assert rows[("2026-01", "CRATE")]["quantity"] == 10
    assert rows[("2026-01", "CRATE")]["value_cents"] == 10_000
    assert rows[("2026-02", "CRATE")]["quantity"] == 10
    assert rows[("2026-03", "CRATE")]["quantity"] == 5
    assert ("2026-04", "CRATE") in rows


def test_each_month_is_totalled_below_the_rows(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "reports", "deposit-months", "--months", "3") == 0
    out = capsys.readouterr().out
    assert "2026-03  50.00 owed" in out


def test_a_trend_too_long_to_read_is_refused(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "reports", "deposit-months", "--months", "61") == 2
    assert "at most 60 months" in capsys.readouterr().err
