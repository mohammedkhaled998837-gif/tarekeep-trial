"""Stock that had been out too long at each of the last month ends."""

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
    """Ten crates out from January, five of them back in March."""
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
            "2026-01-05",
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
            "2026-03-05",
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_each_month_end_reads_the_stock_as_it_stood(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "late-months", "--months", "4", "--over-days", "30") == 0
    reading = json.loads(capsys.readouterr().out)
    months = {point["month"]: point for point in reading["points"]}
    assert months["2026-02"]["quantity"] == 10
    assert months["2026-03"]["quantity"] == 5
    assert months["2026-04"]["quantity"] == 5
    assert months["2026-02"]["value_cents"] == 10_000


def test_the_heaviest_month_end_is_named(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "reports", "late-months", "--months", "4", "--over-days", "30") == 0
    out = capsys.readouterr().out
    assert "heaviest month end: 2026-02, 10 container(s) at 100.00" in out


def test_a_high_threshold_leaves_nothing_late(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "reports", "late-months", "--months", "2", "--over-days", "365") == 0
    assert "nothing was out past 365 day(s)" in capsys.readouterr().out


def test_the_rows_can_be_written_to_csv(
    depot: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "late.csv"
    assert run(depot, "reports", "late-months", "--months", "2", "--out", str(target)) == 0
    body = target.read_text(encoding="utf-8")
    assert "month,lots,containers,value_cents" in body
    assert "2026-04,1,5,50.00" in body
