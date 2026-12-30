"""How long the stock that came back had been out, month by month."""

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
    """Ten crates out for twenty days in February, five out for ten in March."""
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
            "2026-02-01",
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
            "10",
            "--on",
            "2026-02-21",
        )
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
            "2026-03-01",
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
            "2026-03-11",
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_each_month_carries_the_wait_of_what_came_back(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "return-lag-months", "--since", "2026-02-01") == 0
    reading = json.loads(capsys.readouterr().out)
    months = {point["month"]: point for point in reading["points"]}
    assert months["2026-02"]["quantity"] == 10
    assert months["2026-02"]["average_days"] == 20
    assert months["2026-03"]["quantity"] == 5
    assert months["2026-03"]["average_days"] == 10


def test_the_stretch_is_averaged_by_container(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "reports", "return-lag-months", "--since", "2026-02-01") == 0
    out = capsys.readouterr().out
    assert "15 container(s) came back over 2 month(s), 17 day(s) on average" in out
