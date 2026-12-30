"""Customers who have gone quiet while their stock is still on the floor."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tarekeep.cli.main import entrypoint

AT = "2026-12-27T09:00:00+00:00"
SIGNER = "Nadia Fouad"


def run(db: Path, *args: str) -> int:
    return entrypoint(["--db", str(db), "--at", AT, "--actor", SIGNER, *args])


def run_at(db: Path, at: str, *args: str) -> int:
    return entrypoint(["--db", str(db), "--at", at, "--actor", SIGNER, *args])


@pytest.fixture
def depot(tmp_path: Path) -> Path:
    """One customer last seen in September, one seen this week."""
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
    assert run(db, "parties", "add", "QUIET", "Quiet Bakery") == 0
    assert run(db, "parties", "add", "BUSY", "Busy Bakery") == 0
    assert (
        run_at(
            db,
            "2026-09-20T09:00:00+00:00",
            "movements",
            "intake",
            "--type",
            "CRATE",
            "--quantity",
            "100",
            "--on",
            "2026-09-20",
        )
        == 0
    )
    assert (
        run_at(
            db,
            "2026-09-21T09:00:00+00:00",
            "movements",
            "issue",
            "--type",
            "CRATE",
            "--party",
            "QUIET",
            "--quantity",
            "40",
            "--on",
            "2026-09-21",
        )
        == 0
    )
    assert (
        run(
            db,
            "movements",
            "issue",
            "--type",
            "CRATE",
            "--party",
            "BUSY",
            "--quantity",
            "10",
            "--on",
            "2026-12-24",
        )
        == 0
    )
    return db


def test_the_customer_nobody_heard_from_is_listed_with_what_they_hold(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "reports", "dormant") == 0
    output = capsys.readouterr().out
    assert "QUIET" in output
    assert "BUSY" not in output
    assert "40" in output


def test_the_report_reads_how_long_the_quiet_has_been(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "dormant") == 0
    quiet = json.loads(capsys.readouterr().out)["quiet"]
    assert [row["party"] for row in quiet] == ["QUIET"]
    assert quiet[0]["days_quiet"] == 97
    assert quiet[0]["containers_out"] == 40
    assert quiet[0]["last_seen"] == "2026-09-21"


def test_a_short_quiet_spell_is_left_alone(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "reports", "dormant", "--over-days", "120") == 0
    assert "every customer has been heard from" in capsys.readouterr().out


def test_the_ones_holding_nothing_can_be_skipped(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "parties", "add", "GONE", "Gone Ltd") == 0
    capsys.readouterr()
    assert run(depot, "--json", "reports", "dormant", "--with-stock") == 0
    quiet = json.loads(capsys.readouterr().out)["quiet"]
    assert [row["party"] for row in quiet] == ["QUIET"]


def test_the_rows_can_be_written_out_for_the_round_of_calls(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    target = tmp_path / "quiet.csv"
    assert run(depot, "reports", "dormant", "--out", str(target)) == 0
    assert "wrote 1 row(s)" in capsys.readouterr().out
    assert target.read_text(encoding="utf-8").splitlines()[1].startswith("QUIET,")


def test_a_negative_floor_is_refused(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "reports", "dormant", "--over-days", "-5") != 0
    assert "cannot be negative" in capsys.readouterr().err


def test_the_biggest_accounts_come_first(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "--json", "reports", "top-parties") == 0
    parties = json.loads(capsys.readouterr().out)["parties"]
    assert [row["party"] for row in parties] == ["QUIET", "BUSY"]
    assert parties[0]["containers_out"] == 40


def test_the_ranking_can_read_the_deposit_instead(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "parties",
            "settle",
            "BUSY",
            "--amount",
            "90.00",
            "--collected",
            "--on",
            "2026-12-20",
        )
        == 0
    )
    capsys.readouterr()
    assert run(depot, "--json", "reports", "top-parties", "--by", "cash") == 0
    parties = json.loads(capsys.readouterr().out)["parties"]
    assert parties[0]["party"] == "BUSY"
    assert parties[0]["cash_cents"] == 9000


def test_the_list_stops_at_the_limit(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "--json", "reports", "top-parties", "--limit", "1") == 0
    assert len(json.loads(capsys.readouterr().out)["parties"]) == 1


def test_a_limit_below_one_is_refused(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "reports", "top-parties", "--limit", "0") != 0
    assert "at least 1" in capsys.readouterr().err
