"""Run a new natural language batch against an offline fact index on a VM."""

import argparse
from pathlib import Path

from evidencedesk import fact_query as query
from evidencedesk import facts
from tools.agent_study import read, sha, string
from tools.store_bench import request_fn

ROOT = Path("benchmarks/facts-1000")
QUESTIONS = "56b7ae9078fe442d8ef2cb50a5d418e95785dd5e5730dab2c11bee9fcd21d3f0"


def batch():
    name = ROOT / "questions.json"
    if sha(name.read_bytes()) != QUESTIONS:
        raise ValueError("frozen questions changed")
    return read(name)


def run(dbfile, output, replay=False):
    output.mkdir(mode=0o700, parents=True, exist_ok=replay)
    qs = batch()
    with facts.connect(dbfile) as db:
        catalog = query.prepare(db, qs)
        request = query.prompt(qs, catalog)
        saved = [read(output / "turn1.json")] if replay else None
        plan, cost = request_fn(output, saved)[0](request)
        data = {"questions_sha256": QUESTIONS, "usage": cost, "plan": plan}
        answers = query.execute(db, qs, catalog, plan)
        data["answers_sha256"] = sha(string(answers).encode())
        data["values"] = {k: [s["value"] for s in a["fields"]] for k, a in answers.items()}
        if replay:
            if read(output / "record.json") != data:
                raise ValueError("replay mismatch")
        else:
            (output / "record.json").write_text(string(data) + "\n")
            (output / "answers.json").write_text(string(answers) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("database", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--replay", action="store_true")
    args = p.parse_args()
    run(args.database, args.out, args.replay)
