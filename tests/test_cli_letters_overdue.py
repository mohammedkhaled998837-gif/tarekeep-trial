"""The work list for stock that has been out too long."""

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
    """One lot out since October, one since last week."""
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
    assert run(db, "parties", "add", "NEW", "New Bakery") == 0
    assert (
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "100", "--on", "2026-10-01")
        == 0
    )
    assert (
        run(
            db,
            "movements",
            "issue",
            "--party",
            "OLD",
            "--type",
            "CRATE",
            "--quantity",
            "4",
            "--on",
            "2026-10-05",
        )
        == 0
    )
    assert (
        run(
            db,
            "movements",
            "issue",
            "--party",
            "NEW",
            "--type",
            "CRATE",
            "--quantity",
            "6",
            "--on",
            "2026-12-20",
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_only_the_old_lot_is_chased(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "overdue.html"
    assert (
        run(depot, "--json", "letters", "overdue", "--over-days", "30", "--out", str(target)) == 0
    )
    reading = json.loads(capsys.readouterr().out)
    assert reading["lots"] == 1
    assert reading["quantity"] == 4
    body = target.read_text(encoding="utf-8")
    assert "Stock to chase" in body
    assert "OLD" in body
    assert "NEW" not in body


def test_a_sheet_dated_before_the_crates_came_back_still_chases_them(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The sheet is drawn for its day: a return taken later does not clear the chase."""
    assert (
        run(
            depot,
            "movements",
            "return",
            "--party",
            "OLD",
            "--type",
            "CRATE",
            "--quantity",
            "4",
            "--on",
            "2026-12-20",
        )
        == 0
    )
    capsys.readouterr()
    target = depot.parent / "dated.html"
    assert (
        run(
            depot,
            "--json",
            "letters",
            "overdue",
            "--over-days",
            "30",
            "--on",
            "2026-12-10",
            "--out",
            str(target),
        )
        == 0
    )
    reading = json.loads(capsys.readouterr().out)
    assert reading["lots"] == 1
    assert reading["quantity"] == 4
    assert "OLD" in target.read_text(encoding="utf-8")
