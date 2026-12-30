"""Role capabilities and the refusal they produce."""

from __future__ import annotations

import pytest

from tarekeep.domain.permissions import capabilities_for, may, require_capability
from tarekeep.errors import RuleViolation
from tarekeep.spec.enums import ActorRole, Capability
from tarekeep.spec.models import Actor


def actor(role: ActorRole, *, active: bool = True) -> Actor:
    return Actor(id="act-000001", name="Test Actor", role=role, active=active)


def test_operator_records_movements_but_not_master_data() -> None:
    operator = actor(ActorRole.OPERATOR)
    assert may(operator, Capability.RECORD_MOVEMENT)
    assert may(operator, Capability.IMPORT)
    assert not may(operator, Capability.MANAGE_MASTER_DATA)
    assert not may(operator, Capability.POST_COUNT)


def test_supervisor_holds_every_capability() -> None:
    supervisor = actor(ActorRole.SUPERVISOR)
    assert capabilities_for(supervisor) == frozenset(Capability)


def test_auditor_reads_and_renders_but_never_writes() -> None:
    auditor = actor(ActorRole.AUDITOR)
    assert may(auditor, Capability.READ)
    assert may(auditor, Capability.GENERATE_STATEMENT)
    assert not may(auditor, Capability.RECORD_MOVEMENT)
    assert not may(auditor, Capability.IMPORT)


def test_inactive_actor_may_do_nothing() -> None:
    retired = actor(ActorRole.SUPERVISOR, active=False)
    assert not may(retired, Capability.READ)
    with pytest.raises(RuleViolation) as caught:
        require_capability(retired, Capability.READ)
    assert caught.value.code == "actor.inactive"


def test_refusal_names_the_missing_capability() -> None:
    with pytest.raises(RuleViolation) as caught:
        require_capability(actor(ActorRole.OPERATOR), Capability.SET_DEPOSIT_RATE)
    assert caught.value.code == "actor.not_permitted"
    assert caught.value.details["capability"] == "set_deposit_rate"
    assert caught.value.details["role"] == "operator"
    assert "set deposit rate" in caught.value.message
