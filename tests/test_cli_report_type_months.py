"""What each container type earned in deposit, month by month."""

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
    """Crates charged in January and less in February, kegs charged in January only."""
    db = tmp_path / "ledger.sqlite"
    assert entrypoint(["--db", str(db), "actors", "add", SIGNER, "--role", "supervisor"]) == 0
    for code, name, deposit in (("CRATE", "Bakery crate", "10.00"), ("KEG", "Keg", "30.00")):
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
                deposit,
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
        run(db, "movements", "intake", "--type", "KEG", "--quantity", "20", "--on", "2026-01-02")
        == 0
    )
    for code, quantity, on in (
        ("CRATE", "10", "2026-01-10"),
        ("CRATE", "4", "2026-02-10"),
        ("KEG", "2", "2026-01-12"),
    ):
        assert (
            run(
                db,
                "movements",
                "issue",
                "--party",
                "GOOD",
                "--type",
                code,
                "--quantity",
                quantity,
                "--on",
                on,
            )
            == 0
        )
    capsys.readouterr()
    return db


def test_each_month_is_valued_at_the_deposit_it_charged(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "--json",
            "reports",
            "type-months",
            "--since",
            "2026-01-01",
            "--until",
            "2026-02-28",
        )
        == 0
    )
    reading = json.loads(capsys.readouterr().out)
    charged = {(row["month"], row["type"]): row["value_cents"] for row in reading["rows"]}
    assert charged[("2026-01", "CRATE")] == 10_000
    assert charged[("2026-01", "KEG")] == 6_000
    assert charged[("2026-02", "CRATE")] == 4_000
    assert reading["charged_cents"] == 20_000


def test_the_biggest_fall_between_the_last_two_months_is_named(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(depot, "reports", "type-months", "--since", "2026-01-01", "--until", "2026-02-28") == 0
    )
    out = capsys.readouterr().out
    assert "2026-02  40.00 charged" in out
    assert "2026-01  160.00 charged" in out
    assert "biggest fall: CRATE from 100.00 to 40.00" in out


def test_one_type_can_be_read_on_its_own(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run(
            depot,
            "--json",
            "reports",
            "type-months",
            "--since",
            "2026-01-01",
            "--until",
            "2026-02-28",
            "--type",
            "KEG",
        )
        == 0
    )
    reading = json.loads(capsys.readouterr().out)
    assert [row["type"] for row in reading["rows"]] == ["KEG"]


def test_a_backwards_stretch_is_refused(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run(depot, "reports", "type-months", "--since", "2026-02-28", "--until", "2026-01-01") == 2
    )
    assert "since is after until" in capsys.readouterr().err
