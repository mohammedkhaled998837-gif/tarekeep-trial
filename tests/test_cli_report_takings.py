"""Deposit money read by the way it arrived."""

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
    """Two customers with deposit money taken at the counter."""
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
    assert run(db, "parties", "add", "NILE", "Nile Grocers") == 0
    assert (
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "100", "--on", "2026-12-01")
        == 0
    )
    return db


def test_settling_records_how_the_money_moved(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "parties",
            "settle",
            "ACME",
            "--amount",
            "50.00",
            "--collected",
            "--method",
            "cash",
        )
        == 0
    )
    assert "cash" in capsys.readouterr().out
    assert run(depot, "--json", "parties", "settlements", "ACME") == 0
    rows = json.loads(capsys.readouterr().out)["settlements"]
    assert rows[0]["method"] == "cash"


def test_an_unknown_method_is_refused(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run(
            depot,
            "parties",
            "settle",
            "ACME",
            "--amount",
            "50.00",
            "--collected",
            "--method",
            "barter",
        )
        != 0
    )
    assert "method must be one of" in capsys.readouterr().err


def test_takings_split_the_money_by_method(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run(
            depot,
            "parties",
            "settle",
            "ACME",
            "--amount",
            "50.00",
            "--collected",
            "--method",
            "cash",
            "--on",
            "2026-12-20",
        )
        == 0
    )
    assert (
        run(
            depot,
            "parties",
            "settle",
            "NILE",
            "--amount",
            "30.00",
            "--collected",
            "--method",
            "transfer",
            "--on",
            "2026-12-21",
        )
        == 0
    )
    capsys.readouterr()
    assert (
        run(depot, "--json", "reports", "takings", "--since", "2026-12-19", "--until", "2026-12-23")
        == 0
    )
    reading = json.loads(capsys.readouterr().out)
    assert [(row["method"], row["collected_cents"]) for row in reading["rows"]] == [
        ("cash", 5000),
        ("transfer", 3000),
    ]
    assert reading["net_cents"] == 8000


def test_a_refund_takes_money_back_out_of_its_method(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "parties",
            "settle",
            "ACME",
            "--amount",
            "50.00",
            "--collected",
            "--method",
            "cash",
            "--on",
            "2026-12-20",
        )
        == 0
    )
    assert (
        run(
            depot,
            "parties",
            "settle",
            "ACME",
            "--amount",
            "20.00",
            "--refunded",
            "--method",
            "cash",
            "--on",
            "2026-12-21",
        )
        == 0
    )
    capsys.readouterr()
    assert (
        run(depot, "--json", "reports", "takings", "--since", "2026-12-19", "--until", "2026-12-23")
        == 0
    )
    row = json.loads(capsys.readouterr().out)["rows"][0]
    assert (row["method"], row["collected_cents"], row["refunded_cents"]) == ("cash", 5000, 2000)
    assert row["net_cents"] == 3000


def test_a_receipt_that_named_no_method_is_kept_apart(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "parties",
            "settle",
            "ACME",
            "--amount",
            "40.00",
            "--collected",
            "--on",
            "2026-12-20",
        )
        == 0
    )
    capsys.readouterr()
    assert (
        run(depot, "--json", "reports", "takings", "--since", "2026-12-19", "--until", "2026-12-23")
        == 0
    )
    rows = json.loads(capsys.readouterr().out)["rows"]
    assert [row["method"] for row in rows] == ["unrecorded"]


def test_the_report_only_reads_the_days_asked_for(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "parties",
            "settle",
            "ACME",
            "--amount",
            "50.00",
            "--collected",
            "--method",
            "cash",
            "--on",
            "2026-12-01",
        )
        == 0
    )
    capsys.readouterr()
    assert run(depot, "reports", "takings", "--since", "2026-12-19", "--until", "2026-12-23") == 0
    assert "no deposit money moved" in capsys.readouterr().out


def test_the_days_cannot_run_backwards(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "reports", "takings", "--since", "2026-12-23", "--until", "2026-12-19") != 0
    assert "since is after until" in capsys.readouterr().err


def test_the_rows_can_be_written_out_for_the_bookkeeper(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    assert (
        run(
            depot,
            "parties",
            "settle",
            "ACME",
            "--amount",
            "50.00",
            "--collected",
            "--method",
            "cheque",
            "--on",
            "2026-12-20",
        )
        == 0
    )
    capsys.readouterr()
    target = tmp_path / "takings.csv"
    assert (
        run(
            depot,
            "reports",
            "takings",
            "--since",
            "2026-12-19",
            "--until",
            "2026-12-23",
            "--out",
            str(target),
        )
        == 0
    )
    assert "wrote 1 row(s)" in capsys.readouterr().out
    assert target.read_text(encoding="utf-8").splitlines()[1].startswith("cheque,50.00,")
