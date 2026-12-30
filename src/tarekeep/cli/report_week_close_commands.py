"""The week on one page."""

from __future__ import annotations

import sys
from datetime import timedelta

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.dates import day_or_today, refuse_backwards
from tarekeep.cli.output import Report, emit
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain.week_close import week_close
from tarekeep.errors import InputError
from tarekeep.money import format_cents


@reports.command("week-close")
@click.option("--until", "until_text", default=None, help="Last day of the week; today by default.")
@click.option("--since", "since_text", default=None, help="First day; seven days back by default.")
@click.option(
    "--late-days",
    "late_days",
    type=int,
    default=30,
    show_default=True,
    help="Days out before a lot counts as late on the page.",
)
@click.pass_obj
def week_close_report(
    context: AppContext, until_text: str | None, since_text: str | None, late_days: int
) -> None:
    """What moved, what was paid, and what the week left waiting."""
    if late_days < 0:
        raise InputError("late-days cannot be negative", code="input.negative_days")
    until = day_or_today(context, until_text, field="until")
    since = (
        until - timedelta(days=7)
        if since_text is None
        else parse_iso_date(since_text, field="since")
    )
    refuse_backwards(since, until)
    page = week_close(context.database.connection, since=since, until=until, late_days=late_days)
    lines = [
        f"week       {since.isoformat()}..{until.isoformat()}",
        f"stock      {page.movements} movement(s), {page.quantity} container(s)",
        f"money      {format_cents(page.collected_cents)} in, "
        f"{format_cents(page.refunded_cents)} back, {format_cents(page.net_cents)} net",
        f"paperwork  {page.statements_delivered} statement(s) handed over, "
        f"{page.statements_waiting} still waiting",
        f"chasing    {page.promises_missed} promise(s) missed, "
        f"{page.lots_late} lot(s) out over {late_days} days",
    ]
    emit(
        Report(payload={"week": page.payload()}, lines=tuple(lines)),
        as_json=context.as_json,
        out=sys.stdout,
    )
