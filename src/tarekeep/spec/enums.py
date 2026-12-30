"""Closed vocabularies.

Every stored word the tool understands is defined here once. The schema keeps
these columns as plain text and the domain layer refuses anything outside the
enum, so the vocabulary has a single home and a database written by an older
build still reads.
"""

from __future__ import annotations

from enum import Enum
from typing import TypeVar

from tarekeep.errors import InputError


class PartyRole(str, Enum):
    """What a party is to the pool operator."""

    CUSTOMER = "customer"
    CARRIER = "carrier"
    DEPOT = "depot"


class Tracking(str, Enum):
    """How a container type's population is counted."""

    SERIAL = "serial"
    POOLED = "pooled"


class ContainerState(str, Enum):
    """Where one container stands in its life."""

    AVAILABLE = "available"
    ISSUED = "issued"
    IN_TRANSIT = "in_transit"
    QUARANTINE = "quarantine"
    LOST = "lost"
    SCRAPPED = "scrapped"


class MovementKind(str, Enum):
    """What happened to a container or a pooled quantity."""

    INTAKE = "intake"
    ISSUE = "issue"
    RETURN = "return"
    TRANSFER = "transfer"
    LOSS = "loss"
    DAMAGE = "damage"
    RELEASE = "release"
    SCRAP = "scrap"
    ADJUST = "adjust"


class ReservationStatus(str, Enum):
    """Where a promise of stock stands."""

    OPEN = "open"
    FULFILLED = "fulfilled"
    CANCELLED = "cancelled"
    EXPIRED = "expired"


class ActorRole(str, Enum):
    """Who may do what."""

    OPERATOR = "operator"
    SUPERVISOR = "supervisor"
    AUDITOR = "auditor"


class Capability(str, Enum):
    """A single permission a command checks before it writes."""

    READ = "read"
    RECORD_MOVEMENT = "record_movement"
    MANAGE_MASTER_DATA = "manage_master_data"
    SET_DEPOSIT_RATE = "set_deposit_rate"
    POST_COUNT = "post_count"
    GENERATE_STATEMENT = "generate_statement"
    APPLY_AGED_LOSS = "apply_aged_loss"
    IMPORT = "import"
    MAINTAIN_DATABASE = "maintain_database"


ROLE_CAPABILITIES: dict[ActorRole, frozenset[Capability]] = {
    ActorRole.OPERATOR: frozenset({Capability.READ, Capability.RECORD_MOVEMENT, Capability.IMPORT}),
    ActorRole.SUPERVISOR: frozenset(
        {
            Capability.READ,
            Capability.RECORD_MOVEMENT,
            Capability.IMPORT,
            Capability.MANAGE_MASTER_DATA,
            Capability.SET_DEPOSIT_RATE,
            Capability.POST_COUNT,
            Capability.GENERATE_STATEMENT,
            Capability.APPLY_AGED_LOSS,
            Capability.MAINTAIN_DATABASE,
        }
    ),
    ActorRole.AUDITOR: frozenset({Capability.READ, Capability.GENERATE_STATEMENT}),
}

EnumType = TypeVar("EnumType", bound=Enum)


def parse_choice(enum_class: type[EnumType], text: str, *, field: str) -> EnumType:
    """Turn command-line text into an enum member, naming the choices on refusal."""
    candidate = text.strip().lower()
    for member in enum_class:
        if member.value == candidate:
            return member
    raise InputError(
        f"{field} must be one of: {choice_list(enum_class)}",
        code="input.invalid_value",
        field=field,
        value=text,
    )


def choice_list(enum_class: type[Enum]) -> str:
    """The members of an enum as a comma-separated list, in declaration order."""
    return ", ".join(member.value for member in enum_class)
