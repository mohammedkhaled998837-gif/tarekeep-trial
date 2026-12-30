"""How long a count sits between closing and being posted."""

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
    """A count closed on the tenth and posted on the twentieth."""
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
    assert (
        entrypoint(
            [
                "--db",
                str(db),
                "--at",
                "2026-12-05T09:00:00+00:00",
                "--actor",
                COUNTER,
                "counts",
                "open",
                "--type",
                "CRATE",
            ]
        )
        == 0
    )
    session = capsys.readouterr().out.split()[1]
    assert (
        entrypoint(
            [
                "--db",
                str(db),
                "--at",
                "2026-12-05T09:00:00+00:00",
                "--actor",
                COUNTER,
                "counts",
                "record",
                session,
                "--type",
                "CRATE",
                "--counted",
                "98",
            ]
        )
        == 0
    )
    assert (
        entrypoint(
            [
                "--db",
                str(db),
                "--at",
                "2026-12-10T09:00:00+00:00",
                "--actor",
                COUNTER,
                "counts",
                "close",
                session,
            ]
        )
        == 0
    )
    capsys.readouterr()
    assert (
        entrypoint(
            [
                "--db",
                str(db),
                "--at",
                "2026-12-20T09:00:00+00:00",
                "--actor",
                SIGNER,
                "counts",
                "post",
                session,
            ]
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_the_wait_before_posting_is_read(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "--json", "reports", "count-post-lag", "--since", "2026-12-01") == 0
    reading = json.loads(capsys.readouterr().out)
    assert reading["count"] == 1
    assert reading["longest_days"] == 10
    assert reading["counts"][0]["where"] == "the depot"


def test_a_stretch_with_no_posted_count_reads_empty(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(depot, "reports", "count-post-lag", "--since", "2026-11-01", "--until", "2026-11-30")
        == 0
    )
    assert "no count was posted" in capsys.readouterr().out


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "lags.csv"
    assert (
        run(
            depot,
            "--json",
            "reports",
            "count-post-lag",
            "--since",
            "2026-12-01",
            "--out",
            str(target),
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 2
