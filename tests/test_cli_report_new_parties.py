"""Customers who opened an account in a period."""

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
    """An old account and a new one that already took stock out."""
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
    assert run_at(db, "2026-06-01T09:00:00+00:00", "parties", "add", "OLD", "Old Bakery") == 0
    assert (
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "100", "--on", "2026-12-01")
        == 0
    )
    capsys.readouterr()
    assert run(db, "parties", "add", "NEW", "New Bakery") == 0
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
            "8",
            "--on",
            "2026-12-20",
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_only_the_account_opened_in_the_period_is_read(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "new-parties", "--since", "2026-12-01") == 0
    reading = json.loads(capsys.readouterr().out)
    assert reading["count"] == 1
    new = reading["parties"][0]
    assert new["party"] == "NEW"
    assert new["opened_on"] == "2026-12-27"
    assert new["movements"] == 1
    assert new["quantity_out"] == 8
    assert new["value_cents"] == 4000


def test_a_stretch_with_no_new_account_reads_empty(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(depot, "reports", "new-parties", "--since", "2026-07-01", "--until", "2026-07-31") == 0
    )
    assert "no account was opened" in capsys.readouterr().out


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "new.csv"
    assert (
        run(
            depot, "--json", "reports", "new-parties", "--since", "2026-12-01", "--out", str(target)
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 2


def test_the_stock_read_is_the_one_at_the_end_of_the_period(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A page about December is about December, not about what the account took since."""
    assert (
        run_at(
            depot,
            "2026-12-29T09:00:00+00:00",
            "movements",
            "return",
            "--party",
            "NEW",
            "--type",
            "CRATE",
            "--quantity",
            "8",
            "--on",
            "2026-12-28",
        )
        == 0
    )
    capsys.readouterr()
    assert (
        run(
            depot,
            "--json",
            "reports",
            "new-parties",
            "--since",
            "2026-12-01",
            "--until",
            "2026-12-27",
        )
        == 0
    )
    early = json.loads(capsys.readouterr().out)
    assert early["parties"][0]["quantity_out"] == 8
    assert early["parties"][0]["movements"] == 1
    assert (
        run(
            depot,
            "--json",
            "reports",
            "new-parties",
            "--since",
            "2026-12-01",
            "--until",
            "2026-12-29",
        )
        == 0
    )
    late = json.loads(capsys.readouterr().out)
    assert late["parties"][0]["quantity_out"] == 0
    assert late["parties"][0]["movements"] == 2
