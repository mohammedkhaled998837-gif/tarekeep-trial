"""Customers whose stock is all back and whose money is still held."""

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
    """One customer with everything back and cash held, one still holding crates."""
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
    assert run(db, "parties", "add", "BACK", "Back Bakery") == 0
    assert run(db, "parties", "add", "OUT", "Out Bakery") == 0
    assert (
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "100", "--on", "2026-11-01")
        == 0
    )
    for party in ("BACK", "OUT"):
        assert (
            run(
                db,
                "movements",
                "issue",
                "--party",
                party,
                "--type",
                "CRATE",
                "--quantity",
                "4",
                "--on",
                "2026-11-02",
            )
            == 0
        )
        assert (
            run(
                db,
                "parties",
                "settle",
                party,
                "--amount",
                "20.00",
                "--collected",
                "--on",
                "2026-11-02",
            )
            == 0
        )
    assert (
        run(
            db,
            "movements",
            "return",
            "--party",
            "BACK",
            "--type",
            "CRATE",
            "--quantity",
            "4",
            "--on",
            "2026-11-20",
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_only_the_customer_with_nothing_out_is_read(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "refund-ready") == 0
    reading = json.loads(capsys.readouterr().out)
    assert reading["count"] == 1
    assert reading["parties"][0]["party"] == "BACK"
    assert reading["parties"][0]["held_cents"] == 2000
    assert reading["parties"][0]["last_moved_on"] == "2026-11-20"
    assert reading["held_cents"] == 2000


def test_a_day_before_the_crates_came_back_owes_nothing(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The queue is read as it stood on the day, not as it stands now."""
    assert run(depot, "--json", "reports", "refund-ready", "--as-of", "2026-11-15") == 0
    early = json.loads(capsys.readouterr().out)
    assert early["count"] == 0
    assert early["held_cents"] == 0
    assert run(depot, "--json", "reports", "refund-ready", "--as-of", "2026-11-25") == 0
    late = json.loads(capsys.readouterr().out)
    assert late["count"] == 1
    assert late["parties"][0]["last_moved_on"] == "2026-11-20"
    assert late["parties"][0]["days"] == 5


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "ready.csv"
    assert run(depot, "--json", "reports", "refund-ready", "--out", str(target)) == 0
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 2


def test_a_reversed_movement_is_not_the_last_sign_of_life(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A movement that was undone never happened, so the queue reads the one before it."""
    assert run(depot, "--json", "movements", "list") == 0
    rows = json.loads(capsys.readouterr().out)["movements"]
    returned = next(
        row for row in rows if row["occurred_on"] == "2026-11-20" and row["quantity"] == 4
    )
    assert run(depot, "movements", "reverse", returned["id"], "--reason", "typed twice") == 0
    capsys.readouterr()
    assert run(depot, "--json", "reports", "refund-ready", "--as-of", "2026-12-27") == 0
    reading = json.loads(capsys.readouterr().out)
    assert reading["count"] == 0
    assert reading["held_cents"] == 0
