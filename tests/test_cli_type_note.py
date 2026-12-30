"""The note on a container type: the thing the code cannot say."""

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
def depot(tmp_path: Path) -> Path:
    """One crate type with no note on it yet."""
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
    return db


def test_a_note_can_be_written_and_read_back(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "types", "note", "CRATE", "red 20 litre crates, stack two high") == 0
    assert "red 20 litre crates" in capsys.readouterr().out
    assert run(depot, "types", "show", "CRATE") == 0
    assert "red 20 litre crates, stack two high" in capsys.readouterr().out


def test_the_note_reaches_the_json_surface(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "types", "note", "CRATE", "blue lids") == 0
    capsys.readouterr()
    assert run(depot, "--json", "types", "show", "CRATE") == 0
    assert json.loads(capsys.readouterr().out)["type"]["note"] == "blue lids"


def test_a_note_that_stopped_being_true_can_be_cleared(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "types", "note", "CRATE", "blue lids") == 0
    capsys.readouterr()
    assert run(depot, "types", "note", "CRATE", "") == 0
    assert "(no note)" in capsys.readouterr().out
    assert run(depot, "--json", "types", "show", "CRATE") == 0
    assert json.loads(capsys.readouterr().out)["type"]["note"] is None


def test_a_renamed_type_keeps_its_note(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "types", "note", "CRATE", "blue lids") == 0
    capsys.readouterr()
    assert run(depot, "types", "rename", "CRATE", "Bakery crate, large") == 0
    capsys.readouterr()
    assert run(depot, "--json", "types", "show", "CRATE") == 0
    assert json.loads(capsys.readouterr().out)["type"]["note"] == "blue lids"


def test_a_note_too_long_to_read_is_refused(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "types", "note", "CRATE", "x" * 301) != 0
    assert "at most 300 characters" in capsys.readouterr().err


def test_an_unknown_type_is_refused(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "types", "note", "KEG", "steel") != 0
    assert "no container type" in capsys.readouterr().err
