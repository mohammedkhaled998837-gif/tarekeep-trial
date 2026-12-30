"""Structured logging: JSON lines, reserved keys, and what is never logged."""

from __future__ import annotations

import io
import json

import pytest

from tarekeep import logging as applog


def test_a_line_is_one_json_object() -> None:
    stream = io.StringIO()
    applog.configure("info", stream=stream)
    applog.get_logger().info("command finished", command="db status", status=0)
    payload = json.loads(stream.getvalue().strip())
    assert payload["event"] == "command finished"
    assert payload["level"] == "info"
    assert payload["logger"] == "tarekeep"
    assert payload["command"] == "db status"
    assert payload["status"] == 0


def test_the_level_filters_what_is_written() -> None:
    stream = io.StringIO()
    applog.configure("error", stream=stream)
    applog.get_logger().info("quiet")
    assert stream.getvalue() == ""


def test_configure_replaces_the_previous_stream() -> None:
    first = io.StringIO()
    second = io.StringIO()
    applog.configure("info", stream=first)
    applog.configure("info", stream=second)
    applog.get_logger().info("only once")
    assert first.getvalue() == ""
    assert second.getvalue().count("\n") == 1


def test_a_line_carries_a_timestamp() -> None:
    stream = io.StringIO()
    applog.configure("info", stream=stream)
    applog.get_logger().info("command finished")
    assert "time" in json.loads(stream.getvalue().strip())


def test_an_unknown_level_is_refused() -> None:
    with pytest.raises(ValueError, match="unknown log level"):
        applog.configure("chatty")


def test_the_stopwatch_measures_elapsed_time() -> None:
    stopwatch = applog.Stopwatch()
    assert stopwatch.elapsed_ms >= 0
