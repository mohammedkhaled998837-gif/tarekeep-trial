"""The money still owed on statements already issued."""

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
    """One statement paid, one left open."""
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
    for code, name in (("GOOD", "Good Bakery"), ("SLOW", "Slow Bakery")):
        assert run(db, "parties", "add", code, name) == 0
    assert (
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "100", "--on", "2026-11-01")
        == 0
    )
    for code, quantity in (("GOOD", "4"), ("SLOW", "6")):
        assert (
            run(
                db,
                "movements",
                "issue",
                "--party",
                code,
                "--type",
                "CRATE",
                "--quantity",
                quantity,
                "--on",
                "2026-11-05",
            )
            == 0
        )
        assert (
            on_day(
                db,
                "2026-12-01",
                "statements",
                "generate",
                "--party",
                code,
                "--from",
                "2026-11-01",
                "--to",
                "2026-11-30",
            )
            == 0
        )
    capsys.readouterr()
    assert (
        run(
            db,
            "parties",
            "settle",
            "GOOD",
            "--amount",
            "50.00",
            "--collected",
            "--on",
            "2026-12-05",
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_the_open_money_is_read_by_age(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "--json", "reports", "open-statements", "--since", "2026-12-01") == 0
    reading = json.loads(capsys.readouterr().out)
    assert reading["count"] == 1
    assert reading["owed_cents"] == 3000
    assert reading["oldest_days"] == 26
    assert reading["statements"][0]["party"] == "SLOW"
    assert reading["statements"][0]["bucket"] == "up to 30"


def test_a_period_where_everything_was_paid_reads_empty(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "reports",
            "open-statements",
            "--since",
            "2026-11-01",
            "--until",
            "2026-11-30",
        )
        == 0
    )
    assert "has been paid" in capsys.readouterr().out


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "open.csv"
    assert (
        run(
            depot,
            "--json",
            "reports",
            "open-statements",
            "--since",
            "2026-12-01",
            "--out",
            str(target),
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 2


def test_a_corrected_receipt_leaves_the_statement_open(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Money taken back does not close a statement, so it comes back to the queue."""
    assert run(depot, "--json", "parties", "settlements", "GOOD") == 0
    settlement = json.loads(capsys.readouterr().out)["settlements"][0]["id"]
    assert run(depot, "parties", "reverse-settlement", settlement, "--reason", "typed twice") == 0
    capsys.readouterr()
    assert (
        run(
            depot,
            "--json",
            "reports",
            "open-statements",
            "--since",
            "2026-12-01",
            "--until",
            "2026-12-31",
        )
        == 0
    )
    reading = json.loads(capsys.readouterr().out)
    assert reading["count"] == 2
    assert "GOOD" in [row["party"] for row in reading["statements"]]
