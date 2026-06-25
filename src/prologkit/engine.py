"""A persistent SWI-Prolog session over the Machine Query Interface (MQI).

The engine is the only part of the library that needs ``swipl`` at runtime. It
wraps SWI-Prolog's MQI (``library(mqi)`` / the ``swiplserver`` client): a
long-lived Prolog process you ``consult`` files into and run goals against,
getting structured (JSON) bindings back -- no stdout parsing, no process per
query.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from .errors import EngineError, PrologError
from .terms import Compound, render_term

__all__ = ["Engine"]

_INSTALL_HINT = (
    "SWI-Prolog (swipl) was not found on PATH. Install it "
    "(macOS: `brew install swi-prolog`; Debian/Ubuntu: `apt install swi-prolog`) "
    "or pass prolog_path=... pointing at the binary."
)


def _normalize(result: Any) -> list[dict]:
    """Map an MQI result to a list of solution bindings.

    ``False`` (no solutions) -> ``[]``; ``True`` (success, no variables) ->
    ``[{}]`` (one solution); a list of binding dicts -> itself.
    """
    if result is False:
        return []
    if result is True:
        return [{}]
    if isinstance(result, list):
        return result
    return [result]


class Engine:
    """A managed MQI session.

    Use as a context manager (``with Engine() as e: ...``) or call
    :meth:`start`/:meth:`stop` yourself. ``query`` lazily starts the session.
    """

    def __init__(self, *, prolog_path: str | None = None, query_timeout: float | None = None) -> None:
        self.prolog_path = prolog_path
        self.query_timeout = query_timeout
        self._mqi = None
        self._thread = None

    @property
    def running(self) -> bool:
        return self._thread is not None

    def start(self) -> "Engine":
        """Launch the MQI process and a query thread (idempotent)."""
        if self._thread is not None:
            return self
        if self.prolog_path is None and shutil.which("swipl") is None:
            raise EngineError(_INSTALL_HINT)
        try:
            from swiplserver import PrologMQI
        except ImportError as exc:  # pragma: no cover - install-time only
            raise EngineError(
                "The 'swiplserver' package is required for the engine. "
                "Install it with `pip install swiplserver`."
            ) from exc
        try:
            self._mqi = PrologMQI(
                prolog_path=self.prolog_path,
                query_timeout_seconds=self.query_timeout,
            )
            self._thread = self._mqi.create_thread()
        except Exception as exc:
            self._mqi = None
            self._thread = None
            raise EngineError(f"failed to launch the SWI-Prolog MQI: {exc}") from exc
        return self

    def stop(self) -> None:
        """Stop the query thread and the MQI process (idempotent)."""
        thread, mqi = self._thread, self._mqi
        self._thread = None
        self._mqi = None
        try:
            if thread is not None:
                thread.stop()
        finally:
            if mqi is not None:
                mqi.stop()

    def __enter__(self) -> "Engine":
        return self.start()

    def __exit__(self, *exc: object) -> bool:
        self.stop()
        return False

    def run(self, goal: Any) -> list[dict]:
        """Run a goal and return its solutions as a list of binding dicts.

        ``goal`` may be a Prolog source string or any term object from
        :mod:`prologkit.terms`. Raises :class:`PrologError` if Prolog throws and
        :class:`EngineError` on timeout.
        """
        if self._thread is None:
            self.start()
        goal_str = goal if isinstance(goal, str) else render_term(goal)
        from swiplserver import PrologError as MQIError, PrologQueryTimeoutError

        try:
            result = self._thread.query(goal_str, self.query_timeout)  # type: ignore[union-attr]
        except PrologQueryTimeoutError as exc:
            raise EngineError(f"query timed out: {goal_str}") from exc
        except MQIError as exc:
            raise PrologError(str(exc), prolog=getattr(exc, "prolog", None)) from exc
        return _normalize(result)

    def consult(self, path: str | Path) -> list[dict]:
        """Load a ``.pl`` file into the session (runs its directives)."""
        absolute = Path(path).resolve().as_posix()
        return self.run(Compound("consult", [absolute]))

    def assertz(self, clause: str) -> list[dict]:
        """Assert a rendered clause (no trailing period) into the database.

        Wrapping in parentheses makes this work uniformly for facts and rules.
        """
        return self.run(f"assertz(({clause}))")
