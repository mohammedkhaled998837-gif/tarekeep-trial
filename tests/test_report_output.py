"""What stays the same from one table report to the next."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import report_period, trailing_period
from tarekeep.cli.report_output import finish_report
from tarekeep.clock import FixedClock
from tarekeep.errors import InputError


@pytest.fixture
def context(db_path: Path, clock: FixedClock) -> AppContext:
    return AppContext(db_path=db_path, clock=clock, as_json=False)


def test_one_day_on_the_command_clock(context: AppContext) -> None:
    today = context.clock.now().date()
    assert report_period(context, today.isoformat(), None) == (today, today)


def test_backwards_period_names_both_dates(context: AppContext) -> None:
    with pytest.raises(InputError) as refused:
        report_period(context, "2026-04-02", "2026-04-01")
    assert refused.value.code == "input.range_backwards"
    assert refused.value.details == {"since": "2026-04-02", "until": "2026-04-01"}


def test_lookback_ends_on_the_requested_day(context: AppContext) -> None:
    assert trailing_period(context, None, "2026-01-03", days=7) == (
        date(2025, 12, 27),
        date(2026, 1, 3),
    )


def test_empty_export_still_has_a_header(
    context: AppContext, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "empty.csv"
    finish_report(
        context,
        headers=("TYPE",),
        rows=[],
        empty="no issues",
        closing=("issues recorded",),
        payload={"count": 0},
        out_path=str(target),
        csv_headers=("type_code",),
    )
    assert target.read_bytes() == b"type_code\r\n"
    assert capsys.readouterr().out == f"(nothing to show)\nno issues\nwrote 0 row(s) to {target}\n"


def test_closing_lines_precede_the_file_name(
    context: AppContext, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "counts.csv"
    finish_report(
        context,
        headers=("TYPE",),
        rows=[("BOX",)],
        empty="no counts",
        closing=("one count", "no difference"),
        payload={"count": 1},
        out_path=str(target),
        csv_headers=("type_code",),
    )
    assert capsys.readouterr().out == (
        f"TYPE\n----\nBOX\n\none count\nno difference\nwrote 1 row(s) to {target}\n"
    )


def test_json_names_the_csv_and_keeps_the_original_value(
    context: AppContext, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    context.as_json = True
    target = tmp_path / "labels.csv"
    finish_report(
        context,
        headers=("LABEL",),
        rows=[("=1+2",)],
        payload={"label": "=1+2"},
        out_path=str(target),
        csv_headers=("label",),
    )
    assert json.loads(capsys.readouterr().out) == {"label": "=1+2", "written": str(target)}
    assert target.read_bytes() == b"label\r\n'=1+2\r\n"
