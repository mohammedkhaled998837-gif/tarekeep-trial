"""Customers the depot cannot ring."""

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
    """One customer with a number on file, one without, both holding crates."""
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
    assert run(db, "parties", "add", "ACME", "Acme Bakeries", "--phone", "0100") == 0
    assert run(db, "parties", "add", "NILE", "Nile Grocers") == 0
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
            "movements",
            "issue",
            "--type",
            "CRATE",
            "--party",
            "NILE",
            "--quantity",
            "4",
            "--on",
            "2026-12-03",
        )
        == 0
    )
    return db


def test_the_unreachable_customer_is_named(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    capsys.readouterr()
    assert run(depot, "--json", "reports", "contact-gaps") == 0
    reading = json.loads(capsys.readouterr().out)
    assert [row["party"] for row in reading["parties"]] == ["NILE"]
    assert reading["parties"][0]["containers_out"] == 4
    assert reading["parties"][0]["value_cents"] == 2000


def test_filling_the_number_clears_the_gap(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "parties", "contact", "NILE", "--phone", "0111") == 0
    capsys.readouterr()
    assert run(depot, "reports", "contact-gaps") == 0
    assert "every customer holding something can be reached" in capsys.readouterr().out


def test_a_customer_holding_nothing_is_left_out(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "parties", "add", "IDLE", "Idle Ltd") == 0
    capsys.readouterr()
    assert run(depot, "--json", "reports", "contact-gaps") == 0
    parties = [row["party"] for row in json.loads(capsys.readouterr().out)["parties"]]
    assert "IDLE" not in parties


def test_the_rows_can_be_written_out(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    target = tmp_path / "gaps.csv"
    assert run(depot, "reports", "contact-gaps", "--out", str(target)) == 0
    assert "wrote 1 row(s)" in capsys.readouterr().out
    assert target.read_text(encoding="utf-8").splitlines()[1].startswith("NILE,")
