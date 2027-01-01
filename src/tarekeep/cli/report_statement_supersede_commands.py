"""Statements that were replaced by a correction."""

from __future__ import annotations

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.report_commands import reports
from tarekeep.cli.report_output import csv_option, finish_report
from tarekeep.domain.statement_superseded import superseded_statements
from tarekeep.money import format_cents


@reports.command("statement-superseded")
@csv_option
@click.pass_obj
def statement_supersede_report(context: AppContext, out_path: str | None) -> None:
    """Every statement a correction replaced, with what the change came to."""
    found = superseded_statements(context.database.connection)
    rows = [
        (
            item.party_code,
            f"{item.period_start.isoformat()}..{item.period_end.isoformat()}",
            format_cents(item.was_cents),
            format_cents(item.now_cents),
            f"{item.difference_cents / 100:+.2f}",
        )
        for item in found
    ]
    finish_report(
        context,
        rows=rows,
        out_path=out_path,
        headers=("PARTY", "PERIOD", "WAS", "NOW", "CHANGE"),
        csv_headers=("party", "period", "was", "now", "change"),
        empty="no statement has been replaced by a correction",
        closing=(
            f"{len(found)} correction(s), {format_cents(sum(i.difference_cents for i in found))} "
            "moved",
        ),
        payload={
            "count": len(found),
            "difference_cents": sum(item.difference_cents for item in found),
            "statements": [item.payload() for item in found],
        },
    )
