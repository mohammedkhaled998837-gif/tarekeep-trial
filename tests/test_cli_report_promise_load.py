"""Promises against the stock that can keep them."""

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
def depot(tmp_path: Path) -> Path:
    """Ten crates on site, fifteen promised."""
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
    assert run(db, "parties", "add", "ACME", "Acme Bakeries") == 0
    assert (
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "10", "--on", "2026-12-01")
        == 0
    )
    assert (
        run(
            db, "reservations", "add", "ACME", "CRATE", "--quantity", "10", "--pickup", "2027-01-05"
        )
        == 0
    )
    # The yard promises ten, then lends eight of them to somebody else the same week.
    assert run(db, "parties", "add", "NILE", "Nile Grocers") == 0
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
            "8",
            "--on",
            "2026-12-10",
            "--over-promise",
            "replacement delivery due",
        )
        == 0
    )
    return db


def test_the_shortfall_is_read_per_type(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    capsys.readouterr()
    assert run(depot, "--json", "reports", "promise-load") == 0
    reading = json.loads(capsys.readouterr().out)
    row = reading["types"][0]
    assert row["type"] == "CRATE"
    assert row["promised"] == 10
    assert row["on_site"] == 2
    assert row["short"] == 8
    assert reading["short"] == 8


def test_a_promise_the_yard_can_keep_reads_as_no_shortfall(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "movements",
            "intake",
            "--type",
            "CRATE",
            "--quantity",
            "10",
            "--on",
            "2026-12-05",
        )
        == 0
    )
    capsys.readouterr()
    assert run(depot, "--json", "reports", "promise-load", "--short-only") == 0
    assert json.loads(capsys.readouterr().out)["types"] == []


def test_the_page_says_what_is_short(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "reports", "promise-load") == 0
    assert "8 promised container(s) the yard cannot supply" in capsys.readouterr().out


def test_the_rows_can_be_written_out(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    target = tmp_path / "load.csv"
    assert run(depot, "reports", "promise-load", "--out", str(target)) == 0
    assert "wrote 1 row(s)" in capsys.readouterr().out
    assert target.read_text(encoding="utf-8").splitlines()[1].startswith("CRATE,")
