"""The stock and position reports through the real entry point."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.conftest import run_cli as run


@pytest.fixture(name="depot")
def depot_fixture(cli_depot: Path) -> Path:
    """The seeded ledger: one crate type at 5.00, ACME holding ten of them."""
    return cli_depot


def test_the_period_report_adds_up(depot: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(depot, "parties", "settle", "ACME", "--amount", "50.00", "--collected") == 0
    capsys.readouterr()
    assert (
        run(
            depot,
            "parties",
            "settle",
            "ACME",
            "--amount",
            "20.00",
            "--refunded",
            "--note",
            "Advance on stock",
        )
        == 0
    )
    capsys.readouterr()
    assert run(depot, "reports", "settlements", "--from", "2026-12-01", "--to", "2026-12-31") == 0
    output = capsys.readouterr().out
    assert "collected 50.00, refunded 20.00, net 30.00" in output


def test_the_period_report_says_how_much_of_the_movement_was_a_correction(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A correction cancels a wrong entry; a refund hands cash back. Different money."""
    assert run(depot, "parties", "settle", "ACME", "--amount", "50.00", "--collected") == 0
    capsys.readouterr()
    assert run(depot, "--json", "parties", "settlements", "ACME") == 0
    settled = json.loads(capsys.readouterr().out)["settlements"][0]["id"]
    assert run(depot, "parties", "reverse-settlement", settled, "--reason", "typo") == 0
    capsys.readouterr()

    assert (
        run(depot, "--json", "reports", "settlements", "--from", "2026-12-01", "--to", "2026-12-31")
        == 0
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["corrections_cents"] == 5000
    assert payload["collected_cents"] == 0
    assert payload["refunded_cents"] == 0
    assert payload["parties"][0]["corrections_cents"] == 5000


def test_the_period_report_can_be_asked_for_corrections_only(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The accountant asking "what was corrected" gets the parties that had one."""
    assert run(depot, "parties", "settle", "ACME", "--amount", "20.00", "--collected") == 0
    capsys.readouterr()
    assert run(depot, "--json", "parties", "settlements", "ACME") == 0
    settled = json.loads(capsys.readouterr().out)["settlements"][0]["id"]
    assert run(depot, "parties", "reverse-settlement", settled, "--reason", "typo") == 0
    capsys.readouterr()

    assert (
        run(
            depot,
            "--json",
            "reports",
            "settlements",
            "--from",
            "2026-12-01",
            "--to",
            "2026-12-31",
            "--corrections",
        )
        == 0
    )
    payload = json.loads(capsys.readouterr().out)
    assert [party["party_code"] for party in payload["parties"]] == ["ACME"]
    assert payload["corrections_cents"] == 2000


def test_the_liability_report_reads_a_past_day_as_it_stood_then(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A return entered later must not change what was owed on the day before it."""
    assert (
        run(
            depot,
            "movements",
            "return",
            "--type",
            "CRATE",
            "--party",
            "ACME",
            "--quantity",
            "4",
            "--on",
            "2026-12-20",
        )
        == 0
    )
    capsys.readouterr()

    assert run(depot, "--json", "reports", "liability", "--as-of", "2026-12-19") == 0
    then = json.loads(capsys.readouterr().out)
    assert then["total_value_cents"] == 5000
    assert then["rows"][0]["quantity"] == 10

    assert run(depot, "--json", "reports", "liability", "--as-of", "2026-12-20") == 0
    now = json.loads(capsys.readouterr().out)
    assert now["total_value_cents"] == 3000


def test_the_revaluation_prices_what_is_out_without_repricing_the_book(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A rate rise is a proposal about the next issue, not a write to the ledger."""
    assert run(depot, "--json", "reports", "revaluation", "CRATE", "--rate", "40.00") == 0
    proposal = json.loads(capsys.readouterr().out)
    assert proposal["book_cents"] == 5000
    assert proposal["at_rate_cents"] == 40000
    assert proposal["delta_cents"] == 35000
    assert proposal["rows"][0]["party_code"] == "ACME"

    assert run(depot, "--json", "reports", "exposure") == 0
    assert json.loads(capsys.readouterr().out)["total_value_cents"] == 5000


def test_the_trend_reads_the_last_months_and_says_which_way_the_book_moved(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "trend", "--months", "2", "--as-of", "2026-12-20") == 0
    payload = json.loads(capsys.readouterr().out)

    assert [point["value_cents"] for point in payload["points"]] == [0, 5000]
    assert payload["change_cents"] == 5000
    assert payload["points"][-1]["on"] == "2026-12-20"


def test_the_headroom_report_reads_the_cap_the_day_had(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A cap raised today must not make a past day look like it had the bigger cap."""
    assert (
        run(
            depot,
            "--actor",
            "Nadia Fouad",
            "parties",
            "limit",
            "ACME",
            "--deposit-limit",
            "60.00",
            "--from",
            "2026-12-10",
        )
        == 0
    )
    capsys.readouterr()

    assert run(depot, "--json", "reports", "headroom", "--as-of", "2026-12-09") == 0
    assert json.loads(capsys.readouterr().out)["count"] == 0

    assert run(depot, "--json", "reports", "headroom", "--as-of", "2026-12-10") == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["parties"][0]["code"] == "ACME"
    assert payload["parties"][0]["headroom"] == "10.00"


def test_the_headroom_report_can_be_narrowed_to_the_parties_over_their_cap(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The line an operator acts on: who is already past the cap, and since when."""
    assert (
        run(
            depot,
            "parties",
            "limit",
            "ACME",
            "--deposit-limit",
            "40.00",
            "--from",
            "2026-12-05",
        )
        == 0
    )
    capsys.readouterr()

    assert run(depot, "--json", "reports", "headroom", "--over") == 0
    over = json.loads(capsys.readouterr().out)
    assert over["count"] == 1
    assert over["parties"][0]["over"] is True
    assert over["parties"][0]["headroom"] == "-10.00"
    assert over["parties"][0]["since"] == "2026-12-05"

    assert (
        run(
            depot,
            "parties",
            "limit",
            "ACME",
            "--deposit-limit",
            "90.00",
            "--from",
            "2026-12-06",
        )
        == 0
    )
    capsys.readouterr()

    assert run(depot, "--json", "reports", "headroom", "--over") == 0
    assert json.loads(capsys.readouterr().out)["count"] == 0


def test_the_liability_report_can_be_narrowed_to_one_party(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "liability", "--party", "ACME") == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["total_value_cents"] == 5000

    assert (
        run(depot, "--json", "reports", "liability", "--party", "ACME", "--as-of", "2026-12-01")
        == 0
    )
    empty = json.loads(capsys.readouterr().out)
    assert empty["total_value_cents"] == 0
    assert empty["rows"] == []


def test_an_issue_over_the_cap_needs_the_reason_on_the_command(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(depot, "parties", "limit", "ACME", "--deposit-limit", "40.00", "--from", "2026-12-01")
        == 0
    )
    capsys.readouterr()

    assert (
        run(depot, "movements", "issue", "--type", "CRATE", "--party", "ACME", "--quantity", "10")
        != 0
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
            "--over-cap",
            "owner approved",
        )
        == 0
    )
    capsys.readouterr()

    assert run(depot, "--json", "reports", "headroom", "--over") == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["parties"][0]["over"] is True


def test_the_reconciliation_report_can_read_a_past_day(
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
            "2026-12-10",
        )
        == 0
    )
    capsys.readouterr()

    assert run(depot, "--json", "reports", "reconciliation", "--as-of", "2026-12-09") == 0
    before = json.loads(capsys.readouterr().out)
    assert before["as_of"] == "2026-12-09"
    assert before["held_cents"] == 0

    assert run(depot, "--json", "reports", "reconciliation", "--as-of", "2026-12-10") == 0
    assert json.loads(capsys.readouterr().out)["held_cents"] == 5000


def test_the_morning_screen_names_the_money_waiting_to_go_back(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(
            depot,
            "parties",
            "settle",
            "ACME",
            "--amount",
            "90.00",
            "--collected",
            "--on",
            "2026-12-20",
        )
        == 0
    )
    capsys.readouterr()

    assert run(depot, "--json", "reports", "overview") == 0
    payload = json.loads(capsys.readouterr().out)

    assert payload["refundable_cents"] > 0
    assert any("refundable" in item for item in payload["attention"])


def test_the_exposure_report_can_read_a_past_day(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "exposure", "--as-of", "2026-12-01") == 0
    before = json.loads(capsys.readouterr().out)
    assert before["as_of"] == "2026-12-01"
    assert before["total_value_cents"] == 0

    assert run(depot, "--json", "reports", "exposure", "--as-of", "2026-12-20") == 0
    after = json.loads(capsys.readouterr().out)
    assert after["total_value_cents"] == 5000
    assert after["parties"][0]["type"] == "CRATE"


def test_the_pool_report_can_be_written_to_a_csv(
    depot: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    target = tmp_path / "pool.csv"
    assert run(depot, "reports", "pool", "--out", str(target)) == 0
    assert "wrote" in capsys.readouterr().out
    written = target.read_text().splitlines()
    assert written[0] == "position,count"
    assert any(line.startswith("CRATE with customers,") for line in written)
    assert any(line.startswith("CRATE with carriers,") for line in written)


def test_the_headroom_report_can_show_only_the_parties_with_no_room(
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
            "promised the pallet",
        )
        == 0
    )
    capsys.readouterr()
    assert run(depot, "--json", "reports", "headroom", "--as-of", "2026-12-03", "--full") == 0
    full = json.loads(capsys.readouterr().out)
    assert [row["code"] for row in full["parties"]] == ["ACME"]


def test_the_reconciliation_can_ignore_the_rounding_dust(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "reconciliation", "--min-difference", "500.00") == 0
    material = json.loads(capsys.readouterr().out)
    assert material["parties"] == []
    assert run(depot, "--json", "reports", "reconciliation") == 0
    assert json.loads(capsys.readouterr().out)["parties"]


def test_the_quarantine_report_can_show_only_the_long_waiters(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(depot, "--json", "reports", "quarantine", "--older-than", "400") == 0
    old = json.loads(capsys.readouterr().out)
    assert old["count"] == 0
    assert old["older_than"] == 400
    assert run(depot, "--json", "reports", "quarantine", "--older-than", "0") == 0
    assert json.loads(capsys.readouterr().out)["older_than"] == 0


def test_the_losses_report_can_leave_out_the_single_containers(
    depot: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(depot, "--json", "reports", "losses", "--from", "2026-12-01", "--min-quantity", "90")
        == 0
    )
    assert json.loads(capsys.readouterr().out)["rows"] == []
    assert (
        run(depot, "--json", "reports", "losses", "--from", "2026-12-01", "--min-quantity", "1")
        == 0
    )
