"""Error reporting: off unless configured, and it never hides the crash."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import pytest
import sentry_sdk
from sentry_sdk.envelope import Envelope
from sentry_sdk.transport import Transport

from tarekeep import telemetry
from tarekeep.cli import main as cli
from tarekeep.errors import EXIT_UNUSABLE


class Collector(Transport):
    """A transport that keeps what would have been sent."""

    def __init__(self) -> None:
        super().__init__()
        self.envelopes: list[Envelope] = []

    def capture_envelope(self, envelope: Envelope) -> None:
        self.envelopes.append(envelope)


class FakeReporter:
    """A reporter that records the calls it received."""

    def __init__(self) -> None:
        self.calls: list[tuple[BaseException, str]] = []

    def capture(self, error: BaseException, *, command: str) -> None:
        self.calls.append((error, command))


class BrokenReporter:
    """A reporter that fails, as a misconfigured tracker would."""

    def capture(self, error: BaseException, *, command: str) -> None:
        raise RuntimeError("tracker unreachable")


@pytest.fixture(autouse=True)
def clear_reporter() -> Any:
    telemetry.set_reporter(None)
    yield
    telemetry.set_reporter(None)


def test_nothing_is_reported_without_a_dsn() -> None:
    assert telemetry.reporter_from_environment({}) is None


def test_a_dsn_builds_the_reporter() -> None:
    built: list[str] = []

    def factory(dsn: str) -> FakeReporter:
        built.append(dsn)
        return FakeReporter()

    reporter = telemetry.reporter_from_environment(
        {"TAREEKEEP_SENTRY_DSN": "https://key@example.invalid/1"}, factory=factory
    )
    assert isinstance(reporter, FakeReporter)
    assert built == ["https://key@example.invalid/1"]


def test_the_conventional_variable_is_honoured_too() -> None:
    reporter = telemetry.reporter_from_environment(
        {"SENTRY_DSN": "https://key@example.invalid/2"}, factory=lambda _dsn: FakeReporter()
    )
    assert reporter is not None


def test_a_configured_tracker_without_the_sdk_says_so(
    capsys: pytest.CaptureFixture[str],
) -> None:
    def factory(dsn: str) -> FakeReporter:
        raise ImportError("no sentry_sdk")

    assert (
        telemetry.reporter_from_environment(
            {"SENTRY_DSN": "https://k@example.invalid/1"}, factory=factory
        )
        is None
    )
    assert "tarekeep[telemetry]" in capsys.readouterr().err


def test_a_configured_reporter_receives_the_failure() -> None:
    reporter = FakeReporter()
    telemetry.set_reporter(reporter)
    telemetry.report(RuntimeError("boom"), command="db status")
    assert len(reporter.calls) == 1
    assert reporter.calls[0][1] == "db status"


def test_a_broken_reporter_does_not_raise(capsys: pytest.CaptureFixture[str]) -> None:
    telemetry.set_reporter(BrokenReporter())
    telemetry.report(RuntimeError("boom"), command="db status")
    assert "could not send" in capsys.readouterr().err


def test_the_sentry_reporter_sends_the_error_and_the_command() -> None:
    reporter = telemetry.SentryReporter("https://key@example.invalid/1")
    collector = Collector()
    sentry_sdk.get_client().transport = collector
    reporter.capture(RuntimeError("boom"), command="db status")
    assert len(collector.envelopes) == 1
    blob = collector.envelopes[0].serialize()
    assert b"boom" in blob
    assert b"db status" in blob


def test_a_crash_keeps_the_exit_contract_and_is_reported(
    capsys: pytest.CaptureFixture[str],
) -> None:
    reporter = FakeReporter()
    telemetry.set_reporter(reporter)
    status = cli._report_unexpected(RuntimeError("boom"), arguments=["db", "status"], as_json=False)
    assert status == EXIT_UNUSABLE
    assert reporter.calls[0][1] == "db status"
    assert "internal.error" in capsys.readouterr().err


def test_a_crash_can_answer_in_json(capsys: pytest.CaptureFixture[str]) -> None:
    status = cli._report_unexpected(RuntimeError("boom"), arguments=("db", "status"), as_json=True)
    assert status == EXIT_UNUSABLE
    assert '"internal.error"' in capsys.readouterr().out


def test_the_entry_point_reports_a_crash(monkeypatch: pytest.MonkeyPatch) -> None:
    reporter = FakeReporter()
    telemetry.set_reporter(reporter)

    def explode(*_args: Sequence[str], **_kwargs: object) -> int:
        raise RuntimeError("ledger vanished")

    monkeypatch.setattr(cli.main, "invoke", explode)
    assert cli.entrypoint(["db", "status"]) == EXIT_UNUSABLE
    assert reporter.calls[0][1] == "db status"
