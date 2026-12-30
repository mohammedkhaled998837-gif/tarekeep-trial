"""Days in a stretch with nothing written down."""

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
    """Something moved on two of the five days read."""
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
            "2026-12-04",
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_the_quiet_days_are_the_ones_listed(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "--json",
            "reports",
            "movement-gaps",
            "--since",
            "2026-12-01",
            "--until",
            "2026-12-05",
        )
        == 0
    )
    reading = json.loads(capsys.readouterr().out)
    assert reading["days"] == 5
    assert reading["busy_days"] == 2
    assert [gap["on"] for gap in reading["gaps"]] == [
        "2026-12-02",
        "2026-12-03",
        "2026-12-05",
    ]
    assert reading["gaps"][0]["weekday"] == "Wednesday"


def test_a_stretch_that_is_all_quiet_reads_every_day(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "--json",
            "reports",
            "movement-gaps",
            "--since",
            "2026-11-01",
            "--until",
            "2026-11-03",
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["quiet_days"] == 3


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "gaps.csv"
    assert (
        run(
            depot,
            "--json",
            "reports",
            "movement-gaps",
            "--since",
            "2026-12-01",
            "--until",
            "2026-12-05",
            "--out",
            str(target),
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 4
