"""The money reports through the real entry point."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.conftest import run_cli as run


@pytest.fixture(name="depot")
def depot_fixture(cli_depot: Path) -> Path:
    """The seeded ledger: one crate type at 5.00, ACME holding ten of them."""
    return cli_depot


def test_the_cash_report_pairs_the_two_halves_at_each_month_end(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "parties",
            "settle",
            "ACME",
            "--amount",
            "50.00",
            "--collected",
            "--on",
            "2026-12-05",
        )
        == 0
    )
    capsys.readouterr()

    assert run(depot, "--json", "reports", "cash", "--months", "2", "--as-of", "2026-12-20") == 0
    payload = json.loads(capsys.readouterr().out)

    assert [point["held_cents"] for point in payload["points"]] == [0, 5000]
    assert [point["owed_cents"] for point in payload["points"]] == [0, 5000]
    assert payload["points"][-1]["difference_cents"] == 0


def test_the_refund_list_says_who_is_ahead_and_since_when(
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

    assert (
        run(depot, "--json", "reports", "refunds", "--as-of", "2026-12-20", "--min", "10.00") == 0
    )
    payload = json.loads(capsys.readouterr().out)

    assert payload["total_cents"] == 3000
    assert payload["rows"][0]["party_code"] == "ACME"
    assert payload["rows"][0]["since"] == "2026-12-05"
    assert payload["rows"][0]["days"] == 15


def test_the_payables_report_ages_the_money_waiting_to_go_back(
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

    assert run(depot, "--json", "reports", "payables", "--as-of", "2026-12-20") == 0
    payload = json.loads(capsys.readouterr().out)

    assert payload["total_cents"] == 3000
    assert payload["rows"][0]["bucket"] == "0-30"
    assert payload["rows"][0]["days"] == 15
    assert payload["oldest"]["party_code"] == "ACME"


def test_the_payout_report_lists_the_runs_that_went_out(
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
    assert (
        run(
            depot,
            "parties",
            "pay-out",
            "--on",
            "2026-12-20",
            "--note",
            "December",
            "--method",
            "transfer",
        )
        == 0
    )
    capsys.readouterr()

    assert run(depot, "--json", "reports", "payouts") == 0
    payload = json.loads(capsys.readouterr().out)

    assert payload["count"] == 1
    assert payload["total_cents"] == 3000
    assert payload["runs"][0]["note"] == "December"
    assert payload["runs"][0]["parties"] == 1

    assert run(depot, "--json", "parties", "settlements", "ACME") == 0
    paid = json.loads(capsys.readouterr().out)["settlements"]
    assert [row["method"] for row in paid if row["kind"] == "refunded"] == ["transfer"]

    assert run(depot, "--json", "reports", "payouts", "--since", "2026-12-21") == 0
    assert json.loads(capsys.readouterr().out)["count"] == 0


def test_a_refund_run_can_be_reversed_from_the_command_line(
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
    assert run(depot, "--json", "parties", "pay-out", "--on", "2026-12-20") == 0
    paid = json.loads(capsys.readouterr().out)

    assert (
        run(
            depot,
            "--json",
            "parties",
            "reverse-pay-out",
            paid["run"],
            "--reason",
            "wrong month",
            "--on",
            "2026-12-21",
        )
        == 0
    )
    reversal = json.loads(capsys.readouterr().out)
    assert reversal["reversed_cents"] == 3000

    assert run(depot, "--json", "reports", "refunds", "--as-of", "2026-12-21") == 0
    assert json.loads(capsys.readouterr().out)["total_cents"] == 3000


def test_the_money_reports_can_be_narrowed_to_one_party(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Every money page answers the same question about one customer, so they take the flag."""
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
    assert run(depot, "parties", "add", "BORE", "Borealis Foods") == 0
    capsys.readouterr()

    assert run(depot, "--json", "reports", "refunds", "--party", "BORE") == 0
    assert json.loads(capsys.readouterr().out)["rows"] == []

    assert run(depot, "--json", "reports", "refunds", "--party", "ACME") == 0
    assert json.loads(capsys.readouterr().out)["total_cents"] == 3000

    assert run(depot, "--json", "reports", "payables", "--party", "BORE") == 0
    assert json.loads(capsys.readouterr().out)["rows"] == []


