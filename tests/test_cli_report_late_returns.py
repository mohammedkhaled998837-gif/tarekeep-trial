"""The containers that have been out too long, named one by one."""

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
def depot(tmp_path: Path) -> Path:
    """One lot out since September, one issued this week."""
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
    assert run(db, "parties", "add", "ACME", "Acme Bakeries", "--phone", "0100") == 0
    assert run(db, "parties", "add", "NILE", "Nile Grocers") == 0
    assert (
        run_at(
            db,
            "2026-09-20T09:00:00+00:00",
            "movements",
            "intake",
            "--type",
            "CRATE",
            "--quantity",
            "100",
            "--on",
            "2026-09-20",
        )
        == 0
    )
    assert (
        run_at(
            db,
            "2026-09-21T09:00:00+00:00",
            "movements",
            "issue",
            "--type",
            "CRATE",
            "--party",
            "ACME",
            "--quantity",
            "10",
            "--on",
            "2026-09-21",
        )
        == 0
    )
    assert (
        run(
            db,
            "movements",
            "issue",
            "--type",
            "CRATE",
            "--party",
            "NILE",
            "--quantity",
            "4",
            "--on",
            "2026-12-24",
        )
        == 0
    )
    return db


def test_the_late_lot_is_named_with_its_age_and_reach(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "late-returns") == 0
    reading = json.loads(capsys.readouterr().out)
    assert [row["party"] for row in reading["late"]] == ["ACME"]
    assert reading["late"][0]["quantity"] == 10
    assert reading["late"][0]["days_out"] == 97
    assert reading["late"][0]["value_cents"] == 5000
    assert reading["late"][0]["phone"] == "0100"


def test_a_short_loan_is_left_alone(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "reports", "late-returns", "--over-days", "120") == 0
    assert "nothing has been out longer" in capsys.readouterr().out


def test_both_lots_show_when_the_threshold_is_low(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "late-returns", "--over-days", "2") == 0
    late = json.loads(capsys.readouterr().out)["late"]
    assert [row["party"] for row in late] == ["ACME", "NILE"]


def test_a_lot_given_back_is_not_late_on_a_later_day(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The chase list is what stood on the day it was run."""
    assert (
        run(
            depot,
            "movements",
            "return",
            "--type",
            "CRATE",
            "--party",
            "ACME",
            "--quantity",
            "10",
            "--on",
            "2026-12-20",
        )
        == 0
    )
    capsys.readouterr()
    assert run_at(depot, "2026-12-18T09:00:00+00:00", "--json", "reports", "late-returns") == 0
    early = json.loads(capsys.readouterr().out)
    assert early["count"] == 1
    assert early["late"][0]["party"] == "ACME"
    assert early["late"][0]["quantity"] == 10
    assert run_at(depot, "2026-12-24T09:00:00+00:00", "--json", "reports", "late-returns") == 0
    late = json.loads(capsys.readouterr().out)
    assert late["count"] == 0


def test_the_rows_can_be_written_out(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    target = tmp_path / "late.csv"
    assert run(depot, "reports", "late-returns", "--out", str(target)) == 0
    assert "wrote 1 row(s)" in capsys.readouterr().out
    assert target.read_text(encoding="utf-8").splitlines()[1].startswith("ACME,")


def test_a_negative_floor_is_refused(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "reports", "late-returns", "--over-days", "-2") != 0
    assert "cannot be negative" in capsys.readouterr().err
