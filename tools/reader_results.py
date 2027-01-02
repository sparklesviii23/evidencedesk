"""Recompute the persistent-reader audit from the saved model records. Never calls a model."""

import argparse
import csv
import json
from collections import Counter
from pathlib import Path

from evidencedesk.reader_session import usage_delta
from evidencedesk.reading import BatchReader
from tools.agent_census import CASES, FIELDS
from tools.agent_study import MANIFEST, ROOT, mark, read, sha
from tools.reader_bench import QUESTIONS_HASH, documents, questions

HERE = Path("benchmarks/persistent-1000")
KEY_HASH = "637f06133e7cc6e9636d8554dc8d8f705df773ed6c32352e25c1ce6ea9f9c3f9"
RUNS = ("first", "repeat", "lean")


def check_usage(calls):
    previous = {}
    for i, call in enumerate(calls, 1):
        if call["turn"] != i or call["thread_digest"] != calls[0]["thread_digest"]:
            raise ValueError("unexpected thread or turn")
        if call["model"] != "gpt-6.3-astra" or call["effort"] != "low":
            raise ValueError("unexpected model configuration")
        if usage_delta(call["cumulative"], previous) != call["usage"]:
            raise ValueError("usage does not reconcile")
        previous = call["cumulative"]
    return {**previous, "turns": len(calls), "newPromptO200k": sum(c["new_prompt_o200k"] for c in calls)}


def verify(record, key, tasks, usage_check=check_usage):
    if (
        record["questions_sha256"] != QUESTIONS_HASH
        or record["manifest_sha256"] != sha(MANIFEST.read_bytes())
        or record["coverage"] != {"xml": 1000}
    ):
        raise ValueError("study inputs changed")
    result = usage_check(record["usage"])
    replies = {k: [None] * len(q["fields"]) for k, q in tasks.items()}
    when = {k: [None] * len(v) for k, v in replies.items()}
    seen = set()
    stages = []
    for i, (turn, cost) in enumerate(zip(record["history"], record["usage"], strict=True), 1):
        if turn["prompt_sha256"] != cost["prompt_sha256"]:
            raise ValueError("changed request")
        expected = {
            k: [str(j) for j, v in enumerate(values, 1) if v is None]
            for k, values in replies.items()
            if None in values
        }
        if turn["slots"] != expected or set(turn["reply"]) != set(expected):
            raise ValueError("changed settled fields or lost unresolved ones")
        eligible = set()
        for k, slots in expected.items():
            eligible.update(record["matched"].get(k, []))
            for ix, v in zip(slots, turn["reply"][k]["answers"], strict=True):
                replies[k][int(ix) - 1] = v
                if v is not None:
                    when[k][int(ix) - 1] = i
        previous = len(seen)
        for sid, refs in turn["refs"].items():
            if sid not in eligible:
                raise ValueError("unrelated article on follow-up")
            for ref in refs:
                if ref in seen or not ref.startswith(record["fingerprints"][sid][:16] + "."):
                    raise ValueError("repeated or misattributed block")
                seen.add(ref)
        grades = {k: mark(tasks[k], key[k]["expected"], {"answers": replies[k]}) for k in tasks}
        status = Counter(x["status"] for grade in grades.values() for x in grade)
        stages.append(
            {
                "turn": i,
                "questions": len(expected),
                "fields": sum(map(len, expected.values())),
                "papers": len(turn["refs"]),
                "blocks": len(seen) - previous,
                "correct": status["correct"],
                "wrong": status["wrong"],
                "unanswered": status["abstain"],
                "newPromptO200k": cost["new_prompt_o200k"],
                **cost["usage"],
            }
        )
    for k in tasks:
        if replies[k] != record["answers"][k]["answers"]:
            raise ValueError("answer record differs from model output")
        if tasks[k]["select"] and set(record["matched"][k]) != set(key[k]["source_checks"]):
            raise ValueError("eligibility drift")
    result.update(
        stages=stages,
        correct=stages[-1]["correct"],
        wrong=stages[-1]["wrong"],
        unanswered=stages[-1]["unanswered"],
    )
    return result, grades, when


def replay(record, folder):
    """Reconstruct requests from the archived papers without an account or live model."""
    opts = record["settings"]
    reader = BatchReader(documents(folder), questions(), initial=opts["initial"], followup=opts["followup"])
    turns = iter(record["history"])

    def saved(prompt):
        turn = next(turns, None)
        if turn is None or sha(prompt.encode()) != turn["prompt_sha256"]:
            raise ValueError("the reconstructed prompt differs from the measured request")
        return turn["reply"]

    output = reader.run(saved, turns=opts["max_turns"])
    if any(v != record[k] for k, v in output.items()):
        raise ValueError("replay changed the evidence, answers, or unresolved fields")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--compiled", type=Path, help="also replay the main requests from PMC*.xml.edc archives"
    )
    args = parser.parse_args()
    keyfile = ROOT / "key.json"
    if sha(keyfile.read_bytes()) != KEY_HASH:
        raise ValueError("unexpected reference key")
    tasks = {q["id"]: q for q in questions()}
    if list(tasks.values()) != read(HERE / "batch.json"):
        raise ValueError("CLI questions do not reproduce the test")
    key = read(keyfile)
    summaries = {}
    audit = {}
    for name in RUNS:
        record = read(HERE / (name + ".json"))
        if args.compiled:
            replay(record, args.compiled)
            print(name, "verified all main question prompts and outputs")
        summary, grades, when = verify(record, key, tasks)
        summaries[name] = summary
        for k, rows in grades.items():
            for i, check in enumerate(rows):
                audit.setdefault((k, i), [k, i + 1, check["field"], check["expected"]]).extend(
                    [check["actual"], when[k][i], check["status"]]
                )
    counts = read(HERE / "counts.json")
    if counts["papers"] != 1000 or set(counts["answer"]) != set(CASES):
        raise ValueError("incomplete corpus query")
    old = [json.loads(line) for line in (ROOT / "census.jsonl").read_text().splitlines()]
    status = Counter()
    for c, reply in counts["answer"].items():
        ref = next(r for r in old if r["case"] == c and r["arm"] == "raw")
        if ref["matrix"] != counts["matrices"][c]:
            raise ValueError("the corpus query did not recover the independently checked counts")
        checks = mark({"fields": FIELDS}, [x["expected"] for x in ref["checks"]], reply)
        if checks != counts["scores"][c]:
            raise ValueError("query score drift")
        status.update(x["status"] for x in checks)
    summaries["counts"] = {
        **check_usage(counts["usage"]),
        "correct": status["correct"],
        "wrong": status["wrong"],
        "unanswered": status["abstain"],
    }
    old = read(ROOT / "totals.json")
    baselines = {"full": old["fixed"]["full"]["total"], "previous": old["live_second_read"]["total"]}
    for name in RUNS:
        cost = summaries[name]["totalTokens"]
        summaries[name]["saved"] = {
            k: {"tokens": v - cost, "percent": round(100 * (v - cost) / v, 2)} for k, v in baselines.items()
        }
    with (HERE / "audit.csv").open("w", encoding="utf-8", newline="") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(
            ["question", "index", "field", "key"]
            + [n + "_" + k for n in RUNS for k in ("value", "turn", "status")]
        )
        writer.writerows(audit.values())
    (HERE / "summary.json").write_text(json.dumps(summaries, indent=2) + "\n")
    for name, r in summaries.items():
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


if __name__ == "__main__":
    main()
