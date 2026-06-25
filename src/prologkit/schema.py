"""Optional fact-schema validation.

A :class:`Schema` is an allowlist of ``predicate/arity`` signatures. When a
:class:`~prologkit.program.Program` or
:class:`~prologkit.knowledge_base.KnowledgeBase` is given a schema, every
``add_fact`` is validated against it and rejected (with a structured error)
before any Prolog is rendered. This moves the kind of checks that an embedded
``add_fact/5`` helper used to do in Prolog into Python, with machine-readable
results.

No schema (the default) means permissive: any predicate of any arity is allowed,
which is what a general Prolog user wants. Supply a schema only when you want a
controlled vocabulary.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Sequence

from .errors import SchemaError

__all__ = ["PredicateSpec", "Schema", "Vocabulary", "UNKNOWN_PREDICATE", "ARITY_MISMATCH"]

# Structured SchemaError codes.
UNKNOWN_PREDICATE = "unknown_predicate"
ARITY_MISMATCH = "arity_mismatch"


@dataclass(frozen=True)
class PredicateSpec:
    """A declared predicate signature."""

    name: str
    arity: int
    description: str = ""


class Schema:
    """An allowlist of predicate signatures, keyed by name and arity.

    A predicate name may be declared at several arities; each is a distinct
    signature, mirroring Prolog's ``name/arity`` identity.
    """

    def __init__(self, specs: Iterable[PredicateSpec] | None = None) -> None:
        self._by_name: dict[str, dict[int, PredicateSpec]] = {}
        for spec in specs or ():
            self.define(spec.name, spec.arity, spec.description)

    def define(self, name: str, arity: int, description: str = "") -> "Schema":
        """Register ``name/arity``. Returns self for chaining."""
        self._by_name.setdefault(name, {})[arity] = PredicateSpec(name, arity, description)
        return self

    def __contains__(self, name: str) -> bool:
        return name in self._by_name

    def arities(self, name: str) -> list[int]:
        """The declared arities for ``name`` (empty if unknown)."""
        return sorted(self._by_name.get(name, {}))

    def specs(self) -> list[PredicateSpec]:
        """All declared signatures, sorted by name then arity."""
        return [
            self._by_name[name][arity]
            for name in sorted(self._by_name)
            for arity in sorted(self._by_name[name])
        ]

    def validate(self, predicate: str, args: Sequence) -> None:
        """Raise :class:`SchemaError` if ``predicate(args...)`` is not allowed."""
        if predicate not in self._by_name:
            raise SchemaError(
                UNKNOWN_PREDICATE,
                f"{predicate!r} is not in the schema",
                predicate=predicate,
            )
        got = len(args)
        allowed = self._by_name[predicate]
        if got not in allowed:
            raise SchemaError(
                ARITY_MISMATCH,
                f"{predicate} expects arity {sorted(allowed)}, got {got}",
                predicate=predicate,
                expected=sorted(allowed),
                got=got,
            )


# A vocabulary is just a schema; the alias reads better in some domains.
Vocabulary = Schema
