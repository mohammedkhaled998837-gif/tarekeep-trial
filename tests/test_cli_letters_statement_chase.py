"""The letter that chases statements nobody paid."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tarekeep.cli.main import entrypoint

AT = "2026-12-27T09:00:00+00:00"
SIGNER = "Nadia Fouad"


def run(db: Path, *args: str) -> int:
    return entrypoint(["--db", str(db), "--at", AT, "--actor", SIGNER, *args])


def on_day(db: Path, day: str, *args: str) -> int:
    return entrypoint(["--db", str(db), "--at", f"{day}T09:00:00+00:00", "--actor", SIGNER, *args])


@pytest.fixture
def depot(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Path:
    """A statement issued in November that nobody paid."""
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
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "100", "--on", "2026-11-01")
        == 0
    )
    assert (
        run(
            db,
            "movements",
            "issue",
            "--party",
            "GOOD",
            "--type",
            "CRATE",
            "--quantity",
            "8",
            "--on",
            "2026-11-05",
        )
        == 0
    )
    assert (
        on_day(
            db,
            "2026-12-01",
            "statements",
            "generate",
            "--party",
            "GOOD",
            "--from",
            "2026-11-01",
            "--to",
            "2026-11-30",
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_the_unpaid_statement_is_chased(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    target = tmp_path / "chase.html"
    assert (
        run(
            depot,
            "--json",
            "letters",
            "statement-chase",
            "--party",
            "GOOD",
            "--since",
            "2026-12-01",
            "--out",
            str(target),
        )
        == 0
    )
    reading = json.loads(capsys.readouterr().out)
    assert len(reading["statements"]) == 1
    assert reading["total_cents"] == 4000
    assert reading["statements"][0]["days_open"] == 26
    page = target.read_text(encoding="utf-8")
    assert "40.00" in page
    assert "Good Bakery" in page


def test_a_paid_statement_is_not_chased(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    assert run(db := depot, "parties", "settle", "GOOD", "--amount", "40.00", "--collected") == 0
    capsys.readouterr()
    assert (
        run(
            db,
            "letters",
            "statement-chase",
            "--party",
            "GOOD",
            "--since",
            "2026-12-01",
            "--out",
            str(tmp_path / "none.html"),
        )
        != 0
    )
    assert "no statement waiting" in capsys.readouterr().err
