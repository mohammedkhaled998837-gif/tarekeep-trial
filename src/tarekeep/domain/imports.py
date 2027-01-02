"""Bulk import of master data from rows read out of a file.

Rows arrive already parsed; this module decides what is valid and what is not.
Row savepoints let validation continue after a refusal. The outer savepoint
keeps the file atomic, including identifiers, balances and audit events.
A missing column, an unknown role or a duplicate code
is a row error, not a silent skip.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import Clock, parse_iso_date
from tarekeep.domain import counts, movements
from tarekeep.domain.container_types import create_type
from tarekeep.domain.containers import register
from tarekeep.domain.movement_records import container_ids_for, live_movement
from tarekeep.domain.parties import create_party
from tarekeep.errors import InputError, RuleViolation, TarekeepError
from tarekeep.money import parse_cents
from tarekeep.spec.enums import PartyRole, Tracking, parse_choice
from tarekeep.spec.models import Actor, Movement

PARTY_COLUMNS = ("code", "name")
TYPE_COLUMNS = ("code", "name", "tracking", "deposit")
CONTAINER_COLUMNS = ("serial", "type")


@dataclass(frozen=True)
class RowError:
    """One row that could not be imported, and why."""

    line: int
    code: str
    message: str

    def payload(self) -> dict[str, object]:
        return {"line": self.line, "code": self.code, "message": self.message}


@dataclass(frozen=True)
class ImportOutcome:
    """What an import did, row by row."""

    rows: int
    created: int
    errors: tuple[RowError, ...]

    @property
    def failed(self) -> int:
        """How many rows were refused."""
        return len(self.errors)

    def payload(self) -> dict[str, object]:
        return {
            "rows": self.rows,
            "created": self.created,
            "failed": self.failed,
            "errors": [error.payload() for error in self.errors],
        }


def require_columns(headers: Iterable[str], required: tuple[str, ...], *, kind: str) -> None:
    """Refuse a file that is missing a column the import needs."""
    present = {header.strip().lower() for header in headers}
    missing = [column for column in required if column not in present]
    if missing:
        raise InputError(
            f"the {kind} file is missing these columns: {', '.join(missing)}",
            code="import.missing_columns",
            kind=kind,
            missing=missing,
        )


def _run_rows(
    connection: sqlite3.Connection,
    rows: Iterable[Mapping[str, str]],
    handler: Callable[[int, Mapping[str, str]], None],
) -> ImportOutcome:
    """Check every row against earlier accepted rows, then accept the entire file or none."""
    errors: list[RowError] = []
    total = 0
    connection.execute("SAVEPOINT import_file")
    try:
        for total, row in enumerate(rows, start=1):
            line = getattr(row, "source_line", total + 1)
            connection.execute("SAVEPOINT import_row")
            try:
                if "" in row:
                    raise InputError("more cells than column headings", code="import.extra_cell")
                handler(line, row)
            except TarekeepError as error:
                connection.execute("ROLLBACK TO SAVEPOINT import_row")
                errors.append(RowError(line=line, code=error.code, message=error.message))
            except sqlite3.IntegrityError:
                connection.execute("ROLLBACK TO SAVEPOINT import_row")
                errors.append(
                    RowError(line, "import.conflict", "row conflicts with a ledger entry")
                )
            finally:
                connection.execute("RELEASE SAVEPOINT import_row")
        if errors:
            connection.execute("ROLLBACK TO SAVEPOINT import_file")
    except Exception:
        connection.execute("ROLLBACK TO SAVEPOINT import_file")
        raise
    finally:
        connection.execute("RELEASE SAVEPOINT import_file")
    return ImportOutcome(rows=total, created=0 if errors else total, errors=tuple(errors))


def parties(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    rows: Iterable[Mapping[str, str]],
) -> ImportOutcome:
    """Import parties from ``code,name,role`` rows."""

    def handler(_line: int, row: Mapping[str, str]) -> None:
        create_party(
            connection,
            clock,
            actor=actor,
            code=_value(row, "code"),
            name=_value(row, "name"),
            role=_role(row),
        )

    return _run_rows(connection, rows, handler)


def container_types(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    rows: Iterable[Mapping[str, str]],
    effective_from: date,
) -> ImportOutcome:
    """Import container types from ``code,name,tracking,deposit`` rows."""

    def handler(_line: int, row: Mapping[str, str]) -> None:
        create_type(
            connection,
            clock,
            actor=actor,
            code=_value(row, "code"),
            name=_value(row, "name"),
            tracking=parse_choice(Tracking, _value(row, "tracking"), field="tracking"),
            deposit_cents=parse_cents(_value(row, "deposit"), field="deposit"),
            effective_from=effective_from,
        )

    return _run_rows(connection, rows, handler)


def _value(row: Mapping[str, str], column: str) -> str:
    """A required cell, refusing one that is absent or blank."""
    raw = row.get(column)
    if raw is None or not raw.strip():
        raise InputError(
            f"the {column} column is empty on this row",
            code="import.blank_cell",
            column=column,
        )
    return raw


def _integer(row: Mapping[str, str], column: str) -> int:
    try:
        value = int(_value(row, column))
    except ValueError as error:
        raise InputError(
            f"{column} must be a whole number", code="import.invalid_number"
        ) from error
    if abs(value) > 2**63 - 1:
        raise InputError(f"{column} is beyond the supported range", code="import.invalid_number")
    return value


def _role(row: Mapping[str, str]) -> PartyRole:
    """The role cell, defaulting to customer when the column is absent."""
    raw = row.get("role")
    if raw is None or not raw.strip():
        return PartyRole.CUSTOMER
    return parse_choice(PartyRole, raw, field="role")


def containers(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    rows: Iterable[Mapping[str, str]],
    acquired_on: date,
) -> ImportOutcome:
    """Import serial-tracked containers from ``serial,type[,acquired]`` rows.

    A row's own acquisition date wins over the run's default, so a file that
    carries history is imported as history rather than flattened onto one day.
    """

    def handler(_line: int, row: Mapping[str, str]) -> None:
        register(
            connection,
            clock,
            actor=actor,
            serial=_value(row, "serial"),
            type_reference=_value(row, "type"),
            acquired_on=_row_date(row, default=acquired_on),
        )

    return _run_rows(connection, rows, handler)


def _row_date(row: Mapping[str, str], *, default: date) -> date:
    """The date a row carries, falling back to the run's default."""
    raw = row.get("acquired")
    if raw is None or not raw.strip():
        return default
    return parse_iso_date(raw, field="acquired")


