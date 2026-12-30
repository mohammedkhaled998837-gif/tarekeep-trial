"""The life of one container, as a closed set of moves.

Every state change a container can make is written here once. A move that is
not in this table is refused rather than guessed at, so a container cannot be
issued twice, returned by someone who never had it, or scrapped while it is
still out with a customer.

One rule is not a plain lookup: custody handed to a carrier puts the container
in transit rather than with a customer, because a carrier is moving it rather
than holding it.
"""

from __future__ import annotations

from tarekeep.errors import RuleViolation
from tarekeep.spec.enums import ContainerState, MovementKind, PartyRole

MOVES: dict[tuple[ContainerState, MovementKind], ContainerState] = {
    (ContainerState.AVAILABLE, MovementKind.ISSUE): ContainerState.ISSUED,
    (ContainerState.ISSUED, MovementKind.RETURN): ContainerState.AVAILABLE,
    (ContainerState.IN_TRANSIT, MovementKind.RETURN): ContainerState.AVAILABLE,
    (ContainerState.ISSUED, MovementKind.TRANSFER): ContainerState.ISSUED,
    (ContainerState.IN_TRANSIT, MovementKind.TRANSFER): ContainerState.ISSUED,
    (ContainerState.AVAILABLE, MovementKind.DAMAGE): ContainerState.QUARANTINE,
    (ContainerState.ISSUED, MovementKind.DAMAGE): ContainerState.QUARANTINE,
    (ContainerState.IN_TRANSIT, MovementKind.DAMAGE): ContainerState.QUARANTINE,
    (ContainerState.QUARANTINE, MovementKind.RELEASE): ContainerState.AVAILABLE,
    (ContainerState.QUARANTINE, MovementKind.SCRAP): ContainerState.SCRAPPED,
    (ContainerState.AVAILABLE, MovementKind.SCRAP): ContainerState.SCRAPPED,
    (ContainerState.AVAILABLE, MovementKind.LOSS): ContainerState.LOST,
    (ContainerState.ISSUED, MovementKind.LOSS): ContainerState.LOST,
    (ContainerState.IN_TRANSIT, MovementKind.LOSS): ContainerState.LOST,
    (ContainerState.LOST, MovementKind.RETURN): ContainerState.AVAILABLE,
}

TERMINAL_STATES = frozenset({ContainerState.SCRAPPED})


def next_state(
    current: ContainerState,
    kind: MovementKind,
    *,
    destination_role: PartyRole | None = None,
) -> ContainerState:
    """The state a container lands in after a move, or a refusal."""
    if current in TERMINAL_STATES:
        raise RuleViolation(
            f"a container in state {current.value} cannot move again",
            code="state.terminal",
            state=current.value,
            kind=kind.value,
        )
    target = MOVES.get((current, kind))
    if target is None:
        raise RuleViolation(
            f"a container that is {current.value} cannot be moved as {kind.value}",
            code="state.illegal_move",
            state=current.value,
            kind=kind.value,
        )
    if kind is MovementKind.TRANSFER and destination_role is PartyRole.CARRIER:
        return ContainerState.IN_TRANSIT
    return target


def allowed_kinds(state: ContainerState) -> tuple[MovementKind, ...]:
    """Every move a container in this state may make, in declaration order."""
    return tuple(kind for kind in MovementKind if (state, kind) in MOVES)


def is_terminal(state: ContainerState) -> bool:
    """Whether a container in this state is out of the pool for good."""
    return state in TERMINAL_STATES
