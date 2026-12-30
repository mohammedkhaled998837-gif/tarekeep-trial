"""Deposit settlements through the real entry point."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tarekeep.cli.main import entrypoint
from tests.conftest import CLI_SIGNER as SIGNER
from tests.conftest import run_cli as run


@pytest.fixture(name="depot")
def depot_fixture(cli_depot: Path) -> Path:
    """The seeded ledger: one crate type at 5.00, ACME holding ten of them."""
    return cli_depot


@pytest.fixture
def depot(tmp_path: Path) -> Path:
    """One customer holding ten crates at 5.00."""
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
        run(db, "movements", "intake", "--type", "CRATE", "--quantity", "50", "--on", "2026-12-01")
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
            "ACME",
            "--quantity",
            "10",
            "--on",
            "2026-12-02",
        )
        == 0
    )
    return db


def test_collecting_deposit_reads_back(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "parties", "settle", "ACME", "--amount", "50.00", "--collected") == 0
    output = capsys.readouterr().out
    assert "stl-000001  collected  50.00  ACME" in output
    assert "deposit held for ACME: 50.00" in output


def test_the_position_shows_held_against_owed(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "parties", "settle", "ACME", "--amount", "50.00", "--collected") == 0
    capsys.readouterr()
    assert run(depot, "parties", "settlements", "ACME") == 0
    output = capsys.readouterr().out
    assert "held       50.00" in output
    assert "owed back  50.00" in output
    assert "difference 0.00" in output


def test_a_refund_beyond_what_is_held_exits_negative(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "parties", "settle", "ACME", "--amount", "10.00", "--refunded") == 1
    assert "settlement.refund_exceeds_held" in capsys.readouterr().err


def test_a_settlement_needs_exactly_one_direction(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "parties", "settle", "ACME", "--amount", "5.00") == 2
    assert (
        run(depot, "parties", "settle", "ACME", "--amount", "5.00", "--collected", "--refunded")
        == 2
    )


def test_the_party_page_shows_the_cash_position(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "parties", "settle", "ACME", "--amount", "50.00", "--collected") == 0
    capsys.readouterr()
    assert run(depot, "parties", "show", "ACME") == 0
    output = capsys.readouterr().out
    assert "cash held  50.00" in output
    assert "difference 0.00" in output


def test_a_receipt_is_corrected_from_the_command_line(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The correction is a second settlement naming the first, not an edit."""
    assert (
        run(depot, "--json", "parties", "settle", "ACME", "--amount", "50.00", "--collected") == 0
    )
    settled = json.loads(capsys.readouterr().out)["settlement"]["id"]

    assert (
        run(
            depot,
            "--json",
            "parties",
            "reverse-settlement",
            settled,
            "--reason",
            "typed 50.00 instead of 5.00",
        )
        == 0
    )
    written = json.loads(capsys.readouterr().out)
    assert written["settlement"]["kind"] == "refunded"
    assert written["settlement"]["reverses_settlement_id"] == settled
    assert written["held_cents"] == 0


def test_the_command_line_refuses_a_second_correction(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(depot, "--json", "parties", "settle", "ACME", "--amount", "50.00", "--collected") == 0
    )
    settled = json.loads(capsys.readouterr().out)["settlement"]["id"]
    assert run(depot, "parties", "reverse-settlement", settled, "--reason", "typo") == 0
    capsys.readouterr()

    assert run(depot, "parties", "reverse-settlement", settled, "--reason", "again") == 1
    assert "settlement.already_reversed" in capsys.readouterr().err


