"""The notice that tells a customer what was written off against them."""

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
    """A bakery that lost one crate and had two more damaged."""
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
            "loss",
            "--party",
            "GOOD",
            "--type",
            "CRATE",
            "--quantity",
            "1",
            "--on",
            "2026-12-08",
        )
        == 0
    )
    assert (
        run(
            db,
            "movements",
            "damage",
            "--party",
            "GOOD",
            "--type",
            "CRATE",
            "--quantity",
            "2",
            "--on",
            "2026-12-12",
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_the_write_offs_and_their_deposit_are_named(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    target = tmp_path / "notice.html"
    assert (
        run(
            depot,
            "--json",
            "letters",
            "loss-notice",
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
    assert reading["containers"] == 1
    assert reading["value_cents"] == 500
    assert reading["lines"][1]["value_cents"] == 0
    assert [item["how"] for item in reading["lines"]] == ["lost", "damaged"]
    page = target.read_text(encoding="utf-8")
    assert "Good Bakery" in page
    assert "damaged" in page
    assert "5.00" in page


def test_a_clean_period_reads_empty(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    target = tmp_path / "clean.html"
    assert (
        run(
            depot,
            "--json",
            "letters",
            "loss-notice",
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
    assert "Nothing of yours was written off" in target.read_text(encoding="utf-8")
