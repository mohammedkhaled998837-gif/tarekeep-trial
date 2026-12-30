"""What the statements issued each month came to."""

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
    """One customer with a November statement and a December one."""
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
            "2",
            "--on",
            "2026-12-05",
        )
        == 0
    )
    for start, end in (("2026-11-01", "2026-11-30"), ("2026-12-01", "2026-12-31")):
        assert (
            run(db, "statements", "generate", "--party", "GOOD", "--from", start, "--to", end) == 0
        )
    capsys.readouterr()
    return db


def test_each_month_carries_its_statements(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run(
            depot,
            "--json",
            "reports",
            "statement-trend",
            "--since",
            "2026-11-01",
            "--until",
            "2026-12-31",
        )
        == 0
    )
    reading = json.loads(capsys.readouterr().out)
    assert [row["month"] for row in reading["months"]] == ["2026-12", "2026-11"]
    assert reading["months"][0]["statements"] == 1
    assert reading["months"][1]["closing_cents"] == 2000
    assert reading["months"][1]["parties"] == 1


def test_a_stretch_with_no_statement_reads_empty(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(depot, "reports", "statement-trend", "--since", "2026-01-01", "--until", "2026-01-31")
        == 0
    )
    assert "no statement covers a period ending" in capsys.readouterr().out


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "trend.csv"
    assert (
        run(
            depot,
            "--json",
            "reports",
            "statement-trend",
            "--since",
            "2026-11-01",
            "--out",
            str(target),
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 2
