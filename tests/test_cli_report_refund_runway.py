"""How long the deposit in hand would take to pay back."""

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
    """One bakery holding 50.00 of deposit and refunding 2.50 a day."""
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
        run(
            db,
            "movements",
            "issue",
            "--party",
            "GOOD",
            "--type",
            "CRATE",
            "--quantity",
            "10",
            "--on",
            "2026-12-02",
        )
        == 0
    )
    assert (
        run(
            db,
            "parties",
            "settle",
            "GOOD",
            "--amount",
            "300.00",
            "--collected",
            "--on",
            "2026-12-03",
        )
        == 0
    )
    assert (
        run(
            db,
            "parties",
            "settle",
            "GOOD",
            "--amount",
            "250.00",
            "--refunded",
            "--on",
            "2026-12-10",
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_the_runway_is_read_from_the_refund_pace(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "refund-runway", "--since", "2026-12-01") == 0
    reading = json.loads(capsys.readouterr().out)
    assert reading["count"] == 1
    held = reading["parties"][0]
    assert held["party"] == "GOOD"
    assert held["held_cents"] == 5000
    assert held["refunded_cents"] == 25000
    assert held["window_days"] == 27
    assert held["pace_cents"] == 925
    assert held["runway_days"] == 5


def test_the_holding_is_read_at_the_end_of_the_window(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A stock return alone leaves cash in the drawer until a payment goes out."""
    assert (
        run(
            depot,
            "movements",
            "return",
            "--party",
            "GOOD",
            "--type",
            "CRATE",
            "--quantity",
            "4",
            "--on",
            "2026-12-20",
        )
        == 0
    )
    capsys.readouterr()
    assert (
        run(
            depot,
            "--json",
            "reports",
            "refund-runway",
            "--since",
            "2026-12-01",
            "--until",
            "2026-12-15",
        )
        == 0
    )
    early = json.loads(capsys.readouterr().out)
    assert early["parties"][0]["held_cents"] == 5000
    assert (
        run(
            depot,
            "--json",
            "reports",
            "refund-runway",
            "--since",
            "2026-12-01",
            "--until",
            "2026-12-24",
        )
        == 0
    )
    late = json.loads(capsys.readouterr().out)
    assert late["parties"][0]["held_cents"] == 5000


def test_a_customer_that_never_refunded_has_no_runway(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "--json",
            "reports",
            "refund-runway",
            "--since",
            "2026-12-20",
            "--until",
            "2026-12-26",
        )
        == 0
    )
    reading = json.loads(capsys.readouterr().out)
    assert reading["parties"][0]["runway_days"] is None
    assert reading["shortest_days"] is None


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "runway.csv"
    assert (
        run(
            depot,
            "--json",
            "reports",
            "refund-runway",
            "--since",
            "2026-12-01",
            "--out",
            str(target),
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 2
