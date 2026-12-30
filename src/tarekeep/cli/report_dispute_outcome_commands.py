"""How the statement disputes were decided."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today, refuse_backwards
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain.dispute_outcomes import dispute_outcomes
from tarekeep.money import format_cents


@reports.command("dispute-outcomes")
@click.option("--since", "since_text", required=True, help="First day the disputes were decided.")
@click.option("--until", "until_text", default=None, help="Last day; today by default.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def dispute_outcome_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Disputes decided in the period, counted by how they went, with the money behind them."""
    since = parse_iso_date(since_text, field="since")
    until = day_or_today(context, until_text, field="until")
    refuse_backwards(since, until)
    reading = dispute_outcomes(context.database.connection, since=since, until=until)
    rows = [
        (
            item.status,
            str(item.disputes),
            str(item.parties),
            format_cents(item.value_cents),
        )
        for item in reading.outcomes
    ]
    lines = list(table(("OUTCOME", "DISPUTES", "PARTIES", "STATEMENT VALUE"), rows))
    if not rows:
        lines.append(f"no dispute was decided between {since.isoformat()} and {until.isoformat()}")
    else:
        lines.append("")
        lines.append(
            f"{reading.decided} decision(s), {format_cents(reading.value_cents)} of statements "
            f"over {since.isoformat()}..{until.isoformat()}"
        )
    payload: dict[str, object] = {
        "since": since.isoformat(),
        "until": until.isoformat(),
        "decided": reading.decided,
        "value_cents": reading.value_cents,
        "outcomes": [item.payload() for item in reading.outcomes],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("outcome", "disputes", "parties", "value"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
