"""The container state machine."""

from __future__ import annotations

import pytest

from tarekeep.domain.transitions import allowed_kinds, is_terminal, next_state
from tarekeep.errors import RuleViolation
from tarekeep.spec.enums import ContainerState, MovementKind, PartyRole


@pytest.mark.parametrize(
    ("state", "kind", "expected"),
    [
        (ContainerState.AVAILABLE, MovementKind.ISSUE, ContainerState.ISSUED),
        (ContainerState.ISSUED, MovementKind.RETURN, ContainerState.AVAILABLE),
        (ContainerState.IN_TRANSIT, MovementKind.RETURN, ContainerState.AVAILABLE),
        (ContainerState.ISSUED, MovementKind.TRANSFER, ContainerState.ISSUED),
        (ContainerState.AVAILABLE, MovementKind.DAMAGE, ContainerState.QUARANTINE),
        (ContainerState.QUARANTINE, MovementKind.RELEASE, ContainerState.AVAILABLE),
        (ContainerState.QUARANTINE, MovementKind.SCRAP, ContainerState.SCRAPPED),
        (ContainerState.ISSUED, MovementKind.LOSS, ContainerState.LOST),
        (ContainerState.LOST, MovementKind.RETURN, ContainerState.AVAILABLE),
    ],
)
def test_declared_moves(
    state: ContainerState, kind: MovementKind, expected: ContainerState
) -> None:
    assert next_state(state, kind) is expected


def test_custody_handed_to_a_carrier_is_in_transit() -> None:
    assert (
        next_state(ContainerState.ISSUED, MovementKind.TRANSFER, destination_role=PartyRole.CARRIER)
        is ContainerState.IN_TRANSIT
    )


def test_custody_handed_to_a_customer_stays_issued() -> None:
    assert (
        next_state(
            ContainerState.ISSUED, MovementKind.TRANSFER, destination_role=PartyRole.CUSTOMER
        )
        is ContainerState.ISSUED
    )


@pytest.mark.parametrize(
    ("state", "kind"),
    [
        (ContainerState.AVAILABLE, MovementKind.RETURN),
        (ContainerState.ISSUED, MovementKind.ISSUE),
        (ContainerState.LOST, MovementKind.ISSUE),
        (ContainerState.QUARANTINE, MovementKind.ISSUE),
    ],
)
def test_undeclared_moves_are_refused(state: ContainerState, kind: MovementKind) -> None:
    with pytest.raises(RuleViolation) as caught:
        next_state(state, kind)
    assert caught.value.code == "state.illegal_move"
    assert caught.value.details == {"state": state.value, "kind": kind.value}


def test_scrapped_containers_never_move_again() -> None:
    with pytest.raises(RuleViolation) as caught:
        next_state(ContainerState.SCRAPPED, MovementKind.RETURN)
    assert caught.value.code == "state.terminal"


def test_allowed_kinds_lists_only_declared_moves() -> None:
    assert allowed_kinds(ContainerState.AVAILABLE) == (
        MovementKind.ISSUE,
        MovementKind.LOSS,
        MovementKind.DAMAGE,
        MovementKind.SCRAP,
    )
    assert allowed_kinds(ContainerState.QUARANTINE) == (
        MovementKind.RELEASE,
        MovementKind.SCRAP,
    )


def test_terminal_states() -> None:
    assert is_terminal(ContainerState.SCRAPPED)
    assert not is_terminal(ContainerState.LOST)
