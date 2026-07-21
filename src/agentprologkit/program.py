"""A durable Prolog program you build up incrementally.

A :class:`Program` is the authoring surface. It needs no running Prolog engine:
``add_fact`` / ``add_rule`` render a term in Python (via
:mod:`agentprologkit.terms`) and append it to an on-disk ``.pl`` file. That makes
fact authoring a fast, crash-safe file append and -- because terms are rendered,
not parsed from agent-written strings -- malformed Prolog cannot be produced.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

from .errors import SchemaError, TermError
from .schema import Schema
from .terms import Compound, render_clause, render_term

__all__ = ["AddResult", "Program"]


@dataclass
class AddResult:
    """Result of an authoring call.

    ``ok`` is the headline. ``term`` is the rendered clause (without the
    trailing period). ``error`` is a structured dict when ``ok`` is False.
    Truthy iff ``ok``.
    """

    ok: bool
    term: str | None = None
    error: dict | None = None

    def __bool__(self) -> bool:
        return self.ok

    def to_dict(self) -> dict:
        out: dict[str, Any] = {"ok": self.ok}
        if self.term is not None:
            out["term"] = self.term
        if self.error is not None:
            out["error"] = self.error
        return out


class Program:
    """An append-only Prolog document with an in-memory mirror.

    Args:
        path: working ``.pl`` file; each authoring call appends to it. ``None``
            keeps the program purely in memory until :meth:`write` is called.
        schema: optional allowlist; facts are validated before rendering.
        header: optional text written once at the top of the file (directives,
            a base subject, inlined axioms, ...).
    """

    def __init__(
        self,
        path: str | Path | None = None,
        *,
        schema: Schema | None = None,
        header: str | None = None,
    ) -> None:
        self.path = Path(path) if path is not None else None
        self.schema = schema
        self.header = header
        self._clauses: list[str] = []
        self._initialized = False
        self._owned: set[Path] = set()

    @property
    def clauses(self) -> list[str]:
        """All clauses authored so far (rendered, without trailing periods)."""
        return list(self._clauses)

    def add_fact(self, predicate: str, args: Sequence = ()) -> AddResult:
        """Author a ground fact ``predicate(args...)``.

        Validates against the schema (if any), renders the term, appends it,
        and returns an :class:`AddResult`. Schema/term problems are returned as
        structured errors, not raised.
        """
        arglist = list(args)
        if self.schema is not None:
            try:
                self.schema.validate(predicate, arglist)
            except SchemaError as exc:
                return AddResult(False, error=exc.to_dict())
        try:
            term = render_term(Compound(predicate, arglist))
        except TermError as exc:
            return AddResult(False, error={"code": "term_error", "message": str(exc)})
        self._record(term)
        return AddResult(True, term=term)

    def add_rule(self, head: Any, body: Any = None) -> AddResult:
        """Author a clause ``head :- body`` (or a fact when ``body`` is None).

        ``head`` may be a :class:`~agentprologkit.terms.Clause`. ``body`` may be a
        single goal or a sequence of goals (a conjunction).
        """
        try:
            clause = render_clause(head, body)
        except TermError as exc:
            return AddResult(False, error={"code": "term_error", "message": str(exc)})
        self._record(clause)
        return AddResult(True, term=clause)

    def write(self, path: str | Path | None = None) -> Path:
        """Serialize the whole program (header + all clauses) to ``path``.

        Defaults to the program's working ``path``. This is how an in-memory
        program is materialized; file-backed programs are already durable
        (every add appends), so to avoid silently discarding clauses written
        by an earlier run, ``write`` refuses to overwrite a file this Program
        did not itself create.
        """
        target = Path(path) if path is not None else self.path
        if target is None:
            raise ValueError("no path given and the program has no working path")
        resolved = target.resolve()
        if resolved.exists() and resolved not in self._owned:
            raise FileExistsError(
                f"refusing to overwrite {target}: it was not created by this "
                "Program, so writing would discard its existing clauses"
            )
        text = ""
        if self.header:
            text += self.header.rstrip() + "\n\n"
        text += "".join(clause + ".\n" for clause in self._clauses)
        target.write_text(text)
        self._owned.add(resolved)
        return target

    def _record(self, clause: str) -> None:
        self._clauses.append(clause)
        if self.path is not None:
            self._append_to_file(clause)

    def _append_to_file(self, clause: str) -> None:
        self._ensure_initialized()
        with self.path.open("a") as handle:  # type: ignore[union-attr]
            handle.write(clause + ".\n")

    def _ensure_initialized(self) -> None:
        if self._initialized:
            return
        # Write the header exactly once, only when starting a fresh file.
        if self.path is not None and not self.path.exists():
            with self.path.open("w") as handle:
                if self.header:
                    handle.write(self.header.rstrip() + "\n\n")
            self._owned.add(self.path.resolve())
        self._initialized = True
