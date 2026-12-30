"""The command line entry point.

One place maps a raised :class:`~tarekeep.errors.TarekeepError` to a printed
message and an exit status, so every command keeps the same contract:

``0`` the question was answered, ``1`` the answer is negative or partial,
``2`` the input or environment could not be used.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Sequence
from pathlib import Path

import click

from tarekeep import __version__, telemetry
from tarekeep.cli import (
    actor_commands,
    container_batch_commands,  # noqa: F401  (registers its verbs)
    container_commands,
    container_gap_commands,  # noqa: F401  (registers its verbs)
    count_commands,
    db_commands,
    ledger_bulk_commands,  # noqa: F401  (registers its verbs)
    ledger_commands,
    letter_commands,  # noqa: F401  (registers its verbs)
    letter_customer_commands,  # noqa: F401  (registers its verbs)
    letter_transit_commands,  # noqa: F401  (registers its verbs)
    movement_commands,
    movement_read_commands,  # noqa: F401  (registers its verbs)
    movement_writeoff_commands,  # noqa: F401  (registers its verbs)
    party_commands,
    party_history_commands,  # noqa: F401  (registers its verbs)
    party_limit_commands,  # noqa: F401  (registers its verbs)
    party_money_commands,  # noqa: F401  (registers its verbs)
    party_payout_commands,  # noqa: F401  (registers its verbs)
    party_rate_commands,  # noqa: F401  (registers its verbs)
    party_tag_commands,  # noqa: F401  (registers its verbs)
    period_commands,
    report_activity_commands,  # noqa: F401  (registers its verbs)
    report_actor_month_commands,  # noqa: F401  (registers its verbs)
    report_actor_quiet_commands,  # noqa: F401  (registers its verbs)
    report_adjustment_commands,  # noqa: F401  (registers its verbs)
    report_audit_kind_commands,  # noqa: F401  (registers its verbs)
    report_audit_load_commands,  # noqa: F401  (registers its verbs)
    report_cap_event_commands,  # noqa: F401  (registers its verbs)
    report_cap_month_commands,  # noqa: F401  (registers its verbs)
    report_cash_day_commands,  # noqa: F401  (registers its verbs)
    report_cash_flow_commands,  # noqa: F401  (registers its verbs)
    report_collection_commands,  # noqa: F401  (registers its verbs)
    report_collection_run_commands,  # noqa: F401  (registers its verbs)
    report_collection_trend_commands,  # noqa: F401  (registers its verbs)
    report_commands,
    report_contact_gap_commands,  # noqa: F401  (registers its verbs)
    report_contact_trail_commands,  # noqa: F401  (registers its verbs)
    report_container_age_commands,  # noqa: F401  (registers its verbs)
    report_container_value_commands,  # noqa: F401  (registers its verbs)
    report_count_by_party_commands,  # noqa: F401  (registers its verbs)
    report_count_coverage_commands,  # noqa: F401  (registers its verbs)
    report_count_post_lag_commands,  # noqa: F401  (registers its verbs)
    report_count_turnaround_commands,  # noqa: F401  (registers its verbs)
    report_count_value_commands,  # noqa: F401  (registers its verbs)
    report_count_value_trend_commands,  # noqa: F401  (registers its verbs)
    report_count_variance_commands,  # noqa: F401  (registers its verbs)
    report_coverage_commands,  # noqa: F401  (registers its verbs)
    report_damage_rate_commands,  # noqa: F401  (registers its verbs)
    report_delivery_lag_commands,  # noqa: F401  (registers its verbs)
    report_delivery_method_commands,  # noqa: F401  (registers its verbs)
    report_deposit_balance_commands,  # noqa: F401  (registers its verbs)
    report_deposit_month_commands,  # noqa: F401  (registers its verbs)
    report_deposit_summary_commands,  # noqa: F401  (registers its verbs)
    report_dispute_load_commands,  # noqa: F401  (registers its verbs)
    report_dispute_outcome_commands,  # noqa: F401  (registers its verbs)
    report_dispute_rate_commands,  # noqa: F401  (registers its verbs)
    report_dispute_turnaround_commands,  # noqa: F401  (registers its verbs)
    report_dormant_cash_commands,  # noqa: F401  (registers its verbs)
    report_empty_statement_commands,  # noqa: F401  (registers its verbs)
    report_first_issue_commands,  # noqa: F401  (registers its verbs)
    report_first_payment_commands,  # noqa: F401  (registers its verbs)
    report_first_return_commands,  # noqa: F401  (registers its verbs)
    report_hold_value_commands,  # noqa: F401  (registers its verbs)
    report_holds_due_commands,  # noqa: F401  (registers its verbs)
    report_in_transit_commands,  # noqa: F401  (registers its verbs)
    report_issue_frequency_commands,  # noqa: F401  (registers its verbs)
    report_issue_size_commands,  # noqa: F401  (registers its verbs)
    report_late_month_commands,  # noqa: F401  (registers its verbs)
    report_late_return_commands,  # noqa: F401  (registers its verbs)
    report_loss_by_party_commands,  # noqa: F401  (registers its verbs)
    report_loss_by_type_commands,  # noqa: F401  (registers its verbs)
    report_loss_month_commands,  # noqa: F401  (registers its verbs)
    report_merge_trail_commands,  # noqa: F401  (registers its verbs)
    report_movement_gap_commands,  # noqa: F401  (registers its verbs)
    report_movement_lag_commands,  # noqa: F401  (registers its verbs)
    report_new_party_commands,  # noqa: F401  (registers its verbs)
    report_no_show_cost_commands,  # noqa: F401  (registers its verbs)
    report_note_search_commands,  # noqa: F401  (registers its verbs)
    report_oldest_lot_commands,  # noqa: F401  (registers its verbs)
    report_open_statement_commands,  # noqa: F401  (registers its verbs)
    report_ops,
    report_over_cap_commands,  # noqa: F401  (registers its verbs)
    report_override_rate_commands,  # noqa: F401  (registers its verbs)
    report_party_commands,  # noqa: F401  (registers its verbs)
    report_party_credit_commands,  # noqa: F401  (registers its verbs)
    report_party_mix_commands,  # noqa: F401  (registers its verbs)
    report_party_month_commands,  # noqa: F401  (registers its verbs)
    report_party_payment_speed_commands,  # noqa: F401  (registers its verbs)
    report_party_return_rate_commands,  # noqa: F401  (registers its verbs)
    report_party_share_commands,  # noqa: F401  (registers its verbs)
    report_party_statement_gap_commands,  # noqa: F401  (registers its verbs)
    report_party_turnover_commands,  # noqa: F401  (registers its verbs)
    report_party_value_commands,  # noqa: F401  (registers its verbs)
    report_payout_commands,  # noqa: F401  (registers its verbs)
    report_period_commands,  # noqa: F401  (registers its verbs)
    report_period_value_commands,  # noqa: F401  (registers its verbs)
    report_pickup_accuracy_commands,  # noqa: F401  (registers its verbs)
    report_position_commands,  # noqa: F401  (registers its verbs)
    report_promise_load_commands,  # noqa: F401  (registers its verbs)
    report_promise_month_commands,  # noqa: F401  (registers its verbs)
    report_promise_party_commands,  # noqa: F401  (registers its verbs)
    report_quiet_stock_commands,  # noqa: F401  (registers its verbs)
    report_rate_change_commands,  # noqa: F401  (registers its verbs)
    report_rate_discount_commands,  # noqa: F401  (registers its verbs)
    report_rate_drift_commands,  # noqa: F401  (registers its verbs)
    report_rate_missing_commands,  # noqa: F401  (registers its verbs)
    report_rate_trail_commands,  # noqa: F401  (registers its verbs)
    report_receipt_gap_commands,  # noqa: F401  (registers its verbs)
    report_refund_gap_commands,  # noqa: F401  (registers its verbs)
    report_refund_ready_commands,  # noqa: F401  (registers its verbs)
    report_refund_runway_commands,  # noqa: F401  (registers its verbs)
    report_released_hold_commands,  # noqa: F401  (registers its verbs)
    report_reopened_period_commands,  # noqa: F401  (registers its verbs)
    report_reservation_commands,  # noqa: F401  (registers its verbs)
    report_reservation_lead_commands,  # noqa: F401  (registers its verbs)
    report_return_lag_month_commands,  # noqa: F401  (registers its verbs)
    report_serial_holder_commands,  # noqa: F401  (registers its verbs)
    report_serial_lifetime_commands,  # noqa: F401  (registers its verbs)
    report_setting_commands,  # noqa: F401  (registers its verbs)
    report_setting_trail_commands,  # noqa: F401  (registers its verbs)
    report_settlement_cadence_commands,  # noqa: F401  (registers its verbs)
    report_settlement_clerk_commands,  # noqa: F401  (registers its verbs)
    report_settlement_commands,  # noqa: F401  (registers its verbs)
    report_settlement_docket_gap_commands,  # noqa: F401  (registers its verbs)
    report_settlement_lag_commands,  # noqa: F401  (registers its verbs)
    report_settlement_method_commands,  # noqa: F401  (registers its verbs)
    report_settlement_size_commands,  # noqa: F401  (registers its verbs)
    report_signoff_trail_commands,  # noqa: F401  (registers its verbs)
    report_statement_commands,  # noqa: F401  (registers its verbs)
    report_statement_coverage_commands,  # noqa: F401  (registers its verbs)
    report_statement_lag_commands,  # noqa: F401  (registers its verbs)
    report_statement_lines_commands,  # noqa: F401  (registers its verbs)
    report_statement_queue_commands,  # noqa: F401  (registers its verbs)
    report_statement_supersede_commands,  # noqa: F401  (registers its verbs)
    report_statement_trend_commands,  # noqa: F401  (registers its verbs)
    report_statement_undelivered_commands,  # noqa: F401  (registers its verbs)
    report_statement_value_commands,  # noqa: F401  (registers its verbs)
    report_stock_commands,  # noqa: F401  (registers its verbs)
    report_stock_turns_commands,  # noqa: F401  (registers its verbs)
    report_tag_summary_commands,  # noqa: F401  (registers its verbs)
    report_tag_trail_commands,  # noqa: F401  (registers its verbs)
    report_traffic_commands,  # noqa: F401  (registers its verbs)
    report_turn_commands,  # noqa: F401  (registers its verbs)
    report_type_demand_commands,  # noqa: F401  (registers its verbs)
    report_type_flow_commands,  # noqa: F401  (registers its verbs)
    report_type_month_commands,  # noqa: F401  (registers its verbs)
    report_type_return_rate_commands,  # noqa: F401  (registers its verbs)
    report_unlabelled_commands,  # noqa: F401  (registers its verbs)
    report_unposted_count_commands,  # noqa: F401  (registers its verbs)
    report_utilisation_commands,  # noqa: F401  (registers its verbs)
    report_value_trend_commands,  # noqa: F401  (registers its verbs)
    report_week_close_commands,  # noqa: F401  (registers its verbs)
    report_weekday_load_commands,  # noqa: F401  (registers its verbs)
    report_writeoff_run_commands,  # noqa: F401  (registers its verbs)
    reservation_commands,
    reservation_extension_commands,  # noqa: F401  (registers its verbs)
    statement_batch_commands,  # noqa: F401  (registers its verbs)
    statement_commands,
    statement_correction_commands,  # noqa: F401  (registers its verbs)
    statement_dispute_commands,  # noqa: F401  (registers its verbs)
    statement_render_commands,  # noqa: F401  (registers its verbs)
    type_commands,
)
from tarekeep.cli.context import AppContext
from tarekeep.cli.letter_group import letters
from tarekeep.cli.output import Report, emit
from tarekeep.clock import FixedClock, SystemClock, from_timestamp
from tarekeep.errors import EXIT_ANSWERED, EXIT_UNUSABLE, InputError, TarekeepError, exit_status_for
from tarekeep.logging import Stopwatch, get_logger
from tarekeep.logging import configure as configure_logging

DEFAULT_DB_FILENAME = "tarekeep.sqlite"


@click.group(context_settings={"help_option_names": ["-h", "--help"]})
@click.option(
    "--db",
    "db_option",
    envvar="TAREKEEP_DB",
    default=None,
    help=f"Ledger file to open (default: ./{DEFAULT_DB_FILENAME}, or $TAREKEEP_DB).",
)
@click.option(
    "--actor", "actor_option", default=None, help="Name or id of the actor signing this run."
)
@click.option("--json", "as_json", is_flag=True, help="Emit the machine payload instead of text.")
@click.option("--at", "at_option", default=None, help="Read the clock at this instant (ISO-8601).")
@click.option(
    "--log-level",
    "log_level",
    envvar="TAREKEEP_LOG_LEVEL",
    default="warning",
    show_default=True,
    help="Log level for the JSON lines written to stderr (or $TAREKEEP_LOG_LEVEL).",
)
@click.version_option(__version__, "--version", prog_name="tarekeep")
@click.pass_context
def main(
    ctx: click.Context,
    *,
    db_option: str | None,
    actor_option: str | None,
    as_json: bool,
    at_option: str | None,
    log_level: str,
) -> None:
    """Deposit and returnable-container pool accounting."""
    configure_logging(log_level)
    clock = FixedClock(from_timestamp(at_option)) if at_option else SystemClock()
    db_path = Path(db_option) if db_option else Path.cwd() / DEFAULT_DB_FILENAME
    ctx.obj = AppContext(
        db_path=db_path,
        clock=clock,
        as_json=as_json,
        actor_reference=actor_option,
    )
    ctx.call_on_close(ctx.obj.close)


def _requested_log_level(arguments: Sequence[str]) -> str:
    """The level the caller asked for, read before the parser can exit on its own.

    ``--version`` and ``--help`` finish inside click's parsing, so a logger
    configured in the command body never runs for them, and the line the entry point
    writes afterwards lands on structlog's default: console format, on stdout,
    mixed into the payload a script is reading.
    """
    for index, argument in enumerate(arguments):
        if argument == "--log-level" and index + 1 < len(arguments):
            return arguments[index + 1]
        if argument.startswith("--log-level="):
            return argument.split("=", 1)[1]
    return os.environ.get("TAREKEEP_LOG_LEVEL", "warning")


def entrypoint(argv: Sequence[str] | None = None) -> int:
    """Run the CLI and return the process exit status."""
    arguments = list(argv) if argv is not None else sys.argv[1:]
    configure_logging(_requested_log_level(arguments))
    stopwatch = Stopwatch()
    context: click.Context | None = None
    status = EXIT_ANSWERED
    try:
        context = main.make_context("tarekeep", arguments)
        main.invoke(context)
    except (TarekeepError, click.ClickException) as error:
        status = _report(error, as_json=_wants_json(context))
    except click.exceptions.Exit as finished:
        status = int(finished.exit_code)
    except click.exceptions.Abort:  # pragma: no cover - interactive interrupt only
        status = EXIT_UNUSABLE
    except Exception as error:
        status = _report_unexpected(error, arguments=arguments, as_json=_wants_json(context))
    finally:
        if context is not None:
            context.close()
        get_logger().info(
            "command finished",
            command=" ".join(arguments),
            status=status,
            duration_ms=stopwatch.elapsed_ms,
        )
    return status


def _report_unexpected(error: BaseException, *, arguments: Sequence[str], as_json: bool) -> int:
    """Report a crash the tool did not plan for, and keep the exit contract."""
    telemetry.report(error, command=" ".join(arguments))
    get_logger().error("command crashed", code="internal.error", detail=str(error))
    failure = TarekeepError(str(error) or error.__class__.__name__, code="internal.error")
    if as_json:
        emit(Report(payload=failure.as_payload()), as_json=True, out=sys.stdout)
    sys.stderr.write(failure.as_line() + "\n")
    return EXIT_UNUSABLE


def _wants_json(context: click.Context | None) -> bool:
    """Whether this run asked for the machine payload."""
    if context is None:
        return False
    state = context.obj
    return isinstance(state, AppContext) and state.as_json


def _report(error: TarekeepError | click.ClickException, *, as_json: bool) -> int:
    """Write a failure in whichever form the caller asked for, and return its status."""
    if isinstance(error, click.ClickException):
        get_logger().warning("usage refused", detail=str(error))
        error.show()
        return EXIT_UNUSABLE
    get_logger().error("command refused", code=error.code)
    if as_json:
        emit(Report(payload=error.as_payload()), as_json=True, out=sys.stdout)
    sys.stderr.write(error.as_line() + "\n")
    return exit_status_for(error)


def _register_commands() -> None:
    main.add_command(db_commands.db)
    main.add_command(actor_commands.actors)
    main.add_command(party_commands.parties)
    main.add_command(type_commands.types)
    main.add_command(container_commands.containers)
    main.add_command(movement_commands.movement_group)
    main.add_command(statement_commands.statement_group)
    main.add_command(period_commands.periods_group)
    # Importing the operational reports registers their commands on the same
    # group, so the command line still reads as one `reports` command.
    if not report_ops.registered:  # pragma: no cover - the import above sets it
        raise InputError("the operational reports did not register", code="cli.registration_failed")
    main.add_command(report_commands.reports)
    main.add_command(ledger_commands.ledger)
    main.add_command(count_commands.count_group)
    main.add_command(reservation_commands.reservation_group)
    main.add_command(letters)


_register_commands()
