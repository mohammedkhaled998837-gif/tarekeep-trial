"""Every deposit write-off run on the book."""

from __future__ import annotations

import sys

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.csv_output import write_csv
from tarekeep.cli.output import Report, emit, table
from tarekeep.cli.report_commands import reports
from tarekeep.domain.writeoff_runs import writeoff_runs
from tarekeep.money import format_cents


@reports.command("writeoff-runs")
@click.option("--out", "out_path", default=None, help="Write the rows to this CSV file.")
@click.pass_obj
def writeoff_run_report(context: AppContext, out_path: str | None) -> None:
    """Every write-off run recorded, the newest first, with what it charged."""
    found = writeoff_runs(context.database.connection)
    rows = [
        (
            item.as_of.isoformat(),
            str(item.window_days),
            "yes" if item.preview else "no",
            str(item.holdings),
            str(item.quantity),
            format_cents(item.value_cents),
            item.actor_name,
        )
        for item in found
    ]
    lines = list(table(("AS OF", "WINDOW", "DRY RUN", "HOLDINGS", "QTY", "VALUE", "BY"), rows))
    if not rows:
        lines.append("no write-off has been run")
    else:
        charged = sum(item.value_cents for item in found if not item.preview)
        lines.append("")
        lines.append(
            f"{len(found)} run(s), {format_cents(charged)} charged by the ones that counted"
        )
    payload: dict[str, object] = {
        "count": len(found),
        "charged_cents": sum(item.value_cents for item in found if not item.preview),
        "runs": [item.payload() for item in found],
    }
    if out_path is not None:
        target = write_csv(
            out_path,
            headers=("as_of", "window_days", "dry_run", "holdings", "quantity", "value", "actor"),
            rows=rows,
        )
        payload["written"] = str(target)
        lines.append(f"wrote {len(rows)} row(s) to {target}")
    emit(Report(payload=payload, lines=tuple(lines)), as_json=context.as_json, out=sys.stdout)
