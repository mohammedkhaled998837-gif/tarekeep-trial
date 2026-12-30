"""Deposit charged against cash collected, month by month."""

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
    """Charged in January and February, with half of February's charge collected."""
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
            "10.00",
            "--from",
            "2026-01-01",
        )
        == 0
    )
    assert run(db, "parties", "add", "GOOD", "Good Bakery") == 0
    assert (
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "100", "--on", "2026-01-02")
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
            "10",
            "--on",
            "2026-01-10",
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
            "CRATE",
            "--quantity",
            "20",
            "--on",
            "2026-02-10",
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
            "100.00",
            "--collected",
            "--on",
            "2026-02-15",
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_each_month_carries_its_charge_and_its_collection(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "collection-trend", "--months", "3") == 0
    reading = json.loads(capsys.readouterr().out)
    months = {point["month"]: point for point in reading["points"]}
    assert months["2026-01"]["charged_cents"] == 10_000
    assert months["2026-01"]["collected_cents"] == 0
    assert months["2026-02"]["charged_cents"] == 20_000
    assert months["2026-02"]["collected_cents"] == 10_000
    assert months["2026-02"]["rate"] == 0.5
    assert months["2026-03"]["charged_cents"] == 0


def test_the_weakest_month_is_named(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "reports", "collection-trend", "--months", "3") == 0
    assert "weakest month: 2026-01 at 0%" in capsys.readouterr().out


def test_a_stretch_with_no_money_says_so(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "empty.sqlite"
    assert entrypoint(["--db", str(db), "actors", "add", SIGNER, "--role", "supervisor"]) == 0
    capsys.readouterr()
    assert run(db, "reports", "collection-trend", "--months", "2") == 0
    assert "no deposit was charged or collected" in capsys.readouterr().out


def test_the_rows_can_be_written_to_csv(
    depot: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "trend.csv"
    assert run(depot, "reports", "collection-trend", "--months", "2", "--out", str(target)) == 0
    body = target.read_text(encoding="utf-8")
    assert "month,charged,collected,refunded,rate" in body
    assert "2026-02,200.00,100.00,0.00,50%" in body
