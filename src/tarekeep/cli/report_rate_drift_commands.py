"""Where a customer's agreed deposit has drifted from the published one."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.domain.rate_drift import rate_drift
from tarekeep.money import format_cents


@reports.command("rate-drift")
@click.option("--as-of", "as_of_text", default=None, help="The day to read rates on; today.")
@click.option(
    "--matching",
    "include_matching",
    is_flag=True,
    help="Also show the agreements that are exactly the published price.",
)
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def rate_drift_report(
    context: AppContext,
    as_of_text: str | None,
    include_matching: bool,
    out_path: str | None,
) -> None:
    """Agreed party rates that differ from the published deposit, widest gap first."""
    on = day_or_today(context, as_of_text, field="as-of")
    found = rate_drift(context.database.connection, on=on, include_matching=include_matching)
    rows = [
        (
            item.party_code,
            item.type_code,
            format_cents(item.agreed_cents),
            format_cents(item.published_cents),
            f"{item.difference_cents / 100:+.2f}",
            item.since.isoformat(),
        )
        for item in found
    ]
    lines = list(table(("PARTY", "TYPE", "AGREED", "PUBLISHED", "GAP", "SINCE"), rows))
    if not rows:
        lines.append(f"every agreed rate was the published price on {on.isoformat()}")
    else:
        lines.append("")
        lines.append(f"{len(found)} agreement(s) away from the list on {on.isoformat()}")
    payload: dict[str, object] = {
        "as_of": on.isoformat(),
        "count": len(found),
        "drift": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("party", "type", "agreed", "published", "gap", "since"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
