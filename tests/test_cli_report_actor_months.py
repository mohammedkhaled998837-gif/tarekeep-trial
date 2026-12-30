"""Who recorded what, month by month."""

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
    """Two changes signed in January and one in February."""
    db = tmp_path / "ledger.sqlite"
    assert entrypoint(["--db", str(db), "actors", "add", SIGNER, "--role", "supervisor"]) == 0
    steps = (
        (
            "2026-01-02T09:00:00+00:00",
            (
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
            ),
        ),
        ("2026-01-03T09:00:00+00:00", ("parties", "add", "GOOD", "Good Bakery")),
        (
            "2026-01-04T09:00:00+00:00",
            ("movements", "intake", "--type", "CRATE", "--quantity", "50", "--on", "2026-01-02"),
        ),
        (
            "2026-02-10T09:00:00+00:00",
            (
                "movements",
                "issue",
                "--party",
                "GOOD",
                "--type",
                "CRATE",
                "--quantity",
                "5",
                "--on",
                "2026-01-10",
            ),
        ),
    )
    for moment, args in steps:
        assert entrypoint(["--db", str(db), "--at", moment, "--actor", SIGNER, *args]) == 0
    capsys.readouterr()
    return db


def test_each_month_carries_what_was_signed(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "actor-months", "--months", "3") == 0
    reading = json.loads(capsys.readouterr().out)
    months = {row["month"]: row for row in reading["rows"]}
    assert months["2026-01"]["events"] == 3
    assert months["2026-02"]["events"] == 1
    assert months["2026-01"]["actor"] == SIGNER


def test_each_month_is_totalled_with_how_many_signed_it(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "reports", "actor-months", "--months", "3") == 0
    out = capsys.readouterr().out
    assert "2026-01  3 change(s) by 1 person(s)" in out
    assert "2026-02  1 change(s) by 1 person(s)" in out


def test_a_stretch_with_nothing_signed_says_so(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "empty.sqlite"
    assert entrypoint(["--db", str(db), "actors", "add", SIGNER, "--role", "supervisor"]) == 0
    capsys.readouterr()
    assert run(db, "reports", "actor-months", "--months", "2", "--until", "2025-06-30") == 0
    assert "nobody signed a change" in capsys.readouterr().out
