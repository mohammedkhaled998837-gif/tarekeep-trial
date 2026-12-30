"""Backup, restore and export commands."""

from __future__ import annotations

import sys
from datetime import timedelta
from pathlib import Path

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.output import Report, emit
from tarekeep.clock import parse_iso_date
from tarekeep.domain import backup, observability


@click.group()
def ledger() -> None:
    """Copy, verify and export the ledger itself."""


@ledger.command("backup")
@click.argument("destination")
@click.pass_obj
def backup_command(context: AppContext, destination: str) -> None:
    """Write a verified copy of the ledger. The path must not exist."""
    info = backup.create(context.database.connection, destination=Path(destination))
    lines = (
        f"backup     {info.path}",
        f"size       {info.size_bytes} bytes",
        f"integrity  {info.integrity}",
        f"schema     {info.schema_version}",
    )
    emit(
        Report(payload={"backup": info.payload()}, lines=lines),
        as_json=context.as_json,
        out=sys.stdout,
    )


@ledger.command("verify")
@click.argument("source")
@click.pass_obj
def verify_command(context: AppContext, source: str) -> None:
    """Check a copy: its integrity and the schema it was written with."""
    info = backup.verify(Path(source))
    lines = (
        f"file       {info.path}",
        f"size       {info.size_bytes} bytes",
        f"integrity  {info.integrity}",
        f"schema     {info.schema_version}",
    )
    emit(
        Report(payload={"backup": info.payload()}, lines=lines),
        as_json=context.as_json,
        out=sys.stdout,
    )


@ledger.command("restore")
@click.argument("source")
@click.argument("destination")
@click.pass_obj
def restore_command(context: AppContext, source: str, destination: str) -> None:
    """Materialise a verified copy of a backup at a new path."""
    info = backup.restore(Path(source), destination=Path(destination))
    lines = (
        f"restored   {info.path}",
        f"size       {info.size_bytes} bytes",
        f"integrity  {info.integrity}",
        f"schema     {info.schema_version}",
    )
    emit(
        Report(payload={"backup": info.payload()}, lines=lines),
        as_json=context.as_json,
        out=sys.stdout,
    )


@ledger.command("metrics")
@click.option(
    "--out",
    "out_path",
    default="-",
    show_default=True,
    help="File to write, or - for stdout.",
)
@click.option(
    "--since",
    "since_text",
    default=None,
    help="Start of the recent window; 30 days before --at by default.",
)
@click.pass_obj
def write_metrics(context: AppContext, out_path: str, since_text: str | None) -> None:
    """Write the pool's numbers in Prometheus text exposition format."""
    as_of = context.clock.now().date()
    since = (
        as_of - timedelta(days=30)
        if since_text is None
        else parse_iso_date(since_text, field="since")
    )
    body = observability.metrics(context.database.connection, movements_since=since)
    if out_path == "-":
        sys.stdout.write(body)
        return
    target = Path(out_path)
    target.write_text(body, encoding="utf-8")
    emit(
        Report(
            payload={"written": str(target), "bytes": len(body)},
            lines=(f"wrote {len(body)} bytes to {target}",),
        ),
        as_json=context.as_json,
        out=sys.stdout,
    )
