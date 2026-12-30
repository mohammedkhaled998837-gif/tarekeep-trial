"""Every deposit write-off run on the book."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tarekeep.cli.main import entrypoint

AT = "2026-12-27T09:00:00+00:00"
SIGNER = "Nadia Fouad"


def run(db: Path, *args: str) -> int:
    return entrypoint(["--db", str(db), "--at", AT, "--actor", SIGNER, *args])


def run_at(db: Path, at: str, *args: str) -> int:
    return entrypoint(["--db", str(db), "--at", at, "--actor", SIGNER, *args])


@pytest.fixture
def depot(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Path:
    """A deposit left out past the window, written off once."""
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
    assert run(db, "parties", "add", "OLD", "Old Bakery") == 0
    assert (
        run_at(
            db,
            "2026-01-05T09:00:00+00:00",
            "movements",
            "intake",
            "--type",
            "CRATE",
            "--quantity",
            "100",
            "--on",
            "2026-01-05",
        )
        == 0
    )
    assert (
        run_at(
            db,
            "2026-01-06T09:00:00+00:00",
            "movements",
            "issue",
            "--party",
            "OLD",
            "--type",
            "CRATE",
            "--quantity",
            "4",
            "--on",
            "2026-01-06",
        )
        == 0
    )
    capsys.readouterr()
    assert run(db, "reports", "aged-loss", "--apply") == 0
    capsys.readouterr()
    return db


def test_the_run_is_read_with_what_it_charged(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "writeoff-runs") == 0
    reading = json.loads(capsys.readouterr().out)
    assert reading["count"] >= 1
    assert reading["runs"][0]["window_days"] == 120
    assert reading["runs"][0]["quantity"] == 4


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "runs.csv"
    assert run(depot, "--json", "reports", "writeoff-runs", "--out", str(target)) == 0
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") >= 2
