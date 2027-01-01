"""Reading a CSV file at the edge, so the domain layer sees plain rows.

The file is the operator's, not the tool's: headers are lower-cased and trimmed
and values are kept as written, because turning "30.00" into a number here would
decide how every importer has to parse it.
"""

from __future__ import annotations

import csv
from pathlib import Path

from tarekeep.errors import InputError


def read_csv(path: str) -> tuple[list[dict[str, str]], list[str]]:
    """The rows and headers of a CSV file, or a refusal naming the path."""
    source = Path(path)
    if not source.exists():
        raise InputError("there is no file at that path", code="import.missing_file", path=path)
    with source.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        headers = list(reader.fieldnames or [])
        rows = [
            {(key or "").strip().lower(): (value or "") for key, value in row.items()}
            for row in reader
        ]
    return rows, headers
