"""How long a customer kept the first stock they took."""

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
    """One customer back after ten days, one who never brought anything back."""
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
    assert run(db, "parties", "add", "SLOW", "Slow Cafe") == 0
    assert (
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "100", "--on", "2026-01-02")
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
            "5",
            "--on",
            "2026-01-10",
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
            "2026-01-20",
        )
        == 0
    )
    assert (
        run(
            db,
            "movements",
            "issue",
            "--party",
            "SLOW",
            "--type",
            "CRATE",
            "--quantity",
            "2",
            "--on",
            "2026-01-12",
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_the_first_round_is_measured_from_issue_to_return(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "first-return") == 0
    reading = json.loads(capsys.readouterr().out)
    rows = {row["party"]: row for row in reading["rows"]}
    assert rows["GOOD"]["days"] == 10
    assert rows["GOOD"]["first_return_on"] == "2026-01-20"
    assert rows["SLOW"]["days"] is None
    assert reading["never_returned"] == 1


def test_the_ones_who_never_came_back_come_first(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "first-return") == 0
    reading = json.loads(capsys.readouterr().out)
    assert reading["rows"][0]["party"] == "SLOW"


def test_the_page_counts_the_ones_who_came_back(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "reports", "first-return") == 0
    out = capsys.readouterr().out
    assert "1 customer(s) have never brought anything back" in out
    assert "1 customer(s) came back, 10 day(s) on average" in out
