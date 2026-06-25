"""prologkit -- a clean Python (and CLI) interface for authoring and querying
SWI-Prolog, designed so any program (or an LLM agent) can drive Prolog without
touching its surface syntax.

Two surfaces:
  * authoring (no swipl needed): build a durable ``.pl`` via ``add_fact`` /
    ``add_rule`` / ``write`` -- terms are rendered in Python, so malformed
    Prolog is unrepresentable.
  * engine (swipl via MQI): ``load`` files and ``query`` goals, getting
    structured bindings back.
"""

from __future__ import annotations

from .engine import Engine
from .errors import (
    EngineError,
    PrologError,
    PrologKitError,
    SchemaError,
    TermError,
)
from .knowledge_base import KnowledgeBase
from .program import AddResult, Program, Provenance
from .schema import PredicateSpec, Schema, Vocabulary
from .terms import (
    Atom,
    Clause,
    Compound,
    Not,
    Var,
    render_clause,
    render_term,
)

__version__ = "0.1.0"

__all__ = [
    "__version__",
    # facade
    "KnowledgeBase",
    "Program",
    "Engine",
    "AddResult",
    "Provenance",
    # schema
    "Schema",
    "Vocabulary",
    "PredicateSpec",
    # terms
    "Var",
    "Atom",
    "Compound",
    "Not",
    "Clause",
    "render_term",
    "render_clause",
    # errors
    "PrologKitError",
    "TermError",
    "SchemaError",
    "EngineError",
    "PrologError",
]
