"""Agreed deposit rates changed on customers in a period."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today, refuse_backwards
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain.rate_trail import rate_trail
from tarekeep.money import format_cents


def _rate(cents: int | None) -> str:
    """A rate as the desk says it, with no earlier rate spelled out."""
    return "none" if cents is None else format_cents(cents)


@reports.command("rate-trail")
@click.option("--since", "since_text", required=True, help="First day of the period.")
@click.option("--until", "until_text", default=None, help="Last day; today by default.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def rate_trail_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Agreed rate changes in the period, the newest first, with what the rate was before."""
    since = parse_iso_date(since_text, field="since")
    until = day_or_today(context, until_text, field="until")
    refuse_backwards(since, until)
    found = rate_trail(context.database.connection, since=since, until=until)
    rows = [
        (
            item.party_code,
            item.on.isoformat(),
            _rate(item.was_cents),
            _rate(item.now_cents),
            item.actor_name,
        )
        for item in found
    ]
    lines = list(table(("PARTY", "DAY", "WAS", "NOW", "BY"), rows))
    if not rows:
        lines.append(f"no rate was agreed between {since.isoformat()} and {until.isoformat()}")
    else:
        lines.append("")
        lines.append(f"{len(found)} agreement(s) set or moved")
    payload: dict[str, object] = {
        "since": since.isoformat(),
        "until": until.isoformat(),
        "count": len(found),
        "changes": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("party", "day", "was", "now", "actor"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
