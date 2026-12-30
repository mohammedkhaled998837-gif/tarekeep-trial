"""Movements whose note mentions something."""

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
    """One intake noted as dented, one issue with nothing written."""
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
        run(
            db,
            "movements",
            "intake",
            "--type",
            "CRATE",
            "--quantity",
            "100",
            "--on",
            "2026-12-01",
            "--note",
            "four came in dented",
        )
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
            "2026-12-05",
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_only_the_matching_note_is_read(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run(depot, "--json", "reports", "notes", "--match", "dented", "--since", "2026-12-01") == 0
    )
    reading = json.loads(capsys.readouterr().out)
    assert reading["count"] == 1
    assert reading["notes"][0]["kind"] == "intake"
    assert reading["notes"][0]["note"] == "four came in dented"


def test_a_word_nobody_wrote_reads_empty(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "reports", "notes", "--match", "broken", "--since", "2026-12-01") == 0
    assert "mentions 'broken'" in capsys.readouterr().out


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "notes.csv"
    assert (
        run(
            depot,
            "--json",
            "reports",
            "notes",
            "--match",
            "dented",
            "--since",
            "2026-12-01",
            "--out",
            str(target),
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 2
