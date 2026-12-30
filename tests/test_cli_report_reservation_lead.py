"""How far ahead customers make their promises."""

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
    """One promise made a month ahead, one made two days ahead."""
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
    assert run(db, "parties", "add", "EARLY", "Early Bakery") == 0
    assert run(db, "parties", "add", "SOON", "Soon Bakery") == 0
    assert (
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "100", "--on", "2026-11-01")
        == 0
    )
    capsys.readouterr()
    assert (
        run_at(
            db,
            "2026-11-20T09:00:00+00:00",
            "reservations",
            "add",
            "EARLY",
            "CRATE",
            "--quantity",
            "4",
            "--pickup",
            "2026-12-20",
            "--hold-until",
            "2026-12-24",
        )
        == 0
    )
    capsys.readouterr()
    assert (
        run_at(
            db,
            "2026-12-18T09:00:00+00:00",
            "reservations",
            "add",
            "SOON",
            "CRATE",
            "--quantity",
            "6",
            "--pickup",
            "2026-12-20",
            "--hold-until",
            "2026-12-24",
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_the_longest_lead_is_read_first(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run(
            depot,
            "--json",
            "reports",
            "reservation-lead",
            "--since",
            "2026-11-01",
            "--until",
            "2026-12-31",
        )
        == 0
    )
    reading = json.loads(capsys.readouterr().out)
    assert [row["party"] for row in reading["leads"]] == ["EARLY", "SOON"]
    assert reading["leads"][0]["lead_days"] == 30
    assert reading["leads"][1]["lead_days"] == 2
    assert reading["count"] == 2


def test_a_stretch_with_no_promise_reads_empty(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(depot, "reports", "reservation-lead", "--since", "2026-01-01", "--until", "2026-01-31")
        == 0
    )
    assert "no promise was made" in capsys.readouterr().out


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "leads.csv"
    assert (
        run(
            depot,
            "--json",
            "reports",
            "reservation-lead",
            "--since",
            "2026-11-01",
            "--until",
            "2026-12-31",
            "--out",
            str(target),
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 3
