"""Entries written down days after the day they happened."""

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
    """One intake entered the day it happened, one written four days later."""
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
    assert (
        run_at(
            db,
            "2026-12-02T09:00:00+00:00",
            "movements",
            "intake",
            "--type",
            "CRATE",
            "--quantity",
            "40",
            "--on",
            "2026-12-02",
        )
        == 0
    )
    assert (
        run_at(
            db,
            "2026-12-09T09:00:00+00:00",
            "movements",
            "intake",
            "--type",
            "CRATE",
            "--quantity",
            "60",
            "--on",
            "2026-12-05",
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_the_late_entry_is_the_one_read(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "--json", "reports", "movement-lag", "--since", "2026-12-01") == 0
    reading = json.loads(capsys.readouterr().out)
    assert reading["count"] == 1
    assert reading["worst_days"] == 4
    assert reading["entries"][0]["occurred_on"] == "2026-12-05"
    assert reading["entries"][0]["recorded_on"] == "2026-12-09"


def test_a_threshold_hides_the_short_lag(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run(depot, "--json", "reports", "movement-lag", "--since", "2026-12-01", "--min-days", "10")
        == 0
    )
    assert json.loads(capsys.readouterr().out)["count"] == 0


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "lag.csv"
    assert (
        run(
            depot,
            "--json",
            "reports",
            "movement-lag",
            "--since",
            "2026-12-01",
            "--out",
            str(target),
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 2
