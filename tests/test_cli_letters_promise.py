"""The note that confirms a promise to a customer."""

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
    """A promise of six crates for a day still to come."""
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
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "100", "--on", "2026-12-01")
        == 0
    )
    capsys.readouterr()
    assert (
        run_at(
            db,
            "2026-12-15T09:00:00+00:00",
            "reservations",
            "add",
            "GOOD",
            "CRATE",
            "--quantity",
            "6",
            "--pickup",
            "2026-12-30",
            "--hold-until",
            "2027-01-02",
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_the_note_states_the_promise(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "--json", "reservations", "list", "--party", "GOOD") == 0
    reservation = json.loads(capsys.readouterr().out)["reservations"][0]["id"]
    target = depot.parent / "promise.html"
    assert run(depot, "--json", "letters", "promise", reservation, "--out", str(target)) == 0
    reading = json.loads(capsys.readouterr().out)
    assert reading["party"] == "GOOD"
    assert reading["pickup_day"] == "2026-12-30"
    body = target.read_text(encoding="utf-8")
    assert "Stock promised" in body
    assert "2026-12-30" in body
    assert "30.00" in body
