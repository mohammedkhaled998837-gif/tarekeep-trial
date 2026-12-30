"""Receipts with no docket to match them against."""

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
    """One receipt with a docket, two without."""
    db = tmp_path / "ledger.sqlite"
    assert entrypoint(["--db", str(db), "actors", "add", SIGNER, "--role", "supervisor"]) == 0
    assert run(db, "parties", "add", "GOOD", "Good Bakery") == 0
    assert run(db, "parties", "add", "SPOT", "Corner Shop") == 0
    assert (
        run(
            db,
            "parties",
            "settle",
            "GOOD",
            "--amount",
            "100.00",
            "--collected",
            "--reference",
            "RC-1",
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
            "SPOT",
            "--amount",
            "60.00",
            "--collected",
            "--on",
            "2026-12-05",
        )
        == 0
    )
    assert (
        run(
            db, "parties", "settle", "SPOT", "--amount", "20.00", "--refunded", "--on", "2026-12-06"
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_the_receipts_without_a_docket_are_named(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "settlement-docket-gap", "--since", "2026-12-01") == 0
    reading = json.loads(capsys.readouterr().out)
    assert reading["receipts"] == 2
    assert reading["cents"] == 8000
    assert reading["parties"][0]["party"] == "SPOT"
    assert reading["parties"][0]["receipts"] == 2


def test_a_fully_docketed_stretch_reads_empty(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "reports",
            "settlement-docket-gap",
            "--since",
            "2026-12-01",
            "--until",
            "2026-12-04",
        )
        == 0
    )
    assert "has a docket" in capsys.readouterr().out


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "dockets.csv"
    assert (
        run(
            depot,
            "--json",
            "reports",
            "settlement-docket-gap",
            "--since",
            "2026-12-01",
            "--out",
            str(target),
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 2
