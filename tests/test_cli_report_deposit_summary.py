"""One page for the deposit: what moved and what it left behind."""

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
    """Ten crates out at 5.00 with 30.00 of the 50.00 collected."""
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
            "2026-12-20",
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
            "30.00",
            "--collected",
            "--on",
            "2026-12-21",
        )
        == 0
    )
    return db


def test_the_period_and_the_position_are_read_on_one_page(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "--json",
            "reports",
            "deposit-summary",
            "--since",
            "2026-12-19",
            "--until",
            "2026-12-23",
        )
        == 0
    )
    summary = json.loads(capsys.readouterr().out)["summary"]
    assert summary["charged_cents"] == 5000
    assert summary["collected_cents"] == 3000
    assert summary["net_moved_cents"] == 3000
    assert summary["held_cents"] == 3000
    assert summary["owed_cents"] == 5000
    assert summary["gap_cents"] == -2000


def test_the_default_period_is_the_month_so_far(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "deposit-summary") == 0
    summary = json.loads(capsys.readouterr().out)["summary"]
    assert summary["since"] == "2026-12-01"
    assert summary["until"] == "2026-12-27"


def test_the_page_prints_every_line(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run(depot, "reports", "deposit-summary", "--since", "2026-12-19", "--until", "2026-12-23")
        == 0
    )
    output = capsys.readouterr().out
    for label in ("charged", "collected", "refunded", "moved", "held", "owed", "gap"):
        assert label in output


def test_the_days_cannot_run_backwards(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run(depot, "reports", "deposit-summary", "--since", "2026-12-23", "--until", "2026-12-19")
        != 0
    )
    assert "since is after until" in capsys.readouterr().err
