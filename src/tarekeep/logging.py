"""Structured logging at the edge.

The domain layer never logs: it returns records and raises typed errors, and the
command layer decides what is worth a line. Logs are JSON objects on stderr, so a
container or a cron job can collect them without a parser, and stdout stays clean
for the payload a caller asked for.

structlog builds the pipeline: a level filter, a timestamp, the level name and a
JSON renderer, in that order. Keeping the pipeline declarative means the fields a
line carries are visible in one place instead of being assembled by hand inside a
formatter, and a caller passes its fields as ordinary keywords.

Nothing here records business data beyond the command name, the exit status and
the error code: a ledger's contents belong in the ledger, not in a log file.
"""

from __future__ import annotations

import sys
import threading
import time
from collections.abc import MutableMapping
from typing import Any, TextIO

import structlog

LOGGER_NAME = "tarekeep"

_LEVELS = {"debug": 10, "info": 20, "warning": 30, "error": 40, "critical": 50}


def _add_logger_name(
    _logger: Any, _name: str, event_dict: MutableMapping[str, Any]
) -> MutableMapping[str, Any]:
    """Name the producer of the line, so a collector can route on it."""
    event_dict.setdefault("logger", LOGGER_NAME)
    return event_dict


class _LiveStderr:
    """A print logger that writes to ``sys.stderr`` as it is when the line is written.

    A logger that keeps the stream it was built with goes on writing to a file that may since have
    been replaced or closed - under a test harness it is a capture that pytest closes between tests,
    and the failure lands inside the crash handler, which is the one place a log line must not
    raise.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()

    def msg(self, message: str) -> None:
        """Write one rendered line to whatever stderr is now."""
        with self._lock:
            print(message, file=sys.stderr, flush=True)

    err = msg
    debug = msg
    info = msg
    warning = msg
    warn = msg
    error = msg
    critical = msg
    fatal = msg
    exception = msg
    log = msg


class _LiveFactory:
    """Builds the stderr logger above, one per logger the pipeline asks for."""

    def __call__(self, *_args: Any) -> _LiveStderr:
        return _LiveStderr()


def configure(level: str, *, stream: TextIO | None = None) -> None:
    """Point this package's log lines at ``stream`` as JSON at the given level."""
    threshold = _LEVELS.get(level.lower())
    if threshold is None:
        raise ValueError(f"unknown log level: {level}")
    structlog.configure(
        processors=[
            _add_logger_name,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=False, key="time"),
            structlog.processors.JSONRenderer(sort_keys=True, default=str),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(threshold),
        logger_factory=(
            structlog.PrintLoggerFactory(file=stream) if stream is not None else _LiveFactory()
        ),
        cache_logger_on_first_use=False,
    )


def get_logger() -> Any:
    """The package logger, already configured by the command layer."""
    return structlog.get_logger(LOGGER_NAME)


class Stopwatch:
    """Measures how long a command took, for the line logged when it ends."""

    def __init__(self) -> None:
        self._started = time.perf_counter()

    @property
    def elapsed_ms(self) -> int:
        """Whole milliseconds since the stopwatch started."""
        return int((time.perf_counter() - self._started) * 1000)
