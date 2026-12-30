"""Agreed deposit rates changed on customers in a period."""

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
    """A rate agreed at four pounds, then moved to three and a half."""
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
    assert run(db, "parties", "add", "GOOD", "Good Bakery") == 0
    assert (
        run(db, "parties", "rate", "GOOD", "CRATE", "--deposit", "4.00", "--from", "2026-12-01")
        == 0
    )
    assert (
        run(db, "parties", "rate", "GOOD", "CRATE", "--deposit", "3.50", "--from", "2026-12-10")
        == 0
    )
    capsys.readouterr()
    return db


def test_each_agreement_carries_the_rate_before(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "rate-trail", "--since", "2026-12-01") == 0
    reading = json.loads(capsys.readouterr().out)
    assert reading["count"] == 2
    newest, first = reading["changes"]
    assert newest["was_cents"] == 400
    assert newest["now_cents"] == 350
    assert first["was_cents"] is None
    assert first["now_cents"] == 400


def test_a_stretch_with_no_agreement_reads_empty(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(depot, "reports", "rate-trail", "--since", "2026-11-01", "--until", "2026-11-30") == 0
    )
    assert "no rate was agreed" in capsys.readouterr().out


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "rates.csv"
    assert (
        run(depot, "--json", "reports", "rate-trail", "--since", "2026-12-01", "--out", str(target))
        == 0
    )
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 3
