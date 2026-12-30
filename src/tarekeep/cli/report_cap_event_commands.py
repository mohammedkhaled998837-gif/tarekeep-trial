"""Deposit caps that changed in a period."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.dates import day_or_today, refuse_backwards
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.clock import parse_iso_date
from tarekeep.domain.cap_events import cap_events
from tarekeep.money import format_cents


def _cap(cents: int | None) -> str:
    """A cap as the desk says it, with no cap spelled out."""
    return "none" if cents is None else format_cents(cents)


@reports.command("cap-events")
@click.option("--since", "since_text", required=True, help="First day the cap took effect.")
@click.option("--until", "until_text", default=None, help="Last day; today by default.")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def cap_event_report(
    context: AppContext, since_text: str, until_text: str | None, out_path: str | None
) -> None:
    """Every change to a customer's deposit cap in the period, newest first."""
    since = parse_iso_date(since_text, field="since")
    until = day_or_today(context, until_text, field="until")
    refuse_backwards(since, until)
    found = cap_events(context.database.connection, since=since, until=until)
    rows = [
        (
            item.party_code,
            item.effective_from.isoformat(),
            _cap(item.was_cents),
            _cap(item.now_cents),
            item.note or "-",
        )
        for item in found
    ]
    lines = list(table(("PARTY", "FROM", "WAS", "NOW", "WHY"), rows))
    if not rows:
        lines.append(f"no cap changed between {since.isoformat()} and {until.isoformat()}")
    else:
        lines.append("")
        lines.append(f"{len(found)} cap change(s) over {since.isoformat()}..{until.isoformat()}")
    payload: dict[str, object] = {
        "since": since.isoformat(),
        "until": until.isoformat(),
        "count": len(found),
        "events": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("party", "from", "was", "now", "note"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
