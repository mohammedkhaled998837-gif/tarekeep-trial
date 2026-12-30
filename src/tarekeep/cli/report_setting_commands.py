"""Operator settings: one key at a time, read and written.

Small on purpose and separate: a setting is not a report, and the report module was
carrying it.
"""

from __future__ import annotations

import sys
from datetime import date

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.output import Report, emit
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain import (
    settings,
)


@reports.command("settings")
@click.argument("key")
@click.pass_obj
def show_setting(context: AppContext, key: str) -> None:
    """Show one operator setting."""
    value = settings.read(context.database.connection, key)
    emit(
        Report(payload={"key": key, "value": value}, lines=(f"{key} = {value}",)),
        as_json=context.as_json,
        out=sys.stdout,
    )


@reports.command("set")
@click.argument("key")
@click.argument("value")
@click.pass_obj
def write_setting(context: AppContext, key: str, value: str) -> None:
    """Change one operator setting."""
    signer = context.signed_in()
    with context.database.transaction() as connection:
        stored = settings.write(connection, context.clock, actor=signer, key=key, value=value)
    emit(
        Report(payload={"key": key, "value": stored}, lines=(f"{key} = {stored}",)),
        as_json=context.as_json,
        out=sys.stdout,
    )


def _day(context: AppContext, text: str | None) -> date:
    """The date an operator meant: what they typed, else today."""
    if text is None:
        return context.clock.now().date()
    return parse_iso_date(text, field="date")


registered = True
