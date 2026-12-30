"""Reporting a crash to an error tracker, when one is configured.

A depot runs this tool from cron, where a traceback lands in a mailbox nobody
reads. Setting ``TAREKEEP_SENTRY_DSN`` (or the conventional ``SENTRY_DSN``) makes
an unexpected exception go to an error tracker as well as to the operator's
terminal, and the run still exits with the status a supervisor expects.

The tracker is optional in both senses: the SDK is an install extra rather than a
requirement, and nothing is sent unless a DSN is in the environment. What is sent
is the exception, the command line and the package version. Ledger contents are
never attached, because a ledger's rows are the customer's business, not a
vendor's telemetry.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Callable
from typing import Protocol

from tarekeep import __version__

DSN_VARIABLES = ("TAREEKEEP_SENTRY_DSN", "SENTRY_DSN")


class Reporter(Protocol):
    """Something that can be told a run crashed."""

    def capture(self, error: BaseException, *, command: str) -> None:
        """Record one unexpected failure."""
        ...


class SentryReporter:
    """Reports through the Sentry SDK, configured from a DSN."""

    def __init__(self, dsn: str) -> None:
        import sentry_sdk  # noqa: PLC0415 - the SDK is an optional extra

        sentry_sdk.init(
            dsn=dsn,
            release=f"tarekeep@{__version__}",
            traces_sample_rate=0.0,
            attach_stacktrace=True,
        )
        self._sdk = sentry_sdk

    def capture(self, error: BaseException, *, command: str) -> None:
        """Send one failure with the command that produced it."""
        with self._sdk.isolation_scope() as scope:
            scope.set_tag("command", command)
            scope.set_tag("component", "cli")
            self._sdk.capture_exception(error)


class _Installed:
    """The reporter a run has been given, if any."""

    reporter: Reporter | None = None


def set_reporter(reporter: Reporter | None) -> None:
    """Install the reporter a run should use, or clear it."""
    _Installed.reporter = reporter


def reporter_from_environment(
    environ: dict[str, str] | None = None,
    *,
    factory: Callable[[str], Reporter] = SentryReporter,
) -> Reporter | None:
    """Build the reporter the environment asks for, or ``None`` when it asks for none."""
    source = os.environ if environ is None else environ
    dsn = next((source[name] for name in DSN_VARIABLES if source.get(name)), None)
    if not dsn:
        return None
    try:
        return factory(dsn)
    except ImportError:
        sys.stderr.write(
            "error tracking is configured but sentry-sdk is not installed; "
            "install tarekeep[telemetry] to report failures\n"
        )
        return None


def report(error: BaseException, *, command: str) -> None:
    """Tell the configured reporter, if any, and never fail the run doing it."""
    reporter = (
        _Installed.reporter if _Installed.reporter is not None else reporter_from_environment()
    )
    if reporter is None:
        return
    try:
        reporter.capture(error, command=command)
    except Exception:  # pragma: no cover - a broken reporter must not hide the crash
        sys.stderr.write("error tracking could not send this failure\n")