def test_the_list_shows_which_receipt_a_correction_corrects(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A reader has to see the pair: the wrong receipt, and the one that corrects it."""
    assert run(depot, "parties", "settle", "ACME", "--amount", "50.00", "--collected") == 0
    capsys.readouterr()
    assert run(depot, "--json", "parties", "settlements", "ACME") == 0
    settled = json.loads(capsys.readouterr().out)["settlements"][0]["id"]

    assert run(depot, "parties", "reverse-settlement", settled, "--reason", "typo") == 0
    capsys.readouterr()

    assert run(depot, "parties", "settlements", "ACME") == 0
    printed = capsys.readouterr().out
    assert "CORRECTS" in printed
    assert settled in printed


def test_the_party_list_can_be_asked_for_corrections_only(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Two rows that look like a collection and a refund are one wrong receipt."""
    assert run(depot, "parties", "settle", "ACME", "--amount", "30.00", "--collected") == 0
    capsys.readouterr()
    assert run(depot, "--json", "parties", "settlements", "ACME") == 0
    settled = json.loads(capsys.readouterr().out)["settlements"][0]["id"]
    assert run(depot, "parties", "reverse-settlement", settled, "--reason", "typo") == 0
    capsys.readouterr()

    assert run(depot, "--json", "parties", "settlements", "ACME", "--corrections") == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["count"] == 1
    assert payload["settlements"][0]["reverses_settlement_id"] == settled


def test_a_partys_account_page_adds_up_over_a_period(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Opening plus what moved equals closing, and the page says where it stands."""
    assert run(depot, "parties", "settle", "ACME", "--amount", "50.00", "--collected") == 0
    capsys.readouterr()

    assert (
        run(
            depot,
            "--json",
            "parties",
            "account",
            "ACME",
            "--from",
            "2026-12-01",
            "--to",
            "2026-12-31",
        )
        == 0
    )
    page = json.loads(capsys.readouterr().out)
    assert page["opening_value_cents"] == 0
    assert page["issued_cents"] == 5000
    assert page["containers_in"] == 10
    assert page["closing_value_cents"] == page["opening_value_cents"] + page["issued_cents"]
    assert page["cash_collected_cents"] == 5000
    assert page["held_cents"] == 5000
    assert page["statements"] == []


def test_a_party_lists_every_cap_it_has_had(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The list is what an operator shows a customer asking why an issue was refused."""
    for amount, day in (("40.00", "2026-12-05"), ("70.00", "2026-12-20")):
        assert (
            run(
                depot,
                "parties",
                "limit",
                "ACME",
                "--deposit-limit",
                amount,
                "--from",
                day,
            )
            == 0
        )
        capsys.readouterr()

    assert run(depot, "--json", "parties", "limits", "ACME") == 0
    payload = json.loads(capsys.readouterr().out)

    assert [row["limit"] for row in payload["limits"]] == ["40.00", "70.00"]
    assert payload["limits"][-1]["effective_from"] == "2026-12-20"


def test_a_cap_change_can_say_why_it_happened(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "parties",
            "limit",
            "ACME",
            "--deposit-limit",
            "60.00",
            "--from",
            "2026-12-10",
            "--note",
            "annual review",
        )
        == 0
    )
    capsys.readouterr()

    assert run(depot, "--json", "parties", "limits", "ACME") == 0
    payload = json.loads(capsys.readouterr().out)

    assert payload["limits"][0]["note"] == "annual review"


def test_a_rate_change_can_say_why_the_price_moved(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "types",
            "rate",
            "CRATE",
            "--deposit",
            "6.00",
            "--from",
            "2026-12-10",
            "--note",
            "board decision",
        )
        == 0
    )
    capsys.readouterr()

    assert run(depot, "--json", "types", "rates", "CRATE") == 0
    payload = json.loads(capsys.readouterr().out)

    assert payload["rates"][-1]["note"] == "board decision"
    assert payload["rates"][0]["note"] is None


def test_a_refund_run_dry_run_writes_nothing(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "parties",
            "settle",
            "ACME",
            "--amount",
            "80.00",
            "--collected",
            "--on",
            "2026-12-05",
        )
        == 0
    )
    capsys.readouterr()

    assert run(depot, "--json", "parties", "pay-out", "--dry-run") == 0
    preview = json.loads(capsys.readouterr().out)
    assert preview["total_cents"] == 3000
    assert preview["dry_run"] is True

    assert run(depot, "--json", "parties", "pay-outs") == 0
    assert json.loads(capsys.readouterr().out)["runs"] == []


