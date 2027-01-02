"""Generate reproducible unseen cell contrasts from raw XML, without consulting the index."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import Counter
from decimal import Decimal
from pathlib import Path
from xml.etree import ElementTree as ET

from evidencedesk import compiler, fact_query, facts
from tools.agent_study import inventory, read
from tools.fact_bench import batch

SIMPLE = re.compile(r"[−+-]?\d{1,9}(?:\.\d{1,9})?")


def candidates(xml, paper):
    article = ET.fromstring(xml)
    for el in article.iter():
        el.tag = el.tag.rsplit("}", 1)[-1]
    for i, wrap in enumerate(article.iter("table-wrap"), 1):
        grids = list(wrap.iter("table"))
        if len(grids) != 1 or grids[0].find("thead") is None:
            continue
        trs = grids[0].findall("tbody/tr")
        if len(trs) < 2 or any(
            c.get("rowspan", "1") != "1" or c.get("colspan", "1") != "1" for tr in trs for c in tr
        ):
            continue
        rows = [[" ".join("".join(c.itertext()).split()) for c in tr if c.tag in ("th", "td")] for tr in trs]
        if len({len(r) for r in rows}) != 1:
            continue
        for col in range(1, len(rows[0])):
            for ix in range(1, len(rows)):
                x, y = rows[ix - 1][col], rows[ix][col]
                if not SIMPLE.fullmatch(x) or not SIMPLE.fullmatch(y) or x == y:
                    continue
                expr = f"A{ix + 1}C{col + 1}-A{ix}C{col + 1}"
                source = f"{paper}:{i}"
                key = hashlib.sha256((source + "|" + expr).encode()).hexdigest()
                gold = Decimal(y.replace("−", "-")) - Decimal(x.replace("−", "-"))
                yield (key, source, expr, gold, x, y)


def verify(db, folder, old):
    skip = {p.split(":")[0] for q in batch() for p in q["sources"]} | set(old)
    pool = []
    for r in inventory():
        p = r["pmcid"]
        doc = compiler.load(folder / (p + ".xml.edc"))
        xml = doc.original()
        if hashlib.sha256(xml).hexdigest() != r["xml_sha256"]:
            raise ValueError("unverified corpus")
        if db.execute("SELECT sha FROM papers WHERE id=?", (p,)).fetchone()[0] != r["xml_sha256"]:
            raise ValueError("snapshot changed")
        if p not in skip:
            pool.extend(candidates(xml, p))
    selection = sorted(pool)[:1000]
    stats = Counter()
    errors = []
    for _, source, expr, gold, x, y in selection:
        try:
            t = facts.table(db, source)
            result = fact_query.calculate(db, {"A": t}, expr)
        except ValueError as exc:
            stats["unresolved"] += 1
            errors.append([source, expr, str(exc)])
        else:
            if Decimal(result["value"]) == gold and [e["literal"] for e in result["evidence"]] == [y, x]:
                stats["correct"] += 1
            else:
                stats["wrong"] += 1
                errors.append([source, expr, "value or source mismatch"])
    return {
        "pool": len(pool),
        "excluded": len(skip),
        "tested": len(selection),
        "papers": len({s.split(":")[0] for _, s, *_ in selection}),
        "tables": len({s for _, s, *_ in selection}),
        "correct": stats["correct"],
        "unresolved": stats["unresolved"],
        "wrong": stats["wrong"],
        "errors": errors,
        "model_calls": 0,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("database", type=Path)
    p.add_argument("compiled", type=Path)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    with facts.connect(args.database) as db:
        data = verify(db, args.compiled, read(Path("benchmarks/store-1000/measured.json"))["fingerprints"])
    args.out.write_text(json.dumps(data, indent=2) + "\n")
    print({k: v for k, v in data.items() if k != "errors"})
