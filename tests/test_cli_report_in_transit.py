"""What is on the road with a carrier, and what it carries."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tarekeep.cli.main import entrypoint

AT = "2026-03-20T09:00:00+00:00"
SIGNER = "Nadia Fouad"


def run(db: Path, *args: str) -> int:
    return entrypoint(["--db", str(db), "--at", AT, "--actor", SIGNER, *args])


@pytest.fixture
def depot(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Path:
    """Two kegs issued to a customer, one of them handed to a carrier on the road."""
    db = tmp_path / "ledger.sqlite"
    assert entrypoint(["--db", str(db), "actors", "add", SIGNER, "--role", "supervisor"]) == 0
    assert (
        run(
            db,
            "types",
            "add",
            "KEG",
            "Keg",
            "--tracking",
            "serial",
            "--deposit",
            "30.00",
            "--from",
            "2026-01-01",
        )
        == 0
    )
    assert run(db, "parties", "add", "GOOD", "Good Bakery") == 0
    assert run(db, "parties", "add", "CAR", "Fast Freight", "--role", "carrier") == 0
    assert (
        run(
            db,
            "containers",
            "register-batch",
            "KEG",
            "--type",
            "KEG",
            "--start",
            "1",
            "--count",
            "3",
            "--width",
            "4",
            "--acquired",
            "2026-01-05",
        )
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
            "KEG",
            "--serial",
            "KEG0001",
            "--serial",
            "KEG0002",
            "--on",
            "2026-03-02",
        )
        == 0
    )
    assert (
        run(
            db,
            "movements",
            "transfer",
            "--from",
            "GOOD",
            "--to",
            "CAR",
            "--type",
            "KEG",
            "--serial",
            "KEG0001",
            "--on",
            "2026-03-05",
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_the_serial_with_the_carrier_is_named_with_its_days_and_value(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "in-transit") == 0
    reading = json.loads(capsys.readouterr().out)
    assert reading["containers"] == 1
    assert reading["value_cents"] == 3000
    row = reading["rows"][0]
    assert (row["serial"], row["carrier"], row["from_party"], row["days"]) == (
        "KEG0001",
        "CAR",
        "GOOD",
        15,
    )
    assert row["value_cents"] == 3000


def test_a_serial_back_from_the_road_leaves_the_page(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "movements",
            "return",
            "--party",
            "CAR",
            "--type",
            "KEG",
            "--serial",
            "KEG0001",
            "--on",
            "2026-03-10",
        )
        == 0
    )
    capsys.readouterr()
    assert run(depot, "reports", "in-transit") == 0
    assert "nothing was with a carrier" in capsys.readouterr().out


def test_the_carrier_is_totalled_below_the_rows(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "reports", "in-transit") == 0
    out = capsys.readouterr().out
    assert "CAR (Fast Freight): 1 container(s), 30.00" in out
    assert "1 container(s) on the road, 30.00 of deposit" in out


def test_the_rows_can_be_written_to_csv(
    depot: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "in-transit.csv"
    assert run(depot, "reports", "in-transit", "--out", str(target)) == 0
    body = target.read_text(encoding="utf-8")
    assert "carrier,name,from_party,serial,type,since,days,value_cents" in body
    assert "CAR,Fast Freight,GOOD,KEG0001,KEG,2026-03-05,15,30.00" in body


def test_the_load_can_be_narrowed_to_one_carrier_or_one_customer(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "in-transit", "--carrier", "CAR") == 0
    assert json.loads(capsys.readouterr().out)["containers"] == 1
    assert run(depot, "--json", "reports", "in-transit", "--carrier", "GOOD") == 0
    assert json.loads(capsys.readouterr().out)["containers"] == 0
    assert run(depot, "--json", "reports", "in-transit", "--from", "GOOD") == 0
    assert json.loads(capsys.readouterr().out)["containers"] == 1
