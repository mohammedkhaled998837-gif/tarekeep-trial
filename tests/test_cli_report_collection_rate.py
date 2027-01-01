"""Whether the deposit charged in a period was actually collected."""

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
def depot(tmp_path: Path) -> Path:
    """Ten crates out at 5.00, half the money collected."""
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
            "movements",
            "issue",
            "--type",
            "CRATE",
            "--party",
            "ACME",
            "--quantity",
            "10",
            "--on",
            "2026-12-20",
        )
        == 0
    )
    assert (
        run(
            db,
            "parties",
            "settle",
            "ACME",
            "--amount",
            "25.00",
            "--collected",
            "--on",
            "2026-12-21",
        )
        == 0
    )
    return db


def test_the_charge_and_the_cash_are_read_side_by_side(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "--json",
            "reports",
            "collection-rate",
            "--since",
            "2026-12-19",
            "--until",
            "2026-12-23",
        )
        == 0
    )
    reading = json.loads(capsys.readouterr().out)["collection"]
    assert reading["charged_cents"] == 5000
    assert reading["collected_cents"] == 2500
    assert reading["rate"] == 0.5
    assert reading["parties_charged"] == 1


def test_a_refund_comes_off_the_net(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run(
            depot,
            "parties",
            "settle",
            "ACME",
            "--amount",
            "5.00",
            "--refunded",
            "--note",
            "Advance against stock still out",
            "--on",
            "2026-12-22",
        )
        == 0
    )
    capsys.readouterr()
    assert (
        run(
            depot,
            "--json",
            "reports",
            "collection-rate",
            "--since",
            "2026-12-19",
            "--until",
            "2026-12-23",
        )
        == 0
    )
    reading = json.loads(capsys.readouterr().out)["collection"]
    assert reading["refunded_cents"] == 500
    assert reading["net_collected_cents"] == 2000


def test_a_period_with_nothing_charged_reads_honestly(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(depot, "reports", "collection-rate", "--since", "2026-12-01", "--until", "2026-12-10")
        == 0
    )
    assert "covered    0.0% of the period's charge" in capsys.readouterr().out


def test_the_days_cannot_run_backwards(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run(depot, "reports", "collection-rate", "--since", "2026-12-23", "--until", "2026-12-19")
        != 0
    )
    assert "since is after until" in capsys.readouterr().err


def test_a_corrected_receipt_does_not_count_the_customer_as_paid(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Money taken back leaves nobody paid for the period it was written in."""
    assert run(depot, "--json", "parties", "settlements", "ACME") == 0
    settlement = json.loads(capsys.readouterr().out)["settlements"][0]["id"]
    assert run(depot, "parties", "reverse-settlement", settlement, "--reason", "typed twice") == 0
    capsys.readouterr()
    assert (
        run(
            depot,
            "--json",
            "reports",
            "collection-rate",
            "--since",
            "2026-12-19",
            "--until",
            "2026-12-23",
        )
        == 0
    )
    reading = json.loads(capsys.readouterr().out)["collection"]
    assert reading["parties_paid"] == 0
    assert reading["collected_cents"] == 0
    assert reading["refunded_cents"] == 0
