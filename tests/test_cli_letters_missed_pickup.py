"""The note that chases a promise the customer did not collect."""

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
    """A promise for the twentieth that nobody collected."""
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
            "2026-12-15",
            "reservations",
            "add",
            "GOOD",
            "CRATE",
            "--quantity",
            "6",
            "--pickup",
            "2026-12-20",
            "--hold-until",
            "2026-12-24",
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_the_late_promise_is_named(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    target = tmp_path / "chase.html"
    assert (
        run(depot, "--json", "letters", "missed-pickup", "--party", "GOOD", "--out", str(target))
        == 0
    )
    reading = json.loads(capsys.readouterr().out)
    assert len(reading["promises"]) == 1
    assert reading["promises"][0]["quantity"] == 6
    assert reading["promises"][0]["days_late"] == 7
    page = target.read_text(encoding="utf-8")
    assert "2026-12-20" in page
    assert "CRATE" in page


def test_a_customer_with_no_late_promise_is_refused(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    assert (
        run(
            depot,
            "letters",
            "missed-pickup",
            "--party",
            "GOOD",
            "--on",
            "2026-12-19",
            "--out",
            str(tmp_path / "early.html"),
        )
        != 0
    )
    assert "no promise past its pickup day" in capsys.readouterr().err
