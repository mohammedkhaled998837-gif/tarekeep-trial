"""How much the book changed each day."""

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
    """Three changes on one day, one on another."""
    db = tmp_path / "ledger.sqlite"
    assert entrypoint(["--db", str(db), "actors", "add", SIGNER, "--role", "supervisor"]) == 0
    assert (
        run_at(
            db,
            "2026-12-02T09:00:00+00:00",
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
    assert run_at(db, "2026-12-02T09:00:00+00:00", "parties", "add", "GOOD", "Good Bakery") == 0
    assert (
        run_at(
            db,
            "2026-12-02T09:00:00+00:00",
            "movements",
            "intake",
            "--type",
            "CRATE",
            "--quantity",
            "100",
            "--on",
            "2026-12-02",
        )
        == 0
    )
    assert (
        run_at(
            db,
            "2026-12-05T09:00:00+00:00",
            "movements",
            "issue",
            "--party",
            "GOOD",
            "--type",
            "CRATE",
            "--quantity",
            "4",
            "--on",
            "2026-12-05",
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_the_busiest_day_is_read_first(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "--json", "reports", "audit-load", "--since", "2026-12-01") == 0
    reading = json.loads(capsys.readouterr().out)
    assert reading["days"] == 2
    assert reading["days_detail"][0]["on"] == "2026-12-02"
    assert reading["days_detail"][0]["changes"] == 3
    assert reading["days_detail"][0]["kinds"] == 3
    assert reading["days_detail"][1]["changes"] == 1


def test_a_stretch_with_nothing_recorded_reads_empty(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(depot, "reports", "audit-load", "--since", "2026-11-01", "--until", "2026-11-30") == 0
    )
    assert "nothing was recorded" in capsys.readouterr().out


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "audit.csv"
    assert (
        run(depot, "--json", "reports", "audit-load", "--since", "2026-12-01", "--out", str(target))
        == 0
    )
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 3
