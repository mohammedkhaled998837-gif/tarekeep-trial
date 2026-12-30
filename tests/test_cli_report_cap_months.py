"""How many customers sat past their cap at each month end."""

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
    """A customer capped at 50.00 who took 100.00 of stock in February."""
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
    assert run(db, "parties", "limit", "GOOD", "--deposit-limit", "50.00") == 0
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
            "2026-02-05",
            "--over-cap",
            "big order",
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_the_month_end_names_who_was_past_the_cap(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "cap-months", "--months", "4") == 0
    reading = json.loads(capsys.readouterr().out)
    months = {point["month"]: point for point in reading["points"]}
    assert months["2026-04"]["parties"] == 1
    assert months["2026-04"]["over_cents"] == 5_000
    assert months["2026-04"]["worst"] == "GOOD"
    assert months["2026-03"]["parties"] == 0, "the cap only started when it was agreed"


def test_a_book_inside_its_caps_says_so(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "empty.sqlite"
    assert entrypoint(["--db", str(db), "actors", "add", SIGNER, "--role", "supervisor"]) == 0
    capsys.readouterr()
    assert run(db, "reports", "cap-months", "--months", "2") == 0
    assert "no customer was past their cap" in capsys.readouterr().out
