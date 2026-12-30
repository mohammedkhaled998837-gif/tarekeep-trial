"""Deposit money read by the way it arrived."""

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
    """Cash at the counter, a transfer back, and one receipt with no method."""
    db = tmp_path / "ledger.sqlite"
    assert entrypoint(["--db", str(db), "actors", "add", SIGNER, "--role", "supervisor"]) == 0
    assert run(db, "parties", "add", "GOOD", "Good Bakery") == 0
    assert (
        run(
            db,
            "parties",
            "settle",
            "GOOD",
            "--amount",
            "100.00",
            "--collected",
            "--method",
            "cash",
            "--on",
            "2026-12-03",
        )
        == 0
    )
    assert (
        run(
            db,
            "parties",
            "settle",
            "GOOD",
            "--amount",
            "40.00",
            "--refunded",
            "--method",
            "transfer",
            "--on",
            "2026-12-05",
        )
        == 0
    )
    assert (
        run(
            db,
            "parties",
            "settle",
            "GOOD",
            "--amount",
            "10.00",
            "--collected",
            "--on",
            "2026-12-07",
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_each_method_is_read_with_what_went_through_it(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "settlement-method", "--since", "2026-12-01") == 0
    reading = json.loads(capsys.readouterr().out)
    assert reading["total_cents"] == 15000
    methods = {item["method"]: item for item in reading["methods"]}
    assert methods["cash"]["collected_cents"] == 10000
    assert methods["cash"]["net_cents"] == 10000
    assert methods["transfer"]["refunded_cents"] == 4000
    assert methods["transfer"]["net_cents"] == -4000
    assert methods["not recorded"]["collected_cents"] == 1000


def test_the_unrecorded_money_is_named(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "reports", "settlement-method", "--since", "2026-12-01") == 0
    printed = capsys.readouterr().out
    assert "no method written down" in printed


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "methods.csv"
    assert (
        run(
            depot,
            "--json",
            "reports",
            "settlement-method",
            "--since",
            "2026-12-01",
            "--out",
            str(target),
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 4
