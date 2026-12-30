"""The covering note that goes out with a run of statements."""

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
    """Two customers with a statement for the same period."""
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
    for party, quantity in (("GOOD", "4"), ("SLOW", "6")):
        assert (
            run(
                db,
                "movements",
                "issue",
                "--party",
                party,
                "--type",
                "CRATE",
                "--quantity",
                quantity,
                "--on",
                "2026-11-05",
            )
            == 0
        )
    capsys.readouterr()
    assert run(db, "statements", "generate-all", "--from", "2026-11-01", "--to", "2026-11-30") == 0
    capsys.readouterr()
    return db


def test_the_note_lists_the_run(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "run.html"
    assert (
        run(
            depot,
            "--json",
            "letters",
            "statement-run",
            "--since",
            "2026-11-01",
            "--until",
            "2026-11-30",
            "--out",
            str(target),
        )
        == 0
    )
    reading = json.loads(capsys.readouterr().out)
    assert reading["statements"] == 2
    assert reading["closing_cents"] == 5000
    body = target.read_text(encoding="utf-8")
    assert "Statement run" in body
    assert "GOOD" in body
    assert "50.00" in body
    assert "Run signed by" in body


def test_a_stretch_with_no_statement_reads_empty(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = depot.parent / "none.html"
    assert (
        run(
            depot,
            "--json",
            "letters",
            "statement-run",
            "--since",
            "2026-01-01",
            "--until",
            "2026-01-31",
            "--out",
            str(target),
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["statements"] == 0
    assert "No statement covers a period ending" in target.read_text(encoding="utf-8")
