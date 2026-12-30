"""Customers carrying more deposit than their cap allows right now."""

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
    """One customer pushed past a twenty-pound cap by a later issue, one well inside it."""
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
    assert run(db, "parties", "add", "OVER", "Over Bakery") == 0
    assert run(db, "parties", "add", "UNDER", "Under Bakery") == 0
    assert run(db, "parties", "limit", "OVER", "--deposit-limit", "20.00") == 0
    assert run(db, "parties", "limit", "UNDER", "--deposit-limit", "100.00") == 0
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
            "OVER",
            "--type",
            "CRATE",
            "--quantity",
            "8",
            "--on",
            "2026-12-02",
            "--over-cap",
            "order already loaded",
        )
        == 0
    )
    assert (
        run(
            db,
            "movements",
            "issue",
            "--party",
            "UNDER",
            "--type",
            "CRATE",
            "--quantity",
            "4",
            "--on",
            "2026-12-02",
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_only_the_customer_over_the_cap_is_read(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "over-cap") == 0
    reading = json.loads(capsys.readouterr().out)
    assert reading["count"] == 1
    assert reading["parties"][0]["party"] == "OVER"
    assert reading["parties"][0]["owed_cents"] == 4000
    assert reading["parties"][0]["cap_cents"] == 2000
    assert reading["over_cents"] == 2000


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "over.csv"
    assert run(depot, "--json", "reports", "over-cap", "--out", str(target)) == 0
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 2
