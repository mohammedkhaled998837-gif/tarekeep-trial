"""Self-audit: the invariants the ledger promises, checked against itself.

Every rule in this tool rests on a few statements that must stay true: a
movement and the holding rows behind it agree, a container's state matches who
holds it, a pooled balance equals the sum of the movements that touched that
location, and every movement is signed in the audit trail.

This module checks those statements directly against the stored rows. It writes
nothing: an audit that repairs what it finds cannot be trusted to report it.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from tarekeep.domain.audit_chain_invariants import (
    reversals_do_not_chain,
    reversals_match_what_they_undo,
    reversals_swap_the_two_sides,
    settlement_reversals_do_not_chain,
    transfers_move_between_two_parties,
)
from tarekeep.domain.audit_invariants import (
    Check,
    audit_trail_runs_forwards,
    closed_lots_are_empty,
    closed_lots_close_after_they_open,
    consumptions_come_after_their_lots,
    consumptions_take_their_lots_type,
    containers_follow_their_type_tracking,
    containers_hold_the_right_role,
    containers_match_holders,
    corrections_undo_the_other_kind,
    count_lines_are_not_negative,
    counts_match_their_postings,
    deposit_rates_are_positive,
    holdings_belong_to_customers,
    holdings_charge_a_rate,
    holdings_charge_their_own_lot,
    holdings_match_consumptions,
    movements_are_signed,
    movements_match_holdings,
    movements_name_the_right_sides,
    posted_counts_counted_something,
    posted_counts_say_they_are_posted,
    promises_belong_to_customers,
    retired_containers_are_in_the_depot,
    settlement_reversals_match_their_originals,
    settlements_are_recorded_after_they_moved,
    settlements_belong_to_customers,
    settlements_do_not_overdraw,
    statement_lines_fall_inside_their_period,
    statements_belong_to_customers,
)
from tarekeep.domain.audit_limit_invariants import cap_column_matches_the_history
from tarekeep.domain.audit_pool_invariants import (
    pool_balances_hold_only_pooled_types,
    pool_balances_match_movements,
    pooled_balances_match_lots,
    quarantine_balances,
)
from tarekeep.domain.audit_record_invariants import (
    cap_overrides_are_signed,
    cash_reads_the_same_way_twice,
    closed_counts_counted_every_line,
    closed_periods_hold_no_movements,
    closed_periods_hold_no_settlements,
    counts_are_on_the_record,
    deliveries_follow_their_period,
    every_change_names_a_signer,
    every_type_carries_a_rate,
    liability_reads_the_same_way_twice,
    movements_are_on_the_record,
    party_codes_are_unique,
    payout_runs_add_up,
    promises_are_for_trading_accounts,
    reversals_follow_what_they_correct,
    reversals_name_their_original,
    reversed_runs_are_corrected,
    settlements_are_on_the_record,
    statement_lines_stay_with_their_party,
    statements_add_up,
    statements_do_not_cover_the_same_days,
)
from tarekeep.domain.audit_settlement_invariants import (
    corrections_are_the_same_size_as_what_they_undo,
    corrections_reverse_a_receipt,
    corrections_stay_with_their_party,
    settlement_corrections_follow_what_they_correct,
)
from tarekeep.errors import InputError

__all__ = ["Check", "VerificationReport", "verify"]


@dataclass(frozen=True)
class VerificationReport:
    """The whole audit, and whether anything is wrong."""

    checks: tuple[Check, ...]

    @property
    def ok(self) -> bool:
        """Whether every invariant held."""
        return all(check.passed for check in self.checks)

    @property
    def failures(self) -> int:
        """How many findings the audit produced in total."""
        return sum(len(check.failures) for check in self.checks)

    def payload(self) -> dict[str, object]:
        return {
            "ok": self.ok,
            "failures": self.failures,
            "checks": [check.payload() for check in self.checks],
        }


_CHECKS: tuple[tuple[str, Callable[[sqlite3.Connection], Check]], ...] = (
    ("movements_match_holdings", movements_match_holdings),
    ("movements_name_the_right_sides", movements_name_the_right_sides),
    ("holdings_match_consumptions", holdings_match_consumptions),
    ("holdings_belong_to_customers", holdings_belong_to_customers),
    ("holdings_charge_their_own_lot", holdings_charge_their_own_lot),
    ("holdings_charge_a_rate", holdings_charge_a_rate),
    ("deposit_rates_are_positive", deposit_rates_are_positive),
    ("posted_counts_say_they_are_posted", posted_counts_say_they_are_posted),
    ("promises_belong_to_customers", promises_belong_to_customers),
    ("statements_belong_to_customers", statements_belong_to_customers),
    ("containers_follow_their_type_tracking", containers_follow_their_type_tracking),
    ("closed_lots_are_empty", closed_lots_are_empty),
    ("closed_lots_close_after_they_open", closed_lots_close_after_they_open),
    ("retired_containers_are_in_the_depot", retired_containers_are_in_the_depot),
    ("settlements_belong_to_customers", settlements_belong_to_customers),
    ("consumptions_take_their_lots_type", consumptions_take_their_lots_type),
    ("consumptions_come_after_their_lots", consumptions_come_after_their_lots),
    ("corrections_undo_the_other_kind", corrections_undo_the_other_kind),
    ("count_lines_are_not_negative", count_lines_are_not_negative),
    ("containers_match_holders", containers_match_holders),
    ("containers_hold_the_right_role", containers_hold_the_right_role),
    ("quarantine_balances", quarantine_balances),
    ("pool_balances_match_movements", pool_balances_match_movements),
    ("pool_balances_hold_only_pooled_types", pool_balances_hold_only_pooled_types),
    ("posted_counts_counted_something", posted_counts_counted_something),
    ("movements_are_signed", movements_are_signed),
    ("closed_periods_hold_no_movements", closed_periods_hold_no_movements),
    ("closed_periods_hold_no_settlements", closed_periods_hold_no_settlements),
    ("statements_add_up", statements_add_up),
    ("settlements_do_not_overdraw", settlements_do_not_overdraw),
    ("settlements_are_recorded_after_they_moved", settlements_are_recorded_after_they_moved),
    ("settlement_reversals_match_their_originals", settlement_reversals_match_their_originals),
    ("pooled_balances_match_lots", pooled_balances_match_lots),
    ("movements_are_on_the_record", movements_are_on_the_record),
    ("settlements_are_on_the_record", settlements_are_on_the_record),
    ("liability_reads_the_same_way_twice", liability_reads_the_same_way_twice),
    ("cash_reads_the_same_way_twice", cash_reads_the_same_way_twice),
    ("payout_runs_add_up", payout_runs_add_up),
    ("cap_overrides_are_signed", cap_overrides_are_signed),
    ("cap_column_matches_the_history", cap_column_matches_the_history),
    ("corrections_reverse_a_receipt", corrections_reverse_a_receipt),
    (
        "settlement_corrections_follow_what_they_correct",
        settlement_corrections_follow_what_they_correct,
    ),
    ("corrections_stay_with_their_party", corrections_stay_with_their_party),
    (
        "corrections_are_the_same_size_as_what_they_undo",
        corrections_are_the_same_size_as_what_they_undo,
    ),
    ("reversed_runs_are_corrected", reversed_runs_are_corrected),
    ("reversals_name_their_original", reversals_name_their_original),
    ("deliveries_follow_their_period", deliveries_follow_their_period),
    ("counts_match_their_postings", counts_match_their_postings),
    ("statement_lines_stay_with_their_party", statement_lines_stay_with_their_party),
    ("statement_lines_fall_inside_their_period", statement_lines_fall_inside_their_period),
    ("audit_trail_runs_forwards", audit_trail_runs_forwards),
    ("counts_are_on_the_record", counts_are_on_the_record),
    ("closed_counts_counted_every_line", closed_counts_counted_every_line),
    ("statements_do_not_cover_the_same_days", statements_do_not_cover_the_same_days),
    ("promises_are_for_trading_accounts", promises_are_for_trading_accounts),
    ("reversals_follow_what_they_correct", reversals_follow_what_they_correct),
    ("reversals_do_not_chain", reversals_do_not_chain),
    ("settlement_reversals_do_not_chain", settlement_reversals_do_not_chain),
    ("transfers_move_between_two_parties", transfers_move_between_two_parties),
    ("reversals_match_what_they_undo", reversals_match_what_they_undo),
    ("reversals_swap_the_two_sides", reversals_swap_the_two_sides),
    ("party_codes_are_unique", party_codes_are_unique),
    ("every_type_carries_a_rate", every_type_carries_a_rate),
    ("every_change_names_a_signer", every_change_names_a_signer),
)


def check_names() -> tuple[str, ...]:
    """Every invariant this audit knows, in the order it runs them."""
    return tuple(name for name, _ in _CHECKS)


def verify(
    connection: sqlite3.Connection, *, only: Sequence[str] | None = None
) -> VerificationReport:
    """Run the invariant checks against the stored rows, or just the ones named.

    A ledger with one finding does not need the other eighteen checks re-run to be
    triaged, and a name the audit does not know is a refusal rather than a silent
    pass: an empty report would read like a clean one.
    """
    wanted = None if only is None else set(only)
    if wanted is not None:
        unknown = sorted(wanted - set(check_names()))
        if unknown:
            raise InputError(
                f"no such audit check: {', '.join(unknown)}",
                code="audit.unknown_check",
                names=unknown,
                known=list(check_names()),
            )
    return VerificationReport(
        checks=tuple(
            check(connection) for name, check in _CHECKS if wanted is None or name in wanted
        )
    )
