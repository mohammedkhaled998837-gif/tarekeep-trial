"""How long a statement waits between being written and being handed over."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today, refuse_backwards
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain.delivery_lag import delivery_lags


@reports.command("delivery-lag")
@click.option("--since", "since_text", required=True, help="First day a statement went out.")
@click.option("--until", "until_text", default=None, help="Last day; today by default.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def delivery_lag_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Statements handed over in the period, the longest wait before handover first."""
    since = parse_iso_date(since_text, field="since")
    until = day_or_today(context, until_text, field="until")
    refuse_backwards(since, until)
    found = delivery_lags(context.database.connection, since=since, until=until)
    rows = [
        (
            item.statement_id,
            item.party_code,
            item.party_name,
            item.method,
            item.generated_on.isoformat(),
            item.delivered_on.isoformat(),
            str(item.days),
        )
        for item in found
    ]
    lines = list(
        table(("STATEMENT", "PARTY", "NAME", "METHOD", "WRITTEN", "DELIVERED", "DAYS"), rows)
    )
    if not rows:
        lines.append(f"no statement went out between {since.isoformat()} and {until.isoformat()}")
    else:
        average = sum(item.days for item in found) / len(found)
        lines.append("")
        lines.append(
            f"{len(found)} statement(s) went out, {found[0].days} day(s) the longest wait, "
            f"{average:.1f} on average"
        )
    payload: dict[str, object] = {
        "since": since.isoformat(),
        "until": until.isoformat(),
        "count": len(found),
        "longest_days": found[0].days if found else 0,
        "average_days": (sum(item.days for item in found) / len(found)) if found else 0.0,
        "deliveries": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=(
                "statement",
                "party",
                "name",
                "method",
                "generated_on",
                "delivered_on",
                "days",
            ),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
