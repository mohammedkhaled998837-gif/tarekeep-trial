"""What each type was asked for, month by month."""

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
    """Crates asked for in two months, trays in one."""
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
    assert run(db, "parties", "add", "GOOD", "Good Bakery") == 0
    for code, quantity in (("CRATE", "100"), ("TRAY", "50")):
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
                "2026-10-01",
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
            "6",
            "--on",
            "2026-10-05",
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
            "--type",
            "TRAY",
            "--quantity",
            "5",
            "--on",
            "2026-11-06",
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_each_month_carries_its_demand(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "--json", "reports", "type-demand", "--since", "2026-10-01") == 0
    reading = json.loads(capsys.readouterr().out)
    assert next(point["month"] for point in reading["points"]) == "2026-11"
    assert reading["points"][0]["type"] == "CRATE"
    assert reading["points"][0]["quantity"] == 4
    assert len(reading["points"]) == 3


def test_one_type_narrows_the_read(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run(depot, "--json", "reports", "type-demand", "--since", "2026-10-01", "--type", "TRAY")
        == 0
    )
    reading = json.loads(capsys.readouterr().out)
    assert [point["type"] for point in reading["points"]] == ["TRAY"]


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "demand.csv"
    assert (
        run(
            depot, "--json", "reports", "type-demand", "--since", "2026-10-01", "--out", str(target)
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 4
