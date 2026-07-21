"""Term rendering: the linchpin. If this is correct, malformed Prolog is impossible."""

import pytest

from agentprologkit import Atom, Clause, Compound, Not, Var, render_clause, render_term
from agentprologkit.errors import TermError
from agentprologkit.terms import clause_from_json, format_atom, quote_atom, term_from_json


def test_str_is_always_a_quoted_atom():
    assert render_term("h_read_file") == "'h_read_file'"
    assert render_term("Uppercase") == "'Uppercase'"


def test_var_is_the_only_unquoted_name():
    assert render_term(Var("Handler")) == "Handler"
    assert render_term(Var("_")) == "_"


def test_invalid_variable_name_rejected():
    with pytest.raises(TermError):
        Var("lowercase")
    with pytest.raises(TermError):
        Var("1bad")


def test_numbers_and_bools():
    assert render_term(42) == "42"
    assert render_term(3.5) == "3.5"
    assert render_term(True) == "true"
    assert render_term(False) == "false"


def test_lists_and_nesting():
    assert render_term(["a", 1, Var("X")]) == "['a', 1, X]"
    assert render_term(Compound("f", [["a", "b"], 2])) == "f(['a', 'b'], 2)"


def test_adversarial_quoting_round_trips_to_prolog():
    # Single quotes and backslashes must be escaped so the atom is well-formed.
    assert quote_atom("o'brien") == "'o\\'brien'"
    assert quote_atom("a\\b") == "'a\\\\b'"
    assert quote_atom("line\nbreak") == "'line\\nbreak'"


def test_format_atom_bare_vs_quoted():
    assert format_atom("filesystem") == "filesystem"
    assert format_atom("needs-quote") == "'needs-quote'"
    assert format_atom("") == "''"


def test_compound_with_no_args_is_an_atom():
    assert render_term(Compound("done")) == "done"


def test_negation():
    assert render_term(Not(Compound("validates", [Var("H")]))) == "\\+ validates(H)"


def test_render_clause_fact_and_rule():
    fact = render_clause(Compound("tool_handler", ["h_read"]))
    assert fact == "tool_handler('h_read')"

    rule = render_clause(
        Compound("risky", [Var("H")]),
        [Compound("calls_sink", [Var("H"), "filesystem"]), Not(Compound("validates", [Var("H")]))],
    )
    assert rule == "risky(H) :-\n    calls_sink(H, 'filesystem'),\n    \\+ validates(H)"


def test_render_clause_accepts_clause_object():
    clause = Clause(Compound("a", [Var("X")]), Compound("b", [Var("X")]))
    assert render_clause(clause) == "a(X) :-\n    b(X)"


def test_unrenderable_value_raises():
    with pytest.raises(TermError):
        render_term({"not": "a term"})  # bare dict is not a term


def test_term_from_json_round_forms():
    assert render_term(term_from_json("atom")) == "'atom'"
    assert render_term(term_from_json(7)) == "7"
    assert render_term(term_from_json({"var": "X"})) == "X"
    assert render_term(term_from_json({"atom": "ok"})) == "ok"
    assert render_term(term_from_json({"functor": "f", "args": [{"var": "X"}, "a"]})) == "f(X, 'a')"
    assert render_term(term_from_json({"not": {"functor": "p", "args": [{"var": "X"}]}})) == "\\+ p(X)"
    assert render_term(term_from_json({"list": [1, 2]})) == "[1, 2]"


def test_clause_from_json():
    clause = clause_from_json(
        {"head": {"functor": "h", "args": [{"var": "X"}]},
         "body": [{"functor": "b", "args": [{"var": "X"}]}]}
    )
    assert render_clause(clause) == "h(X) :-\n    b(X)"
