"""Actors nobody has heard from."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tarekeep.cli.main import entrypoint

AT = "2026-12-27T09:00:00+00:00"
SIGNER = "Nadia Fouad"
IDLE = "Omar Said"


def run(db: Path, *args: str) -> int:
    return entrypoint(["--db", str(db), "--at", AT, "--actor", SIGNER, *args])


@pytest.fixture
def depot(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Path:
    """One supervisor who records things and one account that never does."""
    db = tmp_path / "ledger.sqlite"
    assert entrypoint(["--db", str(db), "actors", "add", SIGNER, "--role", "supervisor"]) == 0
    assert run(db, "actors", "add", IDLE, "--role", "auditor") == 0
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
    capsys.readouterr()
    return db


def test_the_account_that_never_recorded_is_read_first(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "quiet-actors") == 0
    reading = json.loads(capsys.readouterr().out)
    assert [row["actor"] for row in reading["actors"]] == [IDLE, SIGNER]
    assert reading["actors"][0]["records"] == 0
    assert reading["actors"][0]["last_on"] is None
    assert reading["silent"] == 1


def test_a_threshold_keeps_the_never_recorded(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "quiet-actors", "--over-days", "30") == 0
    assert [row["actor"] for row in json.loads(capsys.readouterr().out)["actors"]] == [IDLE]


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "actors.csv"
    assert run(depot, "--json", "reports", "quiet-actors", "--out", str(target)) == 0
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 3
