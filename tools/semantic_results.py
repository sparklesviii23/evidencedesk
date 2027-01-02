"""Audit offline runs after inference. Compare private outputs, publish only counts and addresses."""

import argparse
import csv
import json
import re
from collections import Counter
from decimal import Decimal
from pathlib import Path
from xml.etree import ElementTree as ET

from evidencedesk import compiler, facts
from tools.agent_study import inventory, plain, read, sha

ROOT = Path("benchmarks/semantic-1000")


def verified(path, digest):
    if sha(path.read_bytes()) != digest:
        raise ValueError(f"mismatched hash for {path}")


def verify_run(folder, name, prompts):
    path = folder / (name + ".json")
    run = read(folder / (name + ".run"))
    verified(prompts, run["questions_sha256"])
    verified(path, run["answers_sha256"])
    payload = read(path)
    if run["blocked_events"] or run["model_calls"] or run["total_tokens"]:
        raise ValueError("unexpected external activity")
    if any(run[k] != payload[k] for k in ("questions", "answered", "model_calls", "total_tokens")):
        raise ValueError("run statistics changed")
    if [a["question"] for a in payload["answers"]] != read(prompts):
        raise ValueError("unexpected questions or order")
    return run, payload["answers"]


def original_cells(xml, source):
    tree = ET.fromstring(xml)
    for el in tree.iter():
        el.tag = el.tag.split("}")[-1]
    wrap = list(tree.iter("table-wrap"))[int(source.split(":")[1]) - 1]
    return [[plain(c) for c in tr if c.tag in ("td", "th")] for tr in wrap.findall(".//tbody/tr")]


def source_evidence(db, compiled, sources):
    """Verify the manifest once and retain only the selected evidence for repeated scoring."""
    refs = {}
    raw = {}
    indexed = {}
    for entry in inventory():
        p = entry["pmcid"]
        doc = compiler.load(compiled / (p + ".xml.edc"))
        xml = doc.original()
        if (
            sha(xml) != entry["xml_sha256"]
            or db.execute("SELECT sha FROM papers WHERE id=?", (p,)).fetchone()[0] != entry["xml_sha256"]
        ):
            raise ValueError("corpus mismatch")
        for source in sources:
            if source.split(":")[0] != p:
                continue
            raw[source] = original_cells(xml, source)
            refs[source] = {node.ref: node.plain for node in doc.nodes() if node.kind in ("header", "cell")}
            indexed[source] = Counter(
                tuple(row)
                for row in db.execute(
                    "SELECT ref,text FROM claims WHERE paper=? AND instr(kind,'limitation')", (p,)
                )
            )
    return refs, raw, indexed


def main_audit(db, compiled, answers, gold, *, evidence_set=None):
    refs, raw, indexed = evidence_set or source_evidence(db, compiled, gold["caveats"])
    terms = {s: set(checks) for s, checks in gold["caveats"].items()}
    seen = set()
    cited = set()
    stats = Counter()
    audit = []
    for i, (a, k) in enumerate(zip(answers, gold["answers"], strict=True), 1):
        s = k["source"]
        expr = re.sub(r"(\d+),(\d+)", r"A\1C\2", k["cells"])
        ctx = a.get("context", {})
        evidence = a.get("evidence", [])
        addresses = re.split(r"[-+/]", expr)
        correct = (
            a["value"] is not None
            and Decimal(a["value"]) == Decimal(k["value"])
            and a["expression"] == expr
            and ctx["source"] == s
            and [c["address"] for c in evidence] == addresses
        )
        stats["unresolved" if a["value"] is None else "correct" if correct else "wrong"] += 1
        audit.append([i, s, expr, k["value"], a.get("expression"), a["value"], a.get("unit"), correct])
        if not correct:
            continue
        seen.add(s)
        for c in evidence:
            r, col = map(int, re.findall(r"\d+", c["address"]))
            if (
                c["source"] != s
                or refs[s].get(c["ref"]) != c["literal"]
                or raw[s][r - 1][col - 1] != c["literal"]
            ):
                raise ValueError("citation mismatch")
            cited.add((s, c["ref"]))
        table = facts.table(db, s)
        if (
            ctx["sha256"] != table["sha"]
            or ctx["table_ref"] != table["ref"]
            or ctx["footnotes"] != table["notes"]
            or ctx["caption"] != table["caption"]
            or ctx["headers"] != table["headers"]
        ):
            raise ValueError("table context changed")
        if Counter((q["ref"], q["text"]) for q in ctx["source_qualifications"]) != indexed[s]:
            raise ValueError("dropped limitation candidate")
        text = compiler.compact(ctx).casefold()
        terms[s].intersection_update({term for term in gold["caveats"][s] if term.casefold() in text})
    for s in terms.keys() - seen:
        terms[s].clear()
    return {
        "corpus_verified": 1000,
        "papers": len({s.split(":")[0] for s in terms}),
        "cited_cells": len(cited),
        "indexed_qualifications": sum(indexed[s].total() for s in terms),
        "preserved_checks": sum(map(len, terms.values())),
        "total_checks": sum(map(len, gold["caveats"].values())),
        "missing_checks": {
            s: sorted(set(gold["caveats"][s]) - v)
            for s, v in terms.items()
            if len(v) != len(gold["caveats"][s])
        },
        "operations": dict(Counter(a.get("operation", "unresolved") for a in answers)),
        **stats,
    }, audit


