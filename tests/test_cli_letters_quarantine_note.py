"""The note that goes with a customer's containers that are out of service."""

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
    """Two kegs out with a bakery, one of them damaged and quarantined."""
    db = tmp_path / "ledger.sqlite"
    assert entrypoint(["--db", str(db), "actors", "add", SIGNER, "--role", "supervisor"]) == 0
    assert (
        run(
            db,
            "types",
            "add",
            "KEG",
            "Beer keg",
            "--tracking",
            "serial",
            "--deposit",
            "30.00",
            "--from",
            "2026-01-01",
        )
        == 0
    )
    assert run(db, "parties", "add", "GOOD", "Good Bakery") == 0
    for serial in ("KEG-1001", "KEG-1002"):
        assert run(db, "containers", "register", serial, "--type", "KEG") == 0
    assert (
        run(
            db,
            "movements",
            "issue",
            "--party",
            "GOOD",
            "--type",
            "KEG",
            "--serial",
            "KEG-1001",
            "--serial",
            "KEG-1002",
            "--on",
            "2026-12-02",
        )
        == 0
    )
    assert (
        run(
            db,
            "movements",
            "damage",
            "--party",
            "GOOD",
            "--type",
            "KEG",
            "--serial",
            "KEG-1002",
            "--on",
            "2026-12-10",
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_the_damaged_container_is_named(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    target = tmp_path / "note.html"
    assert (
        run(
            depot,
            "--json",
            "letters",
            "quarantine-note",
            "--party",
            "GOOD",
            "--on",
            "2026-12-20",
            "--out",
            str(target),
        )
        == 0
    )
    reading = json.loads(capsys.readouterr().out)
    assert reading["containers"] == 1
    assert reading["oldest_days"] == 10
    assert reading["lines"][0]["serial"] == "KEG-1002"
    page = target.read_text(encoding="utf-8")
    assert "KEG-1002" in page
    assert "Good Bakery" in page


def test_a_customer_with_nothing_out_of_service_reads_empty(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    target = tmp_path / "clean.html"
    assert (
        run(
            depot,
            "--json",
            "letters",
            "quarantine-note",
            "--party",
            "GOOD",
            "--on",
            "2026-12-05",
            "--out",
            str(target),
        )
        == 0
    )
    reading = json.loads(capsys.readouterr().out)
    assert reading["containers"] == 0
    assert "Nothing of yours is out of service" in target.read_text(encoding="utf-8")
