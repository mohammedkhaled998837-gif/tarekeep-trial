"""What the count variances came to in money."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today, refuse_backwards
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain.count_value import count_values
from tarekeep.money import format_cents


@reports.command("count-value")
@click.option("--since", "since_text", required=True, help="First day a count was posted.")
@click.option("--until", "until_text", default=None, help="Last day; today by default.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def count_value_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Posted count variances in the period, valued at the deposit rate, the biggest first."""
    since = parse_iso_date(since_text, field="since")
    until = day_or_today(context, until_text, field="until")
    refuse_backwards(since, until)
    found = count_values(context.database.connection, since=since, until=until)
    rows = [
        (
            item.party_code,
            item.party_name,
            item.type_code,
            f"{item.variance:+d}",
            format_cents(item.rate_cents),
            format_cents(item.value_cents),
        )
        for item in found
    ]
    lines = list(table(("PARTY", "NAME", "TYPE", "VARIANCE", "RATE", "VALUE"), rows))
    if not rows:
        lines.append(
            f"no count variance was posted between {since.isoformat()} and {until.isoformat()}"
        )
    else:
        short = sum(item.value_cents for item in found if item.value_cents < 0)
        long = sum(item.value_cents for item in found if item.value_cents > 0)
        lines.append("")
        lines.append(
            f"{len(found)} line(s), {format_cents(abs(short))} short and {format_cents(long)} long"
        )
    payload: dict[str, object] = {
        "since": since.isoformat(),
        "until": until.isoformat(),
        "short_cents": sum(item.value_cents for item in found if item.value_cents < 0),
        "long_cents": sum(item.value_cents for item in found if item.value_cents > 0),
        "lines": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("party", "name", "type", "variance", "rate_cents", "value_cents"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
