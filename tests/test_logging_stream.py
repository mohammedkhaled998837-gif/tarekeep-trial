"""Log lines go to stderr as it is when the line is written.

A logger that keeps the stream it was built with goes on writing to a file that may since have
been replaced or closed. Under a test harness the stream is a capture pytest closes between tests,
and the failure lands inside the crash handler, where a log line must never raise.
"""

from __future__ import annotations

import io
import sys

import pytest

from tarekeep import logging as ledger_logging
from tarekeep.cli import main as cli
from tarekeep.errors import EXIT_UNUSABLE


@pytest.fixture(autouse=True)
def configured() -> None:
    ledger_logging.configure("info")


def test_a_line_follows_the_stream_it_finds(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    replacement = io.StringIO()
    monkeypatch.setattr(sys, "stderr", replacement)
    ledger_logging.get_logger().error("command crashed", code="internal.error")
    assert "command crashed" in replacement.getvalue()


def test_a_replaced_stream_is_not_kept(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    first = io.StringIO()
    monkeypatch.setattr(sys, "stderr", first)
    ledger_logging.get_logger().error("first line")
    second = io.StringIO()
    monkeypatch.setattr(sys, "stderr", second)
    ledger_logging.get_logger().error("second line")
    assert "first line" in first.getvalue()
    assert "second line" in second.getvalue()


def test_the_crash_handler_still_answers_after_the_stream_moves(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    closed = io.StringIO()
    closed.close()
    monkeypatch.setattr(sys, "stderr", closed)
    replacement = io.StringIO()
    monkeypatch.setattr(sys, "stderr", replacement)
    status = cli._report_unexpected(RuntimeError("boom"), arguments=("db", "status"), as_json=True)
    assert status == EXIT_UNUSABLE
    assert "internal.error" in capsys.readouterr().out
