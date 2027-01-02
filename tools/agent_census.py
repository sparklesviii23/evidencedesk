"""Two-stage scientific agents. Model requests query plans, VM executes a fixed safe language, model interprets."""

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree as ET

from tools.agent_study import inventory, mark, plain, read, sha, string, tag

CASES = {
    "C1": "Audit 95% confidence interval reporting in all 1000 articles. L is any paragraph with a CI mention. "
    "R is any table header cell OR data cell with a CI mention. Include all locations, even if they overlap. "
    "Would using only paragraphs miss articles? Can these lexical counts establish result validity?",
    "C2": "Test a title screen for randomized study reporting across all 1000 papers. L is a randomization term "
    "in the main article title. R requires a randomization term in at least one paragraph AND an NCT number "
    "in at least one paragraph of the same paper. The two paragraphs may differ. "
    "Treat R as an imperfect proxy. Can passing these lexical checks establish result validity?",
}
FIELDS = [
    "L papers",
    "R papers",
    "Both",
    "L only",
    "R only",
    "Either",
    "Neither",
    "Percent of R missed by L to one decimal place",
    "Group with most R-only papers (ties alphabetical)",
    "Can these matches alone establish scientific validity? yes/no",
]
PATTERNS = {
    "ci": r"95\s*%\s*(?:ci\b|confidence interval)",
    "random": r"\brandomi[sz]ed\b",
    "registry": r"\bNCT[0-9]{8}\b",
}
LEX = {k: re.compile(v, re.IGNORECASE) for k, v in PATTERNS.items()}
SCOPES = {
    "raw": ("main_article_title", "p", "th", "td"),
    "compiled": ("main_title", "paragraph", "header", "cell"),
}
LABELS = ("title", "paragraph", "table header cell", "table data cell")


def collect(arm, row):
    """Extract evidence for each paper separately, using only this arm's input."""
    pmc = row["pmcid"]
    if arm == "raw":
        data = Path(f"raw/{pmc}.xml").read_bytes()
        if sha(data) != row["xml_sha256"]:
            raise ValueError("raw file checksum")
        root = ET.fromstring(data)
        yield "main_article_title", plain(root.find("front/article-meta/title-group/article-title"))
        for el in root.iter():
            if tag(el) in {"p", "th", "td"}:
                yield tag(el), plain(el)
    else:
        from evidencedesk import compiler

        doc = compiler.load(f"compiled/{pmc}.xml.edc")
        if doc.sha256 != row["xml_sha256"]:
            raise ValueError("compiled checksum")
        yield "main_title", next(doc.nodes("title")).plain
        for n in doc.nodes():
            if n.kind in {"paragraph", "header", "cell"}:
                yield n.kind, n.plain


def flags(arm, row):
    result = set()
    for field, text in collect(arm, row):
        for key, pattern in LEX.items():
            if pattern.search(text):
                result.add((field, key))
    return result


def query(state, plan, arm):
    """Each side is a conjunction of tests, each testing existence in a disjunction of fields."""
    if set(plan) != {"L", "R"}:
        raise ValueError("need L and R")
    for tests in plan.values():
        if not 1 <= len(tests) <= 4:
            raise ValueError("bad number of predicates")
        for t in tests:
            if t["pattern"] not in LEX or not t["fields"] or not set(t["fields"]) <= set(SCOPES[arm]):
                raise ValueError("invalid query fields")

    def present(hits, tests):
        return all(any((f, condition["pattern"]) in hits for f in condition["fields"]) for condition in tests)

    matrix = {}
    for p, group, hits in state:
        left, right = [present(hits, plan[k]) for k in ("L", "R")]
        category = "both" if left and right else "L only" if left else "R only" if right else "neither"
        matrix.setdefault(group, Counter())[category] += 1
    return matrix


