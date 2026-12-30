"""The note that warns a customer their hold is about to lapse."""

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
    """A promise for the second of January, held until the fifth."""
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
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "100", "--on", "2026-12-01")
        == 0
    )
    assert (
        on_day(
            db,
            "2026-12-27",
            "reservations",
            "add",
            "GOOD",
            "CRATE",
            "--quantity",
            "6",
            "--pickup",
            "2027-01-02",
            "--hold-until",
            "2027-01-05",
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_the_lapsing_hold_is_named(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    target = tmp_path / "lapse.html"
    assert (
        run(
            depot,
            "--json",
            "letters",
            "hold-lapse",
            "--party",
            "GOOD",
            "--within",
            "10",
            "--out",
            str(target),
        )
        == 0
    )
    reading = json.loads(capsys.readouterr().out)
    assert len(reading["holds"]) == 1
    assert reading["holds"][0]["quantity"] == 6
    assert reading["holds"][0]["days_left"] == 9
    page = target.read_text(encoding="utf-8")
    assert "2027-01-05" in page
    assert "Good Bakery" in page


def test_a_window_that_reaches_no_hold_is_refused(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    assert (
        run(
            depot,
            "letters",
            "hold-lapse",
            "--party",
            "GOOD",
            "--within",
            "2",
            "--out",
            str(tmp_path / "none.html"),
        )
        != 0
    )
    assert "no hold running out" in capsys.readouterr().err
