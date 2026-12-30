"""Who signed off what in a period."""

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
    """One count posted by the supervisor, one period closed by her, a statement issued."""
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
    assert run(db, "parties", "add", "GOOD", "Good Bakery") == 0
    assert (
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "100", "--on", "2026-11-01")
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
            "2026-11-05",
        )
        == 0
    )
    assert (
        run(
            db,
            "statements",
            "generate",
            "--party",
            "GOOD",
            "--from",
            "2026-11-01",
            "--to",
            "2026-11-30",
        )
        == 0
    )
    assert run(db, "periods", "close", "--from", "2026-11-01", "--to", "2026-11-30") == 0
    capsys.readouterr()
    assert count_as(db, "counts", "open", "--type", "CRATE") == 0
    session = capsys.readouterr().out.split()[1]
    assert count_as(db, "counts", "record", session, "--type", "CRATE", "--counted", "100") == 0
    assert count_as(db, "counts", "close", session) == 0
    assert run(db, "counts", "post", session) == 0
    capsys.readouterr()
    return db


def test_the_signoffs_are_counted_per_actor(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "signoff-trail", "--since", "2026-12-01") == 0
    reading = json.loads(capsys.readouterr().out)
    assert [row["actor"] for row in reading["actors"]] == [SIGNER]
    assert reading["actors"][0]["signoffs"] == {
        "counts posted": 1,
        "statements issued": 1,
        "periods closed": 1,
    }
    assert reading["actors"][0]["total"] == 3


def test_a_stretch_with_no_signoff_reads_empty(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(depot, "reports", "signoff-trail", "--since", "2026-01-01", "--until", "2026-01-31")
        == 0
    )
    assert "nobody signed anything off" in capsys.readouterr().out


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "signoffs.csv"
    assert (
        run(
            depot,
            "--json",
            "reports",
            "signoff-trail",
            "--since",
            "2026-12-01",
            "--out",
            str(target),
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 2
