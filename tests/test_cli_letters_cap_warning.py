"""The letter that says where a customer's deposit cap stands."""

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
    """A bakery capped at 50.00 and holding exactly that."""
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
    assert run(db, "parties", "add", "SPOT", "Corner Shop") == 0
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
            "10",
            "--on",
            "2026-12-02",
        )
        == 0
    )
    assert run(db, "parties", "limit", "GOOD", "--deposit-limit", "50.00") == 0
    capsys.readouterr()
    return db


def test_the_cap_and_the_room_left_are_written(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    target = tmp_path / "cap.html"
    assert (
        run(depot, "--json", "letters", "cap-warning", "--party", "GOOD", "--out", str(target)) == 0
    )
    reading = json.loads(capsys.readouterr().out)
    assert reading["party"] == "GOOD"
    assert reading["held_cents"] == 5000
    assert reading["limit_cents"] == 5000
    assert reading["room_cents"] == 0
    assert reading["used_percent"] == 100
    page = target.read_text(encoding="utf-8")
    assert "Good Bakery" in page
    assert "50.00" in page
    assert "none" in page


def test_a_customer_with_no_cap_is_refused(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    assert (
        run(depot, "letters", "cap-warning", "--party", "SPOT", "--out", str(tmp_path / "x.html"))
        != 0
    )
    assert "no deposit cap" in capsys.readouterr().err


def test_the_room_left_is_read_when_some_is_left(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "roomy.sqlite"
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
            "10",
            "--on",
            "2026-12-02",
        )
        == 0
    )
    assert run(db, "parties", "limit", "GOOD", "--deposit-limit", "80.00") == 0
    capsys.readouterr()
    assert (
        run(
            db,
            "--json",
            "letters",
            "cap-warning",
            "--party",
            "GOOD",
            "--out",
            str(tmp_path / "cap.html"),
        )
        == 0
    )
    reading = json.loads(capsys.readouterr().out)
    assert reading["limit_cents"] == 8000
    assert reading["room_cents"] == 3000
    assert reading["used_percent"] == 62


def test_a_letter_dated_before_a_return_still_counts_the_stock(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The cap letter counts what the customer held on the day it is dated.

    The cap is set in June, the crates go out in June, and four come back later in June, so a
    letter dated before that return has to count the ten crates the customer still held then.
    """
    db = tmp_path / "capped.sqlite"
    assert entrypoint(["--db", str(db), "actors", "add", SIGNER, "--role", "supervisor"]) == 0

    def at(when: str, *args: str) -> int:
        return entrypoint(["--db", str(db), "--at", when, "--actor", SIGNER, *args])

    assert (
        at(
            "2026-06-01T09:00:00+00:00",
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
    assert at("2026-06-01T09:00:00+00:00", "parties", "add", "GOOD", "Good Bakery") == 0
    assert (
        at("2026-06-01T09:00:00+00:00", "parties", "limit", "GOOD", "--deposit-limit", "50.00") == 0
    )
    assert (
        at(
            "2026-06-01T09:00:00+00:00",
            "movements",
            "intake",
            "--type",
            "CRATE",
            "--quantity",
            "100",
            "--on",
            "2026-06-01",
        )
        == 0
    )
    assert (
        at(
            "2026-06-02T09:00:00+00:00",
            "movements",
            "issue",
            "--party",
            "GOOD",
            "--type",
            "CRATE",
            "--quantity",
            "10",
            "--on",
            "2026-06-02",
        )
        == 0
    )
    assert (
        at(
            "2026-06-20T09:00:00+00:00",
            "movements",
            "return",
            "--party",
            "GOOD",
            "--type",
            "CRATE",
            "--quantity",
            "4",
            "--on",
            "2026-06-20",
        )
        == 0
    )
    capsys.readouterr()
    early = tmp_path / "early.html"
    assert (
        at(
            "2026-06-27T09:00:00+00:00",
            "--json",
            "letters",
            "cap-warning",
            "--party",
            "GOOD",
            "--on",
            "2026-06-10",
            "--out",
            str(early),
        )
        == 0
    )
    reading = json.loads(capsys.readouterr().out)
    assert reading["held_cents"] == 5000
    assert reading["room_cents"] == 0
    late = tmp_path / "late.html"
    assert (
        at(
            "2026-06-27T09:00:00+00:00",
            "--json",
            "letters",
            "cap-warning",
            "--party",
            "GOOD",
            "--on",
            "2026-06-24",
            "--out",
            str(late),
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["held_cents"] == 3000
