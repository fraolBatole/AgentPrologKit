"""A persistent SWI-Prolog session over the Machine Query Interface (MQI).

The engine is the only part of the library that needs ``swipl`` at runtime. It
wraps SWI-Prolog's MQI (``library(mqi)`` / the ``swiplserver`` client): a
long-lived Prolog process you ``consult`` files into and run goals against,
getting structured (JSON) bindings back -- no stdout parsing, no process per
query.
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Any

from .errors import EngineError, PrologError, QueryTimeout
from .terms import Compound, quote_atom, render_term

__all__ = ["Engine"]

_INSTALL_HINT = (
    "SWI-Prolog (swipl) was not found on PATH. Install it "
    "(macOS: `brew install swi-prolog`; Debian/Ubuntu: `apt install swi-prolog`) "
    "or pass prolog_path=... pointing at the binary."
)

# Helper predicates asserted once per session (namespaced apk_*). They read a
# file term by term, so a malformed clause surfaces as a catchable exception
# with a file position -- plain consult/1 only prints it to stderr and then
# reports success, which an agent would read as "the file loaded fine".
_HELPER_CLAUSES = (
    "apk_load(File, Mode) :- "
    "setup_call_cleanup(open(File, read, S), apk_load_stream(S, Mode), close(S))",
    "apk_load_stream(S, Mode) :- "
    "read_term(S, T, []), "
    "(T == end_of_file -> true ; apk_term(T, Mode), apk_load_stream(S, Mode))",
    "apk_term(_, check) :- !",
    "apk_term((:- G), load) :- !, call(G)",
    "apk_term(T, load) :- assertz(T)",
    # Status is `ok` or the whole exception rendered as a string; the error
    # term itself stays inside this predicate so MQI never has to serialize it.
    "apk_status(File, Mode, Status) :- "
    "catch((apk_load(File, Mode), Status = ok), E, term_string(E, Status))",
)

# Position inside e.g. "error(syntax_error(...),file('kb.pl',2,13,26))".
_POSITION_RE = re.compile(r"file\(.*?,(\d+),(\d+),\d+\)")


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
    Queries time out after ``query_timeout`` seconds (default 10; pass ``None``
    for no limit) so a nonterminating goal fails fast instead of hanging.
    """

    def __init__(self, *, prolog_path: str | None = None, query_timeout: float | None = 10.0) -> None:
        self.prolog_path = prolog_path
        self.query_timeout = query_timeout
        self._mqi = None
        self._thread = None
        self._helpers_loaded = False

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
        self._helpers_loaded = False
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
        :mod:`agentprologkit.terms`. Raises :class:`PrologError` if Prolog
        throws and :class:`QueryTimeout` on timeout.
        """
        if self._thread is None:
            self.start()
        goal_str = goal if isinstance(goal, str) else render_term(goal)
        from swiplserver import PrologError as MQIError, PrologQueryTimeoutError

        try:
            result = self._thread.query(goal_str, self.query_timeout)  # type: ignore[union-attr]
        except PrologQueryTimeoutError as exc:
            raise QueryTimeout(
                f"query timed out after {self.query_timeout}s: {goal_str}"
            ) from exc
        except MQIError as exc:
            try:
                detail = exc.json()
            except Exception:
                detail = None
            raise PrologError(f"{exc} (goal: {goal_str})", prolog=detail) from exc
        return _normalize(result)

    def consult(self, path: str | Path, *, dynamic: bool = False) -> list[dict]:
        """Load a ``.pl`` file, surfacing malformed clauses as errors.

        The file is first read term by term, so a syntax error raises a
        :class:`PrologError` naming the file, line, and column -- plain
        ``consult/1`` prints the error to stderr and still reports success.

        With ``dynamic=True`` the clauses are loaded via ``assertz`` (directives
        are still executed), so the predicates can be extended by later asserts;
        the default consults the file normally, which makes its predicates
        static.
        """
        if self._thread is None:
            self.start()
        self._ensure_helpers()
        absolute = Path(path).resolve().as_posix()
        mode = "load" if dynamic else "check"
        rows = self.run(f"apk_status({quote_atom(absolute)}, {mode}, Status)")
        status = rows[0]["Status"] if rows else "ok"
        if status != "ok":
            detail: dict[str, Any] = {"file": absolute, "error": status}
            position = _POSITION_RE.search(status)
            if position:
                detail["line"] = int(position.group(1))
                detail["column"] = int(position.group(2))
            raise PrologError(f"cannot load {absolute}: {status}", prolog=detail)
        if dynamic:
            return [{}]
        return self.run(Compound("consult", [absolute]))

    def assertz(self, clause: str) -> list[dict]:
        """Assert a rendered clause (no trailing period) into the database.

        Wrapping in parentheses makes this work uniformly for facts and rules.
        """
        return self.run(f"assertz(({clause}))")

    def _ensure_helpers(self) -> None:
        if self._helpers_loaded:
            return
        for clause in _HELPER_CLAUSES:
            self.assertz(clause)
        self._helpers_loaded = True
