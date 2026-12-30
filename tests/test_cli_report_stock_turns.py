"""How many times the stock on the shelf went out."""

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
    """Crates going out steadily, trays barely moving."""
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
    for code, quantity in (("CRATE", "40"), ("TRAY", "60")):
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
            "20",
            "--on",
            "2026-12-05",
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
            "2026-12-06",
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_the_busiest_type_is_read_first(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "--json", "reports", "stock-turns", "--since", "2026-12-01") == 0
    reading = json.loads(capsys.readouterr().out)
    assert [row["type"] for row in reading["types"]] == ["CRATE", "TRAY"]
    assert reading["types"][0]["on_site"] == 20
    assert reading["types"][0]["turns"] == 1.0
    assert reading["types"][1]["turns"] == 0.09


def test_a_stretch_with_no_issue_still_reads_the_shelf(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "--json",
            "reports",
            "stock-turns",
            "--since",
            "2026-11-01",
            "--until",
            "2026-11-30",
        )
        == 0
    )
    reading = json.loads(capsys.readouterr().out)
    assert reading["types"][0]["issued"] == 0
    assert reading["types"][0]["turns"] == 0.0


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "turns.csv"
    assert (
        run(
            depot, "--json", "reports", "stock-turns", "--since", "2026-12-01", "--out", str(target)
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 3


def test_the_shelf_read_is_the_one_at_the_end_of_the_period(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Turns divide the issues by the shelf on the day the period ends, not the shelf today."""
    assert (
        run(
            depot,
            "movements",
            "issue",
            "--party",
            "GOOD",
            "--type",
            "CRATE",
            "--quantity",
            "10",
            "--on",
            "2026-12-20",
        )
        == 0
    )
    capsys.readouterr()
    assert (
        run(
            depot,
            "--json",
            "reports",
            "stock-turns",
            "--since",
            "2026-12-01",
            "--until",
            "2026-12-10",
        )
        == 0
    )
    early = json.loads(capsys.readouterr().out)
    crate = next(row for row in early["types"] if row["type"] == "CRATE")
    assert crate["issued"] == 20
    assert crate["on_site"] == 20
    assert (
        run(
            depot,
            "--json",
            "reports",
            "stock-turns",
            "--since",
            "2026-12-01",
            "--until",
            "2026-12-24",
        )
        == 0
    )
    late = json.loads(capsys.readouterr().out)
    crate = next(row for row in late["types"] if row["type"] == "CRATE")
    assert crate["issued"] == 30
    assert crate["on_site"] == 10
