"""How the promises went, month by month."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today, refuse_backwards
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain.promise_months import promise_months


@reports.command("promise-months")
@click.option("--since", "since_text", required=True, help="First pickup day of the stretch.")
@click.option("--until", "until_text", default=None, help="Last pickup day; today by default.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def promise_months_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Promises by pickup month, with how many were kept and how many lapsed."""
    since = parse_iso_date(since_text, field="since")
    until = day_or_today(context, until_text, field="until")
    refuse_backwards(since, until)
    found = promise_months(context.database.connection, since=since, until=until)
    rows = [
        (
            item.month,
            str(item.promised),
            str(item.kept),
            str(item.lapsed),
            str(item.cancelled),
            str(item.still_open),
            f"{item.kept_share:.0%}",
        )
        for item in found
    ]
    lines = list(
        table(("MONTH", "PROMISED", "KEPT", "LAPSED", "CANCELLED", "OPEN", "KEPT %"), rows)
    )
    if not rows:
        lines.append(f"nothing was promised between {since.isoformat()} and {until.isoformat()}")
    else:
        promised = sum(item.promised for item in found)
        kept = sum(item.kept for item in found)
        closed = sum(item.kept + item.lapsed + item.cancelled for item in found)
        share = 0.0 if closed == 0 else kept / closed
        lines.append("")
        lines.append(f"{promised} promise(s) over {len(found)} month(s), {share:.0%} kept")
    payload: dict[str, object] = {
        "since": since.isoformat(),
        "until": until.isoformat(),
        "points": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=(
                "month",
                "promised",
                "kept",
                "lapsed",
                "cancelled",
                "still_open",
                "kept_share",
            ),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
