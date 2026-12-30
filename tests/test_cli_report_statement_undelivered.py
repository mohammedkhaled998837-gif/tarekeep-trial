"""Statements issued that nobody can prove were handed over."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tarekeep.cli.main import entrypoint

AT = "2026-12-27T09:00:00+00:00"
SIGNER = "Nadia Fouad"


def run(db: Path, *args: str) -> int:
    return entrypoint(["--db", str(db), "--at", AT, "--actor", SIGNER, *args])


def statement_id(capsys: pytest.CaptureFixture[str], db: Path, party: str) -> str:
    """The current statement issued to one party."""
    assert run(db, "--json", "statements", "list", "--party", party) == 0
    listed = json.loads(capsys.readouterr().out)
    return str(listed["statements"][0]["id"])


@pytest.fixture
def depot(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Path:
    """Two statements issued, one handed over at the counter."""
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
    assert run(db, "parties", "add", "SLOW", "Slow Bakery") == 0
    assert (
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "100", "--on", "2026-11-01")
        == 0
    )
    for code, quantity, on in (("GOOD", "4", "2026-11-05"), ("SLOW", "6", "2026-11-06")):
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
                on,
            )
            == 0
        )
    for code in ("GOOD", "SLOW"):
        assert (
            run(
                db,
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
    printed = statement_id(capsys, db, "GOOD")
    assert (
        run(db, "statements", "deliver", printed, "--method", "printed", "--on", "2026-12-02") == 0
    )
    capsys.readouterr()
    return db


def test_the_statement_with_no_handover_is_named(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "--json",
            "reports",
            "statement-undelivered",
            "--since",
            "2026-12-01",
            "--until",
            "2026-12-31",
        )
        == 0
    )
    reading = json.loads(capsys.readouterr().out)
    assert reading["count"] == 1
    assert reading["statements"][0]["party"] == "SLOW"
    assert reading["statements"][0]["closing_cents"] == 3000


def test_a_period_where_everything_went_out_reads_empty(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "reports",
            "statement-undelivered",
            "--since",
            "2026-11-01",
            "--until",
            "2026-11-30",
        )
        == 0
    )
    assert "has a handover" in capsys.readouterr().out


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "undelivered.csv"
    assert (
        run(
            depot,
            "--json",
            "reports",
            "statement-undelivered",
            "--since",
            "2026-12-01",
            "--out",
            str(target),
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 2
