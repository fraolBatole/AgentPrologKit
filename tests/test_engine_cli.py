"""Engine (MQI) and CLI integration. Skipped when swipl is unavailable."""

import json
import shutil

import pytest

from prologkit import Compound, KnowledgeBase, Var
from prologkit.cli import main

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


def test_engine_error_when_swipl_missing(monkeypatch):
    import prologkit.engine as engine_mod

    monkeypatch.setattr(engine_mod.shutil, "which", lambda _: None)
    from prologkit.errors import EngineError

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
