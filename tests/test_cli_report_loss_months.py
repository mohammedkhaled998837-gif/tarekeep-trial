"""What the pool lost each month, and what it cost."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tarekeep.cli.main import entrypoint

AT = "2026-03-20T09:00:00+00:00"
SIGNER = "Nadia Fouad"


def run(db: Path, *args: str) -> int:
    return entrypoint(["--db", str(db), "--at", AT, "--actor", SIGNER, *args])


@pytest.fixture
def depot(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Path:
    """Three crates lost in January and one in February."""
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
            "20",
            "--on",
            "2026-01-03",
        )
        == 0
    )
    assert (
        run(
            db,
            "movements",
            "loss",
            "--party",
            "GOOD",
            "--type",
            "CRATE",
            "--quantity",
            "3",
            "--on",
            "2026-01-20",
        )
        == 0
    )
    assert (
        run(
            db,
            "movements",
            "loss",
            "--party",
            "GOOD",
            "--type",
            "CRATE",
            "--quantity",
            "1",
            "--on",
            "2026-02-20",
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_each_month_carries_what_left_and_what_it_cost(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "loss-months", "--months", "3") == 0
    reading = json.loads(capsys.readouterr().out)
    months = {point["month"]: point for point in reading["points"]}
    assert months["2026-01"]["quantity"] == 3
    assert months["2026-01"]["value_cents"] == 3000
    assert months["2026-02"]["quantity"] == 1
    assert months["2026-02"]["value_cents"] == 1000
    assert reading["quantity"] == 4
    assert reading["value_cents"] == 4000


def test_the_worst_month_is_named_with_the_stretch_behind_it(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "reports", "loss-months", "--months", "3") == 0
    out = capsys.readouterr().out
    assert "worst month: 2026-01, 3 container(s) at 30.00" in out
    assert "4 container(s) over the stretch, 40.00" in out


def test_a_stretch_that_lost_nothing_says_so(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "quiet.sqlite"
    assert entrypoint(["--db", str(db), "actors", "add", SIGNER, "--role", "supervisor"]) == 0
    capsys.readouterr()
    assert run(db, "reports", "loss-months", "--months", "2") == 0
    assert "nothing left the pool" in capsys.readouterr().out
