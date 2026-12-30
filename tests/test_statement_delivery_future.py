"""A handover cannot be recorded on a day that has not happened.

A statement marked as handed over tomorrow is a page the customer has not seen, and every report
that asks who is up to date counts them as served. The handover is written when it happens, so a
future date is refused the same way a future settlement is.
"""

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
def depot(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> tuple[Path, str]:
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
            "10",
            "--on",
            "2026-11-02",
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
    capsys.readouterr()
    assert run(db, "--json", "statements", "list", "--party", "GOOD") == 0
    statement = json.loads(capsys.readouterr().out)["statements"][0]["id"]
    return db, statement


def test_a_handover_in_the_future_is_refused(
    depot: tuple[Path, str], capsys: pytest.CaptureFixture[str]
) -> None:
    db, statement = depot
    assert (
        run(db, "statements", "deliver", statement, "--method", "printed", "--on", "2027-03-01")
        != 0
    )
    assert "future" in capsys.readouterr().err


def test_a_handover_today_is_kept(
    depot: tuple[Path, str], capsys: pytest.CaptureFixture[str]
) -> None:
    db, statement = depot
    assert (
        run(db, "statements", "deliver", statement, "--method", "printed", "--on", "2026-12-27")
        == 0
    )
    assert "printed" in capsys.readouterr().out
