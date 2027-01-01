"""What the promises nobody collected were worth holding."""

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
    """A promise of six crates that lapsed, one of four that was kept."""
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
    assert run(db, "parties", "add", "SLOW", "Slow Bakery") == 0
    assert run(db, "parties", "add", "GOOD", "Good Bakery") == 0
    assert (
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "100", "--on", "2026-12-01")
        == 0
    )
    capsys.readouterr()
    created: dict[str, str] = {}
    for party, quantity in (("SLOW", "6"), ("GOOD", "4")):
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
                "2026-12-22",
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
            "GOOD",
            "--type",
            "CRATE",
            "--quantity",
            "4",
        )
        == 0
    )
    assert run_at(db, "2026-12-20T09:00:00+00:00", "reservations", "fulfil", created["GOOD"]) == 0
    assert run(db, "reservations", "expire") == 0
    capsys.readouterr()
    return db


def test_the_lapsed_promise_is_the_one_priced(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "no-show-cost", "--since", "2026-12-20") == 0
    reading = json.loads(capsys.readouterr().out)
    assert reading["quantity"] == 6
    assert reading["value_cents"] == 3000
    assert reading["types"][0]["type"] == "CRATE"
    assert reading["types"][0]["lapsed"] == 1


def test_a_stretch_with_no_lapse_reads_empty(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(depot, "reports", "no-show-cost", "--since", "2026-12-01", "--until", "2026-12-10") == 0
    )
    assert "no promise lapsed" in capsys.readouterr().out


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "cost.csv"
    assert (
        run(
            depot,
            "--json",
            "reports",
            "no-show-cost",
            "--since",
            "2026-12-20",
            "--out",
            str(target),
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 2
