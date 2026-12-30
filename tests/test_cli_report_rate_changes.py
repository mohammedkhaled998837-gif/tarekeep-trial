"""Deposit prices that moved in a period."""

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
    """A crate type whose deposit went from 5.00 to 7.00 in December."""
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
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "100", "--on", "2026-12-01")
        == 0
    )
    assert run(db, "types", "rate", "CRATE", "--deposit", "7.00", "--from", "2026-12-10") == 0
    assert (
        run(
            db,
            "movements",
            "issue",
            "--type",
            "CRATE",
            "--party",
            "ACME",
            "--quantity",
            "10",
            "--on",
            "2026-12-11",
        )
        == 0
    )
    return db


def test_the_price_move_is_read_with_what_followed_it(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    capsys.readouterr()
    assert (
        run(
            depot, "--json", "reports", "rate-changes", "--from", "2026-12-01", "--to", "2026-12-27"
        )
        == 0
    )
    reading = json.loads(capsys.readouterr().out)
    change = reading["changes"][-1]
    assert change["type"] == "CRATE"
    assert change["previous_cents"] == 500
    assert change["new_cents"] == 700
    assert change["change_cents"] == 200
    assert change["issued_after"] == 1
    assert change["quantity_after"] == 10


def test_a_period_with_no_move_reads_empty(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "reports", "rate-changes", "--from", "2026-11-01", "--to", "2026-11-30") == 0
    assert "no deposit price changed" in capsys.readouterr().out


def test_the_first_price_reads_as_no_previous(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot, "--json", "reports", "rate-changes", "--from", "2026-01-01", "--to", "2026-01-02"
        )
        == 0
    )
    change = json.loads(capsys.readouterr().out)["changes"][0]
    assert change["previous_cents"] is None
    assert change["change_cents"] == 0


def test_the_rows_can_be_written_out(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    target = tmp_path / "rates.csv"
    assert (
        run(
            depot,
            "reports",
            "rate-changes",
            "--from",
            "2026-12-01",
            "--to",
            "2026-12-27",
            "--out",
            str(target),
        )
        == 0
    )
    assert "wrote 1 row(s)" in capsys.readouterr().out
    assert target.read_text(encoding="utf-8").splitlines()[1].startswith("CRATE,")


def test_the_days_cannot_run_backwards(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "reports", "rate-changes", "--from", "2026-12-27", "--to", "2026-12-01") != 0
    assert "from is after to" in capsys.readouterr().err
