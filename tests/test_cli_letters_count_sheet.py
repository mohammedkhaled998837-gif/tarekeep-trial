"""The sheet the yard counts pooled stock against."""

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
    """Two pooled types on site, one serial type that a pooled sheet skips."""
    db = tmp_path / "ledger.sqlite"
    assert entrypoint(["--db", str(db), "actors", "add", SIGNER, "--role", "supervisor"]) == 0
    for code, name, tracking in (
        ("CRATE", "Bakery crate", "pooled"),
        ("TRAY", "Bakery tray", "pooled"),
        ("DRUM", "Steel drum", "serial"),
    ):
        assert (
            run(
                db,
                "types",
                "add",
                code,
                name,
                "--tracking",
                tracking,
                "--deposit",
                "5.00",
                "--from",
                "2026-01-01",
            )
            == 0
        )
    assert (
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "100", "--on", "2026-11-01")
        == 0
    )
    capsys.readouterr()
    return db


def test_the_sheet_carries_the_expected_count(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = depot.parent / "sheet.html"
    assert run(depot, "--json", "letters", "count-sheet", "--out", str(target)) == 0
    reading = json.loads(capsys.readouterr().out)
    assert reading["types"] == 2
    assert reading["expected"] == 100
    body = target.read_text(encoding="utf-8")
    assert "Stock count sheet" in body
    assert "CRATE" in body
    assert "COUNTED" in body
    assert "DRUM" not in body


def test_a_party_site_is_named_on_the_sheet(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "parties", "add", "GOOD", "Good Bakery") == 0
    capsys.readouterr()
    target = depot.parent / "party.html"
    assert (
        run(depot, "--json", "letters", "count-sheet", "--at-party", "GOOD", "--out", str(target))
        == 0
    )
    assert json.loads(capsys.readouterr().out)["where"] == "Good Bakery (GOOD)"
    assert "Good Bakery (GOOD)" in target.read_text(encoding="utf-8")
