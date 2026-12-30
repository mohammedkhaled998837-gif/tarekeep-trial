"""Turning a date option into the day the operator meant.

An empty option means today on the clock the command was given, which is what
makes `--at` useful in a test and in a replay.
"""

from __future__ import annotations

from datetime import date

import click

from tarekeep.cli.context import AppContext
from tarekeep.clock import parse_iso_date
from tarekeep.errors import InputError

# How far back a monthly trend may be asked to read. Each month is its own read of the
# ledger, so a mistyped --months does not return a long page: it returns a long wait.
MAX_MONTHS = 60


def day_or_today(context: AppContext, text: str | None, *, field: str = "date") -> date:
    """The date given, or today on this run's clock."""
    if text is None:
        return context.clock.now().date()
    return parse_iso_date(text, field=field)


def require_months(months: int) -> int:
    """Refuse a stretch that is not a stretch: no months, or more than a lifetime of them."""
    if months < 1:
        raise click.BadParameter("a trend needs at least one month", param_hint="--months")
    if months > MAX_MONTHS:
        raise click.BadParameter(
            f"a trend reads at most {MAX_MONTHS} months back", param_hint="--months"
        )
    return months


def refuse_backwards(since: date, until: date, *, since_field: str = "since") -> None:
    """Refuse a period that ends before it starts.

    Every command that takes a stretch of days has to say this, and the wording belongs in one
    place so a reader gets the same refusal whichever report they typed.
    """
    if until < since:
        raise InputError(
            f"{since_field} is after until",
            code="input.range_backwards",
            since=since.isoformat(),
            until=until.isoformat(),
        )
