"""How the period's statements reached the customers."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tarekeep.cli.main import entrypoint

AT = "2026-12-27T09:00:00+00:00"
SIGNER = "Nadia Fouad"


def run(db: Path, *args: str) -> int:
    return entrypoint(["--db", str(db), "--at", AT, "--actor", SIGNER, *args])


def statement_id(capsys: pytest.CaptureFixture[str], db: Path, party: str) -> str:
    """The current statement issued to one party."""
    assert run(db, "--json", "statements", "list", "--party", party) == 0
    listed = json.loads(capsys.readouterr().out)
    return str(listed["statements"][0]["id"])


@pytest.fixture
def depot(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Path:
    """Two statements: one printed at the counter, one emailed."""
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
            "4",
            "--on",
            "2026-11-05",
        )
        == 0
    )
    assert (
        run(
            db,
            "movements",
            "issue",
            "--party",
            "SLOW",
            "--type",
            "CRATE",
            "--quantity",
            "6",
            "--on",
            "2026-11-06",
        )
        == 0
    )
    assert (
        run(
            db,
            "statements",
            "generate",
            "--party",
            "GOOD",
            "--from",
            "2026-11-01",
            "--to",
            "2026-11-30",
        )
        == 0
    )
    assert (
        run(
            db,
            "statements",
            "generate",
            "--party",
            "SLOW",
            "--from",
            "2026-11-01",
            "--to",
            "2026-11-30",
        )
        == 0
    )
    capsys.readouterr()
    printed = statement_id(capsys, db, "GOOD")
    emailed = statement_id(capsys, db, "SLOW")
    assert (
        run(db, "statements", "deliver", printed, "--method", "printed", "--on", "2026-12-02") == 0
    )
    assert (
        run(db, "statements", "deliver", emailed, "--method", "emailed", "--on", "2026-12-03") == 0
    )
    capsys.readouterr()
    return db


def test_each_way_out_is_counted(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run(
            depot,
            "--json",
            "reports",
            "delivery-methods",
            "--since",
            "2026-12-01",
            "--until",
            "2026-12-31",
        )
        == 0
    )
    reading = json.loads(capsys.readouterr().out)
    assert reading["total"] == 2
    assert [row["method"] for row in reading["methods"]] == ["emailed", "printed"]
    assert all(row["share"] == 0.5 for row in reading["methods"])


def test_a_stretch_with_no_handovers_reads_empty(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(depot, "reports", "delivery-methods", "--since", "2026-11-01", "--until", "2026-11-30")
        == 0
    )
    assert "no statement was handed over" in capsys.readouterr().out


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "handovers.csv"
    assert (
        run(
            depot,
            "--json",
            "reports",
            "delivery-methods",
            "--since",
            "2026-12-01",
            "--out",
            str(target),
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 3
