"""Moving a promise's day without losing the promise."""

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
    """One open promise for ten crates, held until the thirtieth."""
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
        run(
            db,
            "reservations",
            "add",
            "ACME",
            "CRATE",
            "--quantity",
            "10",
            "--pickup",
            "2027-01-05",
            "--hold-until",
            "2027-01-10",
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_the_day_moves_and_the_promise_stays_open(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reservations", "list", "--party", "ACME") == 0
    reference = json.loads(capsys.readouterr().out)["reservations"][0]["id"]
    assert run(depot, "reservations", "extend", reference, "--hold-until", "2027-01-20") == 0
    assert "2027-01-20" in capsys.readouterr().out
    assert run(depot, "--json", "reservations", "list", "--party", "ACME") == 0
    row = json.loads(capsys.readouterr().out)["reservations"][0]
    assert row["expires_on"] == "2027-01-20"
    assert row["status"] == "open"


def test_the_move_is_signed_on_the_record(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "--json", "reservations", "list", "--party", "ACME") == 0
    reference = json.loads(capsys.readouterr().out)["reservations"][0]["id"]
    assert (
        run(
            depot,
            "reservations",
            "extend",
            reference,
            "--hold-until",
            "2027-01-20",
            "--note",
            "customer rang",
        )
        == 0
    )
    capsys.readouterr()
    assert (
        run(
            depot,
            "--json",
            "reports",
            "trail",
            "--entity-type",
            "reservation",
            "--action",
            "reservation.extend",
        )
        == 0
    )
    events = json.loads(capsys.readouterr().out)["events"]
    assert events[0]["after"]["expires_on"] == "2027-01-20"
    assert events[0]["before"]["expires_on"] == "2027-01-10"


def test_a_hold_before_the_pickup_day_is_refused(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reservations", "list", "--party", "ACME") == 0
    reference = json.loads(capsys.readouterr().out)["reservations"][0]["id"]
    assert run(depot, "reservations", "extend", reference, "--hold-until", "2027-01-01") != 0
    assert "cannot be held only until" in capsys.readouterr().err


def test_moving_a_promise_to_the_day_it_already_has_is_refused(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reservations", "list", "--party", "ACME") == 0
    reference = json.loads(capsys.readouterr().out)["reservations"][0]["id"]
    assert run(depot, "reservations", "extend", reference, "--hold-until", "2027-01-10") != 0
    assert "already held until" in capsys.readouterr().err


def test_a_promise_that_was_kept_cannot_be_moved(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reservations", "list", "--party", "ACME") == 0
    reference = json.loads(capsys.readouterr().out)["reservations"][0]["id"]
    assert run(depot, "reservations", "cancel", reference, "--reason", "gone elsewhere") == 0
    capsys.readouterr()
    assert run(depot, "reservations", "extend", reference, "--hold-until", "2027-01-20") != 0
    assert "already cancelled" in capsys.readouterr().err
