"""Join sealed scores to the local answer key. Write only aggregate measures."""

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path
from statistics import NormalDist

from tools.blind_screen import rule

CASES = ("fabrication", "falsification_or_mixed")
LABELS = (*CASES, "reference", "recent")
RULES = ("review", "strong_patch", "broad")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def rate(events, n):
    if not n:
        return {"flagged": 0, "papers": 0, "fraction": None, "wilson95": None}
    z = NormalDist().inv_cdf(0.975)
    p = events / n
    center = (events + z * z / 2) / (n + z * z)
    half = z * (n * p * (1 - p) + z * z / 4) ** 0.5 / (n + z * z)
    return {
        "flagged": events,
        "papers": n,
        "fraction": round(p, 6),
        "wilson95": [round(max(0.0, center - half), 6), round(min(1.0, center + half), 6)],
    }


def unique(items):
    values = {}
    for key, value in items:
        if key in values:
            raise ValueError(f"duplicate JSON key {key}")
        values[key] = value
    return values


def load_verified(sealed, masked, main, recent, expected):
    if digest(sealed) != expected:
        raise ValueError("answer key changed")
    rows = [json.loads(line, object_pairs_hook=unique) for line in sealed.read_bytes().splitlines()]
    for field in ("key", "doi", "pmcid", "sha"):
        if len({r[field].lower() for r in rows}) != len(rows):
            raise ValueError(f"repeated {field}")
    if {r["label"] for r in rows} != set(LABELS):
        raise ValueError("unexpected label set")
    runs = []
    for path, group in [(main, "main"), (recent, "recent")]:
        result = json.loads(path.read_bytes(), object_pairs_hook=unique)
        if result["model_calls"] or result["model_tokens"] or result["network_guard"] is not True:
            raise ValueError("expected guarded offline results")
        records = result["records"]
        subset = [r for r in rows if (r["label"] == "recent") == (group == "recent")]
        if {r["key"] for r in subset} != set(records):
            raise ValueError("missing, unexpected or misassigned predictions")
        for r in subset:
            key = r["key"]
            score = records[key]
            if score["input_sha256"] != digest(masked / key / "hashes.json"):
                raise ValueError("wrong input receipt")
            if score["coverage"]["linked"] != len(r["names"]):
                raise ValueError("figure count changed")
            if any(score[k] is not v for k, v in rule(score["signals"]).items()):
                raise ValueError("prediction inconsistent with frozen rule")
            for signal in score["signals"]:
                if set(signal.get("peers", [])) - records.keys():
                    raise ValueError("peer outside cohort")
            r["score"] = score
        runs.append((group, {**result, "predictions_sha256": digest(path)}))
    return rows, dict(runs)


def summarize(rows, runs):
    groups = {label: [r for r in rows if r["label"] == label] for label in LABELS}
    groups["all_cases"] = groups[CASES[0]] + groups[CASES[1]]
    metrics = {}
    for name in RULES:
        hits = {k: rate(sum(r["score"][name] for r in group), len(group)) for k, group in groups.items()}
        cases, controls = hits["all_cases"], hits["reference"]
        metrics[name] = {
            "by_label": hits,
            "matrix_against_assumed_labels": {
                "tp": cases["flagged"],
                "fn": cases["papers"] - cases["flagged"],
                "fp": controls["flagged"],
                "tn": controls["papers"] - controls["flagged"],
            },
        }
    audit = {}
    for label in LABELS:
        signals, counts = Counter(), Counter()
        for row in groups[label]:
            signals.update({s["rule"] for s in row["score"]["signals"]})
            counts.update(row["score"]["coverage"])
        audit[label] = {
            "papers_by_rule": dict(signals),
            "coverage": dict(counts),
            "papers_with_scanned_images": sum(
                bool(r["score"]["coverage"].get("within_scanned")) for r in groups[label]
            ),
        }
    return {
        "metrics": metrics,
        "audit": audit,
        "runs": {k: {n: v for n, v in run.items() if n != "records"} for k, run in runs.items()},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sealed", type=Path)
    parser.add_argument("masked", type=Path)
    parser.add_argument("main", type=Path)
    parser.add_argument("recent", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--key-sha256", required=True)
    args = parser.parse_args()
    rows, runs = load_verified(args.sealed, args.masked, args.main, args.recent, args.key_sha256)
    result = summarize(rows, runs)
    result["key_sha256"] = args.key_sha256
    with args.out.open("x") as f:
        print(json.dumps(result, indent=2, sort_keys=True), file=f)


if __name__ == "__main__":
    main()