MOVEMENT_COLUMNS = ("occurred_on", "kind", "type", "quantity", "party")
MOVEMENT_KINDS = {"intake": "intake", "issue": "issue", "return": "return"}


def movements_from_rows(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    rows: Iterable[Mapping[str, str]],
    allow_duplicate: bool = False,
) -> ImportOutcome:
    """Import the movement history from ``occurred_on,kind,type,quantity,party`` rows.

    This is how a depot leaves a spreadsheet behind: the opening months go in as
    movements, dated as they happened, so statements and ageing start from the
    real history rather than from today. Only the three kinds a spreadsheet
    records are accepted; a loss or a transfer is a decision someone made, not a
    line to copy.

    A row that says what an earlier import or the desk already booked is refused, with or
    without a docket, unless the run is told that it is a separate movement. Two equal rows
    in one file are two visits.
    """
    before = int(connection.execute("SELECT COALESCE(MAX(rowid), 0) FROM movements").fetchone()[0])

    def handler(_line: int, row: Mapping[str, str]) -> None:
        booked = _import_movement(
            connection, clock, actor=actor, row=row, allow_duplicate=allow_duplicate
        )
        if not allow_duplicate:
            _refuse_repeat(connection, booked, before=before)

    return _run_rows(connection, rows, handler)


