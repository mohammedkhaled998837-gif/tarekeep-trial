"""How long after a statement the money behind it arrives."""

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
    """One customer paid nine days after its statement, one never paid."""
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
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "100", "--on", "2026-11-01")
        == 0
    )
    for code, quantity in (("GOOD", "4"), ("SLOW", "6")):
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
            "200.00",
            "--collected",
            "--on",
            "2026-12-10",
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_the_slowest_payment_is_read_first(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run(
            depot,
            "--json",
            "reports",
            "settlement-lag",
            "--since",
            "2026-12-01",
            "--until",
            "2026-12-31",
        )
        == 0
    )
    reading = json.loads(capsys.readouterr().out)
    assert reading["count"] == 2
    assert reading["slowest_days"] == 9
    assert reading["unpaid"] == 1
    assert reading["statements"][0]["party"] == "GOOD"
    assert reading["statements"][1]["paid_on"] is None


def test_a_stretch_with_no_statement_reads_empty(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "reports",
            "settlement-lag",
            "--since",
            "2026-10-01",
            "--until",
            "2026-10-31",
        )
        == 0
    )
    assert "no statement was issued" in capsys.readouterr().out


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "lags.csv"
    assert (
        run(
            depot,
            "--json",
            "reports",
            "settlement-lag",
            "--since",
            "2026-12-01",
            "--until",
            "2026-12-31",
            "--out",
            str(target),
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 3


def test_a_corrected_receipt_leaves_the_statement_waiting(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The lag is measured from money that stayed, so a corrected receipt answers nothing."""
    assert run(depot, "--json", "parties", "settlements", "GOOD") == 0
    settlement = json.loads(capsys.readouterr().out)["settlements"][0]["id"]
    assert run(depot, "parties", "reverse-settlement", settlement, "--reason", "typed twice") == 0
    capsys.readouterr()
    assert run(depot, "--json", "reports", "settlement-lag", "--since", "2026-12-01") == 0
    reading = json.loads(capsys.readouterr().out)
    good = next(row for row in reading["statements"] if row["party"] == "GOOD")
    assert good["paid_on"] is None
