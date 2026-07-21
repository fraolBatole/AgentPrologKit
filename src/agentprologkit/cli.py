"""Thin command-line surface over the agentprologkit API.

Each subcommand is a discrete, JSON-in/JSON-out operation, shaped so it can later
be lifted 1:1 into an MCP tool. Every command prints a single JSON object to
stdout and exits non-zero on failure. Failures carry a stable snake_case
``error.code`` (``prolog_error``, ``timeout``, ``engine_unavailable``,
``bad_args_json``, ...) an agent can branch on.

    agentprologkit add-fact --file F PRED [ARG ...] [--args-json JSON]
    agentprologkit add-rule --file F --rule-json JSON
    agentprologkit write    --out F --program-json JSON
    agentprologkit load     PATH ...                 (consult; report ok/errors)
    agentprologkit query    [--load F ...] GOAL [--timeout S]
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from .errors import EngineError, PrologError, QueryTimeout, TermError
from .knowledge_base import KnowledgeBase
from .program import Program
from .terms import clause_from_json, term_from_json


def _emit(obj: dict) -> int:
    """Print one JSON object; exit code 0 iff it reports ok."""
    print(json.dumps(obj))
    return 0 if obj.get("ok", False) else 1


def _error(exc: Exception) -> dict:
    """Map an engine/Prolog exception to a stable snake_case error object."""
    if isinstance(exc, QueryTimeout):
        code = "timeout"
    elif isinstance(exc, PrologError):
        code = "prolog_error"
    else:
        code = "engine_unavailable"
    error: dict[str, Any] = {"code": code, "message": str(exc)}
    prolog = getattr(exc, "prolog", None)
    if prolog is not None:
        error["prolog"] = prolog
    return error


def _cmd_add_fact(args: argparse.Namespace) -> int:
    program = Program(args.file)
    if args.args_json is not None:
        try:
            arglist = [term_from_json(item) for item in json.loads(args.args_json)]
        except (json.JSONDecodeError, TermError) as exc:
            return _emit({"ok": False, "error": {"code": "bad_args_json", "message": str(exc)}})
    else:
        # Bare positional args are atoms (the common, safe case).
        arglist = list(args.args)
    result = program.add_fact(args.predicate, arglist)
    return _emit(result.to_dict())


def _cmd_add_rule(args: argparse.Namespace) -> int:
    program = Program(args.file)
    try:
        clause = clause_from_json(json.loads(args.rule_json))
    except (json.JSONDecodeError, TermError) as exc:
        return _emit({"ok": False, "error": {"code": "bad_rule_json", "message": str(exc)}})
    result = program.add_rule(clause)
    return _emit(result.to_dict())


def _cmd_write(args: argparse.Namespace) -> int:
    program = Program()
    try:
        spec = json.loads(args.program_json)
        for fact in spec.get("facts", []):
            arglist = [term_from_json(a) for a in fact.get("args", [])]
            r = program.add_fact(fact["predicate"], arglist)
            if not r.ok:
                return _emit({"ok": False, "error": r.error})
        for rule in spec.get("rules", []):
            r = program.add_rule(clause_from_json(rule))
            if not r.ok:
                return _emit({"ok": False, "error": r.error})
    except (json.JSONDecodeError, TermError, KeyError) as exc:
        return _emit({"ok": False, "error": {"code": "bad_program_json", "message": str(exc)}})
    try:
        path = program.write(args.out)
    except FileExistsError as exc:
        return _emit({"ok": False, "error": {"code": "file_exists", "message": str(exc)}})
    return _emit({"ok": True, "path": str(path), "clauses": len(program.clauses)})


def _cmd_load(args: argparse.Namespace) -> int:
    try:
        with KnowledgeBase() as kb:
            for path in args.paths:
                kb.load(path)
    except (EngineError, PrologError) as exc:
        return _emit({"ok": False, "error": _error(exc)})
    return _emit({"ok": True, "loaded": list(args.paths)})


def _cmd_query(args: argparse.Namespace) -> int:
    timeout = args.timeout if args.timeout > 0 else None
    try:
        with KnowledgeBase(query_timeout=timeout) as kb:
            for path in args.load:
                kb.load(path)
            rows = kb.query(args.goal)
    except (EngineError, PrologError) as exc:
        return _emit({"ok": False, "error": _error(exc)})
    return _emit({"ok": True, "count": len(rows), "solutions": rows})


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="agentprologkit", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("add-fact", help="append a ground fact to a .pl file")
    p.add_argument("--file", required=True, help="working .pl file (appended to)")
    p.add_argument("predicate", help="predicate name")
    p.add_argument("args", nargs="*", help="positional args, treated as atoms")
    p.add_argument("--args-json", help="JSON array of typed args (overrides positional)")
    p.set_defaults(func=_cmd_add_fact)

    p = sub.add_parser("add-rule", help="append a rule to a .pl file")
    p.add_argument("--file", required=True, help="working .pl file (appended to)")
    p.add_argument("--rule-json", required=True, help='{"head": ..., "body": [...]}')
    p.set_defaults(func=_cmd_add_rule)

    p = sub.add_parser("write", help="write a fresh .pl file from a program spec")
    p.add_argument("--out", required=True, help="output .pl file")
    p.add_argument("--program-json", required=True, help='{"facts": [...], "rules": [...]}')
    p.set_defaults(func=_cmd_write)

    p = sub.add_parser("load", help="consult .pl files to validate they load")
    p.add_argument("paths", nargs="+", help=".pl files to consult")
    p.set_defaults(func=_cmd_load)

    p = sub.add_parser("query", help="consult files and run a goal")
    p.add_argument("goal", help="Prolog goal to run")
    p.add_argument("--load", action="append", default=[], help=".pl file to consult (repeatable)")
    p.add_argument(
        "--timeout", type=float, default=10.0,
        help="query timeout in seconds (default 10; 0 or less disables)",
    )
    p.set_defaults(func=_cmd_query)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
