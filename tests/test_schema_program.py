"""Schema validation and durable program authoring (no swipl needed)."""

from prologkit import Atom, Compound, Program, Provenance, Schema, Var
from prologkit.schema import ARITY_MISMATCH, UNKNOWN_PREDICATE


def test_schema_accepts_declared_signature():
    schema = Schema().define("tool_handler", 1).define("input_flows_to_sink", 3)
    # Should not raise.
    schema.validate("tool_handler", ["h"])
    schema.validate("input_flows_to_sink", ["h", "p", "filesystem"])


def test_schema_rejects_unknown_predicate():
    schema = Schema().define("tool_handler", 1)
    program = Program(schema=schema)
    result = program.add_fact("mystery", ["x"])
    assert not result.ok
    assert result.error["code"] == UNKNOWN_PREDICATE


def test_schema_rejects_arity_mismatch():
    schema = Schema().define("tool_handler", 1)
    program = Program(schema=schema)
    result = program.add_fact("tool_handler", ["a", "b"])
    assert not result.ok
    assert result.error["code"] == ARITY_MISMATCH
    assert result.error["expected"] == [1]
    assert result.error["got"] == 2


def test_no_schema_is_permissive():
    program = Program()
    assert program.add_fact("anything", ["at", "all"]).ok


def test_add_fact_appends_to_file(tmp_path):
    path = tmp_path / "facts.pl"
    program = Program(path, header="% header line")
    program.add_fact("tool_handler", ["h_read"])
    program.add_fact("input_flows_to_sink", ["h_read", "path", "filesystem"])
    text = path.read_text()
    assert "% header line" in text
    assert "tool_handler('h_read').\n" in text
    assert "input_flows_to_sink('h_read', 'path', 'filesystem').\n" in text


def test_header_written_only_once(tmp_path):
    path = tmp_path / "facts.pl"
    Program(path, header="% once").add_fact("a", ["x"])
    # A second Program over the same existing file must not re-add the header.
    Program(path, header="% once").add_fact("b", ["y"])
    assert path.read_text().count("% once") == 1


def test_add_rule_renders_clause(tmp_path):
    path = tmp_path / "rules.pl"
    program = Program(path)
    result = program.add_rule(
        Compound("risky", [Var("H")]),
        Compound("calls_sink", [Var("H"), "filesystem"]),
    )
    assert result.ok
    assert "risky(H) :-\n    calls_sink(H, 'filesystem').\n" in path.read_text()


def test_write_materializes_in_memory_program(tmp_path):
    program = Program(header="% gen")
    program.add_fact("a", ["x"])
    program.add_rule(Compound("b", [Var("X")]), Compound("a", [Var("X")]))
    out = program.write(tmp_path / "out.pl")
    text = out.read_text()
    assert text.startswith("% gen\n\n")
    assert "a('x').\n" in text
    assert "b(X) :-\n    a(X).\n" in text


def test_provenance_companion_written_atomically(tmp_path):
    path = tmp_path / "facts.pl"
    # Wrap the predicate name in Atom so it renders bare (a plain str would be a
    # quoted atom) -- mirrors SpecTrace's evidence/5 row where Pred is a bare atom.
    prov = Provenance(
        predicate="evidence",
        builder=lambda pred, args, meta: [args[0], Atom(pred), meta["file"], meta["line"]],
    )
    program = Program(path, provenance=prov)
    result = program.add_fact("tool_handler", ["h_read"], meta={"file": "s.py", "line": 42})
    assert result.ok
    assert len(result.clauses) == 2
    text = path.read_text()
    assert "tool_handler('h_read').\n" in text
    assert "evidence('h_read', tool_handler, 's.py', 42).\n" in text


def test_provenance_skipped_without_meta(tmp_path):
    path = tmp_path / "facts.pl"
    prov = Provenance(predicate="evidence", builder=lambda p, a, m: [a[0]])
    program = Program(path, provenance=prov)
    result = program.add_fact("tool_handler", ["h_read"])  # no meta
    assert len(result.clauses) == 1
    assert "evidence" not in path.read_text()
