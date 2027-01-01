"""What the open promises are holding back from the shelf."""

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
def depot(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Path:
    """One open promise of six crates, one that was kept."""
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
    assert run(db, "parties", "add", "OPEN", "Open Bakery") == 0
    assert run(db, "parties", "add", "DONE", "Done Bakery") == 0
    assert (
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "100", "--on", "2026-12-01")
        == 0
    )
    capsys.readouterr()
    created: dict[str, str] = {}
    for party, quantity in (("OPEN", "6"), ("DONE", "4")):
        assert (
            run_at(
                db,
                "2026-12-15T09:00:00+00:00",
                "reservations",
                "add",
                party,
                "CRATE",
                "--quantity",
                quantity,
                "--pickup",
                "2026-12-20",
                "--hold-until",
                "2026-12-30",
            )
            == 0
        )
        created[party] = capsys.readouterr().out.split()[0]
    assert (
        run_at(
            db,
            "2026-12-20T09:00:00+00:00",
            "movements",
            "issue",
            "--party",
            "DONE",
            "--type",
            "CRATE",
            "--quantity",
            "4",
        )
        == 0
    )
    assert run_at(db, "2026-12-20T09:00:00+00:00", "reservations", "fulfil", created["DONE"]) == 0
    capsys.readouterr()
    return db


def test_only_the_open_promise_is_priced(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "--json", "reports", "hold-value") == 0
    reading = json.loads(capsys.readouterr().out)
    assert reading["quantity"] == 6
    assert reading["value_cents"] == 3000
    assert reading["types"][0]["promises"] == 1


def test_the_promise_that_stood_on_the_day_is_the_one_priced(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A day before the promise was made has nothing standing, whatever is open today."""
    assert run(depot, "--json", "reports", "hold-value", "--as-of", "2025-12-31") == 0
    assert json.loads(capsys.readouterr().out)["quantity"] == 0
    assert run(depot, "--json", "reports", "hold-value", "--as-of", "2026-12-25") == 0
    reading = json.loads(capsys.readouterr().out)
    assert reading["quantity"] == 6
    assert reading["value_cents"] == 3000


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "holds.csv"
    assert run(depot, "--json", "reports", "hold-value", "--out", str(target)) == 0
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 2
