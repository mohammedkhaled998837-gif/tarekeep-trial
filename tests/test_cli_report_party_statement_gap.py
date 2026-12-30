"""Customers whose movements never got a statement."""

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
    """One customer statemented for November, one left without one."""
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
    assert run(db, "parties", "add", "SLOW", "Slow Bakery") == 0
    assert (
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "100", "--on", "2026-11-01")
        == 0
    )
    for code, quantity in (("GOOD", "4"), ("SLOW", "9")):
        assert (
            run(
                db,
                "movements",
                "issue",
                "--party",
                code,
                "--type",
                "CRATE",
                "--quantity",
                quantity,
                "--on",
                "2026-11-05",
            )
            == 0
        )
    assert (
        run(
            db,
            "statements",
            "generate",
            "--party",
            "GOOD",
            "--from",
            "2026-11-01",
            "--to",
            "2026-11-30",
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_the_customer_nobody_wrote_to_is_named(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "--json",
            "reports",
            "party-statement-gap",
            "--since",
            "2026-11-01",
            "--until",
            "2026-11-30",
        )
        == 0
    )
    reading = json.loads(capsys.readouterr().out)
    assert reading["parties"] == 1
    assert reading["gaps"][0]["party"] == "SLOW"
    assert reading["gaps"][0]["movements"] == 1
    assert reading["gaps"][0]["quantity"] == 9


def test_a_period_with_no_movements_reads_empty(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "reports",
            "party-statement-gap",
            "--since",
            "2026-10-01",
            "--until",
            "2026-10-31",
        )
        == 0
    )
    assert "has a statement over those days" in capsys.readouterr().out


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "gaps.csv"
    assert (
        run(
            depot,
            "--json",
            "reports",
            "party-statement-gap",
            "--since",
            "2026-11-01",
            "--until",
            "2026-11-30",
            "--out",
            str(target),
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 2
