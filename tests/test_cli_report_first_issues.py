"""When each customer first took stock out."""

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
    """One customer trading since October, one who started in December."""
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
    assert run(db, "parties", "add", "OLD", "Old Bakery") == 0
    assert run(db, "parties", "add", "NEW", "New Bakery") == 0
    assert (
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "100", "--on", "2026-10-01")
        == 0
    )
    assert (
        run(
            db,
            "movements",
            "issue",
            "--party",
            "OLD",
            "--type",
            "CRATE",
            "--quantity",
            "4",
            "--on",
            "2026-10-05",
        )
        == 0
    )
    assert (
        run(
            db,
            "movements",
            "issue",
            "--party",
            "NEW",
            "--type",
            "CRATE",
            "--quantity",
            "6",
            "--on",
            "2026-12-20",
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_only_the_customer_who_started_in_the_period_is_read(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "first-issues", "--since", "2026-12-01") == 0
    reading = json.loads(capsys.readouterr().out)
    assert reading["count"] == 1
    assert reading["parties"][0]["party"] == "NEW"
    assert reading["parties"][0]["first_on"] == "2026-12-20"
    assert reading["parties"][0]["days_trading"] == 7
    assert reading["parties"][0]["quantity_out"] == 6


def test_a_wider_stretch_reaches_the_older_customer(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "first-issues", "--since", "2026-10-01") == 0
    assert [row["party"] for row in json.loads(capsys.readouterr().out)["parties"]] == [
        "NEW",
        "OLD",
    ]


def test_the_stock_read_is_the_one_at_the_end_of_the_period(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A period ending in December is about December's book, not about the stock since."""
    assert (
        run(
            depot,
            "movements",
            "return",
            "--party",
            "NEW",
            "--type",
            "CRATE",
            "--quantity",
            "6",
            "--on",
            "2026-12-22",
        )
        == 0
    )
    capsys.readouterr()
    assert (
        run(
            depot,
            "--json",
            "reports",
            "first-issues",
            "--since",
            "2026-12-01",
            "--until",
            "2026-12-21",
        )
        == 0
    )
    early = json.loads(capsys.readouterr().out)
    assert early["parties"][0]["quantity_out"] == 6
    assert (
        run(
            depot,
            "--json",
            "reports",
            "first-issues",
            "--since",
            "2026-12-01",
            "--until",
            "2026-12-24",
        )
        == 0
    )
    late = json.loads(capsys.readouterr().out)
    assert late["parties"][0]["quantity_out"] == 0


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "first.csv"
    assert (
        run(
            depot,
            "--json",
            "reports",
            "first-issues",
            "--since",
            "2026-12-01",
            "--out",
            str(target),
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 2
