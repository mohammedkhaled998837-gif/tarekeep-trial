"""The receipt for the containers a customer brought back."""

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
    """A bakery that took twenty crates and brought twelve back."""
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
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "100", "--on", "2026-12-01")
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
            "2026-12-02",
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
            "12",
            "--on",
            "2026-12-10",
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_what_came_back_and_what_it_released(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    target = tmp_path / "receipt.html"
    assert (
        run(
            depot,
            "--json",
            "letters",
            "intake-receipt",
            "--party",
            "GOOD",
            "--since",
            "2026-12-01",
            "--out",
            str(target),
        )
        == 0
    )
    reading = json.loads(capsys.readouterr().out)
    assert reading["containers"] == 12
    assert reading["released_cents"] == 6000
    page = target.read_text(encoding="utf-8")
    assert "60.00" in page
    assert "CRATE" in page


def test_a_period_with_nothing_back_reads_empty(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    target = tmp_path / "quiet.html"
    assert (
        run(
            depot,
            "--json",
            "letters",
            "intake-receipt",
            "--party",
            "GOOD",
            "--since",
            "2026-12-01",
            "--until",
            "2026-12-05",
            "--out",
            str(target),
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["containers"] == 0
    assert "Nothing came back" in target.read_text(encoding="utf-8")
