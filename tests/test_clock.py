"""Clock behaviour and timestamp handling."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest

from tarekeep.clock import (
    FixedClock,
    SystemClock,
    from_timestamp,
    parse_iso_date,
    require_aware,
    to_iso_date,
    to_timestamp,
)
from tarekeep.errors import InputError

MOMENT = datetime(2026, 12, 27, 9, 0, 0, tzinfo=timezone.utc)


def test_fixed_clock_stands_still() -> None:
    clock = FixedClock(MOMENT)
    assert clock.now() == MOMENT
    assert clock.now() == MOMENT


def test_fixed_clock_advances() -> None:
    clock = FixedClock(MOMENT)
    clock.advance(90)
    assert clock.now() == MOMENT + timedelta(seconds=90)


def test_fixed_clock_normalises_to_utc() -> None:
    cairo = timezone(timedelta(hours=2))
    clock = FixedClock(datetime(2026, 12, 27, 11, 0, 0, tzinfo=cairo))
    assert clock.now() == MOMENT


def test_system_clock_is_aware_and_utc() -> None:
    now = SystemClock().now()
    assert now.tzinfo is not None
    assert now.utcoffset() == timedelta(0)
    assert now.microsecond == 0


def test_require_aware_refuses_naive() -> None:
    with pytest.raises(InputError) as caught:
        require_aware(datetime(2026, 12, 27, 9, 0, 0))  # noqa: DTZ001 - naive on purpose
    assert caught.value.code == "input.naive_timestamp"


def test_timestamp_round_trip() -> None:
    text = to_timestamp(MOMENT)
    assert text == "2026-12-27T09:00:00+00:00"
    assert from_timestamp(text) == MOMENT


def test_from_timestamp_refuses_naive_text() -> None:
    with pytest.raises(InputError) as caught:
        from_timestamp("2026-12-27T09:00:00")
    assert caught.value.code == "input.naive_timestamp"


def test_from_timestamp_refuses_garbage() -> None:
    with pytest.raises(InputError) as caught:
        from_timestamp("yesterday")
    assert caught.value.code == "input.invalid_timestamp"


def test_iso_date_round_trip() -> None:
    assert to_iso_date(date(2026, 1, 5)) == "2026-01-05"
    assert parse_iso_date("2026-01-05") == date(2026, 1, 5)


def test_parse_iso_date_refuses_garbage() -> None:
    with pytest.raises(InputError) as caught:
        parse_iso_date("05/01/2026", field="issued_on")
    assert caught.value.code == "input.invalid_date"
    assert caught.value.details["field"] == "issued_on"
