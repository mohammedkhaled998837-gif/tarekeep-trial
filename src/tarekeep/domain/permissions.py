"""Who may do what.

A command checks a capability before it writes; the role-to-capability table
lives in :mod:`tarekeep.spec.enums` so it has one home. Refusals are negative
answers (exit 1), not input errors: the request was understood and declined.
"""

from __future__ import annotations

from tarekeep.errors import RuleViolation
from tarekeep.spec.enums import ROLE_CAPABILITIES, Capability
from tarekeep.spec.models import Actor


def capabilities_for(actor: Actor) -> frozenset[Capability]:
    """Everything this actor may do, given its role."""
    return ROLE_CAPABILITIES[actor.role]


def may(actor: Actor, capability: Capability) -> bool:
    """Whether an active actor holds a capability."""
    return actor.active and capability in ROLE_CAPABILITIES[actor.role]


def require_capability(actor: Actor, capability: Capability) -> None:
    """Refuse an inactive actor, then refuse a missing capability."""
    if not actor.active:
        raise RuleViolation(
            f"actor {actor.name} is not active",
            code="actor.inactive",
            actor=actor.name,
        )
    if capability not in ROLE_CAPABILITIES[actor.role]:
        raise RuleViolation(
            f"actor {actor.name} may not {capability.value.replace('_', ' ')}",
            code="actor.not_permitted",
            actor=actor.name,
            role=actor.role.value,
            capability=capability.value,
        )
