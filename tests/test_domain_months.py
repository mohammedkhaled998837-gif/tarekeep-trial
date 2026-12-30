"""The bounds of a month, worked out in one place.

Two trend reports read a stretch month by month. Where a month starts and ends is a rule,
not an arithmetic detail, and the newest month is the one that is still running.
"""

from __future__ import annotations

from datetime import date

import pytest
from click import BadParameter

from tarekeep.cli.dates import MAX_MONTHS, require_months
from tarekeep.domain.months import month_end, month_label, month_start, recent_months


def test_a_month_starts_on_its_first_day() -> None:
    assert month_start(date(2026, 3, 20)) == date(2026, 3, 1)


def test_going_back_crosses_the_year() -> None:
    assert month_start(date(2026, 1, 15), months_back=1) == date(2025, 12, 1)
    assert month_start(date(2026, 3, 1), months_back=14) == date(2025, 1, 1)


def test_a_month_ends_on_the_day_the_calendar_says() -> None:
    assert month_end(date(2026, 2, 10)) == date(2026, 2, 28)
    assert month_end(date(2024, 2, 10)) == date(2024, 2, 29)
    assert month_end(date(2026, 12, 31)) == date(2026, 12, 31)


def test_the_label_is_the_month_the_reports_write() -> None:
    assert month_label(date(2026, 3, 20)) == "2026-03"
    assert month_label(date(2026, 11, 1)) == "2026-11"


def test_the_newest_month_runs_to_the_day_asked_for() -> None:
    found = list(recent_months(date(2026, 3, 20), months=3))
    assert found == [
        ("2026-03", date(2026, 3, 1), date(2026, 3, 20)),
        ("2026-02", date(2026, 2, 1), date(2026, 2, 28)),
        ("2026-01", date(2026, 1, 1), date(2026, 1, 31)),
    ]


def test_a_stretch_needs_at_least_one_month() -> None:
    with pytest.raises(ValueError):
        list(recent_months(date(2026, 3, 20), months=0))


def test_a_trend_cannot_be_asked_to_read_forever() -> None:
    """Each month is its own read of the ledger, so a mistyped count is a wait, not a page."""
    with pytest.raises(BadParameter):
        require_months(0)
    with pytest.raises(BadParameter):
        require_months(MAX_MONTHS + 1)
    assert require_months(6) == 6
