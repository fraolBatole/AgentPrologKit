"""Render Python values into safe SWI-Prolog source text.

This module is the single place that knows Prolog surface syntax. Every part of
the library that emits Prolog -- facts, rules, query goals -- goes through
``render_term`` / ``render_clause`` here, so quoting and escaping are correct by
construction and callers never assemble Prolog strings by hand.

The design rule that kills a whole class of bugs: a Python ``str`` always becomes
a *quoted atom*. The only way to produce an unquoted logical variable is the
explicit :class:`Var` sentinel. That makes "a bare name was silently read as a
variable" -- the classic failure when an agent hand-writes ``add_fact`` calls --
unrepresentable.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Sequence

from .errors import TermError

__all__ = [
    "Var",
    "Atom",
    "Compound",
    "Not",
    "Clause",
    "render_term",
    "render_clause",
    "quote_atom",
    "format_atom",
    "term_from_json",
    "clause_from_json",
]

# A Prolog variable: an uppercase letter or underscore, then word characters.
_VARIABLE_RE = re.compile(r"^[A-Z_][A-Za-z0-9_]*$")
# An atom that needs no quoting: a lowercase letter, then word characters.
_BARE_ATOM_RE = re.compile(r"^[a-z][A-Za-z0-9_]*$")


class Var:
    """A Prolog logical variable, e.g. ``Var("Handler")`` -> ``Handler``.

    The explicit sentinel is the *only* way to emit an unquoted variable; plain
    strings are always quoted atoms.
    """

    __slots__ = ("name",)

    def __init__(self, name: str) -> None:
        if not isinstance(name, str) or not _VARIABLE_RE.match(name):
            raise TermError(
                f"invalid Prolog variable name {name!r} "
                "(must start with an uppercase letter or underscore)"
            )
        self.name = name

    def __repr__(self) -> str:  # pragma: no cover - debug aid
        return f"Var({self.name!r})"

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Var) and other.name == self.name

    def __hash__(self) -> int:
        return hash((Var, self.name))


class Atom:
    """An explicit Prolog atom, bare when the grammar allows, else quoted.

    Use this for symbolic atoms or atoms you want emitted without quotes when
    possible. A plain ``str`` also renders as an atom but is *always* quoted.
    """

    __slots__ = ("name",)

    def __init__(self, name: str) -> None:
        if not isinstance(name, str):
            raise TermError(f"atom name must be a string, got {type(name).__name__}")
        self.name = name

    def __repr__(self) -> str:  # pragma: no cover - debug aid
        return f"Atom({self.name!r})"

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Atom) and other.name == self.name

    def __hash__(self) -> int:
        return hash((Atom, self.name))


@dataclass
class Compound:
    """A compound term ``functor(arg1, ..., argN)``.

    With no arguments it renders as the bare functor atom (Prolog has no
    zero-arity compound; it is just an atom).
    """

    functor: str
    args: Sequence[Any] = field(default_factory=tuple)


@dataclass
class Not:
    """Negation as failure: ``Not(goal)`` renders as ``\\+ goal``."""

    goal: Any


@dataclass
class Clause:
    """A program clause: a fact (``body is None``) or a rule ``head :- body``.

    ``body`` may be a single term or a sequence of goals (a conjunction).
    """

    head: Any
    body: Any = None


def quote_atom(name: str) -> str:
    """Return ``name`` as a single-quoted Prolog atom, escaping as needed."""
    escaped = (
        name.replace("\\", "\\\\")
        .replace("'", "\\'")
        .replace("\n", "\\n")
        .replace("\t", "\\t")
        .replace("\r", "\\r")
    )
    return f"'{escaped}'"


def format_atom(name: str) -> str:
    """Render an atom bare when it is a valid unquoted atom, else quoted."""
    if _BARE_ATOM_RE.match(name):
        return name
    return quote_atom(name)


def render_term(value: Any) -> str:
    """Render a single Python value as Prolog source text.

    Mapping: :class:`Var` -> variable; :class:`Atom` -> bare/quoted atom;
    :class:`Compound` -> ``f(...)``; :class:`Not` -> ``\\+ g``;
    ``bool`` -> ``true``/``false``; ``int``/``float`` -> number; ``str`` ->
    quoted atom; ``list``/``tuple`` -> Prolog list ``[...]``.

    Raises :class:`TermError` for anything else.
    """
    if isinstance(value, Var):
        return value.name
    if isinstance(value, Atom):
        return format_atom(value.name)
    if isinstance(value, Not):
        return f"\\+ {render_term(value.goal)}"
    if isinstance(value, Compound):
        if not value.args:
            return format_atom(value.functor)
        inner = ", ".join(render_term(arg) for arg in value.args)
        return f"{format_atom(value.functor)}({inner})"
    if isinstance(value, Clause):
        return render_clause(value)
    # bool is a subclass of int -- check it first.
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return repr(value)
    if isinstance(value, str):
        return quote_atom(value)
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(render_term(item) for item in value) + "]"
    raise TermError(
        f"cannot render value of type {type(value).__name__}: {value!r} "
        "(use Var/Atom/Compound, or a str/int/float/list)"
    )


def render_clause(head: Any, body: Any = None) -> str:
    """Render a clause as Prolog source (no trailing period).

    ``head`` may be a :class:`Clause`, in which case ``body`` is ignored.
    A ``body`` that is a sequence is rendered as a comma-separated conjunction.
    """
    if isinstance(head, Clause):
        head, body = head.head, head.body
    head_str = render_term(head)
    if body is None:
        return head_str
    if isinstance(body, (list, tuple)):
        body_str = ",\n    ".join(render_term(goal) for goal in body)
    else:
        body_str = render_term(body)
    return f"{head_str} :-\n    {body_str}"


def term_from_json(obj: Any) -> Any:
    """Build a term object from a JSON-friendly spec (used by the CLI).

    Encoding: ``str`` -> quoted atom; ``int``/``float``/``bool`` -> literal;
    ``list`` -> Prolog list; ``{"var": "X"}`` -> :class:`Var`;
    ``{"atom": "foo"}`` -> :class:`Atom`; ``{"functor": f, "args": [...]}`` ->
    :class:`Compound`; ``{"not": spec}`` -> :class:`Not`;
    ``{"list": [...]}`` -> Prolog list.
    """
    if isinstance(obj, dict):
        if "var" in obj:
            return Var(obj["var"])
        if "atom" in obj:
            return Atom(obj["atom"])
        if "functor" in obj:
            return Compound(obj["functor"], [term_from_json(a) for a in obj.get("args", [])])
        if "not" in obj:
            return Not(term_from_json(obj["not"]))
        if "list" in obj:
            return [term_from_json(item) for item in obj["list"]]
        raise TermError(f"unrecognized term spec: {obj!r}")
    if isinstance(obj, bool):
        return obj
    if isinstance(obj, (int, float, str)):
        return obj
    if isinstance(obj, list):
        return [term_from_json(item) for item in obj]
    raise TermError(f"cannot build a term from {type(obj).__name__}: {obj!r}")


def clause_from_json(obj: dict) -> Clause:
    """Build a :class:`Clause` from ``{"head": spec, "body": spec | [spec, ...]}``."""
    if "head" not in obj:
        raise TermError("rule spec requires a 'head'")
    head = term_from_json(obj["head"])
    body = obj.get("body")
    if body is None:
        return Clause(head, None)
    if isinstance(body, list):
        return Clause(head, [term_from_json(goal) for goal in body])
    return Clause(head, term_from_json(body))
