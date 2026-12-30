"""Where each customer's paperwork stands."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.output import Report, emit, table, yes_no
from tarekeep.cli.report_commands import reports
from tarekeep.domain.statement_queue import statement_queue


@reports.command("statement-queue")
@click.option(
    "--waiting-only",
    "waiting_only",
    is_flag=True,
    help="Only the customers whose current statement has not gone out.",
)
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def statement_queue_report(context: AppContext, waiting_only: bool, out_path: str | None) -> None:
    """Each trading customer's current statement, whether it went out, and how long it waited."""
    found = statement_queue(context.database.connection, today=context.clock.now().date())
    if waiting_only:
        found = [item for item in found if not item.delivered and item.statements]
    rows = [
        (
            item.party_code,
            item.party_name,
            str(item.statements),
            "-" if item.last_period_end is None else item.last_period_end.isoformat(),
            yes_no(item.delivered),
            str(item.days_waiting),
        )
        for item in found
    ]
    lines = list(table(("PARTY", "NAME", "ISSUED", "LAST PERIOD", "HANDED OVER", "WAITING"), rows))
    lines.append("")
    waiting = sum(1 for item in found if not item.delivered and item.statements)
    lines.append(
        f"{waiting} customer(s) waiting on their current statement"
        if waiting
        else "every trading customer is up to date on paperwork"
    )
    payload: dict[str, object] = {
        "parties": [item.payload() for item in found],
        "count": len(found),
        "waiting": waiting,
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("party", "name", "issued", "last_period", "handed_over", "waiting"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
