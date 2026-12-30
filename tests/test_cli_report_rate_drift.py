"""Where a customer's agreed deposit has drifted from the published one."""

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
    """One customer on a discount, one on the published price, one on a better deal."""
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
    assert run(db, "parties", "add", "CHEAP", "Cheap Bakery") == 0
    assert run(db, "parties", "add", "SAME", "Same Bakery") == 0
    assert run(db, "parties", "add", "RICH", "Rich Bakery") == 0
    assert (
        run(db, "parties", "rate", "CHEAP", "CRATE", "--deposit", "3.00", "--from", "2026-02-01")
        == 0
    )
    assert (
        run(db, "parties", "rate", "SAME", "CRATE", "--deposit", "5.00", "--from", "2026-02-01")
        == 0
    )
    assert (
        run(db, "parties", "rate", "RICH", "CRATE", "--deposit", "7.50", "--from", "2026-03-01")
        == 0
    )
    capsys.readouterr()
    return db


def test_only_the_agreements_off_the_list_are_read(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "rate-drift") == 0
    reading = json.loads(capsys.readouterr().out)
    assert reading["count"] == 2
    assert [row["party"] for row in reading["drift"]] == ["CHEAP", "RICH"]
    assert reading["drift"][0]["difference_cents"] == -200
    assert reading["drift"][1]["difference_cents"] == 250
    assert reading["drift"][1]["since"] == "2026-03-01"


def test_the_matching_ones_can_be_shown_too(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "rate-drift", "--matching") == 0
    assert json.loads(capsys.readouterr().out)["count"] == 3


def test_a_day_before_any_agreement_reads_empty(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "reports", "rate-drift", "--as-of", "2026-01-15") == 0
    assert "every agreed rate was the published price" in capsys.readouterr().out


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "drift.csv"
    assert run(depot, "--json", "reports", "rate-drift", "--out", str(target)) == 0
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 3
