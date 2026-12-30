"""Every change to an operator setting."""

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
    """One setting written twice, so the second change has a before."""
    db = tmp_path / "ledger.sqlite"
    assert entrypoint(["--db", str(db), "actors", "add", SIGNER, "--role", "supervisor"]) == 0
    assert run_at(db, "2026-12-02T09:00:00+00:00", "reports", "set", "aged_loss.days", "30") == 0
    assert run_at(db, "2026-12-10T09:00:00+00:00", "reports", "set", "aged_loss.days", "45") == 0
    capsys.readouterr()
    return db


def test_each_change_carries_what_it_was(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "--json", "reports", "setting-trail", "--since", "2026-12-01") == 0
    reading = json.loads(capsys.readouterr().out)
    assert reading["count"] == 2
    newest, first = reading["changes"]
    assert newest["key"] == "aged_loss.days"
    assert newest["was"] == "30"
    assert newest["now"] == "45"
    assert first["was"] == "120"
    assert first["now"] == "30"


def test_a_stretch_with_no_change_reads_empty(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(depot, "reports", "setting-trail", "--since", "2026-11-01", "--until", "2026-11-30")
        == 0
    )
    assert "no setting changed" in capsys.readouterr().out


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "settings.csv"
    assert (
        run(
            depot,
            "--json",
            "reports",
            "setting-trail",
            "--since",
            "2026-12-01",
            "--out",
            str(target),
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 3
