"""Counts that were opened and never posted."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tarekeep.cli.main import entrypoint

AT = "2026-12-27T09:00:00+00:00"
SIGNER = "Nadia Fouad"
POSTER = "Omar Said"


def run(db: Path, *args: str) -> int:
    return entrypoint(["--db", str(db), "--at", AT, "--actor", SIGNER, *args])


def count_as(db: Path, *args: str) -> int:
    """The counter opens the session; the other supervisor posts what it found."""
    return entrypoint(["--db", str(db), "--at", AT, "--actor", POSTER, *args])


def opened(capsys: pytest.CaptureFixture[str], db: Path, party: str | None = None) -> str:
    """Open a count session and read the id the command printed."""
    args = ["counts", "open", "--type", "CRATE"]
    if party is not None:
        args.extend(["--at-party", party])
    assert count_as(db, *args) == 0
    printed = capsys.readouterr().out
    return printed.split()[1]


@pytest.fixture
def depot(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Path:
    """One count posted, one counted and closed, one still open."""
    db = tmp_path / "ledger.sqlite"
    assert entrypoint(["--db", str(db), "actors", "add", SIGNER, "--role", "supervisor"]) == 0
    assert run(db, "actors", "add", POSTER, "--role", "supervisor") == 0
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
    capsys.readouterr()
    posted = opened(capsys, db)
    assert count_as(db, "counts", "record", posted, "--type", "CRATE", "--counted", "97") == 0
    assert count_as(db, "counts", "close", posted) == 0
    assert run(db, "counts", "post", posted, "--on", "2026-12-20") == 0
    capsys.readouterr()
    closed = opened(capsys, db)
    assert count_as(db, "counts", "record", closed, "--type", "CRATE", "--counted", "99") == 0
    assert count_as(db, "counts", "close", closed) == 0
    opened(capsys, db, "GOOD")
    capsys.readouterr()
    return db


def test_the_sessions_still_waiting_are_listed(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "unposted-counts") == 0
    reading = json.loads(capsys.readouterr().out)
    assert reading["count"] == 2
    assert [session["status"] for session in reading["sessions"]] == ["closed", "open"]
    assert reading["sessions"][0]["variance"] == 2
    assert reading["sessions"][1]["lines"] == 1
    assert reading["sessions"][1]["where"] == "Good Bakery"


def test_the_older_session_is_the_one_that_shows_over_a_threshold(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "unposted-counts", "--over-days", "7") == 0
    assert json.loads(capsys.readouterr().out)["count"] == 0


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "counts.csv"
    assert run(depot, "--json", "reports", "unposted-counts", "--out", str(target)) == 0
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 3
