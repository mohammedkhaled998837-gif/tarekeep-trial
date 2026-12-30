"""How fast each customer pays once the statement is out."""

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
    """One customer pays after nine days, one pays the same day, one never pays."""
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
    for code, name in (("GOOD", "Good Bakery"), ("SPOT", "Corner Shop"), ("SLOW", "Slow Bakery")):
        assert run(db, "parties", "add", code, name) == 0
    assert (
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "100", "--on", "2026-11-01")
        == 0
    )
    for code, quantity in (("GOOD", "4"), ("SPOT", "6"), ("SLOW", "2")):
        assert (
            run(
                db,
                "movements",
                "issue",
                "--party",
                code,
                "--type",
                "CRATE",
                "--quantity",
                quantity,
                "--on",
                "2026-11-05",
            )
            == 0
        )
        assert (
            on_day(
                db,
                "2026-12-01",
                "statements",
                "generate",
                "--party",
                code,
                "--from",
                "2026-11-01",
                "--to",
                "2026-11-30",
            )
            == 0
        )
    capsys.readouterr()
    assert (
        run(
            db,
            "parties",
            "settle",
            "GOOD",
            "--amount",
            "50.00",
            "--collected",
            "--on",
            "2026-12-10",
        )
        == 0
    )
    assert (
        run(
            db,
            "parties",
            "settle",
            "SPOT",
            "--amount",
            "50.00",
            "--collected",
            "--on",
            "2026-12-01",
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_the_slowest_payer_is_read_first(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "--json", "reports", "party-payment-speed", "--since", "2026-12-01") == 0
    reading = json.loads(capsys.readouterr().out)
    assert reading["count"] == 3
    assert reading["slowest_average"] == 9.0
    first = reading["parties"][0]
    assert first["party"] == "GOOD"
    assert first["slowest_days"] == 9
    unpaid = next(item for item in reading["parties"] if item["party"] == "SLOW")
    assert unpaid["unpaid"] == 1
    assert unpaid["average_days"] == 0.0


def test_a_stretch_with_no_statement_reads_empty(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "reports",
            "party-payment-speed",
            "--since",
            "2026-10-01",
            "--until",
            "2026-10-31",
        )
        == 0
    )
    assert "no statement was issued" in capsys.readouterr().out


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "speed.csv"
    assert (
        run(
            depot,
            "--json",
            "reports",
            "party-payment-speed",
            "--since",
            "2026-12-01",
            "--out",
            str(target),
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 4


def test_a_corrected_receipt_leaves_the_statement_unpaid(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Money that was written down and then corrected never settled the statement."""
    assert run(depot, "--json", "reports", "party-payment-speed", "--since", "2026-12-01") == 0
    before = json.loads(capsys.readouterr().out)
    assert before["parties"][0]["party"] == "GOOD"
    assert before["parties"][0]["paid"] == 1
    receipts = run(depot, "--json", "parties", "settlements", "GOOD")
    assert receipts == 0
    settlement = json.loads(capsys.readouterr().out)["settlements"][0]["id"]
    assert (
        run(
            depot,
            "parties",
            "reverse-settlement",
            settlement,
            "--reason",
            "typed twice",
        )
        == 0
    )
    capsys.readouterr()
    assert run(depot, "--json", "reports", "party-payment-speed", "--since", "2026-12-01") == 0
    after = json.loads(capsys.readouterr().out)
    good = next(item for item in after["parties"] if item["party"] == "GOOD")
    assert good["paid"] == 0
    assert good["unpaid"] == 1
