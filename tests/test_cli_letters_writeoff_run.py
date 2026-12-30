"""The page that records the aged stock written off."""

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
    """Crates out since the spring, written off as aged in December."""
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
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "100", "--on", "2026-03-01")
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
            "2026-04-01",
        )
        == 0
    )
    capsys.readouterr()
    assert run(db, "reports", "aged-loss", "--apply") == 0
    capsys.readouterr()
    return db


def test_the_run_and_what_it_took_are_written(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    target = tmp_path / "runs.html"
    assert (
        run(
            depot,
            "--json",
            "letters",
            "writeoff-run",
            "--since",
            "2026-12-01",
            "--out",
            str(target),
        )
        == 0
    )
    reading = json.loads(capsys.readouterr().out)
    assert len(reading["runs"]) == 1
    assert reading["runs"][0]["quantity"] == 6
    assert reading["value_cents"] == 3000
    page = target.read_text(encoding="utf-8")
    assert "written off" in page
    assert "30.00" in page


def test_a_period_with_no_run_reads_empty(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    target = tmp_path / "quiet.html"
    assert (
        run(
            depot,
            "--json",
            "letters",
            "writeoff-run",
            "--since",
            "2026-11-01",
            "--until",
            "2026-11-30",
            "--out",
            str(target),
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["runs"] == []
    assert "Nothing was written off" in target.read_text(encoding="utf-8")
