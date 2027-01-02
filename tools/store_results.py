"""Audit the recorded independent requests, scores, caveats and optional source replay offline."""

import argparse
import csv
import json
from collections import Counter
from pathlib import Path

from evidencedesk import compiler, reading
from tools import reader_results as prior
from tools.agent_census import CASES, FIELDS
from tools.agent_study import ROOT, mark, read, sha, string
from tools.reader_bench import questions
from tools.store_bench import replay

HERE = Path("benchmarks/store-1000")
RUNS = ("cold", "repeat", "measured", "confirmed")
# These are source checks for the two previously identified conflicts. Never sent to a reader.
CONFLICTS = {
    "Q02": ("PMC11754242", {"173": ["0.928"], "1313": ["0.864"]}),
    "Q06": (
        "PMC11639462",
        {
            "136": ["94.6", "89.4", "94.8", "70.4"],
            "1457": ["94.6", "89.4", "94.8", "70.4"],
            "3301": ["94.7", "89.9", "94.9", "70.5"],
        },
    ),
}


def independent(calls):
    if not calls or len({c["thread_digest"] for c in calls}) != len(calls):
        raise ValueError("a fresh thread is required for each call")
    result = Counter()
    for c in calls:
        result.update(prior.check_usage([c]))
    return dict(result)


def check_evidence(record, folder):
    for q, (sid, nodes) in CONFLICTS.items():
        seen = {ref.rsplit(".", 1)[-1] for step in record["sources_by_turn"][q] for ref in step.get(sid, [])}
        if not set(nodes) <= seen:
            raise ValueError("conflict evidence missing")
        if folder:
            doc = compiler.load(folder / (sid + ".xml.edc"))
            blocks = {b.ref.rsplit(".", 1)[-1]: b.text for b in reading.blocks(doc)}
            for n, values in nodes.items():
                if not all(v in blocks[n] for v in values):
                    raise ValueError("reference value missing from source")
        notes = record["answers"][q]["caveats"]
        required = [sid, *nodes, *[v for group in nodes.values() for v in group]]
        if not any(all(v in text for v in required) for text in notes):
            raise ValueError("expected paired values and source nodes in caveats")
    for k, a in record["answers"].items():
        replies = [t["reply"][k] for t in record["history"] if k in t["reply"]]
        notes = list(dict.fromkeys(note for item in replies for note in item["caveats"]))
        reasons = [e["reason"] for e in a["earlier_reasons"]] + [a["reason"]]
        if a["caveats"] != notes or reasons != [item["reason"] for item in replies]:
            raise ValueError("lost a qualification or explanation")
    if record["warm"] != {
        "cached": list(record["answers"]),
        "requests": 0,
        "answer_sha256": sha(string(record["answers"]).encode()),
    }:
        raise ValueError("warm result mismatch")


def census():
    d = read(HERE / "counts.json")
    old = [json.loads(line) for line in (ROOT / "census.jsonl").read_text().splitlines()]
    if d["papers"] != 1000 or set(d["answer"]) != set(CASES):
        raise ValueError("census missing a case or paper")
    stats = Counter()
    for k in CASES:
        ref = next(r for r in old if r["case"] == k and r["arm"] == "raw")
        grade = mark({"fields": FIELDS}, [x["expected"] for x in ref["checks"]], d["answer"][k])
        if ref["matrix"] != d["matrices"][k] or d["scores"][k] != grade:
            raise ValueError("changed census table or score")
        stats.update(x["status"] for x in grade)
    return {
        **independent(d["usage"]),
        "correct": stats["correct"],
        "wrong": stats["wrong"],
        "unanswered": stats["abstain"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiled", type=Path, help="also replay the main study with original archives")
    parser.add_argument(
        "--keep-store", type=Path, help="save a new private SQLite copy from the measured replay"
    )
    args = parser.parse_args()
    if args.keep_store and not args.compiled:
        parser.error("--keep-store needs --compiled")
    if sha((ROOT / "key.json").read_bytes()) != prior.KEY_HASH:
        raise ValueError("reference key changed")
    if (
        sha((HERE / "caveats.json").read_bytes())
        != "ac3e82418fd3cc03a266133fa507c6823d1ca694c7e130d23fe34d85782ba594"
    ):
        raise ValueError("caveat checklist changed")
    tasks = {q["id"]: q for q in questions()}
    key = read(ROOT / "key.json")
    baseline = read(prior.HERE / "summary.json")
    totals = {}
    audit = {}
    for name in RUNS:
        d = read(HERE / (name + ".json"))
        if args.compiled:
            replay(d, args.compiled, keep=args.keep_store if name == "measured" else None)
        summary, grades, when = prior.verify(d, key, tasks, usage_check=independent)
        check_evidence(d, args.compiled)
        summary["caveats"] = sum(len(a["caveats"]) for a in d["answers"].values())
        summary["warmQuestions"] = len(d["warm"]["cached"])
        summary["warmCalls"] = d["warm"]["requests"]
        totals[name] = summary
        for k, rows in grades.items():
            for i, check in enumerate(rows):
                audit.setdefault((k, i), [k, i + 1, check["field"], check["expected"]]).extend(
                    [check["actual"], when[k][i], check["status"]]
                )
    totals["counts"] = census()
    for name, r in totals.items():
        base = baseline["counts" if name == "counts" else "first"]["totalTokens"]
        r["savedTokens"] = base - r["totalTokens"]
        r["savedPercent"] = round(100 * r["savedTokens"] / base, 2)
        print(
            name,
            r["correct"],
            "correct",
            r["wrong"],
            "wrong",
            r["unanswered"],
            "unanswered",
            r["totalTokens"],
            "tokens",
        )
    with (HERE / "audit.csv").open("w", encoding="utf-8", newline="") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(
            ["question", "index", "field", "key"]
            + [n + "_" + k for n in RUNS for k in ("value", "turn", "status")]
        )
        writer.writerows(audit.values())
    (HERE / "summary.json").write_text(json.dumps(totals, indent=2) + "\n")


if __name__ == "__main__":
    main()
