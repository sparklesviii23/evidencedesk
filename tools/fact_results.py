"""Grade serialized fresh plans, raw cell provenance, caveat retention and whole-corpus screens."""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from decimal import Decimal
from pathlib import Path
from xml.etree import ElementTree as ET

from evidencedesk import compiler, facts
from evidencedesk import fact_query as query
from tools.agent_study import inventory, mark, read, sha, string
from tools.fact_bench import QUESTIONS, ROOT, batch
from tools.reader_results import check_usage

HASHES = {
    "key.json": "03fa08539270b18902e66a8805580ae5b1d7b8bd785cdda79d5fed86d51e49e2",
    "caveats.json": "a7c4576ee722e1a0ba24be475bf82a1d3484e045684fda08b6937f8be8c9847d",
    "expressions.json": "40f94372709498372573468ac83cd0ec991ba16cb96bb56df43f12833ffc3071",
}


def qualifications(answers):
    """Check that the required evidence survived output, separately from numeric grades."""

    def all_context(k):
        return string(answers[k]["context"]).casefold()

    rules = {
        "F01": ["small sample", "mean ± sd", "change direction", "post minus pre", "rounded"],
        "F02": ["95%ci", "marginal interval", "significance test"],
        "F03": ["rac-2", "af1%rac-2", "causation", "0.41"],
        "F04": ["average pce of ten devices"],
        "F05": ["training and test", "external generalization"],
        "F06": ["preprocessing", "selected configurations", "general superiority"],
        "F07": ["rounded cells", "residuals"],
        "F08": ["different studies", "comparable performance"],
        "F09": ["cross-sectional", "causal mediation", "indirect 1", "indirect 2", "indirect 3", "round"],
        "F10": ["cross-sectional", "standardization", "outside printed interval"],
    }
    out = {k: all(term in all_context(k) for term in terms) for k, terms in rules.items()}

    def fields(k):
        return answers[k]["fields"]

    out["F01"] &= [
        Decimal(f["value"]).is_signed()
        for f in (fields("F01")[4], fields("F01")[5], fields("F01")[7], fields("F01")[8])
        if f["value"] is not None
    ] == [False, True, True, False]
    out["F03"] &= all(f.get("unit") == "MPa" for f in fields("F03"))
    out["F03"] &= all(
        any(e["header"].endswith(age) for e in f.get("evidence", []))
        for f, age in zip(fields("F03")[:8], ["3 d", "7 d", "28 d", "90 d"] * 2, strict=True)
    )
    out["F04"] &= fields("F04")[2].get("expression", "").endswith(".second")
    out["F06"] &= len(answers["F06"]["context"]) == 2 and all(
        c["row_context"] for c in answers["F06"]["context"]
    )
    out["F07"] &= fields("F07")[-1]["value"] == "0.001"
    out["F08"] &= fields("F08")[6].get("unit") == "Å"
    out["F09"] &= fields("F09")[7]["value"] == "-0.001"
    out["F10"] &= {1, 2} <= {item["row"] for item in answers["F10"]["context"][0]["interval_flags"]}
    return out


