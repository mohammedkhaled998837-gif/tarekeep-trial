"""How long after the crates came back the deposit went back."""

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
    """Six crates out, four back on the fifth, the money handed back nine days later."""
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
            "6",
            "--on",
            "2026-11-02",
        )
        == 0
    )
    assert (
        run(
            db,
            "parties",
            "settle",
            "GOOD",
            "--amount",
            "30.00",
            "--collected",
            "--on",
            "2026-11-02",
        )
        == 0
    )
    assert (
        run(
            db,
            "movements",
            "return",
            "--party",
            "GOOD",
            "--type",
            "CRATE",
            "--quantity",
            "4",
            "--on",
            "2026-12-05",
        )
        == 0
    )
    assert (
        run(
            db, "parties", "settle", "GOOD", "--amount", "20.00", "--refunded", "--on", "2026-12-14"
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_the_wait_after_the_return_is_read(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "--json", "reports", "refund-gap", "--since", "2026-12-01") == 0
    reading = json.loads(capsys.readouterr().out)
    assert reading["count"] == 1
    assert reading["amount_cents"] == 2000
    assert reading["refunds"][0]["last_return_on"] == "2026-12-05"
    assert reading["refunds"][0]["days"] == 9


def test_a_stretch_with_no_refund_reads_empty(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(depot, "reports", "refund-gap", "--since", "2026-11-01", "--until", "2026-11-30") == 0
    )
    assert "no refund went out" in capsys.readouterr().out


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "refunds.csv"
    assert (
        run(depot, "--json", "reports", "refund-gap", "--since", "2026-12-01", "--out", str(target))
        == 0
    )
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 2
