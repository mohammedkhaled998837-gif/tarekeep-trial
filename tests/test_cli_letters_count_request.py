"""The note that asks a site to have its stock ready to count."""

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
    """A count opened at a bakery's site with two types on it."""
    db = tmp_path / "ledger.sqlite"
    assert entrypoint(["--db", str(db), "actors", "add", SIGNER, "--role", "supervisor"]) == 0
    for code, name in (("CRATE", "Bakery crate"), ("TRAY", "Bakery tray")):
        assert (
            run(
                db,
                "types",
                "add",
                code,
                name,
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
        run(db, "movements", "intake", "--type", "TRAY", "--quantity", "40", "--on", "2026-12-01")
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
            "12",
            "--on",
            "2026-12-02",
        )
        == 0
    )
    capsys.readouterr()
    assert run(db, "counts", "open", "--at-party", "GOOD", "--type", "CRATE") == 0
    session = capsys.readouterr().out.split()[1]
    return db, session


def test_the_types_the_count_expects_are_named(
    depot: tuple[Path, str], capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    db, session = depot
    target = tmp_path / "request.html"
    assert (
        run(
            db,
            "--json",
            "letters",
            "count-request",
            "--session",
            session,
            "--out",
            str(target),
        )
        == 0
    )
    reading = json.loads(capsys.readouterr().out)
    assert reading["party"] == "GOOD"
    assert reading["expected"] == 12
    assert reading["lines"][0]["type"] == "CRATE"
    page = target.read_text(encoding="utf-8")
    assert "Good Bakery" in page
    assert "CRATE" in page


def test_the_depots_own_count_has_no_site_to_write_to(
    depot: tuple[Path, str], capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    db, _ = depot
    assert run(db, "counts", "open", "--type", "CRATE") == 0
    own = capsys.readouterr().out.split()[1]
    assert (
        run(
            db,
            "letters",
            "count-request",
            "--session",
            own,
            "--out",
            str(tmp_path / "own.html"),
        )
        != 0
    )
    assert "no site to write to" in capsys.readouterr().err
