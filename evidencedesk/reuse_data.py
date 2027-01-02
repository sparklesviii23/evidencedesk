"""Index dataset identifiers in article text and numeric series in table bodies."""

import json
import math
import re
from collections import defaultdict
from decimal import Decimal
from itertools import combinations

import numpy as np

from . import compiler, facts
from .compiler import compact

SCHEMA = """
CREATE TABLE datasets(paper TEXT, sha TEXT, kind TEXT, name TEXT, ref TEXT, context TEXT,
                      PRIMARY KEY(paper,kind,name)) WITHOUT ROWID;
CREATE INDEX dataset_lookup ON datasets(kind,name);
CREATE TABLE series(id INTEGER PRIMARY KEY, paper TEXT, sha TEXT, loc TEXT, numbers TEXT);
CREATE TABLE windows(digest TEXT, series_id INTEGER, pos INTEGER);
CREATE INDEX window_lookup ON windows(digest);
"""
ACCESSION = re.compile(
    r"\b(?:GSE\d{3,9}|GSM\d{4,10}|(?:S|E|D)R[APRXS]\d{5,12}|PRJ[NED][A-Z]\d{3,10}|E-MTAB-\d{3,9}|phs\d{6}(?:\.v\d+\.p\d+)?|PXD\d{6}|GCA_\d{9}\.\d+)\b",
    re.IGNORECASE,
)
DATA_DOI = re.compile(
    r"\b10\.(?:5281/zenodo\.\d+|5061/dryad\.[\w.-]+|6084/m9\.figshare\.\d+(?:\.v\d+)?|7910/dvn/[\w-]+|17632/[a-z0-9]+\.\d+)\b",
    re.IGNORECASE,
)
# Deliberately keep benchmark names separate from unambiguous record identifiers.
NAMED = re.compile(
    r"\b(?:ImageNet(?:-1K|-21K)?|(?:MS[ -])?COCO|CIFAR-?(?:10|100)|(?:Fashion-)?MNIST|Cityscapes|PASCAL VOC(?: 20\d\d)?|KITTI|CheXpert|MIMIC-(?:III|IV)|UK Biobank|NHANES|KNHANES|TCGA-[A-Z]{2,6}|ADNI|Human Connectome Project|Open Images|Pascal3D)\b"
)
WINDOW = 6


def _index_mentions(db, paper, doc, refs, counts):
    saved = {}

    def visit(t):
        kind = facts.tag(t)
        if kind in {
            "ref-list",
            "ref",
            "sub-article",
            "permissions",
            "ack",
            "funding-group",
            "fn-group",
            "disp-quote",
            "element-citation",
            "mixed-citation",
        }:
            return
        if kind in {"p", "td", "data-title", "article-title", "accession-id"}:
            text = re.sub("[‐‑–−]", "-", facts.plain(t))
            for pattern, typ in [
                (ACCESSION, "accession"),
                (DATA_DOI, "repository-doi"),
                (NAMED, "dataset-name"),
            ]:
                for m in pattern.finditer(text):
                    name = m[0].upper()
                    if typ == "dataset-name":
                        name = re.sub(r"^MS[ -]", "", name).replace("CIFAR-", "CIFAR")
                    excerpt = text[max(0, m.start() - 80) : m.end() + 80]
                    saved.setdefault((typ, name), (refs[id(t)], excerpt))
            return
        for child in t[4]:
            visit(child)

    visit(doc.tree)
    for (typ, name), (ref, text) in saved.items():
        db.execute("INSERT INTO datasets VALUES(?,?,?,?,?,?)", (paper, doc.sha256, typ, name, ref, text))
        counts[typ] += 1


def _sequence(db, paper, sha, loc, values, counts):
    # Never join across gaps or expand merged cells into independent observations.
    if len(values) < WINDOW:
        return
    counts["runs"] += 1
    refs = [ref for num, ref in values]
    numbers = [num for num, ref in values]
    sid = db.execute(
        "INSERT INTO series(paper,sha,loc,numbers) VALUES(?,?,?,?)",
        (paper, sha, compact({**loc, "refs": refs}), compact(numbers)),
    ).lastrowid
    for pos in range(len(values) - WINDOW + 1):
        block = numbers[pos : pos + WINDOW]
        if len(set(refs[pos : pos + WINDOW])) != WINDOW or len(set(block)) < 5:
            continue
        if sorted(block) in (block, block[::-1]):
            counts["monotone_windows"] += 1
            continue
        # Compare ordered shapes independent of units, then verify every number.
        norm = max(map(abs, block))
        key = compiler.digest(compact([round(x / norm * 10000) for x in block]).encode())
        db.execute("INSERT INTO windows VALUES(?,?,?)", (key, sid, pos))
        counts["windows"] += 1


