"""Which clerk took which money."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tarekeep.cli.main import entrypoint

AT = "2026-12-27T09:00:00+00:00"
SIGNER = "Nadia Fouad"
OTHER = "Omar Said"


def run(db: Path, *args: str) -> int:
    return entrypoint(["--db", str(db), "--at", AT, "--actor", SIGNER, *args])


def as_other(db: Path, *args: str) -> int:
    return entrypoint(["--db", str(db), "--at", AT, "--actor", OTHER, *args])


@pytest.fixture
def depot(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Path:
    """One clerk takes two receipts, another takes one and hands money back."""
    db = tmp_path / "ledger.sqlite"
    assert entrypoint(["--db", str(db), "actors", "add", SIGNER, "--role", "supervisor"]) == 0
    assert run(db, "actors", "add", OTHER, "--role", "supervisor") == 0
    assert run(db, "parties", "add", "GOOD", "Good Bakery") == 0
    assert (
        run(
            db,
            "parties",
            "settle",
            "GOOD",
            "--amount",
            "100.00",
            "--collected",
            "--on",
            "2026-12-03",
        )
        == 0
    )
    assert (
        run(
            db,
            "parties",
            "settle",
            "GOOD",
            "--amount",
            "50.00",
            "--collected",
            "--on",
            "2026-12-04",
        )
        == 0
    )
    assert (
        as_other(
            db,
            "parties",
            "settle",
            "GOOD",
            "--amount",
            "30.00",
            "--collected",
            "--on",
            "2026-12-05",
        )
        == 0
    )
    assert (
        as_other(
            db, "parties", "settle", "GOOD", "--amount", "10.00", "--refunded", "--on", "2026-12-06"
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_the_receipts_are_read_per_actor(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "--json", "reports", "settlement-clerk", "--since", "2026-12-01") == 0
    reading = json.loads(capsys.readouterr().out)
    assert reading["receipts"] == 4
    assert reading["net_cents"] == 17000
    by_actor = {item["actor"]: item for item in reading["actors"]}
    assert by_actor[SIGNER]["receipts"] == 2
    assert by_actor[SIGNER]["net_cents"] == 15000
    assert by_actor[OTHER]["refunded_cents"] == 1000
    assert by_actor[OTHER]["net_cents"] == 2000


def test_a_stretch_with_no_receipt_reads_empty(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "reports",
            "settlement-clerk",
            "--since",
            "2026-11-01",
            "--until",
            "2026-11-30",
        )
        == 0
    )
    assert "no money moved" in capsys.readouterr().out


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "clerks.csv"
    assert (
        run(
            depot,
            "--json",
            "reports",
            "settlement-clerk",
            "--since",
            "2026-12-01",
            "--out",
            str(target),
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 3


def test_a_corrected_receipt_is_not_money_the_clerk_took(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A receipt that was corrected is off the book, so it does not count for its clerk."""
    assert run(depot, "--json", "parties", "settlements", "GOOD") == 0
    receipts = json.loads(capsys.readouterr().out)["settlements"]
    wrong = next(row for row in receipts if row["amount_cents"] == 5000)
    assert run(depot, "parties", "reverse-settlement", wrong["id"], "--reason", "wrong party") == 0
    capsys.readouterr()
    assert run(depot, "--json", "reports", "settlement-clerk", "--since", "2026-12-01") == 0
    rows = json.loads(capsys.readouterr().out)["actors"]
    signer = next(row for row in rows if row["actor"] == SIGNER)
    assert signer["collected_cents"] == 10000
