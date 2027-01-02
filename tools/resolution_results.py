"""Score frozen resolver versions against original XML after all question runs finish."""

import argparse
import csv
import json
from pathlib import Path

from evidencedesk import compiler, facts
from tools.agent_study import read
from tools.semantic_results import main_audit, source_evidence, verified, verify_run

ROOT = Path("benchmarks/resolve-1000")
OLD = Path("benchmarks/semantic-1000")
HASHES = {
    "previous": "2fb795a6f7e1105e7ddf7ef876524e91a29b5f2621777dd70875a442e0ca3c8a",
    **{
        name: (ROOT / file).read_text().split()[0]
        for name, file in [
            ("resolved", "PARSER.sha256"),
            ("final", "FINAL.sha256"),
            ("current", "CURRENT.sha256"),
            ("release", "RELEASE.sha256"),
            ("provenance", "PROVENANCE.sha256"),
            ("units", "UNITS.sha256"),
        ]
    },
}
BATCHES = {
    "questions": ROOT,
    "fresh": ROOT / "fresh",
    "holdout": ROOT / "holdout",
    "old-questions": OLD,
    "old-holdout": OLD / "holdout",
}


def audit_options(db, compiled, answers, key, evidence):
    selected, expected = [], []
    for number, alternative in read(ROOT / "conditions.json").items():
        index = int(number) - 1
        response = answers[index]
        options = response.get("alternatives", [])
        if response["value"] is not None or len(options) != 2:
            raise ValueError("expected two alternative readings")
        for item in [key["answers"][index], alternative]:
            (option,) = [o for o in options if o["source"] == item["source"]]
            selected.append(option["answer"])
            expected.append(item)
    checks = {k["source"]: [] for k in expected}
    audit, _ = main_audit(
        db, compiled, selected, {"answers": expected, "caveats": checks}, evidence_set=evidence
    )
    if audit["correct"] != len(expected):
        raise ValueError("condition or source mismatch")
    return audit["correct"]


def check_comments(db, compiled, answers):
    """Keep author correspondence distinct and resolve its citations against the XML."""
    documents = {}
    seen = set()
    for a in answers:
        if a["value"] is None:
            continue
        ctx = a["context"]
        paper = ctx["source"].split(":")[0]
        rows = db.execute(
            "SELECT ref,text FROM claims WHERE paper=? AND kind='author-comment' ORDER BY rowid",
            (paper,),
        )
        if ctx["author_comment_qualifications"] != [dict(r) for r in rows]:
            raise ValueError("author correspondence changed")
        for q in ctx["author_comment_qualifications"]:
            if paper not in documents:
                documents[paper] = compiler.load(compiled / (paper + ".xml.edc"))
            if q["text"] not in " ".join(documents[paper].resolve(q["ref"]).plain.split()):
                raise ValueError("author correspondence citation mismatch")
            seen.add((paper, q["ref"], q["text"]))
    return len(seen)


def score(args, db):
    for folder in [ROOT, ROOT / "fresh", ROOT / "holdout"]:
        for line in (folder / "SHA256SUMS").read_text().splitlines():
            digest, name = line.split()
            verified(folder / name, digest)
    gold = {k: read(path / "key.json") for k, path in BATCHES.items()}
    keys = {s for entry in gold.values() for s in entry["caveats"]}
    keys.update(item["source"] for item in read(ROOT / "conditions.json").values())
    ev = source_evidence(db, args.compiled, keys)
    result = {}
    rows = []
    for version in args.versions:
        folder = args.runs / version
        names = ["questions", "controls"]
        if version != "previous":
            names += ["old-questions", "old-controls", "old-holdout"]
        if version != "resolved":
            names.append("fresh")
        if version not in ("resolved", "final"):
            names.append("holdout")
        result[version] = {}
        for name in names:
            controls = name.endswith("controls")
            if controls:
                prompts = (ROOT if name == "controls" else OLD) / "controls.json"
            else:
                prompts = BATCHES[name] / "questions.json"
            run, answers = verify_run(folder, name, prompts)
            if run["parser_sha256"] != HASHES[version]:
                raise ValueError("unexpected parser version")
            if controls:
                stats = {"declined": sum(a["value"] is None and bool(a["unresolved"]) for a in answers)}
            else:
                stats, audit = main_audit(db, args.compiled, answers, gold[name], evidence_set=ev)
                for k in ("correct", "unresolved", "wrong"):
                    stats.setdefault(k, 0)
                stats["review_flags"] = [i for i, a in enumerate(answers, 1) if a.get("needs_review")]
                stats["alternative_counts"] = {
                    str(i): a["candidate_count"] for i, a in enumerate(answers, 1) if "candidate_count" in a
                }
                stats["related_tables"] = [i for i, a in enumerate(answers, 1) if a.get("related_tables")]
                stats["blank_units"] = sum(a["value"] is not None and not a["unit"] for a in answers)
                if version in ("provenance", "units"):
                    stats["author_comments_verified"] = check_comments(db, args.compiled, answers)
                if name == "questions" and version not in ("previous", "resolved"):
                    stats["alternative_answers_checked"] = audit_options(
                        db, args.compiled, answers, gold[name], ev
                    )
                for row, a in zip(audit, answers, strict=True):
                    status = "correct" if row[-1] else "declined" if a["value"] is None else "wrong"
                    rows.append(
                        [
                            version,
                            name,
                            *row[:-1],
                            status,
                            a.get("needs_review", False),
                            len(a.get("alternatives", [])),
                        ]
                    )
            print(
                version,
                name,
                {
                    k: stats[k]
                    for k in (
                        "correct",
                        "wrong",
                        "unresolved",
                        "declined",
                        "preserved_checks",
                        "missing_checks",
                    )
                    if k in stats
                },
            )
            result[version][name] = {**run, **stats}
    args.out.mkdir(exist_ok=True)
    (args.out / "summary.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    with (args.out / "audit.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(
            [
                "version",
                "batch",
                "number",
                "source",
                "expected_expression",
                "expected_value",
                "expression",
                "value",
                "unit",
                "status",
                "needs_review",
                "alternatives",
            ]
        )
        writer.writerows(rows)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("database", "compiled", "runs", "out"):
        p.add_argument(key, type=Path)
    p.add_argument("--versions", nargs="+", choices=list(HASHES), default=list(HASHES))
    args = p.parse_args()
    with facts.connect(args.database) as db:
        score(args, db)
