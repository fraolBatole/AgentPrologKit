"""A durable Prolog program you build up incrementally.

A :class:`Program` is the authoring surface. It needs no running Prolog engine:
``add_fact`` / ``add_rule`` render a term in Python (via
:mod:`prologkit.terms`) and append it to an on-disk ``.pl`` file. That makes
fact authoring a fast, crash-safe file append and -- because terms are rendered,
not parsed from agent-written strings -- malformed Prolog cannot be produced.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Sequence

from .errors import SchemaError, TermError
from .schema import Schema
from .terms import Compound, render_clause, render_term

__all__ = ["AddResult", "Provenance", "Program"]


@dataclass
class AddResult:
    """Result of an authoring call.

    ``ok`` is the headline. ``term`` is the rendered primary clause (without the
    trailing period); ``clauses`` is every clause appended (the term plus any
    provenance companion). ``error`` is a structured dict when ``ok`` is False.
    Truthy iff ``ok``.
    """

    ok: bool
    term: str | None = None
    clauses: list[str] = field(default_factory=list)
    error: dict | None = None

    def __bool__(self) -> bool:
        return self.ok

    def to_dict(self) -> dict:
        out: dict[str, Any] = {"ok": self.ok}
        if self.term is not None:
            out["term"] = self.term
        if self.clauses:
            out["clauses"] = self.clauses
        if self.error is not None:
            out["error"] = self.error
        return out


@dataclass
class Provenance:
    """Configures an automatic companion fact for every ``add_fact`` call.

    ``builder`` maps ``(fact_predicate, fact_args, meta)`` to the argument list
    of a companion fact named ``predicate``. The companion is appended in the
    same write as the fact, so the two never desync. Only triggered when a fact
    is added with a ``meta`` mapping.
    """

    predicate: str
    builder: Callable[[str, list, dict], Sequence]


class Program:
    """An append-only Prolog document with an in-memory mirror.

    Args:
        path: working ``.pl`` file; each authoring call appends to it. ``None``
            keeps the program purely in memory until :meth:`write` is called.
        schema: optional allowlist; facts are validated before rendering.
        provenance: optional companion-fact configuration.
        header: optional text written once at the top of the file (directives,
            a base subject, inlined axioms, ...).
    """

    def __init__(
        self,
        path: str | Path | None = None,
        *,
        schema: Schema | None = None,
        provenance: Provenance | None = None,
        header: str | None = None,
    ) -> None:
        self.path = Path(path) if path is not None else None
        self.schema = schema
        self.provenance = provenance
        self.header = header
        self._clauses: list[str] = []
        self._initialized = False

    @property
    def clauses(self) -> list[str]:
        """All clauses authored so far (rendered, without trailing periods)."""
        return list(self._clauses)

    def add_fact(self, predicate: str, args: Sequence = (), *, meta: dict | None = None) -> AddResult:
        """Author a ground fact ``predicate(args...)``.

        Validates against the schema (if any), renders the term, appends it (and
        a provenance companion when ``meta`` is given), and returns an
        :class:`AddResult`. Schema/term problems are returned as structured
        errors, not raised.
        """
        arglist = list(args)
        if self.schema is not None:
            try:
                self.schema.validate(predicate, arglist)
            except SchemaError as exc:
                return AddResult(False, error=exc.to_dict())
        try:
            term = render_term(Compound(predicate, arglist))
            new = [term]
            if self.provenance is not None and meta is not None:
                companion_args = list(self.provenance.builder(predicate, arglist, meta))
                new.append(render_term(Compound(self.provenance.predicate, companion_args)))
        except TermError as exc:
            return AddResult(False, error={"code": "term_error", "message": str(exc)})
        self._record(new)
        return AddResult(True, term=term, clauses=new)

    def add_rule(self, head: Any, body: Any = None) -> AddResult:
        """Author a clause ``head :- body`` (or a fact when ``body`` is None).

        ``head`` may be a :class:`~prologkit.terms.Clause`. ``body`` may be a
        single goal or a sequence of goals (a conjunction).
        """
        try:
            clause = render_clause(head, body)
        except TermError as exc:
            return AddResult(False, error={"code": "term_error", "message": str(exc)})
        self._record([clause])
        return AddResult(True, term=clause, clauses=[clause])

    def write(self, path: str | Path | None = None) -> Path:
        """Serialize the whole program (header + all clauses) to ``path``.

        Defaults to the program's working ``path``. Useful to materialize an
        in-memory program or snapshot to a new file.
        """
        target = Path(path) if path is not None else self.path
        if target is None:
            raise ValueError("no path given and the program has no working path")
        text = ""
        if self.header:
            text += self.header.rstrip() + "\n\n"
        text += "".join(clause + ".\n" for clause in self._clauses)
        target.write_text(text)
        return target

    def _record(self, clauses: list[str]) -> None:
        self._clauses.extend(clauses)
        if self.path is not None:
            self._append_to_file(clauses)

    def _append_to_file(self, clauses: list[str]) -> None:
        self._ensure_initialized()
        with self.path.open("a") as handle:  # type: ignore[union-attr]
            for clause in clauses:
                handle.write(clause + ".\n")

    def _ensure_initialized(self) -> None:
        if self._initialized:
            return
        # Write the header exactly once, only when starting a fresh file.
        if self.path is not None and not self.path.exists():
            with self.path.open("w") as handle:
                if self.header:
                    handle.write(self.header.rstrip() + "\n\n")
        self._initialized = True
