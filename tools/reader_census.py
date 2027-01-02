"""Repeat two corpus queries with a shared thread or independent planning and interpretation calls."""

import argparse
from pathlib import Path

from tools import agent_census as c
from tools.agent_study import inventory, string
from tools.reader_bench import request_fn, save


def run(output, replay=False, independent=False):
    output.mkdir(mode=0o700, parents=True, exist_ok=replay)
    if independent:
        from tools.agent_study import read
        from tools.store_bench import request_fn as independent_requests

        saved = [read(output / f"turn{i}.json") for i in (1, 2)] if replay else None
        ask, calls = independent_requests(output, saved)
    else:
        ask, calls = request_fn(output, replay)
    prompt = """As a scientific evidence analyst, plan both audits in JSON keyed by case id. No external actions.
For each return {"L":[tests],"R":[tests]}. Each test has {"fields":["field_name",...],"pattern":"pattern_name"}.
A test passes if ANY listed field matches anywhere on that paper. ALL tests on a side must pass.
Do not answer the questions yet. The local program will run both queries.
Fields, fixed case-insensitive patterns, and questions follow.
""" + string([dict(zip(c.SCOPES["compiled"], c.LABELS)), c.PATTERNS, c.CASES])
    plan = ask(prompt)
    if independent:
        plan = plan[0]
    if set(plan) != set(c.CASES):
        raise ValueError("unexpected census query")
    state = [(r["pmcid"], r["group"], c.flags("compiled", r)) for r in inventory()]
    matrices = {case: c.query(state, plan[case], "compiled") for case in c.CASES}
    reply = ask(
        """Answer both previous audits using only these tables, with missing cells zero and groups disjoint.
Return JSON keyed by case id with {"answers":[values in exact field order],"reason":"interpretation in up to 50 words"}.
Use bare numbers including percentages, exact group names, yes/no strings and null if unknown.
Fields and group counts follow.
"""
        + string([c.CASES, c.FIELDS, matrices] if independent else [c.FIELDS, matrices])
    )
    if independent:
        reply = reply[0]
    raw = [(r["pmcid"], r["group"], c.flags("raw", r)) for r in inventory()]
    names = dict(zip(c.SCOPES["compiled"], c.SCOPES["raw"]))
    for (p, g, hits), (p2, g2, other) in zip(raw, state, strict=True):
        if (p, g, hits) != (p2, g2, {(names[f], k) for f, k in other}):
            raise ValueError("raw XML disagrees with compiler")
    scores = {case: c.mark({"fields": c.FIELDS}, c.gold(raw, case), reply[case]) for case in c.CASES}
    save(
        output,
        replay,
        {
            "plans": plan,
            "matrices": matrices,
            "answer": reply,
            "scores": scores,
            "usage": calls,
            "papers": len(raw),
        },
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("out", type=Path)
    p.add_argument("--replay", action="store_true")
    p.add_argument("--independent", action="store_true")
    args = p.parse_args()
    run(args.out, args.replay, args.independent)
