"""Promises a customer did not come to collect."""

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
def depot(tmp_path: Path) -> Path:
    """One customer who promised to collect ten crates on the twentieth."""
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
    assert run(db, "parties", "add", "ACME", "Acme Bakeries") == 0
    assert (
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "100", "--on", "2026-12-01")
        == 0
    )
    assert (
        run_at(
            db,
            "2026-12-15T09:00:00+00:00",
            "reservations",
            "add",
            "ACME",
            "CRATE",
            "--quantity",
            "10",
            "--pickup",
            "2026-12-20",
            "--hold-until",
            "2026-12-30",
        )
        == 0
    )
    return db


def test_a_promise_that_came_due_and_was_not_collected_is_listed(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "reports", "no-shows") == 0
    output = capsys.readouterr().out
    assert "ACME" in output
    assert "7" in output
    assert "1 promise(s) missed, 10 container(s) still held" in output


def test_a_promise_that_has_not_come_due_yet_is_left_alone(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "reservations",
            "add",
            "ACME",
            "CRATE",
            "--quantity",
            "5",
            "--pickup",
            "2027-01-05",
            "--hold-until",
            "2027-01-10",
        )
        == 0
    )
    capsys.readouterr()
    assert run(depot, "--json", "reports", "no-shows") == 0
    missed = json.loads(capsys.readouterr().out)["missed"]
    assert [row["quantity"] for row in missed] == [10]


def test_the_list_can_ignore_promises_that_are_only_a_day_late(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "reports", "no-shows", "--over-days", "14") == 0
    assert "every promise that has come due was collected" in capsys.readouterr().out


def test_a_collected_promise_leaves_the_list(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reservations", "list", "--party", "ACME") == 0
    reservation = json.loads(capsys.readouterr().out)["reservations"][0]["id"]
    assert (
        run(depot, "movements", "issue", "--party", "ACME", "--type", "CRATE", "--quantity", "10")
        == 0
    )
    assert run(depot, "reservations", "fulfil", reservation) == 0
    capsys.readouterr()
    assert run(depot, "reports", "no-shows") == 0
    assert "every promise that has come due was collected" in capsys.readouterr().out


def test_the_rows_can_be_written_out_for_chasing(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    target = tmp_path / "no-shows.csv"
    assert run(depot, "reports", "no-shows", "--out", str(target)) == 0
    assert "wrote 1 row(s)" in capsys.readouterr().out
    assert target.read_text(encoding="utf-8").splitlines()[1].startswith("rsv-")


def test_a_negative_floor_is_refused(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "reports", "no-shows", "--over-days", "-1") != 0
    assert "cannot be negative" in capsys.readouterr().err
