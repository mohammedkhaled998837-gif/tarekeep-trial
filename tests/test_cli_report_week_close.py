"""The week on one page."""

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
    """A week with stock moving, money in, and a statement handed over."""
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
            "2026-12-21",
        )
        == 0
    )
    assert (
        run(
            db,
            "parties",
            "settle",
            "ACME",
            "--amount",
            "40.00",
            "--collected",
            "--on",
            "2026-12-22",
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
    return db


def test_the_week_reads_stock_money_and_paperwork_together(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    capsys.readouterr()
    assert (
        run(
            depot,
            "--json",
            "reports",
            "week-close",
            "--since",
            "2026-12-21",
            "--until",
            "2026-12-27",
        )
        == 0
    )
    week = json.loads(capsys.readouterr().out)["week"]
    assert week["movements"] == 1
    assert week["quantity"] == 10
    assert week["collected_cents"] == 4000
    assert week["net_cents"] == 4000
    assert week["statements_waiting"] == 1
    assert week["statements_delivered"] == 0


def test_a_handover_inside_the_week_is_counted(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "statements", "list", "--party", "ACME") == 0
    statement = json.loads(capsys.readouterr().out)["statements"][0]["id"]
    assert (
        run(depot, "statements", "deliver", statement, "--method", "handed", "--on", "2026-12-24")
        == 0
    )
    capsys.readouterr()
    assert (
        run(
            depot,
            "--json",
            "reports",
            "week-close",
            "--since",
            "2026-12-21",
            "--until",
            "2026-12-27",
        )
        == 0
    )
    week = json.loads(capsys.readouterr().out)["week"]
    assert week["statements_delivered"] == 1
    assert week["statements_waiting"] == 0


def test_the_page_prints_its_five_lines(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    capsys.readouterr()
    assert (
        run(depot, "reports", "week-close", "--since", "2026-12-21", "--until", "2026-12-27") == 0
    )
    output = capsys.readouterr().out
    for label in ("week", "stock", "money", "paperwork", "chasing"):
        assert label in output


def test_the_days_cannot_run_backwards(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run(depot, "reports", "week-close", "--since", "2026-12-27", "--until", "2026-12-21") != 0
    )
    assert "since is after until" in capsys.readouterr().err
