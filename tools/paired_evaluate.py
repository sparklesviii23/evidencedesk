"""Reconcile both masked predictions with the private key after both runs finish."""

import argparse
import hashlib
import json
from collections import Counter
from math import comb
from pathlib import Path

from evidencedesk import triage
from tools.blind_evaluate import digest, rate, unique
from tools.blind_screen import rule

BENCHMARK = Path(__file__).resolve().parents[1] / "benchmarks/paired-1000"
ARMS = ("baseline", "upgraded")


def read(path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def verify(folder, benchmark=BENCHMARK):
    protocol = read(benchmark / "protocol.json")
    for f, field in [
        (folder / "sealed.jsonl", "sealed"),
        (folder / "keys", "keys"),
        (folder / "frozen.sha256", "vm_manifest"),
        (benchmark / "notices.json", "notices"),
    ]:
        if digest(f) != protocol[field + "_sha256"]:
            raise ValueError(f"{field} digest changed")
    rows = [
        json.loads(line, object_pairs_hook=unique)
        for line in (folder / "sealed.jsonl").read_bytes().splitlines()
    ]
    if len(rows) != protocol["examples"] or Counter(r["label"] for r in rows) != protocol["labels"]:
        raise ValueError("unexpected population")
    for field in ("key", "pmcid", "doi", "sha"):
        if len({r[field].lower() for r in rows}) != len(rows):
            raise ValueError(f"duplicate {field}")
    notices = {n["pmcid"]: n for n in read(benchmark / "notices.json")}
    keys = set((folder / "keys").read_text().splitlines())
    if keys != {r["key"] for r in rows} or set(notices) != {
        r["pmcid"] for r in rows if r["label"] != "reference"
    }:
        raise ValueError("unexpected IDs")
    runs = {}
    for arm in ARMS:
        path = folder / (arm + ".json")
        data = read(path)
        if data["network_guard"] is not True or data["model_calls"] or data["model_tokens"]:
            raise ValueError("expected offline scores")
        checksum = digest(path)
        if checksum != (folder / (arm + ".log")).read_text().splitlines()[-1]:
            raise ValueError(f"{arm} disagrees with VM receipt")
        if set(data["records"]) != keys:
            raise ValueError("missing or extra scores")
        runs[arm] = dict(data, sha256=checksum)
    if runs["upgraded"]["baseline_sha256"] != runs["baseline"]["sha256"]:
        raise ValueError("mismatched runs")
    receipts = hashlib.sha256()
    for r in sorted(rows, key=lambda x: x["key"]):
        k = r["key"]
        masked = folder / "masked" / k
        receipt = digest(masked / "hashes.json")
        cap = digest(masked / "captions.json")
        receipts.update((k + receipt + cap).encode())
        for name, expected in read(masked / "hashes.json").items():
            if Path(name).name != name or digest(masked / name) != expected:
                raise ValueError("changed masked asset")
        for arm, decide in zip(ARMS, (rule, triage.decision), strict=True):
            score = r[arm] = runs[arm]["records"][k]
            if score["input_sha256"] != receipt or score["coverage"]["linked"] != len(r["names"]):
                raise ValueError("wrong inputs")
            if arm == "upgraded" and score["caption_sha256"] != cap:
                raise ValueError("unexpected caption receipt")
            if any(score[a] != v for a, v in decide(score["signals"]).items()):
                raise ValueError("inconsistent decision")
            for h in score["signals"]:
                if h.get("peer", k) not in keys or set(h.get("peers", [])) - keys:
                    raise ValueError("unexpected peer")
        if r["pmcid"] in notices:
            notice = notices[r["pmcid"]]
            if any(r[f] != notice[f] for f in ("label", "doi", "notice", "notice_pmc")):
                raise ValueError("unexpected case label")
            r["map"] = notice
    if (
        receipts.hexdigest() != protocol["masked_sha256"]
        or sum(len(r["names"]) for r in rows) != protocol["linked_figures"]
    ):
        raise ValueError("input set changed")
    return rows, runs, protocol


def paired(pairs):
    counts = Counter(pairs)
    both = counts[True, True]
    gain = counts[False, True]
    lost = counts[True, False]
    same = counts[False, False]
    n = both + gain + lost + same
    discordant = gain + lost
    tail = sum(comb(discordant, j) for j in range(min(gain, lost) + 1))
    return {
        "baseline": rate(lost + both, n),
        "upgraded": rate(gain + both, n),
        "both": both,
        "neither": same,
        "added": gain,
        "removed": lost,
        "net": gain - lost,
        "delta_percentage_points": round(100 * (gain - lost) / n, 3) if n else None,
        "paired_exact_p": round(min(1, 2 * tail / 2**discordant), 10),
    }


def matched(r, arm):
    score = r[arm]
    if not score["review"]:
        return []
    figs = set()
    for hit in score["signals"]:
        if arm == "upgraded" and hit["points"] < 2:
            continue
        files = hit.get("files", [])
        if hit.get("peer") != r["key"]:
            files = files[:1]
        if "file" in hit:
            files = [*files, hit["file"]]
        for name in files:
            figs.add(r["map"]["figure_numbers"][int(Path(name).stem)])
    return sorted(figs.intersection(r["map"]["mapped_main_figures"]))


def summarize(rows, runs, protocol):
    groups = {label: [r for r in rows if r["label"] == label] for label in protocol["labels"]}
    cases = groups["all_cases"] = [r for r in rows if "map" in r]
    groups["shared_notice"] = [r for r in cases if r["notice"] == protocol["shared_notice"]]
    groups["fabrication_other"] = [
        r for r in groups["fabrication"] if r["notice"] != protocol["shared_notice"]
    ]
    groups["all_cases_other"] = [r for r in cases if r["notice"] != protocol["shared_notice"]]
    groups["fabrication_or_mixed"] = groups["fabrication"] + groups["falsification_or_mixed"]
    groups["reference_same_journal_year"] = [
        r for r in groups["reference"] if r["journal_match"] and r["year_match"]
    ]
    groups["mapped_cases"] = [r for r in cases if r["map"]["mapped_main_figures"]]
    metrics = {
        name: paired((r["baseline"]["review"], r["upgraded"]["review"]) for r in group)
        for name, group in groups.items()
    }
    metrics["overlap_mapped_figure"] = paired(
        (bool(matched(r, "baseline")), bool(matched(r, "upgraded"))) for r in groups["mapped_cases"]
    )
    audit = []
    for r in sorted(cases, key=lambda x: x["pmcid"]):
        details = {arm: {"review": r[arm]["review"], "matched": matched(r, arm)} for arm in ARMS}
        audit.append(dict(pmcid=r["pmcid"], label=r["label"], **details))
    stats = {}
    for arm, run in runs.items():
        coverage = Counter()
        reasons = {}
        for name in ("all_cases", "reference"):
            rules = Counter()
            for r in groups[name]:
                rec = r[arm]
                coverage.update(rec["coverage"])
                if rec["review"]:
                    rules.update(
                        {
                            h["rule"]
                            for h in rec["signals"]
                            if (rule([h])["review"] if arm == "baseline" else h["points"] >= 2)
                        }
                    )
            reasons[name] = dict(rules)
        stats[arm] = {
            **{k: v for k, v in run.items() if k != "records"},
            "coverage": dict(coverage),
            "papers_with_support_by_rule": reasons,
        }
    return {"metrics": metrics, "runs": stats}, audit


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    summary, audit = summarize(*verify(args.folder))
    args.output.mkdir(exist_ok=True, parents=True)
    for name, obj in [("summary", summary), ("case-audit", audit)]:
        with (args.output / (name + ".json")).open("x") as f:
            json.dump(obj, f, indent=2, sort_keys=True)
            print(file=f)
    for label, row in summary["metrics"].items():
        print(
            label,
            row["baseline"]["papers"],
            row["baseline"]["flagged"],
            row["upgraded"]["flagged"],
            row["added"],
            row["removed"],
        )


if __name__ == "__main__":
    main()
