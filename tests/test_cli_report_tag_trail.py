"""Labels put on and taken off customers in a period."""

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
    """One label put on and taken off again."""
    db = tmp_path / "ledger.sqlite"
    assert entrypoint(["--db", str(db), "actors", "add", SIGNER, "--role", "supervisor"]) == 0
    assert run(db, "parties", "add", "GOOD", "Good Bakery") == 0
    assert run(db, "parties", "tag", "GOOD", "north") == 0
    assert run(db, "parties", "untag", "GOOD", "north") == 0
    capsys.readouterr()
    return db


def test_the_label_changes_are_read(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "--json", "reports", "tag-trail", "--since", "2026-12-01") == 0
    reading = json.loads(capsys.readouterr().out)
    assert reading["count"] == 2
    assert reading["changes"][0]["change"] == "removed"
    assert reading["changes"][1]["change"] == "added"
    assert all(change["tag"] == "north" for change in reading["changes"])
    assert all(change["party"] == "GOOD" for change in reading["changes"])


def test_a_stretch_with_no_change_reads_empty(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "reports", "tag-trail", "--since", "2026-11-01", "--until", "2026-11-30") == 0
    assert "no label changed" in capsys.readouterr().out


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "tags.csv"
    assert (
        run(depot, "--json", "reports", "tag-trail", "--since", "2026-12-01", "--out", str(target))
        == 0
    )
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 3
