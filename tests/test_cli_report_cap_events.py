"""Deposit caps that changed in a period."""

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
    """A cap put on in November, raised in December, then lifted."""
    db = tmp_path / "ledger.sqlite"
    assert entrypoint(["--db", str(db), "actors", "add", SIGNER, "--role", "supervisor"]) == 0
    assert run(db, "parties", "add", "GOOD", "Good Bakery") == 0
    assert (
        run_at(
            db,
            "2026-11-01T09:00:00+00:00",
            "parties",
            "limit",
            "GOOD",
            "--deposit-limit",
            "100.00",
            "--from",
            "2026-11-01",
        )
        == 0
    )
    assert (
        run_at(
            db,
            "2026-12-05T09:00:00+00:00",
            "parties",
            "limit",
            "GOOD",
            "--deposit-limit",
            "150.00",
            "--from",
            "2026-12-05",
            "--note",
            "bigger orders",
        )
        == 0
    )
    assert (
        run_at(
            db,
            "2026-12-20T09:00:00+00:00",
            "parties",
            "limit",
            "GOOD",
            "--clear",
            "--from",
            "2026-12-20",
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_each_change_shows_what_it_moved_from(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "cap-events", "--since", "2026-12-01") == 0
    reading = json.loads(capsys.readouterr().out)
    assert reading["count"] == 2
    lifted, raised = reading["events"]
    assert lifted["was_cents"] == 15000
    assert lifted["now_cents"] is None
    assert raised["was_cents"] == 10000
    assert raised["now_cents"] == 15000
    assert raised["note"] == "bigger orders"


def test_a_stretch_with_no_change_reads_empty(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(depot, "reports", "cap-events", "--since", "2026-10-01", "--until", "2026-10-31") == 0
    )
    assert "no cap changed" in capsys.readouterr().out


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "caps.csv"
    assert (
        run(depot, "--json", "reports", "cap-events", "--since", "2026-12-01", "--out", str(target))
        == 0
    )
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 3