def corpus(db, folder, answers):
    """Evaluate two new reporting screens using independently parsed originals."""
    text_signals = ("cross-sectional", "self-reported")
    caption_signals = ("baseline", "regression")
    observed = {}
    for word in text_signals:
        observed[word] = {
            r[0] for r in db.execute("SELECT DISTINCT paper FROM claims WHERE instr(lower(text),?)", (word,))
        }
    for word in caption_signals:
        observed[word] = {
            r[0]
            for r in db.execute("SELECT DISTINCT paper FROM grids WHERE instr(lower(caption),?)", (word,))
        }
    raw = {term: set() for term in observed}
    refs = {}
    for a in answers.values():
        for f in a["fields"]:
            for e in f.get("evidence", []):
                refs.setdefault(e["source"].split(":")[0], {})[e["ref"]] = e["literal"]
    for row in inventory():
        p = row["pmcid"]
        doc = compiler.load(folder / (p + ".xml.edc"))
        xml = doc.original()
        if (
            sha(xml) != row["xml_sha256"]
            or db.execute("SELECT sha FROM papers WHERE id=?", (p,)).fetchone()[0] != row["xml_sha256"]
        ):
            raise ValueError("article hash mismatch")
        if p in refs:
            for ref, literal in refs[p].items():
                n = doc.resolve(ref)
                if n.kind not in ("cell", "header") or n.plain != literal:
                    raise ValueError("wrong cell reference")
        article = ET.fromstring(xml)
        for el in article.iter():
            el.tag = el.tag.split("}")[-1]
        for cap in article.findall(".//table-wrap/caption"):
            content = "".join(cap.itertext()).lower()
            for word in caption_signals:
                if word in content:
                    raw[word].add(p)

        def walk(node, p=p):
            if node.tag in ("ref-list", "permissions", "table-wrap", "sub-article", "front-stub"):
                return
            if node.tag == "p":
                text = (node.text or "") + "".join(
                    ("".join(child.itertext()) if child.tag not in ("table-wrap", "fig") else "")
                    + (child.tail or "")
                    for child in node
                )
                for word in text_signals:
                    if word in text.lower():
                        raw[word].add(p)
                return
            for child in node:
                walk(child)

        walk(article)

    def counts(a, b):
        return {
            "left": len(a),
            "right": len(b),
            "both": len(a & b),
            "left_only": len(a - b),
            "right_only": len(b - a),
            "neither": 1000 - len(a | b),
        }

    return {
        "papers": 1000,
        "resolvedCells": sum(map(len, refs.values())),
        "screens": [
            {
                "terms": [l, r],
                "raw": counts(raw[l], raw[r]),
                "index": counts(observed[l], observed[r]),
                "disagreeingPapers": sorted((raw[l] ^ observed[l]) | (raw[r] ^ observed[r])),
            }
            for l, r in [text_signals, caption_signals]
        ],
    }


def score(db, folder):
    for path, sig in HASHES.items():
        if sha((ROOT / path).read_bytes()) != sig:
            raise ValueError("study inputs changed")
    qs = batch()
    catalog = query.prepare(db, qs)
    question_hash = sha(query.prompt(qs, catalog).encode())
    reference = read(ROOT / "key.json")
    rows = {}
    report = {
        "index": json.loads(db.execute("SELECT value FROM metadata WHERE key='coverage'").fetchone()[0])
    }
    for key in ("linked_notes", "other_formats"):
        report["index"].pop(key, None)
    for name in ("structured", "live", "repeat"):
        if name == "structured":
            plan = read(ROOT / "expressions.json")
            usage = {"totalTokens": 0, "turns": 0}
        else:
            rec = read(ROOT / (name + ".json"))
            if rec["questions_sha256"] != QUESTIONS or rec["usage"]["prompt_sha256"] != question_hash:
                raise ValueError("questions or layout changed")
            usage = check_usage([rec["usage"]])
            plan = rec["plan"]
        answers = query.execute(db, qs, catalog, plan)
        checksum = sha(string(answers).encode())
        by_question = {q["id"]: [item["value"] for item in answers[q["id"]]["fields"]] for q in qs}
        if name != "structured" and (checksum != rec["answers_sha256"] or by_question != rec["values"]):
            raise ValueError("recorded answers changed")
        status = Counter()
        for q in qs:
            k = q["id"]
            checks = mark(q, reference[k], {"answers": by_question[k]})
            for i, c in enumerate(checks, 1):
                status[c["status"]] += 1
                rows.setdefault((k, i), [k, i, c["field"], c["expected"]]).extend([c["actual"], c["status"]])
        checks = qualifications(answers)
        report[name] = {
            "usage": usage,
            "score": dict(status),
            "unresolved": status["abstain"],
            "wrong": status["wrong"],
            "caveatChecks": checks,
            "outputSHA256": checksum,
        }
        print(
            name,
            status,
            usage["totalTokens"],
            "tokens",
            sum(checks.values()),
            "caveats",
            [k for k in checks if not checks[k]],
        )
        if name == "structured":
            report["corpus"] = corpus(db, folder, answers)
    with (ROOT / "audit.csv").open("w", encoding="utf-8", newline="") as out:
        w = csv.writer(out, lineterminator="\n")
        w.writerow(
            ["question", "index", "field", "key"]
            + [f"{run}_{col}" for run in ("structured", "live", "repeat") for col in ("value", "status")]
        )
        w.writerows(rows.values())
    (ROOT / "summary.json").write_text(json.dumps(report, indent=2) + "\n")
    print(report["corpus"])


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("database", type=Path)
    p.add_argument("compiled", type=Path)
    args = p.parse_args()
    with facts.connect(args.database) as db:
        score(db, args.compiled)
