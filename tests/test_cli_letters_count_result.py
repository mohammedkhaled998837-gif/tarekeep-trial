"""The page that tells a customer what the count found."""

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
    """A count at a bakery's site that came up two crates short."""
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
    capsys.readouterr()
    assert run(db, "counts", "open", "--at-party", "GOOD", "--type", "CRATE") == 0
    session = capsys.readouterr().out.split()[1]
    assert run(db, "counts", "record", session, "--type", "CRATE", "--counted", "18") == 0
    assert run(db, "counts", "close", session) == 0
    capsys.readouterr()
    return db, session


def test_the_variance_is_reported(
    depot: tuple[Path, str], capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    db, session = depot
    target = tmp_path / "result.html"
    assert (
        run(db, "--json", "letters", "count-result", "--session", session, "--out", str(target))
        == 0
    )
    reading = json.loads(capsys.readouterr().out)
    assert reading["party"] == "GOOD"
    assert reading["short"] == 2
    assert reading["lines"][0]["variance"] == -2
    page = target.read_text(encoding="utf-8")
    assert "Good Bakery" in page
    assert "-2" in page


def test_the_depots_own_count_has_no_customer_to_write_to(
    depot: tuple[Path, str], capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    db, _ = depot
    assert run(db, "counts", "open", "--type", "CRATE") == 0
    own = capsys.readouterr().out.split()[1]
    assert (
        run(
            db,
            "letters",
            "count-result",
            "--session",
            own,
            "--out",
            str(tmp_path / "own.html"),
        )
        != 0
    )
    assert "no customer to write to" in capsys.readouterr().err


def test_the_page_says_what_the_difference_is_worth(
    depot: tuple[Path, str], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A short line is stock; the customer argues about the money behind it."""
    db, session = depot
    target = tmp_path / "result.html"
    assert (
        run(db, "--json", "letters", "count-result", "--session", session, "--out", str(target))
        == 0
    )
    reading = json.loads(capsys.readouterr().out)
    line = reading["lines"][0]
    assert line["rate_cents"] == 500
    assert line["value_cents"] == line["variance"] * line["rate_cents"]
    assert "Deposit behind the difference" in target.read_text(encoding="utf-8")
