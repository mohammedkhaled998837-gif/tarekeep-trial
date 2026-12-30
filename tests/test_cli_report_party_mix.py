"""What each customer is actually holding, type by type."""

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
    """One customer on two types, one on a single type."""
    db = tmp_path / "ledger.sqlite"
    assert entrypoint(["--db", str(db), "actors", "add", SIGNER, "--role", "supervisor"]) == 0
    for code, name, deposit in (
        ("CRATE", "Bakery crate", "5.00"),
        ("TRAY", "Bakery tray", "2.00"),
    ):
        assert (
            run(
                db,
                "types",
                "add",
                code,
                name,
                "--tracking",
                "pooled",
                "--deposit",
                deposit,
                "--from",
                "2026-01-01",
            )
            == 0
        )
    assert run(db, "parties", "add", "BIG", "Big Bakery") == 0
    assert run(db, "parties", "add", "SMALL", "Small Bakery") == 0
    for code, quantity in (("CRATE", "100"), ("TRAY", "100")):
        assert (
            run(
                db,
                "movements",
                "intake",
                "--type",
                code,
                "--quantity",
                quantity,
                "--on",
                "2026-12-01",
            )
            == 0
        )
    assert (
        run(
            db,
            "movements",
            "issue",
            "--party",
            "BIG",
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
            "movements",
            "issue",
            "--party",
            "BIG",
            "--type",
            "TRAY",
            "--quantity",
            "4",
            "--on",
            "2026-12-02",
        )
        == 0
    )
    assert (
        run(
            db,
            "movements",
            "issue",
            "--party",
            "SMALL",
            "--type",
            "TRAY",
            "--quantity",
            "2",
            "--on",
            "2026-12-03",
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_each_customer_carries_their_own_mix(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "party-mix") == 0
    reading = json.loads(capsys.readouterr().out)
    assert [row["party"] for row in reading["parties"]] == ["BIG", "SMALL"]
    big = reading["parties"][0]
    assert big["quantity"] == 14
    assert big["value_cents"] == 5800
    assert [line["type"] for line in big["types"]] == ["CRATE", "TRAY"]
    assert big["types"][1]["share"] == 0.2857
    assert reading["quantity"] == 16


def test_a_minimum_keeps_the_big_holders(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "--json", "reports", "party-mix", "--min", "10") == 0
    assert [row["party"] for row in json.loads(capsys.readouterr().out)["parties"]] == ["BIG"]


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "mix.csv"
    assert run(depot, "--json", "reports", "party-mix", "--out", str(target)) == 0
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 3
