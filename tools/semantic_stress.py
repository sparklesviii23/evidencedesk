"""Generate paired English prompts from the original XML, independently of the fact index."""

import argparse
import itertools
import re
from collections import Counter
from decimal import Decimal
from pathlib import Path
from xml.etree import ElementTree as ET

from evidencedesk import compiler
from tools.agent_study import inventory, plain, read, sha

ROOT = Path("benchmarks/semantic-1000")
SIMPLE = re.compile(r"[−+-]?\d{1,9}(?:\.\d{1,9})?")


def examples(xml, paper):
    article = ET.fromstring(xml)
    for el in article.iter():
        el.tag = el.tag.rsplit("}", 1)[-1]
    title = plain(article.find(".//article-title"))
    if not title or len(title) > 330:
        return
    for i, wrap in enumerate(article.iter("table-wrap"), 1):
        headers = wrap.findall("table/thead/tr")
        trs = wrap.findall("table/tbody/tr")
        if (
            len(headers) != 1
            or len(trs) < 2
            or any(
                x.get("colspan", "1") != "1" or x.get("rowspan", "1") != "1"
                for tr in headers + trs
                for x in tr
            )
        ):
            continue
        header, *rows = [[plain(c) for c in tr if c.tag in ("td", "th")] for tr in headers + trs]
        if not header or any(len(row) != len(header) for row in rows):
            continue
        labels = Counter(row[0] for row in rows)
        for j, h in enumerate(header[1:], 1):
            if header.count(h) > 1:
                continue
            for k, (a, b) in enumerate(itertools.pairwise(rows), 1):
                x, y = a[j], b[j]
                if not SIMPLE.fullmatch(x) or not SIMPLE.fullmatch(y) or x == y:
                    continue
                if any(labels[s] != 1 for s in (a[0], b[0])):
                    continue
                if not all(s and len(s) <= 90 for s in [a[0], b[0], h]) or re.search(
                    '["“”]', title + h + a[0] + b[0]
                ):
                    continue
                if not all(re.search(r"[^\W\d_]", s) for s in (a[0], b[0], h)):
                    continue
                source = f"{paper}:{i}"
                expr = f"A{k + 1}C{j + 1}-A{k}C{j + 1}"
                rank = sha(f"english-v1|{source}|{expr}".encode())
                value = Decimal(y.replace("−", "-")) - Decimal(x.replace("−", "-"))
                cases = {}
                for mode, quote in [("plain", ""), ("quoted", '"')]:
                    col, left, right = [quote + s + quote for s in (h, b[0], a[0])]
                    cases[mode] = f'In "{title}", what was {col} for {left} minus that for {right}?'
                yield (
                    rank,
                    cases,
                    {"source": source, "expression": expr, "value": str(value), "literals": [y, x]},
                )


def generate(compiled, out, *, fresh=False):
    skip = set(read(Path("benchmarks/store-1000/measured.json"))["fingerprints"])
    skip.update(
        s.split(":")[0] for q in read(Path("benchmarks/facts-1000/questions.json")) for s in q["sources"]
    )
    skip.update(s.split(":")[0] for s in read(ROOT / "key.json")["caveats"])
    pool = []
    for r in inventory():
        p = r["pmcid"]
        if p in skip:
            continue
        xml = compiler.load(compiled / (p + ".xml.edc")).original()
        if sha(xml) != r["xml_sha256"]:
            raise ValueError("unverified corpus")
        pool.extend(examples(xml, p))
    selection = sorted(pool)[:1000]
    if fresh:
        # A second split excludes every paper sampled in the first one.
        used = {gold["source"].split(":")[0] for _, _, gold in selection}
        skip.update(used)
        pool = [row for row in pool if row[2]["source"].split(":")[0] not in used]
        selection = sorted(pool)[:1000]
    if not selection:
        raise ValueError("insufficient sample")
    out.mkdir(mode=0o700)
    for mode in ("plain", "quoted", "key"):
        data = [gold if mode == "key" else cases[mode] for _, cases, gold in selection]
        with compiler._create(out / (mode + ".json")) as f:
            f.write(compiler.compact(data).encode())
    print(
        {
            "pool": len(pool),
            "excluded": len(skip),
            "papers": len({g["source"].split(":")[0] for _, _, g in selection}),
            "tables": len({g["source"] for _, _, g in selection}),
        }
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiled", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--fresh", action="store_true")
    args = parser.parse_args()
    generate(args.compiled, args.out, fresh=args.fresh)
