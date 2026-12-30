"""Statements that were replaced by a correction."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.domain.statement_superseded import superseded_statements
from tarekeep.money import format_cents


@reports.command("statement-superseded")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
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
    lines = list(table(("PARTY", "PERIOD", "WAS", "NOW", "CHANGE"), rows))
    if not rows:
        lines.append("no statement has been replaced by a correction")
    else:
        lines.append("")
        lines.append(
            f"{len(found)} correction(s), {format_cents(sum(i.difference_cents for i in found))} "
            "moved"
        )
    payload: dict[str, object] = {
        "count": len(found),
        "difference_cents": sum(item.difference_cents for item in found),
        "statements": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("party", "period", "was", "now", "change"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
