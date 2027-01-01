"""Reading a CSV file at the edge, so the domain layer sees plain rows.

The file is the operator's, not the tool's: headers are lower-cased and trimmed
and values are kept as written, because turning "30.00" into a number here would
decide how every importer has to parse it.
"""

from __future__ import annotations

import csv
from pathlib import Path

import click

from tarekeep.cli.context import AppContext
from tarekeep.cli.report_output import emit_lines
from tarekeep.domain.imports import ImportOutcome
from tarekeep.errors import InputError, PartialAnswer


class _Row(dict[str, str]):
    source_line: int


def read_csv(path: str) -> tuple[list[dict[str, str]], list[str]]:
    """The rows and headers of a CSV file, or a refusal naming the path."""
    source = Path(path)
    if not source.exists():
        raise InputError("there is no file at that path", code="import.missing_file", path=path)
    rows: list[dict[str, str]] = []
    with source.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.reader(handle, strict=True)
        try:
            headers = [cell.strip().lower() for cell in next(reader, [])]
            if len(headers) != len(set(headers)) or "" in headers:
                raise InputError(
                    "line 1 needs distinct, non-empty headings", code="import.bad_header"
                )
            while True:
                line = reader.line_num + 1
                cells = next(reader, None)
                if cells is None:
                    break
                if not cells:
                    continue
                row = _Row(zip(headers, cells, strict=False))
                row.source_line = line
                if len(cells) > len(headers):
                    row[""] = ""
                rows.append(row)
        except (csv.Error, UnicodeError) as exc:
            raise InputError(
                f"cannot read CSV near line {max(reader.line_num, 1)}: {exc}",
                code="import.invalid_file",
            ) from exc
    return rows, headers


def report_import(context: AppContext, outcome: ImportOutcome, *, count: bool = False) -> None:
    """Keep the file result and every line error together, including in JSON."""
    lines = [
        f"rows     {outcome.rows}",
        f"recorded {outcome.created}" if count else f"created  {outcome.created}",
        f"failed   {outcome.failed}",
    ]
    lines.extend(f"line {error.line}: {error.code}: {error.message}" for error in outcome.errors)
    payload: dict[str, object] = {"import": outcome.payload()}
    refusal = PartialAnswer(
        f"{outcome.failed} of {outcome.rows} rows were refused. Nothing written. "
        "Correct the file and import it again.",
        code="answer.partial" if count else "import.partial",
        failed=outcome.failed,
        rows=outcome.rows,
    )
    if outcome.failed:
        payload.update(refusal.as_payload())
    emit_lines(context, payload, tuple(lines))
    if outcome.failed:
        if context.as_json:
            raise click.exceptions.Exit(refusal.exit_status)
        raise refusal
