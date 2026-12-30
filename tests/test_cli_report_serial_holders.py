"""Which customers are holding the serial-tracked containers."""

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
    """Two drums out with one customer, one drum still on site."""
    db = tmp_path / "ledger.sqlite"
    assert entrypoint(["--db", str(db), "actors", "add", SIGNER, "--role", "supervisor"]) == 0
    assert (
        run(
            db,
            "types",
            "add",
            "DRUM",
            "Steel drum",
            "--tracking",
            "serial",
            "--deposit",
            "5.00",
            "--from",
            "2026-01-01",
        )
        == 0
    )
    assert run(db, "parties", "add", "GOOD", "Good Bakery") == 0
    for serial in ("DR-1", "DR-2", "DR-3"):
        assert (
            run(db, "containers", "register", serial, "--type", "DRUM", "--acquired", "2026-11-01")
            == 0
        )
    capsys.readouterr()
    assert (
        run(
            db,
            "movements",
            "issue",
            "--party",
            "GOOD",
            "--serial",
            "DR-1",
            "--type",
            "DRUM",
            "--on",
            "2026-11-05",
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
            "--serial",
            "DR-2",
            "--type",
            "DRUM",
            "--on",
            "2026-11-05",
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_only_the_serials_out_are_counted(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "--json", "reports", "serial-holders") == 0
    reading = json.loads(capsys.readouterr().out)
    assert reading["serials"] == 2
    assert reading["holders"][0]["party"] == "GOOD"
    assert reading["holders"][0]["type"] == "DRUM"


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "holders.csv"
    assert run(depot, "--json", "reports", "serial-holders", "--out", str(target)) == 0
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 2


def test_the_deposit_behind_the_serials_is_on_the_page(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "serial-holders") == 0
    reading = json.loads(capsys.readouterr().out)
    assert reading["value_cents"] > 0
    assert reading["holders"][0]["value_cents"] > 0
    assert run(depot, "reports", "serial-holders") == 0
    assert "of deposit" in capsys.readouterr().out