def test_the_cash_trend_can_be_read_for_one_party_and_the_day_written_out(
    depot: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    day_csv = tmp_path / "day.csv"
    assert run(depot, "--json", "reports", "cash", "--months", "1", "--party", "ACME") == 0
    assert len(json.loads(capsys.readouterr().out)["points"]) == 1

    assert run(depot, "--json", "reports", "day", "--out", str(day_csv)) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["written"] == str(day_csv)
    assert "list" in day_csv.read_text().splitlines()[0]


def test_the_refunds_report_can_leave_out_the_fresh_money(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(depot, "--json", "reports", "refunds", "--as-of", "2026-12-21", "--over-days", "400")
        == 0
    )
    assert json.loads(capsys.readouterr().out)["rows"] == []
    assert (
        run(depot, "--json", "reports", "refunds", "--as-of", "2026-12-21", "--over-days", "0") == 0
    )
    kept = json.loads(capsys.readouterr().out)
    assert kept["over_days"] == 0
    assert run(depot, "--json", "reports", "refunds", "--as-of", "2026-12-21") == 0
    unfiltered = json.loads(capsys.readouterr().out)
    assert unfiltered["over_days"] is None
    assert kept["rows"] == unfiltered["rows"]


def test_every_grouped_report_writes_its_own_spreadsheet(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """Each of these answers a review, and a review happens in a spreadsheet."""
    cases = [
        (("reports", "cash"), "month_end,cash_held,deposit_owed,gap"),
        (("reports", "payables"), "code,refundable,oldest_payment,days,bucket"),
        (("reports", "payouts"), "run,opened_on,parties,paid,state,note"),
        (("reports", "overrides", "--by-actor"), "signed_by,decisions,containers"),
        (("reports", "overrides", "--by-party"), "party,decisions,containers"),
        (("reports", "reversals", "--by-actor"), "signed_by,corrections,containers"),
        (("reports", "reversals", "--by-party"), "party,corrections,containers"),
        (("reports", "trail", "--by-actor"), "signed_by,events"),
        (("reports", "trail"), "at,action,entity,actor_id"),
        (("reports", "ageing"), "bucket,quantity,value"),
    ]
    for index, (arguments, header) in enumerate(cases):
        target = tmp_path / f"report-{index}.csv"
        assert run(depot, *arguments, "--out", str(target)) == 0
        capsys.readouterr()
        assert target.read_text().splitlines()[0] == header


def test_the_payout_report_can_read_one_period(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A quarter's refund runs, not every run since the depot opened."""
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
    assert run(depot, "parties", "pay-out", "--on", "2026-12-20", "--note", "December") == 0
    capsys.readouterr()
    assert run(depot, "--json", "reports", "payouts", "--until", "2026-12-10") == 0
    assert json.loads(capsys.readouterr().out)["runs"] == []
    assert run(depot, "--json", "reports", "payouts", "--until", "2026-12-31") == 0
    kept = json.loads(capsys.readouterr().out)
    assert kept["until"] == "2026-12-31"
    assert kept["count"] == 1


def test_the_refunds_report_carries_the_number_to_ring(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The chase list is only useful with a way to reach the customer on it."""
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
    assert run(depot, "parties", "contact", "ACME", "--phone", "+20 100 000 0000") == 0
    capsys.readouterr()
    assert run(depot, "--json", "reports", "refunds") == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["rows"][0]["party_code"] == "ACME"
    assert payload["rows"][0]["contact"] == "+20 100 000 0000"


def test_the_aged_list_can_show_only_the_parties_nobody_can_reach(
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
    assert run(depot, "--json", "reports", "payables", "--unreachable") == 0
    missing = json.loads(capsys.readouterr().out)
    assert [row["party_code"] for row in missing["rows"]] == ["ACME"]
    assert run(depot, "parties", "contact", "ACME", "--phone", "+20 100 000 0000") == 0
    capsys.readouterr()
    assert run(depot, "--json", "reports", "payables", "--unreachable") == 0
    assert json.loads(capsys.readouterr().out)["rows"] == []
