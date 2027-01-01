"""Promises whose hold runs out soon."""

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
    """One hold lapsing in two days, one already lapsed, one standing for a month."""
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
    assert run(db, "parties", "add", "SOON", "Soon Bakery") == 0
    assert run(db, "parties", "add", "LATE", "Late Bakery") == 0
    assert run(db, "parties", "add", "FAR", "Far Bakery") == 0
    assert (
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "100", "--on", "2026-12-01")
        == 0
    )
    for party, quantity, pickup, hold in (
        ("SOON", "4", "2026-12-28", "2026-12-29"),
        ("LATE", "6", "2026-12-20", "2026-12-22"),
        ("FAR", "2", "2027-01-20", "2027-01-25"),
    ):
        assert (
            run_at(
                db,
                "2026-12-15T09:00:00+00:00",
                "reservations",
                "add",
                party,
                "CRATE",
                "--quantity",
                quantity,
                "--pickup",
                pickup,
                "--hold-until",
                hold,
            )
            == 0
        )
    capsys.readouterr()
    return db


def test_the_holds_lapsing_soonest_are_read_first(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "holds-due") == 0
    reading = json.loads(capsys.readouterr().out)
    assert reading["count"] == 2
    assert [hold["party"] for hold in reading["holds"]] == ["LATE", "SOON"]
    assert reading["holds"][0]["days_left"] == -5
    assert reading["holds"][1]["days_left"] == 2
    assert reading["quantity"] == 10


def test_a_wider_window_reaches_the_far_hold(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "holds-due", "--within-days", "40") == 0
    assert json.loads(capsys.readouterr().out)["count"] == 3


def test_nothing_due_reads_empty(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "reports", "holds-due", "--as-of", "2026-12-01") == 0
    assert "no hold lapses" in capsys.readouterr().out


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "holds.csv"
    assert run(depot, "--json", "reports", "holds-due", "--out", str(target)) == 0
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 3


def test_a_hold_kept_since_is_not_on_an_earlier_list(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The list is drawn for its day: a promise kept later was still waiting then."""
    assert run(depot, "--json", "reports", "holds-due") == 0
    soon = json.loads(capsys.readouterr().out)["holds"][1]["reservation"]
    assert (
        run(depot, "movements", "issue", "--party", "SOON", "--type", "CRATE", "--quantity", "4")
        == 0
    )
    assert run(depot, "reservations", "fulfil", soon) == 0
    capsys.readouterr()
    assert run(depot, "--json", "reports", "holds-due", "--as-of", "2026-12-26") == 0
    early = json.loads(capsys.readouterr().out)
    assert [hold["party"] for hold in early["holds"]] == ["LATE", "SOON"]
    assert run(depot, "--json", "reports", "holds-due") == 0
    late = json.loads(capsys.readouterr().out)
    assert [hold["party"] for hold in late["holds"]] == ["LATE"]
