"""Stock that came back into the pool because a promise let go."""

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
    """One promise cancelled, one left to lapse, one still standing."""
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
    assert run(db, "parties", "add", "SLOW", "Slow Bakery") == 0
    assert (
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "100", "--on", "2026-12-01")
        == 0
    )
    capsys.readouterr()
    created: dict[str, str] = {}
    for party, quantity in (("GOOD", "4"), ("SLOW", "6")):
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
    assert run(db, "reservations", "cancel", created["GOOD"], "--reason", "order fell through") == 0
    capsys.readouterr()
    assert run(db, "reservations", "expire") == 0
    capsys.readouterr()
    return db


def test_each_customer_that_let_go_is_read(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "--json", "reports", "released-holds", "--since", "2026-12-20") == 0
    reading = json.loads(capsys.readouterr().out)
    assert [row["party"] for row in reading["parties"]] == ["SLOW", "GOOD"]
    assert reading["parties"][0]["lapsed"] == 1
    assert reading["parties"][1]["cancelled"] == 1
    assert reading["quantity"] == 10


def test_a_stretch_before_anything_let_go_reads_empty(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(depot, "reports", "released-holds", "--since", "2026-12-01", "--until", "2026-12-10")
        == 0
    )
    assert "no hold let go" in capsys.readouterr().out


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "released.csv"
    assert (
        run(
            depot,
            "--json",
            "reports",
            "released-holds",
            "--since",
            "2026-12-20",
            "--out",
            str(target),
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 3
