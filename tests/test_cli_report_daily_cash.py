"""Deposit money day by day, with the balance it left."""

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
    """Two customers with deposit money moving over three days."""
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
    assert run(db, "parties", "add", "NILE", "Nile Grocers") == 0
    assert (
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "100", "--on", "2026-12-01")
        == 0
    )
    assert (
        run(
            db,
            "parties",
            "settle",
            "ACME",
            "--amount",
            "50.00",
            "--collected",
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
            "NILE",
            "--amount",
            "30.00",
            "--collected",
            "--on",
            "2026-12-21",
        )
        == 0
    )
    assert (
        run(
            db, "parties", "settle", "ACME", "--amount", "20.00", "--refunded", "--on", "2026-12-22"
        )
        == 0
    )
    return db


def test_each_day_carries_the_balance_forward(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "--json",
            "reports",
            "daily-cash",
            "--since",
            "2026-12-19",
            "--until",
            "2026-12-23",
        )
        == 0
    )
    walk = json.loads(capsys.readouterr().out)
    assert [day["on"] for day in walk["days"]] == ["2026-12-20", "2026-12-21", "2026-12-22"]
    assert [day["balance_cents"] for day in walk["days"]] == [5000, 8000, 6000]
    assert walk["opening_cents"] == 0
    assert walk["closing_cents"] == 6000


def test_the_days_before_the_window_are_in_the_opening_balance(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "--json",
            "reports",
            "daily-cash",
            "--since",
            "2026-12-22",
            "--until",
            "2026-12-23",
        )
        == 0
    )
    walk = json.loads(capsys.readouterr().out)
    assert walk["opening_cents"] == 8000
    assert walk["days"][0]["net_cents"] == -2000
    assert walk["closing_cents"] == 6000


def test_one_customers_money_can_be_read_alone(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "--json",
            "reports",
            "daily-cash",
            "--since",
            "2026-12-19",
            "--until",
            "2026-12-23",
            "--party",
            "ACME",
        )
        == 0
    )
    walk = json.loads(capsys.readouterr().out)
    assert [day["balance_cents"] for day in walk["days"]] == [5000, 3000]


def test_a_quiet_stretch_still_says_what_the_book_holds(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(depot, "reports", "daily-cash", "--since", "2026-12-24", "--until", "2026-12-26") == 0
    )
    assert "the book holds 60.00" in capsys.readouterr().out


def test_the_days_can_be_written_out(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    target = tmp_path / "days.csv"
    assert (
        run(
            depot,
            "reports",
            "daily-cash",
            "--since",
            "2026-12-19",
            "--until",
            "2026-12-23",
            "--out",
            str(target),
        )
        == 0
    )
    assert "wrote 3 row(s)" in capsys.readouterr().out
    assert target.read_text(encoding="utf-8").splitlines()[1].startswith("2026-12-20,50.00,")


def test_the_days_cannot_run_backwards(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run(depot, "reports", "daily-cash", "--since", "2026-12-23", "--until", "2026-12-19") != 0
    )
    assert "since is after until" in capsys.readouterr().err