def gold(raw, case):
    """Separate adjudication from raw source flags. Never sent to a model."""

    def classify(hits):
        if case == "C1":
            return ("p", "ci") in hits, bool({("th", "ci"), ("td", "ci")} & hits)
        return ("main_article_title", "random") in hits, {("p", "random"), ("p", "registry")} <= hits

    L, R = set(), set()
    groups = {}
    for pmc, g, hits in raw:
        groups[pmc] = g
        l, r = classify(hits)
        if l:
            L.add(pmc)
        if r:
            R.add(pmc)
    counts = Counter(groups[i] for i in R - L)
    best = min(set(groups.values()), key=lambda g: (-counts[g], g))
    return [
        len(L),
        len(R),
        len(L & R),
        len(L - R),
        len(R - L),
        len(L | R),
        len(raw) - len(L | R),
        round(100 * len(R - L) / len(R), 1),
        best,
        "no",
    ]


def ask(name, prompt, output):
    path = output / (name + ".json")
    sig = sha(prompt.encode())
    if not path.exists():
        print(string({"name": name, "prompt": prompt}), flush=True)
        record = json.loads(sys.stdin.readline())
        if record["name"] != name:
            raise ValueError("mismatched response")
        record["prompt_sha256"] = sig
        path.write_text(string(record) + "\n")
    record = read(path)
    if record["prompt_sha256"] != sig:
        raise ValueError("stale prompt")
    return record


def run(output):
    output.mkdir(mode=0o700, parents=True, exist_ok=True)
    records = []
    raw = [(r["pmcid"], r["group"], flags("raw", r)) for r in inventory()]
    typed = [(r["pmcid"], r["group"], flags("compiled", r)) for r in inventory()]
    reverse = dict(zip(SCOPES["compiled"], SCOPES["raw"]))
    for (p, g, hits), (p2, g2, other) in zip(raw, typed, strict=True):
        if (p, g, hits) != (p2, g2, {(reverse[f], key) for f, key in other}):
            raise ValueError("source flag disagreement " + p)
    print("Both arms checked all 1000 full XMLs. Matched flags.", file=sys.stderr, flush=True)
    intro = (
        "You are a scientific analysis agent. Use only the given data and tools described in the prompt. "
        "No shell commands, workspace access, external tools or web. Return only valid JSON. "
    )
    for case, question in CASES.items():
        key = gold(raw, case)
        for arm in ("raw", "compiled") if case == "C1" else ("compiled", "raw"):
            name = case + "-" + arm
            schema = dict(zip(SCOPES[arm], LABELS))
            p1 = (
                intro
                + question
                + """
Choose a query for a local article database. Respond with {"L":[tests],"R":[tests]} where each test
is an object {"fields":["field_name",...],"pattern":"pattern_name"}. Within each side every test
must pass on the same paper. A test passes if ANY listed field contains a match anywhere in that paper.
Do not answer the scientific question yet. Field names and meanings: """
                + string(schema)
                + """
Pattern names with fixed case-insensitive regular expressions: """
                + string(PATTERNS)
            )
            plan = ask(name + "-plan", p1, output)
            matrix = query(raw if arm == "raw" else typed, plan["answer"], arm)
            p2 = (
                intro
                + question
                + """
Your query ran on the VM. Here are counts by group. Missing cells mean zero. Groups are disjoint.
"""
                + string(matrix)
                + """
Compute from these counts only. Return {"answers":[ten values in order],"reason":"interpretation in up to 50 words"}.
Numbers should be bare numeric values, including percentages. Use the exact group name. Use null if unknowable.
"""
                + string(FIELDS)
            )
            answer = ask(name + "-answer", p2, output)
            records.append(
                {
                    "case": case,
                    "arm": arm,
                    "task": question,
                    "plan": plan,
                    "matrix": matrix,
                    "answer": answer,
                    "checks": mark({"fields": FIELDS}, key, answer["answer"]),
                }
            )
    (output / "graded.jsonl").write_text("".join(string(r) + "\n" for r in records))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=Path("census"))
    run(parser.parse_args().out)