def _import_movement(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    row: Mapping[str, str],
    allow_duplicate: bool,
) -> Movement:
    """Turn one row into the movement it describes."""
    kind = _value(row, "kind").strip().lower()
    if kind not in MOVEMENT_KINDS:
        raise InputError(
            f"a movement import accepts intake, issue or return, not {kind!r}",
            code="import.unknown_kind",
            kind=kind,
        )
    type_reference = _value(row, "type")
    occurred_on = parse_iso_date(_value(row, "occurred_on"), field="occurred_on")
    party = (row.get("party") or "").strip()
    serials = tuple(part.strip() for part in (row.get("serials") or "").split(";") if part.strip())
    quantity = _integer(row, "quantity") if (row.get("quantity") or "").strip() else None
    if kind == "intake":
        if party:
            raise InputError(
                "an intake lands on the operator's own site, so it takes no party",
                code="import.unexpected_party",
                party=party,
            )
        return movements.intake(
            connection,
            clock,
            actor=actor,
            type_reference=type_reference,
            occurred_on=occurred_on,
            quantity=quantity or 0,
            reference=(row.get("reference") or None),
        )
    if not party:
        raise InputError(
            f"a {kind} needs the party it is with",
            code="import.missing_party",
            kind=kind,
        )
    action = movements.issue if kind == "issue" else movements.give_back
    return action(
        connection,
        clock,
        actor=actor,
        type_reference=type_reference,
        party_reference=party,
        occurred_on=occurred_on,
        serials=serials,
        quantity=quantity,
        reference=(row.get("reference") or None),
        allow_duplicate=allow_duplicate,
    )


def _refuse_repeat(connection: sqlite3.Connection, booked: Movement, *, before: int) -> None:
    """Refuse a row that repeats a movement which stood before the file was opened."""
    earlier = connection.execute(
        f"""SELECT m.id FROM movements AS m
            WHERE m.rowid <= ? AND m.kind = ? AND m.type_id = ? AND m.quantity = ?
              AND m.occurred_on = ? AND m.from_party_id IS ? AND m.to_party_id IS ?
              AND COALESCE(m.reference, '') = ? AND {live_movement("m")}
            ORDER BY m.rowid""",
        (
            before,
            booked.kind.value,
            booked.type_id,
            booked.quantity,
            booked.occurred_on.isoformat(),
            booked.from_party_id,
            booked.to_party_id,
            booked.reference or "",
        ),
    ).fetchall()
    serials = container_ids_for(connection, booked.id)
    for row in earlier:
        if container_ids_for(connection, str(row["id"])) == serials:
            raise RuleViolation(
                f"this {booked.kind.value} of {booked.quantity} on "
                f"{booked.occurred_on.isoformat()} is already booked as {row['id']}. "
                "Use --allow-duplicate for a separate movement.",
                code="movement.duplicate",
                movement=str(row["id"]),
            )


COUNT_COLUMNS = ("type", "counted")


def count_rows(
    connection: sqlite3.Connection,
    *,
    actor: Actor,
    session_id: str,
    recorded_on: date | None = None,
    rows: Iterable[Mapping[str, str]],
) -> ImportOutcome:
    """Fill a count session from ``type,counted`` rows.

    A count sheet is filled in on paper and typed back in one go, so the import
    is one row per type. A row the session does not cover is refused with its line
    number rather than silently ignored: a count that quietly drops a type is
    worse than one that says which line it could not use.
    """

    seen: set[str] = set()

    def handler(line: int, row: Mapping[str, str]) -> None:
        reference = _value(row, "type")
        if reference.strip().upper() in seen:
            raise InputError(
                f"line {line}: {reference} is already counted on an earlier line of this file",
                code="count.duplicate_type",
                line=line,
                type=reference,
            )
        seen.add(reference.strip().upper())
        counts.record(
            connection,
            actor=actor,
            session_id=session_id,
            type_reference=reference,
            counted=_integer(row, "counted"),
            recorded_on=recorded_on,
        )

    return _run_rows(connection, rows, handler)
