"""Exploratory live second read. Select questions by abstention only, without using the answer key."""

import argparse
import re
from pathlib import Path

from evidencedesk import compiler
from tools.agent_census import ask
from tools.agent_study import ROOT, inventory, mark, prompt, read, string


def wider(doc):
    """Complete abstracts, results and findings paragraphs, all table rows with captions and notes."""
    lines = []

    def tag(t):
        return t[0].rsplit("}", 1)[-1]

    def render(t):
        return " ".join("".join(compiler._content(t)).split())

    def visit(tree, selected=False):
        name = tag(tree)
        if name in {"ref-list", "sub-article"}:
            return
        if name == "abstract":
            lines.append("Abstract " + render(tree))
            return
        if name == "sec":
            heading = next((render(c) for c in tree[4] if tag(c) == "title"), "")
            selected = selected or bool(
                re.search(
                    r"result|finding|outcome", heading + " " + tree[1].get("sec-type", ""), re.IGNORECASE
                )
            )
            if selected:
                lines.append(heading)
        if name == "table-wrap":
            for t in tree[4]:
                if tag(t) in {"label", "caption"}:
                    lines.append(render(t))
            for t in compiler._walk(tree):
                if tag(t) == "tr":
                    lines.append(" | ".join(render(cell) for cell in t[4] if tag(cell) in {"td", "th"}))
                elif tag(t) == "table-wrap-foot":
                    lines.append(render(t))
            return
        if name == "p" and selected:
            line = tree[2] + "".join(
                ("".join(compiler._content(c)) if tag(c) not in {"table-wrap", "fig"} else "") + c[3]
                for c in tree[4]
            )
            lines.append(" ".join(line.split()))
        for child in tree[4]:
            visit(child, selected)

    visit(doc.tree)
    return "\n".join(lines)


def run(first, output):
    output.mkdir(mode=0o700, parents=True, exist_ok=True)
    records = []
    titles = {}
    for row in inventory():
        pmc = row["pmcid"]
        doc = compiler.load(f"compiled/{pmc}.xml.edc")
        if doc.sha256 != row["xml_sha256"]:
            raise ValueError("checksum mismatch")
        titles[pmc] = next(doc.nodes("title")).plain
    for q in read(ROOT / "questions.json"):
        name = q["id"]
        prior = read(first / (name + "-compiled.json"))["answer"]["answers"]
        gaps = [i + 1 for i, v in enumerate(prior) if v is None]
        if not gaps:
            continue
        if q["select"]:
            entries = [
                [p, t, wider(compiler.load(f"compiled/{p}.xml.edc"))]
                for p, t in titles.items()
                if any(w in t.casefold() for w in q["select"])
            ]
        else:
            entries = list(titles.items())
        response = ask(name + "-recheck", prompt(q, entries), output)
        new = response["answer"]["answers"]
        merged = [x if x is not None else y for x, y in zip(prior, new, strict=True)]
        records.append(dict(id=name, gaps=gaps, merged=merged, **response))
    key = read(ROOT / "key.json")
    for record in records:
        q = next(q for q in read(ROOT / "questions.json") if q["id"] == record["id"])
        record["checks"] = mark(q, key[q["id"]]["expected"], {"answers": record["merged"]})
    (output / "graded.jsonl").write_text("".join(string(r) + "\n" for r in records))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--first", type=Path, default=Path("runs"))
    p.add_argument("--out", type=Path, default=Path("recheck"))
    args = p.parse_args()
    run(args.first, args.out)
