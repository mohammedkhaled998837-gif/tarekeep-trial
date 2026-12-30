"""The page one shift leaves for the next."""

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
    """A day with one issue, one collection, and a receipt with no number."""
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
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "100", "--on", "2026-12-20")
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
            "2026-12-20",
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
            "20.00",
            "--collected",
            "--on",
            "2026-12-20",
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_the_day_is_summarised(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "handover.html"
    assert (
        run(depot, "--json", "letters", "handover", "--on", "2026-12-20", "--out", str(target)) == 0
    )
    reading = json.loads(capsys.readouterr().out)
    assert reading["movements"] == 2
    assert reading["attention"] == ["Receipts with no number"]
    body = target.read_text(encoding="utf-8")
    assert "Shift handover" in body
    assert "20.00" in body
    assert "Handed over by" in body


def test_a_quiet_day_reads_empty(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "quiet.html"
    assert (
        run(depot, "--json", "letters", "handover", "--on", "2026-12-24", "--out", str(target)) == 0
    )
    reading = json.loads(capsys.readouterr().out)
    assert reading["movements"] == 0
    assert reading["attention"] == []
    assert "Nothing is waiting on the next shift." in target.read_text(encoding="utf-8")
