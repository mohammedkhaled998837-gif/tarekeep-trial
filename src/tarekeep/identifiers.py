"""Record identifiers.

Identifiers are assigned by the store from a per-prefix sequence and rendered
as ``prefix-000123``. They are sortable inside a prefix, readable in a report,
and refused at the edge if the prefix is not one the tool issues.
"""

from __future__ import annotations

import re

from tarekeep.errors import InputError

ID_PATTERN = re.compile(r"^(?P<prefix>[a-z]{3})-(?P<sequence>[0-9]{6,})$")

ACTOR = "act"
PARTY = "pty"
CONTAINER_TYPE = "cty"
DEPOSIT_RATE = "drt"
CONTAINER = "ctr"
MOVEMENT = "mov"
HOLDING = "hld"
STATEMENT = "stm"
COUNT_SESSION = "cnt"
IMPORT_BATCH = "imp"
AGED_RUN = "agr"
PERIOD_CLOSE = "pdc"
RESERVATION = "rsv"
PARTY_RATE = "prt"
DISPUTE = "dsp"
SETTLEMENT = "stl"
PARTY_LIMIT = "pdl"
PAYOUT_RUN = "pay"
STATEMENT_DELIVERY = "dlv"

PREFIXES = frozenset(
    {
        ACTOR,
        PARTY,
        CONTAINER_TYPE,
        DEPOSIT_RATE,
        CONTAINER,
        MOVEMENT,
        HOLDING,
        STATEMENT,
        STATEMENT_DELIVERY,
        COUNT_SESSION,
        IMPORT_BATCH,
        AGED_RUN,
        PERIOD_CLOSE,
        RESERVATION,
        PARTY_RATE,
        DISPUTE,
        SETTLEMENT,
        PARTY_LIMIT,
        PAYOUT_RUN,
    }
)


def format_id(prefix: str, sequence: int) -> str:
    """Render a record identifier from its prefix and sequence number."""
    if prefix not in PREFIXES:
        raise InputError("unknown identifier prefix", code="input.invalid_id", prefix=prefix)
    if sequence < 1:
        raise InputError(
            "identifier sequences start at one",
            code="input.invalid_id",
            sequence=sequence,
        )
    return f"{prefix}-{sequence:06d}"


def parse_id(value: str) -> tuple[str, int]:
    """Split an identifier into its prefix and sequence, refusing anything else."""
    match = ID_PATTERN.match(value.strip())
    if match is None or match.group("prefix") not in PREFIXES:
        raise InputError(
            "identifier is not one this tool issues",
            code="input.invalid_id",
            value=value,
        )
    return match.group("prefix"), int(match.group("sequence"))


def is_prefix(value: str, prefix: str) -> bool:
    """Whether ``value`` is a well-formed identifier of ``prefix``."""
    match = ID_PATTERN.match(value.strip())
    return match is not None and match.group("prefix") == prefix