def contrast_audit(answers, key):
    counts = Counter()
    errors = []
    reasons = Counter()
    for i, (a, k) in enumerate(zip(answers, key, strict=True), 1):
        if a["value"] is None:
            counts["unresolved"] += 1
            reasons[a["unresolved"].split(":")[0]] += 1
        elif (
            Decimal(a["value"]) == Decimal(k["value"])
            and a["expression"] == k["expression"]
            and a["context"]["source"] == k["source"]
            and [c["literal"] for c in a["evidence"]] == k["literals"]
        ):
            counts["correct"] += 1
        else:
            counts["wrong"] += 1
            errors.append([i, k["source"], k["expression"], a["context"]["source"], a["expression"]])
    return {
        "papers": len({k["source"].split(":")[0] for k in key}),
        "tables": len({k["source"] for k in key}),
        "correct": counts["correct"],
        "wrong": counts["wrong"],
        "unresolved": counts["unresolved"],
        "errors": errors,
        "reasons": dict(reasons),
    }


def score(args):
    for path in [ROOT] if args.first else [ROOT, ROOT / "holdout"]:
        for line in (path / "SHA256SUMS").read_text().splitlines():
            digest, name = line.split()
            verified(path / name, digest)
    report = {}
    audits = {}
    for name in ["questions", "controls", "plain", "quoted"] + (
        [] if args.first else ["fresh-plain", "fresh-quoted", "holdout"]
    ):
        source = args.inputs / ("fresh" if name.startswith("fresh-") else "stress")
        prompts = (ROOT if name in ("questions", "controls") else source) / (
            name.removeprefix("fresh-") + ".json"
        )
        if name == "holdout":
            prompts = ROOT / "holdout/questions.json"
        run, answers = verify_run(args.outputs, name, prompts)
        if run["parser_sha256"] != report.get("questions", run)["parser_sha256"]:
            raise ValueError("mixed parser versions")
        if name in ("questions", "holdout"):
            with facts.connect(args.database) as db:
                stats, audit = main_audit(db, args.compiled, answers, read(prompts.parent / "key.json"))
                audits["audit.csv" if name == "questions" else "holdout.csv"] = audit
        elif name == "controls":
            stats = {"declined": sum(a["value"] is None and bool(a["unresolved"]) for a in answers)}
        else:
            stats = contrast_audit(answers, read(source / "key.json"))
            stats["key_sha256"] = sha((source / "key.json").read_bytes())
        report[name] = {**run, **stats}
        print(name, {k: v for k, v in stats.items() if k not in ("errors", "reasons", "key_sha256")})
    args.out.mkdir(exist_ok=True)
    (args.out / ("first.json" if args.first else "summary.json")).write_text(
        json.dumps(report, indent=2) + "\n"
    )
    if args.first:
        return
    for filename, audit in audits.items():
        with (args.out / filename).open("w", newline="", encoding="utf-8") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(
                [
                    "question",
                    "source",
                    "expected_expression",
                    "expected_value",
                    "expression",
                    "value",
                    "unit",
                    "correct",
                ]
            )
            w.writerows(audit)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ("database", "compiled", "inputs", "outputs", "out"):
        p.add_argument(arg, type=Path)
    p.add_argument("--first", action="store_true")
    score(p.parse_args())
