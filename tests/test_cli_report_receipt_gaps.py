"""Deposit money written down without a receipt number."""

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
    """One receipt written down with its number, two without."""
    db = tmp_path / "ledger.sqlite"
    assert entrypoint(["--db", str(db), "actors", "add", SIGNER, "--role", "supervisor"]) == 0
    assert run(db, "parties", "add", "GOOD", "Good Bakery") == 0
    assert run(db, "parties", "add", "SLOW", "Slow Bakery") == 0
    assert (
        run(
            db,
            "parties",
            "settle",
            "GOOD",
            "--amount",
            "40.00",
            "--collected",
            "--on",
            "2026-12-10",
            "--reference",
            "RCPT-1",
        )
        == 0
    )
    assert (
        run(
            db,
            "parties",
            "settle",
            "SLOW",
            "--amount",
            "60.00",
            "--collected",
            "--on",
            "2026-12-12",
            "--note",
            "taken at the counter",
        )
        == 0
    )
    assert (
        run(
            db, "parties", "settle", "GOOD", "--amount", "25.00", "--refunded", "--on", "2026-12-14"
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_the_receipts_with_no_number_are_the_ones_listed(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "--json",
            "reports",
            "receipt-gaps",
            "--since",
            "2026-12-01",
            "--until",
            "2026-12-31",
        )
        == 0
    )
    reading = json.loads(capsys.readouterr().out)
    assert reading["settlements"] == 3
    assert reading["gap_count"] == 2
    assert reading["gap_cents"] == 8500
    assert [gap["party"] for gap in reading["gaps"]] == ["SLOW", "GOOD"]
    assert reading["gaps"][0]["days"] == 19


def test_a_minimum_hides_the_small_gaps(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run(depot, "--json", "reports", "receipt-gaps", "--since", "2026-12-01", "--min", "50.00")
        == 0
    )
    reading = json.loads(capsys.readouterr().out)
    assert [gap["party"] for gap in reading["gaps"]] == ["SLOW"]


def test_a_stretch_with_no_money_moves_reads_empty(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(depot, "reports", "receipt-gaps", "--since", "2026-11-01", "--until", "2026-11-30") == 0
    )
    printed = capsys.readouterr().out
    assert "every one of the 0 settlement(s)" in printed


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "gaps.csv"
    assert (
        run(
            depot,
            "--json",
            "reports",
            "receipt-gaps",
            "--since",
            "2026-12-01",
            "--out",
            str(target),
        )
        == 0
    )
    reading = json.loads(capsys.readouterr().out)
    assert reading["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 3
