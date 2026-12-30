"""How long after a period ends its statement is issued."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today, refuse_backwards
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain.statement_lag import statement_lag


@reports.command("statement-lag")
@click.option("--since", "since_text", required=True, help="First day a statement was issued.")
@click.option("--until", "until_text", default=None, help="Last day; today by default.")
@click.option(
    "--over-days",
    "over_days",
    type=int,
    default=None,
    help="Only the statements issued at least this many days after the period.",
)
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def statement_lag_report(
    context: AppContext,
    since_text: str,
    until_text: str | None,
    over_days: int | None,
    out_path: str | None,
) -> None:
    """Statements issued in the period, the longest wait after the period end first."""
    since = parse_iso_date(since_text, field="since")
    until = day_or_today(context, until_text, field="until")
    refuse_backwards(since, until)
    found = statement_lag(context.database.connection, since=since, until=until)
    if over_days is not None:
        found = tuple(item for item in found if item.days >= over_days)
    rows = [
        (
            item.party_code,
            item.period_end.isoformat(),
            item.issued_on.isoformat(),
            str(item.days),
        )
        for item in found
    ]
    lines = list(table(("PARTY", "PERIOD END", "ISSUED", "DAYS"), rows))
    if not rows:
        lines.append(f"no statement was issued between {since.isoformat()} and {until.isoformat()}")
    else:
        lines.append("")
        lines.append(f"{len(found)} statement(s), {found[0].days} day(s) the longest wait")
    payload: dict[str, object] = {
        "since": since.isoformat(),
        "until": until.isoformat(),
        "count": len(found),
        "longest_days": found[0].days if found else None,
        "statements": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("party", "period_end", "issued_on", "days"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
