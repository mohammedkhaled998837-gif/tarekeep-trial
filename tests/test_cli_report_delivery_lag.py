"""How long a statement waits before it goes out."""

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


def statement_id(capsys: pytest.CaptureFixture[str], db: Path, party: str) -> str:
    """The current statement issued to one party."""
    assert run(db, "--json", "statements", "list", "--party", party) == 0
    listed = json.loads(capsys.readouterr().out)
    return str(listed["statements"][0]["id"])


@pytest.fixture
def depot(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Path:
    """One statement handed over the next day, one a week later."""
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
    for code in ("GOOD", "SLOW"):
        assert (
            on_day(
                db,
                "2026-12-20",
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
    quick = statement_id(capsys, db, "GOOD")
    late = statement_id(capsys, db, "SLOW")
    assert run(db, "statements", "deliver", quick, "--method", "printed", "--on", "2026-12-21") == 0
    assert run(db, "statements", "deliver", late, "--method", "posted", "--on", "2026-12-27") == 0
    capsys.readouterr()
    return db


def test_the_wait_before_handover_is_read(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run(
            depot,
            "--json",
            "reports",
            "delivery-lag",
            "--since",
            "2026-12-01",
            "--until",
            "2027-01-31",
        )
        == 0
    )
    reading = json.loads(capsys.readouterr().out)
    assert reading["count"] == 2
    assert reading["longest_days"] == 7
    assert reading["deliveries"][0]["party"] == "SLOW"
    assert reading["deliveries"][0]["method"] == "posted"
    assert reading["deliveries"][1]["days"] == 1


def test_a_stretch_with_no_handovers_reads_empty(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(depot, "reports", "delivery-lag", "--since", "2026-11-01", "--until", "2026-11-30") == 0
    )
    assert "no statement went out" in capsys.readouterr().out


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "delivery.csv"
    assert (
        run(
            depot,
            "--json",
            "reports",
            "delivery-lag",
            "--since",
            "2026-12-01",
            "--until",
            "2027-01-31",
            "--out",
            str(target),
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 3
