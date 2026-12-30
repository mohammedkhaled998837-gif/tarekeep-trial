"""Which container types have not been counted lately."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tarekeep.cli.main import entrypoint

AT = "2026-12-27T09:00:00+00:00"
SIGNER = "Nadia Fouad"
COUNTER = "Omar Said"


def run(db: Path, *args: str) -> int:
    return entrypoint(["--db", str(db), "--at", AT, "--actor", SIGNER, *args])


def count_as(db: Path, *args: str) -> int:
    return entrypoint(["--db", str(db), "--at", AT, "--actor", COUNTER, *args])


@pytest.fixture
def depot(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Path:
    """Crates counted once, trays never."""
    db = tmp_path / "ledger.sqlite"
    assert entrypoint(["--db", str(db), "actors", "add", SIGNER, "--role", "supervisor"]) == 0
    assert run(db, "actors", "add", COUNTER, "--role", "supervisor") == 0
    for code, name in (("CRATE", "Bakery crate"), ("TRAY", "Bakery tray")):
        assert (
            run(
                db,
                "types",
                "add",
                code,
                name,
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
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "100", "--on", "2026-12-01")
        == 0
    )
    capsys.readouterr()
    assert count_as(db, "counts", "open", "--type", "CRATE") == 0
    session = capsys.readouterr().out.split()[1]
    assert count_as(db, "counts", "record", session, "--type", "CRATE", "--counted", "100") == 0
    assert count_as(db, "counts", "close", session) == 0
    assert run(db, "counts", "post", session, "--on", "2026-12-20") == 0
    capsys.readouterr()
    return db


def test_the_type_nobody_counted_is_read_first(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "count-coverage") == 0
    reading = json.loads(capsys.readouterr().out)
    assert [row["type"] for row in reading["types"]] == ["TRAY", "CRATE"]
    assert reading["types"][0]["days"] is None
    assert reading["types"][1]["days"] == 0
    assert reading["never_counted"] == 1


def test_a_threshold_keeps_the_stale_types(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "--json", "reports", "count-coverage", "--over-days", "30") == 0
    assert [row["type"] for row in json.loads(capsys.readouterr().out)["types"]] == ["TRAY"]


def test_a_day_before_the_count_was_posted_reads_the_type_as_never_counted(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A count posted on the 20th had not happened on the 15th."""
    assert run(depot, "--json", "reports", "count-coverage", "--as-of", "2026-12-15") == 0
    early = json.loads(capsys.readouterr().out)
    assert early["never_counted"] == 2
    assert [row["type"] for row in early["types"]] == ["CRATE", "TRAY"]
    assert run(depot, "--json", "reports", "count-coverage", "--as-of", "2026-12-27") == 0
    late = json.loads(capsys.readouterr().out)
    assert late["never_counted"] == 1
    assert [row["type"] for row in late["types"]] == ["TRAY", "CRATE"]


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "coverage.csv"
    assert run(depot, "--json", "reports", "count-coverage", "--out", str(target)) == 0
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 3
