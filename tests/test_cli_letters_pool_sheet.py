"""The sheet that goes on the wall beside the gate."""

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
    """One type with stock on site and out."""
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
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "100", "--on", "2026-12-01")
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
            "2026-12-02",
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_the_sheet_splits_on_site_from_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "pool.html"
    assert run(depot, "--json", "letters", "pool-sheet", "--out", str(target)) == 0
    reading = json.loads(capsys.readouterr().out)
    assert reading["on_site"] == 96
    assert reading["out"] == 4
    body = target.read_text(encoding="utf-8")
    assert "What the pool holds" in body
    assert "96" in body
    assert "CRATE" in body
