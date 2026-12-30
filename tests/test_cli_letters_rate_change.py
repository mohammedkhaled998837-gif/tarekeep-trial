"""The page that tells a customer their agreed deposit rates."""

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
    """A tray rate agreed at four, then raised to five in December."""
    db = tmp_path / "ledger.sqlite"
    assert entrypoint(["--db", str(db), "actors", "add", SIGNER, "--role", "supervisor"]) == 0
    assert (
        run(
            db,
            "types",
            "add",
            "TRAY",
            "Bakery tray",
            "--tracking",
            "pooled",
            "--deposit",
            "6.00",
            "--from",
            "2026-01-01",
        )
        == 0
    )
    assert run(db, "parties", "add", "GOOD", "Good Bakery") == 0
    assert (
        run(
            db,
            "parties",
            "rate",
            "GOOD",
            "TRAY",
            "--deposit",
            "4.00",
            "--from",
            "2026-02-01",
        )
        == 0
    )
    assert (
        run(
            db,
            "parties",
            "rate",
            "GOOD",
            "TRAY",
            "--deposit",
            "5.00",
            "--from",
            "2026-12-01",
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_the_change_and_what_it_replaced_are_written(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    target = tmp_path / "rates.html"
    assert (
        run(
            depot,
            "--json",
            "letters",
            "rate-change",
            "--party",
            "GOOD",
            "--from",
            "2026-12-01",
            "--out",
            str(target),
        )
        == 0
    )
    reading = json.loads(capsys.readouterr().out)
    assert len(reading["changes"]) == 1
    change = reading["changes"][0]
    assert change["type"] == "TRAY"
    assert change["before_cents"] == 400
    assert change["after_cents"] == 500
    assert change["difference_cents"] == 100
    page = target.read_text(encoding="utf-8")
    assert "4.00" in page
    assert "5.00" in page


def test_a_stretch_with_no_change_reads_empty(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    target = tmp_path / "quiet.html"
    assert (
        run(
            depot,
            "--json",
            "letters",
            "rate-change",
            "--party",
            "GOOD",
            "--from",
            "2027-01-01",
            "--out",
            str(target),
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["changes"] == []
    assert "No rate of yours has changed" in target.read_text(encoding="utf-8")
