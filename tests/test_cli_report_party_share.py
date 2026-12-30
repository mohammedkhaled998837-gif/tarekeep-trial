"""How much of the book each customer is."""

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
    """One customer holding three quarters of the book, one holding the rest."""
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
    assert run(db, "parties", "add", "BIG", "Big Bakery") == 0
    assert run(db, "parties", "add", "SMALL", "Small Bakery") == 0
    assert (
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "100", "--on", "2026-12-01")
        == 0
    )
    assert (
        run(
            db,
            "movements",
            "issue",
            "--party",
            "BIG",
            "--type",
            "CRATE",
            "--quantity",
            "15",
            "--on",
            "2026-12-02",
        )
        == 0
    )
    assert (
        run(
            db,
            "movements",
            "issue",
            "--party",
            "SMALL",
            "--type",
            "CRATE",
            "--quantity",
            "5",
            "--on",
            "2026-12-02",
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_the_biggest_share_is_read_first(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "--json", "reports", "party-share") == 0
    reading = json.loads(capsys.readouterr().out)
    assert [row["party"] for row in reading["parties"]] == ["BIG", "SMALL"]
    assert reading["parties"][0]["share"] == 75.0
    assert reading["total_cents"] == 10000
    assert reading["top_share"] == 100.0


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "share.csv"
    assert run(depot, "--json", "reports", "party-share", "--out", str(target)) == 0
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 3
