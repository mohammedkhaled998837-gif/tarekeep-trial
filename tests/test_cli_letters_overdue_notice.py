"""The notice that tells a customer their stock has been out too long."""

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
    """One customer with crates out since the summer, one with a fresh issue."""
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
    for code, name in (("GOOD", "Good Bakery"), ("SPOT", "Corner Shop")):
        assert run(db, "parties", "add", code, name) == 0
    assert (
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "100", "--on", "2026-06-01")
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
            "8",
            "--on",
            "2026-07-01",
        )
        == 0
    )
    assert (
        run(
            db,
            "movements",
            "issue",
            "--party",
            "SPOT",
            "--type",
            "CRATE",
            "--quantity",
            "4",
            "--on",
            "2026-12-20",
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_only_the_overdue_customer_is_noticed(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    target = tmp_path / "notice.html"
    assert (
        run(depot, "--json", "letters", "overdue-notice", "--party", "GOOD", "--out", str(target))
        == 0
    )
    reading = json.loads(capsys.readouterr().out)
    assert reading["containers"] == 8
    assert reading["lots"] == 1
    page = target.read_text(encoding="utf-8")
    assert "Good Bakery" in page
    assert "2026-07-01" in page


def test_a_customer_inside_the_window_is_refused(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    assert (
        run(
            depot,
            "letters",
            "overdue-notice",
            "--party",
            "SPOT",
            "--out",
            str(tmp_path / "none.html"),
        )
        != 0
    )
    assert "nothing out longer than" in capsys.readouterr().err
