"""Disputes still open, and how long a customer has waited."""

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
    """One statement issued, with a dispute raised against it."""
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
            "2026-12-02",
        )
        == 0
    )
    assert (
        run(
            db,
            "statements",
            "generate",
            "--party",
            "ACME",
            "--from",
            "2026-12-01",
            "--to",
            "2026-12-20",
        )
        == 0
    )
    capsys.readouterr()
    assert run(db, "--json", "statements", "list", "--party", "ACME") == 0
    statement = json.loads(capsys.readouterr().out)["statements"][0]["id"]
    assert run(db, "statements", "dispute", statement, "--reason", "two crates came back") == 0
    capsys.readouterr()
    return db


def test_the_open_dispute_is_read_with_its_age_and_value(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "dispute-load") == 0
    reading = json.loads(capsys.readouterr().out)
    assert reading["count"] == 1
    row = reading["disputes"][0]
    assert row["party"] == "ACME"
    assert row["days_open"] == 0
    assert row["closing_cents"] == 5000


def test_a_resolved_dispute_leaves_the_list(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "dispute-load") == 0
    dispute = json.loads(capsys.readouterr().out)["disputes"][0]["dispute"]
    assert (
        run(depot, "statements", "resolve", dispute, "--rejected", "--note", "counted twice") == 0
    )
    capsys.readouterr()
    assert run(depot, "reports", "dispute-load") == 0
    assert "no dispute is waiting" in capsys.readouterr().out


def test_a_day_floor_can_hide_a_fresh_dispute(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "dispute-load", "--over-days", "3") == 0
    assert json.loads(capsys.readouterr().out)["disputes"] == []


def test_the_rows_can_be_written_out(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    target = tmp_path / "disputes.csv"
    assert run(depot, "reports", "dispute-load", "--out", str(target)) == 0
    assert "wrote 1 row(s)" in capsys.readouterr().out
    assert "ACME" in target.read_text(encoding="utf-8")
