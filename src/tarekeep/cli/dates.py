"""Turning a date option into the day the operator meant.

An empty option means today on the clock the command was given, which is what
makes `--at` useful in a test and in a replay.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, timedelta
from typing import TypeVar

import click

from tarekeep.cli.context import AppContext
from tarekeep.clock import parse_iso_date
from tarekeep.errors import InputError

# How far back a monthly trend may be asked to read. Each month is its own read of the
# ledger, so a mistyped --months does not return a long page: it returns a long wait.
MAX_MONTHS = 60
F = TypeVar("F", bound=Callable[..., object])

trend_until = click.option(
    "--until", "until_text", default=None, help="Day to read back from; today by default."
)


def months_option(default: int = 6) -> Callable[[F], F]:
    """How far to read back from the last day of a monthly report."""
    return click.option(
        "--months",
        "months",
        type=int,
        default=default,
        show_default=True,
        help="How many months back to read.",
    )


def trend_end(context: AppContext, until_text: str | None, months: int) -> date:
    """Check the end date before checking the length of the trend."""
    until = day_or_today(context, until_text, field="until")
    require_months(months)
    return until


def period_options(
    since_help: str, until_help: str = "Last day; today by default."
) -> Callable[[F], F]:
    """Keep the report's own description of what starts the period."""

    def decorate(command: F) -> F:
        command = click.option("--until", "until_text", default=None, help=until_help)(command)
        return click.option("--since", "since_text", required=True, help=since_help)(command)

    return decorate


def report_period(
    context: AppContext, since_text: str, until_text: str | None
) -> tuple[date, date]:
    """Read both dates at the point where the command checks its period."""
    since = parse_iso_date(since_text, field="since")
    until = day_or_today(context, until_text, field="until")
    refuse_backwards(since, until)
    return since, until


def trailing_period(
    context: AppContext, since_text: str | None, until_text: str | None, *, days: int
) -> tuple[date, date]:
    """Read the end first for reports whose default start depends on it."""
    until = day_or_today(context, until_text, field="until")
    since = (
        until - timedelta(days=days)
        if since_text is None
        else parse_iso_date(since_text, field="since")
    )
    refuse_backwards(since, until)
    return since, until


def day_or_today(context: AppContext, text: str | None, *, field: str = "date") -> date:
    """The date given, or today on this run's clock."""
    if text is None:
        return context.clock.now().date()
    return parse_iso_date(text, field=field)


def from_to(from_text: str, to_text: str) -> tuple[date, date]:
    """The required --from and --to pair has its own refusal text."""
    start = parse_iso_date(from_text, field="from")
    end = parse_iso_date(to_text, field="to")
    if start > end:
        raise InputError("from is after to", code="input.range_backwards")
    return start, end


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
