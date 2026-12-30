"""What each closed period held when it was closed."""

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
    """One closed November with a movement and money in it."""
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
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "40", "--on", "2026-11-10")
        == 0
    )
    assert (
        run(
            db,
            "parties",
            "settle",
            "ACME",
            "--amount",
            "20.00",
            "--collected",
            "--on",
            "2026-11-12",
        )
        == 0
    )
    assert run(db, "periods", "close", "--from", "2026-11-01", "--to", "2026-11-30") == 0
    return db


def test_a_closed_period_reads_with_what_it_came_to(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    capsys.readouterr()
    assert run(depot, "--json", "reports", "closed-periods") == 0
    reading = json.loads(capsys.readouterr().out)
    assert reading["count"] == 1
    row = reading["periods"][0]
    assert row["period_start"] == "2026-11-01"
    assert row["movements"] == 1
    assert row["quantity"] == 40
    assert row["collected_cents"] == 2000
    assert row["net_cents"] == 2000
    assert row["reopened"] is False


def test_a_reopened_period_says_so(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    capsys.readouterr()
    assert run(depot, "--json", "periods", "list") == 0
    period_id = json.loads(capsys.readouterr().out)["periods"][0]["id"]
    assert run(depot, "periods", "reopen", period_id, "--reason", "late docket") == 0
    capsys.readouterr()
    assert run(depot, "--json", "reports", "closed-periods") == 0
    row = json.loads(capsys.readouterr().out)["periods"][0]
    assert row["reopened"] is True


def test_the_rows_can_be_written_out(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    capsys.readouterr()
    target = tmp_path / "periods.csv"
    assert run(depot, "reports", "closed-periods", "--out", str(target)) == 0
    assert "wrote 1 row(s)" in capsys.readouterr().out
    assert "2026-11-01" in target.read_text(encoding="utf-8")


def test_a_limit_below_one_is_refused(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "reports", "closed-periods", "--limit", "0") != 0
    assert "at least 1" in capsys.readouterr().err


def test_a_corrected_receipt_does_not_count_for_the_period(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A receipt corrected before the month closed is not what the month came to."""
    db = tmp_path / "ledger.sqlite"
    assert entrypoint(["--db", str(db), "actors", "add", SIGNER, "--role", "supervisor"]) == 0
    assert run(db, "parties", "add", "ACME", "Acme Bakeries") == 0
    assert (
        run(
            db,
            "parties",
            "settle",
            "ACME",
            "--amount",
            "20.00",
            "--collected",
            "--on",
            "2026-11-12",
        )
        == 0
    )
    capsys.readouterr()
    assert run(db, "--json", "parties", "settlements", "ACME") == 0
    receipts = json.loads(capsys.readouterr().out)["settlements"]
    assert run(db, "parties", "reverse-settlement", receipts[0]["id"], "--reason", "wrong day") == 0
    assert run(db, "periods", "close", "--from", "2026-11-01", "--to", "2026-11-30") == 0
    capsys.readouterr()
    assert run(db, "--json", "reports", "closed-periods") == 0
    row = json.loads(capsys.readouterr().out)["periods"][0]
    assert row["collected_cents"] == 0
    assert row["net_cents"] == 0
