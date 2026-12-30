"""When each customer's site was last counted."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tarekeep.cli.main import entrypoint

AT = "2026-12-27T09:00:00+00:00"
SIGNER = "Nadia Fouad"
COUNTER = "Omar Said"


def run(db: Path, *args: str) -> int:
    return entrypoint(["--db", str(db), "--at", AT, "--actor", SIGNER, *args])


def count_as(db: Path, *args: str) -> int:
    return entrypoint(["--db", str(db), "--at", AT, "--actor", COUNTER, *args])


@pytest.fixture
def depot(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Path:
    """One customer site counted and posted, one holding stock nobody has counted."""
    db = tmp_path / "ledger.sqlite"
    assert entrypoint(["--db", str(db), "actors", "add", SIGNER, "--role", "supervisor"]) == 0
    assert run(db, "actors", "add", COUNTER, "--role", "supervisor") == 0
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
    assert run(db, "parties", "add", "COUNTED", "Counted Bakery") == 0
    assert run(db, "parties", "add", "QUIET", "Quiet Bakery") == 0
    assert (
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "100", "--on", "2026-12-01")
        == 0
    )
    for party in ("COUNTED", "QUIET"):
        assert (
            run(
                db,
                "movements",
                "issue",
                "--party",
                party,
                "--type",
                "CRATE",
                "--quantity",
                "4",
                "--on",
                "2026-12-02",
            )
            == 0
        )
    capsys.readouterr()
    assert count_as(db, "counts", "open", "--at-party", "COUNTED", "--type", "CRATE") == 0
    session = capsys.readouterr().out.split()[1]
    assert count_as(db, "counts", "record", session, "--type", "CRATE", "--counted", "4") == 0
    assert count_as(db, "counts", "close", session) == 0
    assert run(db, "counts", "post", session) == 0
    capsys.readouterr()
    return db


def test_the_site_nobody_counted_is_read_first(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "count-sites") == 0
    reading = json.loads(capsys.readouterr().out)
    assert [row["party"] for row in reading["sites"]] == ["QUIET", "COUNTED"]
    assert reading["sites"][0]["days"] is None
    assert reading["sites"][1]["counts"] == 1
    assert reading["never_counted"] == 1


def test_a_threshold_keeps_the_never_counted(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "count-sites", "--over-days", "30") == 0
    assert [row["party"] for row in json.loads(capsys.readouterr().out)["sites"]] == ["QUIET"]


def test_the_rows_can_be_written_out(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = depot.parent / "sites.csv"
    assert run(depot, "--json", "reports", "count-sites", "--out", str(target)) == 0
    assert json.loads(capsys.readouterr().out)["written"] == str(target)
    assert target.read_text(encoding="utf-8").count("\n") == 3


def test_the_stock_a_site_holds_is_on_the_page(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A site nobody has counted is only urgent if it is holding something worth counting."""
    assert run(depot, "--json", "reports", "count-sites") == 0
    reading = json.loads(capsys.readouterr().out)
    site = reading["sites"][0]
    assert site["quantity"] > 0
    assert site["value_cents"] > 0
    assert reading["value_cents"] > 0


def test_a_day_before_the_crates_came_back_reads_the_site_holding_them(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The list is drawn for the day: a lot given back later was still at the site then."""
    assert (
        run(
            depot,
            "movements",
            "return",
            "--party",
            "QUIET",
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
    assert run(depot, "--json", "reports", "count-sites", "--as-of", "2026-12-10") == 0
    early = json.loads(capsys.readouterr().out)
    assert sorted(site["party"] for site in early["sites"]) == ["COUNTED", "QUIET"]
    assert run(depot, "--json", "reports", "count-sites", "--as-of", "2026-12-24") == 0
    late = json.loads(capsys.readouterr().out)
    assert [site["party"] for site in late["sites"]] == ["COUNTED"]
