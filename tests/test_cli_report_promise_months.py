"""How the promises went, month by month."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tarekeep.cli.main import entrypoint

AT = "2026-01-05T09:00:00+00:00"
SIGNER = "Nadia Fouad"


def run(db: Path, *args: str) -> int:
    return entrypoint(["--db", str(db), "--at", AT, "--actor", SIGNER, *args])


@pytest.fixture
def depot(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Path:
    """Two promises for January, one kept and one lapsed, and one for February."""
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
            "10.00",
            "--from",
            "2026-01-01",
        )
        == 0
    )
    assert run(db, "parties", "add", "GOOD", "Good Bakery") == 0
    assert (
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "50", "--on", "2026-01-02")
        == 0
    )
    assert (
        run(
            db,
            "reservations",
            "add",
            "GOOD",
            "CRATE",
            "--quantity",
            "4",
            "--pickup",
            "2026-01-10",
            "--hold-until",
            "2026-01-12",
        )
        == 0
    )
    assert (
        run(
            db,
            "reservations",
            "add",
            "GOOD",
            "CRATE",
            "--quantity",
            "3",
            "--pickup",
            "2026-01-20",
            "--hold-until",
            "2026-01-22",
        )
        == 0
    )
    assert (
        run(
            db,
            "reservations",
            "add",
            "GOOD",
            "CRATE",
            "--quantity",
            "2",
            "--pickup",
            "2026-02-05",
            "--hold-until",
            "2026-02-07",
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_each_pickup_month_carries_what_it_was_promised(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "--json",
            "reports",
            "promise-months",
            "--since",
            "2026-01-01",
            "--until",
            "2026-02-28",
        )
        == 0
    )
    reading = json.loads(capsys.readouterr().out)
    months = {point["month"]: point for point in reading["points"]}
    assert months["2026-01"]["promised"] == 2
    assert months["2026-01"]["still_open"] == 2
    assert months["2026-02"]["promised"] == 1
    assert months["2026-01"]["kept"] == 0


def test_the_stretch_is_totalled(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run(depot, "reports", "promise-months", "--since", "2026-01-01", "--until", "2026-02-28")
        == 0
    )
    out = capsys.readouterr().out
    assert "3 promise(s) over 2 month(s)" in out


def test_a_backwards_stretch_is_refused(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run(depot, "reports", "promise-months", "--since", "2026-02-01", "--until", "2026-01-01")
        == 2
    )
    assert "since is after until" in capsys.readouterr().err
