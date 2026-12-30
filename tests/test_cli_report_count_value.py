"""What the count variances came to in money."""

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
    """A count at a bakery's site two crates short."""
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
            "20",
            "--on",
            "2026-12-02",
        )
        == 0
    )
    capsys.readouterr()
    assert count_as(db, "counts", "open", "--at-party", "GOOD", "--type", "CRATE") == 0
    session = capsys.readouterr().out.split()[1]
    assert count_as(db, "counts", "record", session, "--type", "CRATE", "--counted", "18") == 0
    assert count_as(db, "counts", "close", session) == 0
    assert run(db, "counts", "post", session) == 0
    capsys.readouterr()
    return db


def test_the_variance_is_valued_at_the_rate(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "count-value", "--since", "2026-12-01") == 0
    reading = json.loads(capsys.readouterr().out)
    assert reading["short_cents"] == -1000
    assert reading["long_cents"] == 0
    line = reading["lines"][0]
    assert line["party"] == "GOOD"
    assert line["variance"] == -2
    assert line["value_cents"] == -1000


def test_a_stretch_with_no_posted_count_reads_empty(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(depot, "reports", "count-value", "--since", "2026-11-01", "--until", "2026-11-30") == 0
    )
    assert "no count variance was posted" in capsys.readouterr().out


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "values.csv"
    assert (
        run(
            depot,
            "--json",
            "reports",
            "count-value",
            "--since",
            "2026-12-01",
            "--out",
            str(target),
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 2