def index(db, paper, doc, counts):
    refs = {id(n._tree): n.ref for n in doc.nodes()}
    _index_mentions(db, paper, doc, refs, counts)
    for table, n in enumerate(doc.nodes("table"), 1):
        counts["tables"] += 1
        try:
            headers, body = facts.grid(n._tree, refs)
        except ValueError:
            counts["skipped_tables"] += 1
            continue
        counts["usable_tables"] += 1
        grid = []
        for row in body:
            cells = []
            for (s, ref), header in zip(row, headers, strict=True):
                value = next(facts.numbers(s, header), None)
                if value:
                    dec = Decimal(value[1])
                    if dec.is_finite() and (dec == 0 or -50 <= dec.adjusted() <= 50):
                        cells.append((float(dec), ref))
                        counts["numeric_cells"] += 1
                        continue
                cells.append(None)
            grid.append(cells)
        for orientation, lines in [("row", grid), ("column", zip(*grid, strict=True))]:
            for line, entries in enumerate(lines, 1):
                run = []
                for pos, cell in enumerate([*entries, None], 1):
                    if cell and (not run or cell[1] != run[-1][1]):
                        run.append(cell)
                    elif run:
                        loc = {"table": table, "axis": orientation, "line": line, "start": pos - len(run)}
                        _sequence(db, paper, doc.sha256, loc, run, counts)
                        run = []


def _point(row, i, n):
    _, paper, sha, loc, _ = row
    detail = json.loads(loc)
    refs = detail.pop("refs")
    detail["start"] += i
    return dict(paper=paper, sha256=sha, **detail, refs=refs[i : i + n])


def _permutations(db, add, counts):
    """Whole-run multiset matches can survive sorting or a permutation of the original rows."""
    groups = defaultdict(list)
    for row in db.execute("SELECT * FROM series ORDER BY id"):
        values = json.loads(row[4])
        if len(set(values)) < 8 or sum(not x.is_integer() for x in values) < 4:
            continue
        counts["order_independent_runs"] += 1
        groups[tuple(sorted(values))].append(row)
    for values, rows in groups.items():
        if len(rows) > 64:
            counts["busy_multisets"] += 1
            continue
        for a, b in combinations(rows, 2):
            if a[1] == b[1] or json.loads(a[4]) == json.loads(b[4]):
                continue
            add("reordered-values", {"length": len(values)}, [_point(r, 0, len(values)) for r in (a, b)])


def match(db, add, counts):
    for typ, name, total in db.execute(
        "SELECT kind,name,count(*) FROM datasets GROUP BY kind,name HAVING count(*)>1 ORDER BY kind,name"
    ):
        rows = db.execute(
            "SELECT paper,sha,ref,context FROM datasets WHERE kind=? AND name=? ORDER BY paper", (typ, name)
        )
        add(typ, {"name": name}, [{"paper": p, "sha256": s, "ref": r, "context": c} for p, s, r, c in rows])
    _permutations(db, add, counts)
    covered = defaultdict(list)
    for key, n in db.execute(
        "SELECT digest,count(*) FROM windows GROUP BY digest HAVING count(*)>1 ORDER BY digest"
    ):
        if n > 64:
            counts["busy_numeric_buckets"] += 1
            continue
        rows = list(
            db.execute(
                "SELECT s.*,w.pos FROM windows w JOIN series s ON s.id=w.series_id WHERE w.digest=? ORDER BY s.id,w.pos",
                (key,),
            )
        )
        for left, right in combinations(rows, 2):
            if left[1] == right[1]:
                continue
            sid, t = left[0], right[0]
            i, j = left[-1], right[-1]
            overlap = (sid, t, i - j)
            if any(start <= i and i + WINDOW <= stop for start, stop in covered[overlap]):
                continue
            a, b = json.loads(left[4]), json.loads(right[4])
            x, y = np.array(a[i : i + WINDOW]), np.array(b[j : j + WINDOW])
            factor = float((x @ y) / (x @ x))
            if not 1e-8 < factor < 1e8 or not np.allclose(x * factor, y, atol=0, rtol=2e-6):
                continue

            def fits(k, l, factor=factor, a=a, b=b):
                return math.isclose(factor * a[k], b[l], rel_tol=2e-6)

            while i > 0 and j > 0 and fits(i - 1, j - 1):
                i -= 1
                j -= 1
            length = WINDOW
            while i + length < len(a) and j + length < len(b) and fits(i + length, j + length):
                length += 1
            covered[overlap].append((i, i + length))
            exact = a[i : i + length] == b[j : j + length]
            add(
                "equal-values" if exact else "scaled-values",
                {"length": length, "factor": factor, "from_paper": left[1]},
                [_point(left[:-1], i, length), _point(right[:-1], j, length)],
            )
