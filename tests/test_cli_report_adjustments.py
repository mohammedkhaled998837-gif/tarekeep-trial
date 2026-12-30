"""Stock the ledger moved without a container changing hands."""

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
    """One count that came up three crates short, posted by the supervisor."""
    db = tmp_path / "ledger.sqlite"
    assert entrypoint(["--db", str(db), "actors", "add", SIGNER, "--role", "supervisor"]) == 0
    assert run(db, "actors", "add", COUNTER, "--role", "supervisor") == 0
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
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "100", "--on", "2026-12-01")
        == 0
    )
    capsys.readouterr()
    assert count_as(db, "counts", "open", "--type", "CRATE") == 0
    session = capsys.readouterr().out.split()[1]
    assert count_as(db, "counts", "record", session, "--type", "CRATE", "--counted", "97") == 0
    assert count_as(db, "counts", "close", session) == 0
    assert run(db, "counts", "post", session, "--on", "2026-12-10") == 0
    capsys.readouterr()
    return db


def test_the_posted_variance_is_the_adjustment(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "adjustments", "--since", "2026-12-01") == 0
    reading = json.loads(capsys.readouterr().out)
    assert reading["count"] == 1
    assert reading["delta"] == -3
    assert reading["adjustments"][0]["type"] == "CRATE"
    assert reading["adjustments"][0]["delta"] == -3
    assert reading["adjustments"][0]["actor"] == SIGNER


def test_a_stretch_with_no_adjustment_reads_empty(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(depot, "reports", "adjustments", "--since", "2026-11-01", "--until", "2026-11-30") == 0
    )
    assert "no adjustment was written" in capsys.readouterr().out


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "adjustments.csv"
    assert (
        run(
            depot, "--json", "reports", "adjustments", "--since", "2026-12-01", "--out", str(target)
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 2
