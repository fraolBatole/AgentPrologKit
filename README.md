# prologkit

A clean Python (and CLI) interface for **authoring and querying SWI-Prolog** —
designed so any program, including an LLM agent, can drive Prolog without ever
touching its surface syntax.

The motivating problem: agents driving Prolog by shelling out
`swipl -g "add_fact(...)" -g halt` fight two escaping layers at once (shell
quoting *and* Prolog term syntax). prologkit removes that surface entirely.

## Two surfaces

1. **Authoring — no `swipl` needed.** `add_fact` / `add_rule` / `write` render
   terms in Python and append them to a `.pl` file. Because terms are *rendered*
   (never parsed from a hand-written string), malformed Prolog is
   unrepresentable, and a plain `str` is *always* a quoted atom — the only way to
   get a logical variable is the explicit `Var("X")` sentinel.
2. **Engine — `swipl` via MQI.** `load` consults files; `query` runs goals and
   returns structured bindings (`list[dict]`), no stdout parsing. Backed by
   SWI-Prolog's Machine Query Interface (`swiplserver`).

## Install

```bash
pip install prologkit          # plus a SWI-Prolog >= 8.4.2 binary on PATH
```

## Python

```python
from prologkit import KnowledgeBase, Compound, Var

with KnowledgeBase("facts.pl") as kb:
    kb.add_fact("tool_handler", ["h_read"])
    kb.add_fact("input_flows_to_sink", ["h_read", "path", "filesystem"])
    # risky(H) :- input_flows_to_sink(H, _, filesystem).
    kb.add_rule(
        Compound("risky", [Var("H")]),
        Compound("input_flows_to_sink", [Var("H"), Var("_P"), "filesystem"]),
    )
    for row in kb.query("risky(H)"):
        print(row)        # {"H": "h_read"}
```

### Controlled vocabulary (optional)

```python
from prologkit import KnowledgeBase, Schema

schema = Schema().define("tool_handler", 1).define("input_flows_to_sink", 3)
kb = KnowledgeBase("facts.pl", schema=schema)
kb.add_fact("tool_handler", ["a", "b"])   # -> AddResult(ok=False, error={code: arity_mismatch, ...})
```

## CLI

```bash
prologkit add-fact --file facts.pl tool_handler h_read
prologkit add-fact --file facts.pl input_flows_to_sink h_read path filesystem
prologkit query --load rules.pl --load facts.pl 'violation(R, S)'
```

Each command emits one JSON object and is shaped to map 1:1 onto a future MCP
tool.
