"""Reservation commands through the real entry point."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tarekeep.cli.main import entrypoint

AT = "2026-12-27T09:00:00+00:00"
SIGNER = "Nadia Fouad"


def run(db: Path, *args: str, at: str = AT) -> int:
    return entrypoint(["--db", str(db), "--at", at, "--actor", SIGNER, *args])


@pytest.fixture
def depot(tmp_path: Path) -> Path:
    """Sixty crates on site and one customer to promise them to."""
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
    assert run(db, "parties", "add", "ACME", "Acme Bakeries") == 0
    assert (
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "60", "--on", "2026-12-20")
        == 0
    )
    return db


def test_a_promise_reads_back_in_text(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run(
            depot,
            "reservations",
            "add",
            "ACME",
            "CRATE",
            "--quantity",
            "40",
            "--pickup",
            "2026-12-30",
        )
        == 0
    )
    output = capsys.readouterr().out
    assert "rsv-000001" in output
    assert "40 promised for 2026-12-30" in output
    assert "free after this promise: 20" in output


def test_a_promise_reads_back_in_json(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        entrypoint(
            [
                "--db",
                str(depot),
                "--at",
                AT,
                "--actor",
                SIGNER,
                "--json",
                "reservations",
                "add",
                "ACME",
                "CRATE",
                "--quantity",
                "40",
                "--pickup",
                "2026-12-30",
            ]
        )
        == 0
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["reservation"]["party_code"] == "ACME"
    assert payload["reservation"]["days_to_pickup"] == 3
    assert payload["free_after"] == 20


def test_a_promise_beyond_the_pool_exits_negative(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "reservations",
            "add",
            "ACME",
            "CRATE",
            "--quantity",
            "80",
            "--pickup",
            "2026-12-30",
        )
        == 1
    )
    assert "reservation.over_capacity" in capsys.readouterr().err


def test_an_unknown_party_is_unusable_input(depot: Path) -> None:
    assert (
        run(
            depot,
            "reservations",
            "add",
            "NOPE",
            "CRATE",
            "--quantity",
            "1",
            "--pickup",
            "2026-12-30",
        )
        == 2
    )


def test_the_list_and_the_capacity_page_agree(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "reservations",
            "add",
            "ACME",
            "CRATE",
            "--quantity",
            "25",
            "--pickup",
            "2026-12-29",
        )
        == 0
    )
    capsys.readouterr()
    assert run(depot, "reservations", "list") == 0
    listing = capsys.readouterr().out
    assert "ACME" in listing
    assert "CRATE" in listing
    assert run(depot, "reservations", "capacity") == 0
    page = capsys.readouterr().out
    assert "60" in page
    assert "25" in page
    assert "35" in page


def test_a_promise_can_be_cancelled_and_the_room_comes_back(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "reservations",
            "add",
            "ACME",
            "CRATE",
            "--quantity",
            "50",
            "--pickup",
            "2026-12-29",
        )
        == 0
    )
    capsys.readouterr()
    assert run(depot, "reservations", "cancel", "rsv-000001", "--reason", "order dropped") == 0
    assert "free again" in capsys.readouterr().out
    assert (
        run(
            depot,
            "reservations",
            "add",
            "ACME",
            "CRATE",
            "--quantity",
            "50",
            "--pickup",
            "2026-12-31",
        )
        == 0
    )


def test_a_promise_can_be_fulfilled_once(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run(
            depot,
            "reservations",
            "add",
            "ACME",
            "CRATE",
            "--quantity",
            "10",
            "--pickup",
            "2026-12-29",
        )
        == 0
    )
    capsys.readouterr()
    assert (
        run(depot, "movements", "issue", "--party", "ACME", "--type", "CRATE", "--quantity", "10")
        == 0
    )
    assert run(depot, "reservations", "fulfil", "1", "--note", "collected") == 0
    assert "fulfilled" in capsys.readouterr().out
    assert run(depot, "reservations", "fulfil", "1") == 1


def test_the_sweep_reports_what_lapsed(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run(
            depot,
            "reservations",
            "add",
            "ACME",
            "CRATE",
            "--quantity",
            "10",
            "--pickup",
            "2026-12-29",
        )
        == 0
    )
    capsys.readouterr()
    assert run(depot, "reservations", "expire", at="2027-01-05T09:00:00+00:00") == 0
    output = capsys.readouterr().out
    assert "rsv-000001" in output
    assert "2026-12-29" in output


def test_showing_a_promise_names_the_words(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run(
            depot,
            "reservations",
            "add",
            "ACME",
            "CRATE",
            "--quantity",
            "10",
            "--pickup",
            "2026-12-29",
            "--note",
            "new account",
        )
        == 0
    )
    capsys.readouterr()
    assert run(depot, "reservations", "show", "rsv-000001") == 0
    output = capsys.readouterr().out
    assert "ACME" in output
    assert "new account" in output
    assert "status     open" in output


def test_the_list_can_be_written_as_csv(
    depot: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "reservations",
            "add",
            "ACME",
            "CRATE",
            "--quantity",
            "10",
            "--pickup",
            "2026-12-29",
        )
        == 0
    )
    capsys.readouterr()
    out = tmp_path / "promises.csv"
    assert run(depot, "reservations", "list", "--out", str(out)) == 0
    text = out.read_text()
    assert text.splitlines()[0].startswith("id,party,type,quantity")
    assert "ACME" in text


def test_an_issue_can_keep_the_promise_it_was_made_for(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "reservations",
            "add",
            "ACME",
            "CRATE",
            "--quantity",
            "12",
            "--pickup",
            "2026-12-29",
        )
        == 0
    )
    capsys.readouterr()
    assert (
        run(
            depot,
            "movements",
            "issue",
            "--type",
            "CRATE",
            "--party",
            "ACME",
            "--quantity",
            "12",
            "--on",
            "2026-12-29",
            "--reservation",
            "rsv-000001",
            at="2026-12-29T09:00:00+00:00",
        )
        == 0
    )
    capsys.readouterr()
    assert run(depot, "reservations", "show", "rsv-000001") == 0
    assert "fulfilled" in capsys.readouterr().out


def test_an_issue_that_does_not_match_the_promise_leaves_both_alone(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "reservations",
            "add",
            "ACME",
            "CRATE",
            "--quantity",
            "12",
            "--pickup",
            "2026-12-29",
        )
        == 0
    )
    capsys.readouterr()
    assert (
        run(
            depot,
            "movements",
            "issue",
            "--type",
            "CRATE",
            "--party",
            "ACME",
            "--quantity",
            "9",
            "--on",
            "2026-12-29",
            "--reservation",
            "rsv-000001",
            at="2026-12-29T09:00:00+00:00",
        )
        == 1
    )
    assert "reservation.quantity_mismatch" in capsys.readouterr().err
    assert run(depot, "reservations", "show", "rsv-000001") == 0
    assert "status     open" in capsys.readouterr().out


def test_the_month_report_says_what_was_kept(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "reservations",
            "add",
            "ACME",
            "CRATE",
            "--quantity",
            "10",
            "--pickup",
            "2026-12-29",
        )
        == 0
    )
    capsys.readouterr()
    assert (
        run(
            depot,
            "movements",
            "issue",
            "--type",
            "CRATE",
            "--party",
            "ACME",
            "--quantity",
            "10",
            "--on",
            "2026-12-29",
            "--reservation",
            "1",
            at="2026-12-29T09:00:00+00:00",
        )
        == 0
    )
    capsys.readouterr()
    assert run(depot, "reports", "promises", "--from", "2026-12-01", "--to", "2026-12-31") == 0
    output = capsys.readouterr().out
    assert "ACME" in output
    assert "10 promised, 10 kept, 0 broken" in output


def test_a_period_that_ends_before_it_starts_is_unusable(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "reports", "promises", "--from", "2026-12-31", "--to", "2026-12-01") == 2
    assert "input.bad_period" in capsys.readouterr().err


def test_the_promises_report_can_be_read_by_day(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    assert (
        run(
            depot,
            "--json",
            "reservations",
            "add",
            "ACME",
            "CRATE",
            "--quantity",
            "10",
            "--pickup",
            "2026-12-29",
            at="2026-12-29T09:00:00+00:00",
        )
        == 0
    )
    capsys.readouterr()
    target = tmp_path / "promises.csv"
    assert (
        run(
            depot,
            "reports",
            "promises",
            "--from",
            "2026-12-01",
            "--to",
            "2026-12-31",
            "--by-day",
            "--out",
            str(target),
        )
        == 0
    )
    output = capsys.readouterr().out
    assert "2026-12-29" in output
    assert (
        target.read_text().splitlines()[0]
        == "day,promised,kept,broken,dropped,open,kept_share,by_hand"
    )
