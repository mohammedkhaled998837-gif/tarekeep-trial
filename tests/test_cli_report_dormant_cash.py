"""Money the depot is sitting on for customers it no longer hears from."""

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
def depot(tmp_path: Path) -> Path:
    """One customer who paid in March and vanished, one seen this week."""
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
    assert run(db, "parties", "add", "GONE", "Gone Ltd", "--phone", "0100") == 0
    assert run(db, "parties", "add", "BUSY", "Busy Bakery") == 0
    assert (
        run_at(
            db,
            "2026-03-10T09:00:00+00:00",
            "movements",
            "intake",
            "--type",
            "CRATE",
            "--quantity",
            "100",
            "--on",
            "2026-03-10",
        )
        == 0
    )
    assert (
        run_at(
            db,
            "2026-03-11T09:00:00+00:00",
            "parties",
            "settle",
            "GONE",
            "--amount",
            "60.00",
            "--collected",
            "--on",
            "2026-03-11",
        )
        == 0
    )
    assert (
        run_at(
            db,
            "2026-03-11T09:00:00+00:00",
            "parties",
            "settle",
            "BUSY",
            "--amount",
            "30.00",
            "--collected",
            "--on",
            "2026-03-11",
        )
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
            "BUSY",
            "--quantity",
            "4",
            "--on",
            "2026-12-24",
        )
        == 0
    )
    return db


def test_the_forgotten_money_is_named_with_its_age(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    capsys.readouterr()
    assert run(depot, "--json", "reports", "dormant-cash") == 0
    reading = json.loads(capsys.readouterr().out)
    assert [row["party"] for row in reading["parties"]] == ["GONE"]
    assert reading["parties"][0]["cash_cents"] == 6000
    assert reading["parties"][0]["last_moved"] == "2026-03-11"
    assert reading["parties"][0]["phone"] == "0100"
    assert reading["cash_cents"] == 6000


def test_a_short_quiet_spell_is_left_alone(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "reports", "dormant-cash", "--over-days", "400") == 0
    assert "nobody holding cash has been quiet" in capsys.readouterr().out


def test_the_page_totals_the_money(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "reports", "dormant-cash") == 0
    assert "60.00" in capsys.readouterr().out


def test_the_rows_can_be_written_out(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    target = tmp_path / "dormant.csv"
    assert run(depot, "reports", "dormant-cash", "--out", str(target)) == 0
    assert "wrote 1 row(s)" in capsys.readouterr().out
    assert target.read_text(encoding="utf-8").splitlines()[1].startswith("GONE,")


def test_a_negative_floor_is_refused(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "reports", "dormant-cash", "--over-days", "-5") != 0
    assert "cannot be negative" in capsys.readouterr().err
