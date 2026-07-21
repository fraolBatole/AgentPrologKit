"""Structured error types for agentprologkit.

Errors are data, not prose. Validation failures carry a machine-readable
``code`` plus context so callers (and agents) can branch on the failure rather
than string-matching a message.
"""

from __future__ import annotations

from typing import Any


class AgentPrologKitError(Exception):
    """Base class for everything this library raises."""


class TermError(AgentPrologKitError):
    """A value could not be rendered as a valid Prolog term."""


class SchemaError(AgentPrologKitError):
    """A fact violated the active schema (unknown predicate, wrong arity, ...).

    ``code`` is one of the constants in :mod:`agentprologkit.schema`. ``context``
    holds structured detail (predicate, expected/got arity, ...).
    """

    def __init__(self, code: str, message: str, **context: Any) -> None:
        super().__init__(message)
        self.code = code
        self.context = context

    def to_dict(self) -> dict:
        return {"code": self.code, "message": str(self), **self.context}


class EngineError(AgentPrologKitError):
    """SWI-Prolog / the MQI engine is unavailable or failed to launch.

    Carries actionable install guidance in its message.
    """


class QueryTimeout(EngineError):
    """A query exceeded the engine's timeout (default 10 seconds).

    Retry with a higher ``query_timeout`` (or ``None`` for no limit) if the
    goal is expected to be slow; otherwise suspect nontermination.
    """


class PrologError(AgentPrologKitError):
    """SWI-Prolog raised an exception while running a goal.

    ``prolog`` holds the structured exception term reported by the engine,
    when available.
    """

    def __init__(self, message: str, *, prolog: Any = None) -> None:
        super().__init__(message)
        self.prolog = prolog
