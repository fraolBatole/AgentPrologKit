"""The high-level facade: author Prolog and query it in one object.

A :class:`KnowledgeBase` ties the durable authoring surface
(:class:`~agentprologkit.program.Program`) to a live engine
(:class:`~agentprologkit.engine.Engine`). You ``load`` static logic files (rules,
reasoning), ``add_fact`` / ``add_rule`` your own observations, then ``query``.

Opening a knowledge base on an existing ``.pl`` file loads that file, so facts
written by an earlier run are queryable immediately. The working file and all
authored terms live in the engine as *dynamic* clauses (via ``assertz``), which
is what lets an agent keep adding to predicates it loaded from disk -- a
consulted (static) predicate would reject later asserts.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Sequence

from .engine import Engine
from .program import AddResult, Program
from .schema import Schema

__all__ = ["KnowledgeBase"]


class KnowledgeBase:
    """Author and query a Prolog knowledge base.

    Args:
        path: working ``.pl`` file for authored facts/rules (``None`` = in
            memory until :meth:`save`). If the file already exists, its
            contents are loaded when the engine starts.
        schema: optional controlled vocabulary for ``add_fact``.
        header: optional header text for the working file.
        prolog_path / query_timeout: forwarded to the engine (queries time out
            after 10 seconds by default; pass ``None`` for no limit).
        autoload: when True (default), authored terms are asserted into a
            running engine immediately so queries see them.
    """

    def __init__(
        self,
        path: str | Path | None = None,
        *,
        schema: Schema | None = None,
        header: str | None = None,
        prolog_path: str | None = None,
        query_timeout: float | None = 10.0,
        autoload: bool = True,
    ) -> None:
        self.program = Program(path, schema=schema, header=header)
        self.engine = Engine(prolog_path=prolog_path, query_timeout=query_timeout)
        self.autoload = autoload
        self._sources: list[Path] = []
        self._consulted = 0
        self._asserted = 0
        self._file_loaded = False

    # -- authoring -----------------------------------------------------------
    def add_fact(self, predicate: str, args: Sequence = ()) -> AddResult:
        """Author a fact; mirror it into a running engine when autoload is on."""
        result = self.program.add_fact(predicate, args)
        if result.ok and self.autoload and self.engine.running:
            self._sync()
        return result

    def add_rule(self, head: Any, body: Any = None) -> AddResult:
        """Author a rule; mirror it into a running engine when autoload is on."""
        result = self.program.add_rule(head, body)
        if result.ok and self.autoload and self.engine.running:
            self._sync()
        return result

    def load(self, path: str | Path) -> "KnowledgeBase":
        """Register a static ``.pl`` source; consult it now if the engine runs."""
        self._sources.append(Path(path))
        if self.engine.running:
            self._sync()
        return self

    def save(self, path: str | Path | None = None) -> Path:
        """Serialize the authored program to disk (see :meth:`Program.write`)."""
        return self.program.write(path)

    # -- querying ------------------------------------------------------------
    def start(self) -> "KnowledgeBase":
        """Start the engine and load all pending sources/clauses."""
        self.engine.start()
        self._sync()
        return self

    def query(self, goal: Any) -> list[dict]:
        """Run ``goal`` against the current knowledge base, returning bindings."""
        if not self.engine.running:
            self.start()
        else:
            self._sync()
        return self.engine.run(goal)

    def stop(self) -> None:
        self.engine.stop()
        self._consulted = 0
        self._asserted = 0
        self._file_loaded = False

    def __enter__(self) -> "KnowledgeBase":
        return self.start()

    def __exit__(self, *exc: object) -> bool:
        self.stop()
        return False

    # -- internals -----------------------------------------------------------
    def _sync(self) -> None:
        """Reconcile the live engine with sources loaded and clauses authored."""
        if not self._file_loaded:
            path = self.program.path
            if path is not None and path.exists():
                # Load the working file dynamically so its predicates stay
                # assertable. Clauses authored this session are already in the
                # file, so mark them asserted to avoid loading them twice.
                self.engine.consult(path, dynamic=True)
                self._asserted = len(self.program.clauses)
            self._file_loaded = True
        for source in self._sources[self._consulted:]:
            self.engine.consult(source)
        self._consulted = len(self._sources)
        clauses = self.program.clauses
        for clause in clauses[self._asserted:]:
            self.engine.assertz(clause)
        self._asserted = len(clauses)
