"""Recompute the cost and answer audits offline. No external service or source texts needed."""

import csv
import json
from collections import Counter

from tools.agent_census import FIELDS
from tools.agent_study import ARMS, ROOT, mark, read


def usage(row):
    u = row["usage"]
    base, out, cached = u["input_tokens"], u["output_tokens"], u["cached_input_tokens"]
    if not (0 <= cached <= base and 0 <= u.get("reasoning_output_tokens", 0) <= out):
        raise ValueError("inconsistent usage")
    return Counter(
        calls=1,
        input=base,
        cached=cached,
        output=out,
        total=base + out,
        reasoning=u.get("reasoning_output_tokens", 0),
        uncached_input=base - cached,
        prompt_o200k=row["prompt_o200k"],
    )


def load_ordered(path, fields, count):
    rows = [json.loads(s) for s in path.read_text().splitlines()]
    result = {tuple(row[k] for k in fields): row for row in rows}
    if not len(rows) == len(result) == count:
        raise ValueError("missing or duplicate responses")
    return result


def compare(rows, questions, key):
    totals = {a: Counter() for a in (*ARMS, "fallback_replay")}
    comparison = []
    detail = []
    for q in questions:
        i = q["id"]
        truth = key[i]["expected"]
        full, keyword, compiled = [rows[i, a] for a in ARMS]
        partial = any(x is None for x in compiled["answer"]["answers"])
        evidence = key[i]["source_checks"]
        for a, row in zip(totals, [full, keyword, compiled, full if partial else compiled], strict=True):
            checked = mark(q, truth, row["answer"])
            if checked != row["checks"]:
                raise ValueError("score disagrees with VM")
            cost = usage(row)
            if a == "fallback_replay" and partial:
                cost.update(usage(compiled))
            status = Counter(x["status"] for x in checked)
            cost.update(
                {
                    "right": status["correct"],
                    "wrong": status["wrong"],
                    "abstain": status["abstain"],
                    "perfect": int(status["correct"] == len(truth)),
                }
            )
            if q["select"]:
                expected_ids = set(evidence)
                actual_ids = set(row["answer"]["sources"])
                cost.update(
                    {
                        "correct_source_ids": len(expected_ids & actual_ids),
                        "extra_source_ids": len(actual_ids - expected_ids),
                        "missing_source_ids": len(expected_ids - actual_ids),
                    }
                )
            totals[a].update(cost)
        comparison.append(
            [i, q["topic"]]
            + [
                v
                for r in (full, keyword, compiled)
                for v in (sum(x["status"] == "correct" for x in r["checks"]), usage(r)["total"])
            ]
        )
        for j, field in enumerate(q["fields"]):
            line = [i, j + 1, field, truth[j]]
            for r in (full, keyword, compiled):
                check = r["checks"][j]
                line.extend([check["actual"], check["status"]])
            detail.append(line)
    return totals, comparison, detail


def census_cost(rows):
    results = {}
    for arm in ("raw", "compiled"):
        total = Counter()
        for case in ("C1", "C2"):
            r = rows[case, arm]
            total.update(usage(r["plan"]))
            total.update(usage(r["answer"]))
            truth = [x["expected"] for x in r["checks"]]
            if mark({"fields": FIELDS}, truth, r["answer"]["answer"]) != r["checks"]:
                raise ValueError("inconsistent census scoring")
            if sum(sum(values.values()) for values in r["matrix"].values()) != 1000:
                raise ValueError("matrix missing papers")
            for x in r["checks"]:
                total["right" if x["status"] == "correct" else x["status"]] += 1
        results[arm] = total
    return results


def recheck(rows, questions, key, comparisons, detail):
    results = {}
    for line in (ROOT / "recheck.jsonl").read_text().splitlines():
        r = json.loads(line)
        if r["id"] in results:
            raise ValueError("duplicate second read")
        results[r["id"]] = r
    total = Counter()
    for i, q in enumerate(questions):
        name = q["id"]
        article = rows[name, "compiled"]
        initial = article["answer"]["answers"]
        gaps = [j + 1 for j, v in enumerate(initial) if v is None]
        final = initial[:]
        cost = usage(article)
        if gaps:
            r = results.pop(name)
            if gaps != r["gaps"]:
                raise ValueError("changed targeting")
            for j in gaps:
                final[j - 1] = r["answer"]["answers"][j - 1]
            if final != r["merged"]:
                raise ValueError("inconsistent recheck")
            cost.update(usage(r))
        checks = mark(q, key[name]["expected"], {"answers": final})
        if gaps and checks != r["checks"]:
            raise ValueError("wrong VM scores")
        status = Counter(x["status"] for x in checks)
        total.update(cost)
        total.update(
            {
                "right": status["correct"],
                "wrong": status["wrong"],
                "abstain": status["abstain"],
                "perfect": int(status["correct"] == 10),
            }
        )
        comparisons[i].extend([status["correct"], cost["total"]])
        for j, x in enumerate(checks):
            detail[i * 10 + j].extend([x["actual"], x["status"]])
    if results:
        raise ValueError("extra second read")
    return total


def write_csv(name, header, rows):
    with (ROOT / name).open("w", encoding="utf-8", newline="") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)


def main():
    q = read(ROOT / "questions.json")
    key = read(ROOT / "key.json")
    rows = load_ordered(ROOT / "answers.jsonl", ["id", "arm"], 30)
    census = load_ordered(ROOT / "census.jsonl", ["case", "arm"], 4)
    totals, comparisons, detail = compare(rows, q, key)
    domain = compare(rows, q[:-1], key)[0]
    cost = census_cost(census)
    adaptive = recheck(rows, q, key, comparisons, detail)
    summary = {
        "live_second_read": adaptive,
        "fixed": totals,
        "article_questions_only": domain,
        "query_agents": cost,
    }
    (ROOT / "totals.json").write_text(json.dumps(summary, indent=2) + "\n")
    write_csv(
        "tasks.csv",
        ["id", "topic"] + [a + "_" + k for a in (*ARMS, "adaptive") for k in ("correct", "total_tokens")],
        comparisons,
    )
    write_csv(
        "audit.csv",
        ["id", "number", "field", "key"]
        + [a + "_" + k for a in (*ARMS, "adaptive") for k in ("value", "status")],
        detail,
    )
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
