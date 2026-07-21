"""Engine (MQI) and CLI integration. Skipped when swipl is unavailable."""

import json
import shutil

import pytest

from agentprologkit import Compound, Engine, KnowledgeBase, PrologError, QueryTimeout, Var
from agentprologkit.cli import main

requires_swipl = pytest.mark.skipif(
    shutil.which("swipl") is None, reason="swipl not installed"
)


@requires_swipl
def test_query_over_authored_facts(tmp_path):
    with KnowledgeBase(tmp_path / "facts.pl") as kb:
        kb.add_fact("color", ["sky", "blue"])
        kb.add_fact("color", ["grass", "green"])
        rows = kb.query("color(X, blue)")
    assert rows == [{"X": "sky"}]


@requires_swipl
def test_rule_and_fact_interplay(tmp_path):
    with KnowledgeBase(tmp_path / "kb.pl") as kb:
        kb.add_fact("calls_sink", ["h_read", "filesystem"])
        kb.add_fact("calls_sink", ["h_ping", "network"])
        kb.add_rule(
            Compound("risky", [Var("H")]),
            Compound("calls_sink", [Var("H"), "filesystem"]),
        )
        rows = kb.query("risky(H)")
    assert rows == [{"H": "h_read"}]


@requires_swipl
def test_load_consults_a_file(tmp_path):
    src = tmp_path / "lib.pl"
    src.write_text("greeting(hello).\ngreeting(world).\n")
    with KnowledgeBase() as kb:
        kb.load(src)
        rows = kb.query("greeting(X)")
    assert {r["X"] for r in rows} == {"hello", "world"}


@requires_swipl
def test_no_solution_returns_empty(tmp_path):
    with KnowledgeBase(tmp_path / "f.pl") as kb:
        kb.add_fact("p", ["a"])
        assert kb.query("p(nope)") == []
        assert kb.query("p(a)") == [{}]  # success, no variables


@requires_swipl
def test_loading_a_broken_file_reports_the_error(tmp_path):
    bad = tmp_path / "broken.pl"
    bad.write_text("good(a).\nbad(oops.\n")
    with KnowledgeBase() as kb:
        with pytest.raises(PrologError) as err:
            kb.load(bad)
    assert "broken.pl" in str(err.value)
    assert err.value.prolog["line"] == 2  # position of the malformed clause


@requires_swipl
def test_prolog_error_carries_structured_term():
    with Engine() as e:
        with pytest.raises(PrologError) as err:
            e.run("no_such_pred(X)")
    assert err.value.prolog["functor"] == "existence_error"
    assert "no_such_pred(X)" in str(err.value)  # the goal is named in the message


@requires_swipl
def test_reopened_kb_sees_prior_facts_and_stays_extensible(tmp_path):
    path = tmp_path / "kb.pl"
    with KnowledgeBase(path) as kb:
        kb.add_fact("color", ["sky", "blue"])
    # A fresh KnowledgeBase over the same file: prior facts are queryable and
    # the loaded predicates can still be extended by new add_fact calls.
    with KnowledgeBase(path) as kb:
        assert kb.query("color(sky, X)") == [{"X": "blue"}]
        kb.add_fact("color", ["grass", "green"])
        assert sorted(r["N"] for r in kb.query("color(N, _C)")) == ["grass", "sky"]


@requires_swipl
def test_facts_added_before_start_are_not_double_loaded(tmp_path):
    kb = KnowledgeBase(tmp_path / "kb.pl")
    kb.add_fact("q", ["a"])  # engine not running yet; appended to the file
    try:
        # start() loads the file; the same clause must not also be asserted.
        assert kb.query("q(X)") == [{"X": "a"}]
    finally:
        kb.stop()


@requires_swipl
def test_runaway_query_raises_query_timeout():
    with Engine(query_timeout=0.5) as e:
        with pytest.raises(QueryTimeout):
            e.run("sleep(2)")


def test_engine_error_when_swipl_missing(monkeypatch):
    import agentprologkit.engine as engine_mod

    monkeypatch.setattr(engine_mod.shutil, "which", lambda _: None)
    from agentprologkit.errors import EngineError

    with pytest.raises(EngineError):
        engine_mod.Engine().start()


# -- CLI ---------------------------------------------------------------------
def _run_cli(capsys, argv):
    code = main(argv)
    out = json.loads(capsys.readouterr().out)
    return code, out


def test_cli_add_fact_atoms(tmp_path, capsys):
    facts = tmp_path / "facts.pl"
    code, out = _run_cli(capsys, ["add-fact", "--file", str(facts), "tool_handler", "h_read"])
    assert code == 0 and out["ok"]
    assert "tool_handler('h_read').\n" in facts.read_text()


def test_cli_add_fact_typed_args(tmp_path, capsys):
    facts = tmp_path / "facts.pl"
    code, out = _run_cli(
        capsys,
        ["add-fact", "--file", str(facts), "scored", "--args-json", '["h", 5]'],
    )
    assert out["ok"]
    assert "scored('h', 5).\n" in facts.read_text()


def test_cli_add_rule(tmp_path, capsys):
    rules = tmp_path / "rules.pl"
    spec = json.dumps({
        "head": {"functor": "risky", "args": [{"var": "H"}]},
        "body": [{"functor": "calls_sink", "args": [{"var": "H"}, "filesystem"]}],
    })
    code, out = _run_cli(capsys, ["add-rule", "--file", str(rules), "--rule-json", spec])
    assert out["ok"]
    assert "risky(H) :-" in rules.read_text()


def test_cli_write(tmp_path, capsys):
    out_pl = tmp_path / "out.pl"
    spec = json.dumps({
        "facts": [{"predicate": "tool_handler", "args": ["h_read"]}],
        "rules": [{"head": {"functor": "h", "args": [{"var": "X"}]},
                   "body": [{"functor": "tool_handler", "args": [{"var": "X"}]}]}],
    })
    code, out = _run_cli(capsys, ["write", "--out", str(out_pl), "--program-json", spec])
    assert out["ok"] and out["clauses"] == 2
    assert "tool_handler('h_read')." in out_pl.read_text()


@requires_swipl
def test_cli_query(tmp_path, capsys):
    facts = tmp_path / "facts.pl"
    facts.write_text("color(sky, blue).\ncolor(grass, green).\n")
    code, out = _run_cli(capsys, ["query", "--load", str(facts), "color(X, blue)"])
    assert code == 0 and out["ok"]
    assert out["solutions"] == [{"X": "sky"}]


@requires_swipl
def test_cli_query_error_uses_snake_case_code(capsys):
    code, out = _run_cli(capsys, ["query", "undefined_pred_xyz(X)"])
    assert code == 1 and not out["ok"]
    assert out["error"]["code"] == "prolog_error"
    assert out["error"]["prolog"]["functor"] == "existence_error"


@requires_swipl
def test_cli_load_reports_broken_file(tmp_path, capsys):
    bad = tmp_path / "broken.pl"
    bad.write_text("bad(oops.\n")
    code, out = _run_cli(capsys, ["load", str(bad)])
    assert code == 1 and not out["ok"]
    assert out["error"]["code"] == "prolog_error"
    assert "broken.pl" in out["error"]["message"]
