"""How long the serial-tracked stock lasts."""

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
    """Three crates bought in January: one scrapped, one damaged, one kept."""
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
            "serial",
            "--deposit",
            "5.00",
            "--from",
            "2026-01-01",
        )
        == 0
    )
    for serial in ("CR-1", "CR-2", "CR-3"):
        assert (
            run(db, "containers", "register", serial, "--type", "CRATE", "--acquired", "2026-01-10")
            == 0
        )
    capsys.readouterr()
    assert (
        run(db, "movements", "damage", "--serial", "CR-1", "--type", "CRATE", "--on", "2026-12-05")
        == 0
    )
    assert (
        run(db, "movements", "scrap", "--serial", "CR-2", "--type", "CRATE", "--on", "2026-12-10")
        == 0
    )
    capsys.readouterr()
    return db


def test_the_retired_serials_are_the_ones_counted(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "serial-lifetime", "--since", "2026-12-01") == 0
    reading = json.loads(capsys.readouterr().out)
    assert reading["retired"] == 1
    assert reading["types"][0]["type"] == "CRATE"
    assert reading["types"][0]["retired"] == 1
    assert reading["types"][0]["average_days"] > 300


def test_a_stretch_with_no_retirement_reads_empty(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(depot, "reports", "serial-lifetime", "--since", "2026-11-01", "--until", "2026-11-30")
        == 0
    )
    assert "no serial was retired" in capsys.readouterr().out


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "lifetime.csv"
    assert (
        run(
            depot,
            "--json",
            "reports",
            "serial-lifetime",
            "--since",
            "2026-12-01",
            "--out",
            str(target),
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 2
