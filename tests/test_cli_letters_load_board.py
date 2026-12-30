"""The board the yard loads from on the day of the pickups."""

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
    """Two customers promised stock for the second of January."""
    db = tmp_path / "ledger.sqlite"
    assert entrypoint(["--db", str(db), "actors", "add", SIGNER, "--role", "supervisor"]) == 0
    for code, name in (("CRATE", "Bakery crate"), ("TRAY", "Bakery tray")):
        assert (
            run(
                db,
                "types",
                "add",
                code,
                name,
                "--tracking",
                "pooled",
                "--deposit",
                "5.00",
                "--from",
                "2026-01-01",
            )
            == 0
        )
    for code, name in (("GOOD", "Good Bakery"), ("SPOT", "Corner Shop")):
        assert run(db, "parties", "add", code, name) == 0
    for code, quantity in (("CRATE", "100"), ("TRAY", "100")):
        assert (
            run(
                db,
                "movements",
                "intake",
                "--type",
                code,
                "--quantity",
                quantity,
                "--on",
                "2026-12-01",
            )
            == 0
        )
    for party, type_code, quantity in (
        ("GOOD", "CRATE", "6"),
        ("GOOD", "TRAY", "4"),
        ("SPOT", "CRATE", "3"),
    ):
        assert (
            run(
                db,
                "reservations",
                "add",
                party,
                type_code,
                "--quantity",
                quantity,
                "--pickup",
                "2027-01-02",
            )
            == 0
        )
    capsys.readouterr()
    return db


def test_the_day_is_totalled_by_customer_and_by_type(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    target = tmp_path / "board.html"
    assert (
        run(depot, "--json", "letters", "load-board", "--on", "2027-01-02", "--out", str(target))
        == 0
    )
    reading = json.loads(capsys.readouterr().out)
    assert reading["containers"] == 13
    assert [item["party"] for item in reading["customers"]] == ["GOOD", "SPOT"]
    assert {item["type"]: item["quantity"] for item in reading["types"]} == {
        "CRATE": 9,
        "TRAY": 4,
    }
    page = target.read_text(encoding="utf-8")
    assert "Good Bakery" in page
    assert "CRATE" in page


def test_a_day_with_no_promise_reads_empty(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    target = tmp_path / "quiet.html"
    assert (
        run(depot, "--json", "letters", "load-board", "--on", "2027-01-09", "--out", str(target))
        == 0
    )
    assert json.loads(capsys.readouterr().out)["containers"] == 0
    assert "Nothing is promised for collection today" in target.read_text(encoding="utf-8")
