"""The page a carrier signs when the van leaves."""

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
    """One keg handed to a carrier, one still with the customer."""
    db = tmp_path / "ledger.sqlite"
    assert entrypoint(["--db", str(db), "actors", "add", SIGNER, "--role", "supervisor"]) == 0
    assert (
        run(
            db,
            "types",
            "add",
            "KEG",
            "Keg",
            "--tracking",
            "serial",
            "--deposit",
            "30.00",
            "--from",
            "2026-01-01",
        )
        == 0
    )
    assert run(db, "parties", "add", "GOOD", "Good Bakery") == 0
    assert run(db, "parties", "add", "CAR", "Fast Freight", "--role", "carrier") == 0
    assert (
        run(
            db,
            "containers",
            "register-batch",
            "KEG",
            "--type",
            "KEG",
            "--start",
            "1",
            "--count",
            "2",
            "--width",
            "4",
            "--acquired",
            "2026-01-05",
        )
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
            "KEG",
            "--serial",
            "KEG0001",
            "--serial",
            "KEG0002",
            "--on",
            "2026-03-02",
        )
        == 0
    )
    assert (
        run(
            db,
            "movements",
            "transfer",
            "--from",
            "GOOD",
            "--to",
            "CAR",
            "--type",
            "KEG",
            "--serial",
            "KEG0001",
            "--on",
            "2026-03-05",
        )
        == 0
    )
    capsys.readouterr()
    return db


def test_the_load_is_named_serial_by_serial(
    depot: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "manifest.html"
    assert (
        run(
            depot, "--json", "letters", "transit-manifest", "--carrier", "CAR", "--out", str(target)
        )
        == 0
    )
    reading = json.loads(capsys.readouterr().out)
    assert reading["containers"] == 1
    assert reading["value_cents"] == 3000
    assert [line["serial"] for line in reading["lines"]] == ["KEG0001"]
    page = target.read_text(encoding="utf-8")
    assert "Fast Freight" in page
    assert "KEG0001" in page
    assert "30.00" in page
    assert "Received by" in page


def test_a_carrier_with_an_empty_van_gets_a_page_that_says_so(
    depot: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "parties", "add", "SLOW", "Slow Haulage", "--role", "carrier") == 0
    target = tmp_path / "empty.html"
    assert (
        run(
            depot,
            "letters",
            "transit-manifest",
            "--carrier",
            "SLOW",
            "--out",
            str(target),
        )
        == 0
    )
    page = target.read_text(encoding="utf-8")
    assert "0" in page
    capsys.readouterr()


def test_a_party_that_is_not_a_carrier_gets_no_manifest(
    depot: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "wrong.html"
    assert run(depot, "letters", "transit-manifest", "--carrier", "GOOD", "--out", str(target)) == 1
    assert "does not carry a load" in capsys.readouterr().err
    assert not target.exists()
