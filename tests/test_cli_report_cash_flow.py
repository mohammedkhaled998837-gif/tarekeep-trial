"""Who the deposit money moved for in a period."""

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
    """Three customers paying in, one taking money back."""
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
    for code, name in (("BIG", "Big Bakery"), ("MID", "Mid Bakery"), ("SML", "Small Bakery")):
        assert run(db, "parties", "add", code, name) == 0
    assert (
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "100", "--on", "2026-12-01")
        == 0
    )
    assert (
        run(
            db, "parties", "settle", "BIG", "--amount", "90.00", "--collected", "--on", "2026-12-20"
        )
        == 0
    )
    assert (
        run(
            db, "parties", "settle", "MID", "--amount", "40.00", "--collected", "--on", "2026-12-20"
        )
        == 0
    )
    assert (
        run(
            db, "parties", "settle", "SML", "--amount", "10.00", "--collected", "--on", "2026-12-21"
        )
        == 0
    )
    assert (
        run(db, "parties", "settle", "BIG", "--amount", "20.00", "--refunded", "--on", "2026-12-22")
        == 0
    )
    return db


def test_the_biggest_mover_is_first(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    capsys.readouterr()
    assert (
        run(
            depot,
            "--json",
            "reports",
            "cash-flow",
            "--since",
            "2026-12-19",
            "--until",
            "2026-12-23",
        )
        == 0
    )
    reading = json.loads(capsys.readouterr().out)
    assert [row["party"] for row in reading["parties"]] == ["BIG", "MID", "SML"]
    assert reading["parties"][0]["collected_cents"] == 9000
    assert reading["parties"][0]["refunded_cents"] == 2000
    assert reading["parties"][0]["net_cents"] == 7000
    assert reading["parties"][0]["receipts"] == 2


def test_the_list_stops_at_the_limit(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run(
            depot,
            "--json",
            "reports",
            "cash-flow",
            "--since",
            "2026-12-19",
            "--until",
            "2026-12-23",
            "--limit",
            "1",
        )
        == 0
    )
    assert len(json.loads(capsys.readouterr().out)["parties"]) == 1


def test_a_quiet_period_reads_empty(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "reports", "cash-flow", "--since", "2026-11-01", "--until", "2026-11-30") == 0
    assert "no deposit money moved" in capsys.readouterr().out


def test_the_rows_can_be_written_out(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    target = tmp_path / "flow.csv"
    assert (
        run(
            depot,
            "reports",
            "cash-flow",
            "--since",
            "2026-12-19",
            "--until",
            "2026-12-23",
            "--out",
            str(target),
        )
        == 0
    )
    assert "wrote 3 row(s)" in capsys.readouterr().out
    assert target.read_text(encoding="utf-8").splitlines()[1].startswith("BIG,")


def test_a_corrected_receipt_comes_off_the_flow(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A receipt corrected afterwards is not money this period moved for the party."""
    assert run(depot, "--json", "parties", "settlements", "MID") == 0
    receipt = json.loads(capsys.readouterr().out)["settlements"][0]["id"]
    assert run(depot, "parties", "reverse-settlement", receipt, "--reason", "wrong party") == 0
    capsys.readouterr()
    assert (
        run(
            depot,
            "--json",
            "reports",
            "cash-flow",
            "--since",
            "2026-12-01",
            "--until",
            "2026-12-31",
        )
        == 0
    )
    rows = {row["party"]: row for row in json.loads(capsys.readouterr().out)["parties"]}
    assert rows["MID"]["collected_cents"] == 0
    assert rows["MID"]["refunded_cents"] == 0