def test_a_refund_run_pays_and_is_listed(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        run(
            depot,
            "parties",
            "settle",
            "ACME",
            "--amount",
            "80.00",
            "--collected",
            "--on",
            "2026-12-05",
        )
        == 0
    )
    capsys.readouterr()

    assert run(depot, "--json", "parties", "pay-out", "--note", "December run") == 0
    paid = json.loads(capsys.readouterr().out)
    assert paid["total_cents"] == 3000
    assert paid["parties"] == 1
    assert paid["run"].startswith("pay-")

    assert run(depot, "--json", "parties", "pay-outs") == 0
    listed = json.loads(capsys.readouterr().out)["runs"]
    assert listed[0]["run"] == paid["run"]
    assert listed[0]["paid"] == "30.00"


def test_the_party_page_shows_the_cap_it_has_and_what_is_refundable(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "parties",
            "limit",
            "ACME",
            "--deposit-limit",
            "60.00",
            "--from",
            "2026-12-10",
            "--note",
            "annual review",
        )
        == 0
    )
    capsys.readouterr()
    assert (
        run(
            depot,
            "parties",
            "settle",
            "ACME",
            "--amount",
            "80.00",
            "--collected",
            "--on",
            "2026-12-11",
        )
        == 0
    )
    capsys.readouterr()

    assert run(depot, "--json", "parties", "show", "ACME") == 0
    payload = json.loads(capsys.readouterr().out)

    assert payload["cap_history"][-1]["limit_cents"] == 6000
    assert payload["cap_history"][-1]["note"] == "annual review"
    assert payload["refundable_cents"] == 3000


def test_the_journal_lists_only_the_corrections_when_asked(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "movements", "list", "--kind", "issue") == 0
    issued = json.loads(capsys.readouterr().out)["movements"][0]["id"]
    assert run(depot, "movements", "reverse", issued, "--reason", "wrong party") == 0
    capsys.readouterr()

    assert run(depot, "--json", "movements", "list", "--corrected") == 0
    only = json.loads(capsys.readouterr().out)
    assert only["count"] == 1
    assert only["movements"][0]["reference"] == f"reversal of {issued}"

    assert run(depot, "--json", "movements", "list", "--no-corrected") == 0
    clean = json.loads(capsys.readouterr().out)
    assert all(row["reference"] != f"reversal of {issued}" for row in clean["movements"])


def test_the_journal_can_show_only_the_issues_let_past_a_cap(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(depot, "parties", "limit", "ACME", "--deposit-limit", "40.00", "--from", "2026-12-01")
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
            "2026-12-02",
            "--over-cap",
            "owner approved",
        )
        == 0
    )
    capsys.readouterr()

    assert run(depot, "--json", "movements", "list", "--over-cap") == 0
    only = json.loads(capsys.readouterr().out)
    assert only["count"] == 1

    assert run(depot, "--json", "movements", "list", "--no-over-cap") == 0
    plain = json.loads(capsys.readouterr().out)
    assert all(row["id"] != only["movements"][0]["id"] for row in plain["movements"])


def test_the_two_histories_export_as_csv(
    depot: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    caps_and_rates = tmp_path / "rates.csv"
    caps = tmp_path / "caps.csv"
    assert run(depot, "types", "rates", "CRATE", "--out", str(caps_and_rates)) == 0
    assert run(depot, "parties", "limits", "ACME", "--out", str(caps)) == 0
    capsys.readouterr()

    assert "effective_from" in caps_and_rates.read_text()
    assert caps.exists()


def test_the_journal_can_be_narrowed_to_a_size_of_movement(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "movements", "list", "--min-qty", "40") == 0
    large = json.loads(capsys.readouterr().out)
    assert large["count"] == 1
    assert large["movements"][0]["quantity"] == 50

    assert run(depot, "--json", "movements", "list", "--max-qty", "10") == 0
    small = json.loads(capsys.readouterr().out)
    assert [movement["quantity"] for movement in small["movements"]] == [10]

    assert run(depot, "movements", "list", "--min-qty", "20", "--max-qty", "5") != 0
    assert "below the smallest" in capsys.readouterr().err
