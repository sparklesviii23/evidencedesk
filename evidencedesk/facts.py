"""Index source statements and table measurements without a model.

The database is an immutable snapshot. Citation handles are the same as the
compiled source. Numbers in prose stay with their sentences, not free scalars.
"""

from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter
from contextlib import contextmanager
from decimal import Decimal
from pathlib import Path

from . import compiled, compiler
from .compiler import compact

SCHEMA = """
CREATE TABLE papers(id TEXT PRIMARY KEY, sha TEXT UNIQUE, title TEXT, warnings TEXT);
CREATE TABLE claims(paper TEXT, ref TEXT, kind TEXT, text TEXT);
CREATE TABLE grids(source TEXT PRIMARY KEY, paper TEXT, ref TEXT, label TEXT, caption TEXT,
                   notes TEXT, headers TEXT, body TEXT, warning TEXT);
CREATE TABLE facts(source TEXT, r INTEGER, c INTEGER, part TEXT, value TEXT, unit TEXT, ref TEXT,
                   PRIMARY KEY(source,r,c,part)) WITHOUT ROWID;
CREATE TABLE annotations(paper TEXT, origin TEXT, note TEXT);
CREATE TABLE metadata(key TEXT PRIMARY KEY, value TEXT);
"""
NUMBER = r"[+\-−]?(?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|\.\d+)(?:[eE][+\-−]?\d+)?"
CELL = re.compile(
    rf"(?P<main>{NUMBER})\s*(?P<percent>%?)\s*"
    rf"(?:(?:±\s*(?P<spread>{NUMBER}))|"
    rf"[\[(]\s*(?P<second>{NUMBER})\s*(?P<inner>%?)"
    rf"(?:\s*(?:–|—|-|to|,)\s*(?P<upper>{NUMBER}))?\s*[\])])?"
    rf"\s*(?:[*†‡]+)?"
)
LIMIT = re.compile(
    r"\b(?:limitation[s]?|small sample|generaliz\w*|self.report\w*|cross.sectional|"
    r"confound\w*|interpret\w* with caution|cannot|retrospective|uncertain\w*|"
    r"observational|non.inferiority|pilot study|potential bias)\b",
    re.IGNORECASE,
)
RELATION = re.compile(
    r"\b(?:associat\w+|correlat\w+|predict\w+|compar\w+|higher|lower|increas\w+|"
    r"decreas\w+|differ\w+|versus|improv\w+|mediat\w+)\b",
    re.IGNORECASE,
)
UNITS = re.compile(
    r"(?<![\w])(?:mA\s*cm[−-]2|kg[· ]m[−-][23]|kg/m[23²³]|MPa|kPa|Pa|mmHg|m/s|cm/s|m2\s*g[−-]1|cm3\s*g[−-]1|Å|°C|°|"
    r"nm|mm|cm|kg|mg|mL|ppm|ppb|eV|mV|dB|years?|weeks?|days?|[Hh]ours?|seconds?|"
    r"GB|MB|ms|fps|kN|km[2²])(?!\w)"
)


def tag(t):
    return t[0].rsplit("}", 1)[-1]


def plain(t):
    return " ".join("".join(compiler._content(t)).split())


def child_text(t, name):
    return " ".join(plain(c) for c in t[4] if tag(c) == name)


def grid(w, refs):
    tables = [t for t in compiler._walk(w) if tag(t) == "table"]
    if len(tables) != 1:
        raise ValueError("need one machine-readable table")
    table = tables[0]
    heads = {
        id(t)
        for section in table[4]
        if tag(section) == "thead"
        for t in compiler._walk(section)
        if tag(t) == "tr"
    }
    rows = [t for t in compiler._walk(table) if tag(t) == "tr"]
    if not rows:
        raise ValueError("no table rows")
    cells = {}
    width = 0
    nh = 0
    for i, row in enumerate(rows):
        cols = [c for c in row[4] if tag(c) in {"td", "th"}]
        if id(row) in heads or (not heads and i == nh and cols and all(tag(c) == "th" for c in cols)):
            nh += 1
        j = 0
        for c in cols:
            while (i, j) in cells:
                j += 1
            rs = int(c[1].get("rowspan", "1"))
            cs = int(c[1].get("colspan", "1"))
            if not (1 <= rs <= len(rows) - i and 1 <= cs <= 256 - j) or len(cells) + rs * cs > 150000:
                raise ValueError("invalid or oversized table span")
            text = plain(c)
            data = [text, refs[id(c)]]
            for a in range(i, i + rs):
                for b in range(j, j + cs):
                    if (a, b) in cells:
                        raise ValueError("overlapping table spans")
                    cells[a, b] = data
            j += cs
            width = max(width, j)
    if not nh or nh == len(rows) or len(cells) != len(rows) * width:
        raise ValueError("header missing or irregular table")
    # Some publishers place a second level of text-only CI labels in tbody.
    while nh < len(rows) - 1:
        labels = [cells[nh, j][0] for j in range(width) if cells[nh, j][0]]
        if not labels or not all(
            re.fullmatch(r"(?:llci|ulci|lower|upper)(?: bound)?", s, re.IGNORECASE) for s in labels
        ):
            break
        nh += 1
    headers = [
        " / ".join(dict.fromkeys(cells[i, j][0] for i in range(nh) if cells[i, j][0])) for j in range(width)
    ]
    body = [[cells[i, j] for j in range(width)] for i in range(nh, len(rows))]
    return headers, body


def numbers(text, header):
    m = CELL.fullmatch(text.strip())
    if not m:
        return
    if ("(" in text) != (")" in text) or ("[" in text) != ("]" in text):
        return
    header = re.sub(r"\b\d+(?:\.\d+)?\s*%\s*(?:CI|confidence interval)", "", header, flags=re.IGNORECASE)
    u = UNITS.search(header)
    unit = "%" if m["percent"] or "%" in header else u[0] if u else ""
    if re.fullmatch(r"p(?:[ -]?value)?(?:\s*\*)?", header.strip(), re.IGNORECASE):
        unit = "p-value"
    if not unit and re.search(
        r"\b(?:auc|f1[- ]?score|precision|recall|sensitivity|specificity)\b", header, re.IGNORECASE
    ):
        # A score above one might use a 0–100 scale. Preserve the printed
        # number and leave its scale open unless the publisher specifies it.
        score = Decimal(m["main"].replace("−", "-").replace(",", ""))
        if 0 <= score <= 1:
            unit = "proportion"

    def num(raw):
        return str(Decimal(raw.replace("−", "-").replace(",", "")))

    yield "main", num(m["main"]), unit
    if m["spread"]:
        yield "spread", num(m["spread"]), unit
    if m["upper"]:
        yield "lo", num(m["second"]), unit
        yield "hi", num(m["upper"]), unit
    elif m["second"]:
        yield "second", num(m["second"]), "%" if m["inner"] else unit


def measure_header(header, label):
    """Keep condition labels such as 'Group (10 mm)' distinct from the measurement."""
    header = re.sub(
        r"\(\s*\d+(?:\.\d+)?\s*(?:mm|cm|kg|mg|days?|years?|[Hh]ours?|GB|MB|ms|fps|kN|km[2²])\s*\)",
        "",
        header,
    )
    if re.fullmatch(r"(?:p(?:[ -]?value)?\s*\*?|count|sample size|n)", header.strip(), re.IGNORECASE):
        return header
    if not UNITS.search(header):
        header += " " + " ".join(re.findall(r"\(([^()]+)\)", label))
    return header


def index_document(db, doc, counts):
    paper = doc.path.stem.removesuffix(".xml")
    if ":" in paper:
        raise ValueError("use source filenames without colons")
    refs = {id(n._tree): n.ref for n in doc.nodes()}
    title = next((n.plain for n in doc.nodes("title")), "")
    db.execute("INSERT INTO papers VALUES (?,?,?,?)", (paper, doc.sha256, title, compact(doc.warnings)))
    counts["papers"] += 1

    def visit(t, *, author_comment=False):
        kind = tag(t)
        if kind == "sub-article":
            # Replies can quote reviewers. Keep them out of the article's claims.
            if t[1].get("article-type") == "author-comment":
                for child in t[4]:
                    if tag(child) == "body":
                        visit(child, author_comment=True)
            return
        if kind in {"ref-list", "front-stub", "permissions", "table-wrap"}:
            return
        if kind == "p":
            content = t[2] + "".join(
                ("".join(compiler._content(c)) if tag(c) not in {"table-wrap", "fig"} else "") + c[3]
                for c in t[4]
            )
            for s in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9])", " ".join(content.split())):
                if not s:
                    continue
                roles = []
                if LIMIT.search(s):
                    roles.append("limitation")
                if RELATION.search(s):
                    roles.append("relationship")
                if re.search(r"\d", s):
                    roles.append("quantity")
                if author_comment:
                    roles = ["author-comment"] if "limitation" in roles else []
                if not roles:
                    continue
                db.execute("INSERT INTO claims VALUES (?,?,?,?)", (paper, refs[id(t)], ",".join(roles), s))
                counts["statements"] += 1
                counts.update(roles)
            return
        for c in t[4]:
            visit(c, author_comment=author_comment)

    visit(doc.tree)
    for n, w in enumerate((t for t in compiler._walk(doc.tree) if tag(t) == "table-wrap"), 1):
        key = f"{paper}:{n}"
        caption = child_text(w, "caption")
        notes = "\n".join(plain(c) for f in w[4] if tag(f) == "table-wrap-foot" for c in f[4]) or child_text(
            w, "table-wrap-foot"
        )
        markers = {}
        for cell in compiler._walk(w):
            if tag(cell) in {"td", "th"}:
                for x in compiler._walk(cell):
                    if tag(x) == "xref" and x[1].get("ref-type") == "table-fn" and plain(x):
                        markers[refs[id(cell)]] = plain(x)
        warning = ""
        try:
            headers, body = grid(w, refs)
        except ValueError as exc:
            headers, body, warning = [], [], str(exc)
            counts["skipped_tables"] += 1
        db.execute(
            "INSERT INTO grids VALUES (?,?,?,?,?,?,?,?,?)",
            (
                key,
                paper,
                refs[id(w)],
                child_text(w, "label"),
                caption,
                notes,
                compact(headers),
                compact(body),
                warning,
            ),
        )
        if warning:
            continue
        counts["usable_tables"] += 1
        for i, row in enumerate(body, 1):
            for j, (s, ref) in enumerate(row, 1):
                numeric = s.removesuffix(markers[ref]).strip() if ref in markers else s
                header = measure_header(headers[j - 1], row[0][0] if j > 1 else "")
                for part, value, unit in numbers(numeric, header):
                    db.execute(
                        "INSERT INTO facts VALUES (?,?,?,?,?,?,?)", (key, i, j, part, value, unit, ref)
                    )
                    counts["components"] += 1


def build(source, out, store=None, *, images=True):
    """Build a private snapshot. Only completed databases carry the version marker."""
    from . import paper_checks

    checks = paper_checks.Index(source, images)
    with compiler._create(out):
        pass
    db = sqlite3.connect(out)
    counts = Counter()
    try:
        db.executescript(SCHEMA + paper_checks.SCHEMA)
        with db:
            for doc in compiled.documents(source):
                if doc.format == "xml":
                    index_document(db, doc, counts)
                else:
                    counts["other_formats"] += 1
                checks.inspect(db, doc)
            if not checks.coverage:
                raise ValueError("no XML or PDF sources")
            checks.finish(db, counts)
            db.execute("CREATE INDEX claims_paper ON claims(paper)")
            if store:
                from .evidence_store import VERSION, digest, open_store

                with open_store(store, preview=True) as saved:
                    if saved is None:
                        raise ValueError("evidence store missing")
                    for signature, row in saved.execute("SELECT signature,entry FROM readings"):
                        e = json.loads(row)
                        scope = e["fingerprints"]
                        links = list(scope)
                        if not scope and e.get("title_counts"):
                            inventory = db.execute("SELECT id,sha FROM papers ORDER BY id").fetchall()
                            identity = [sorted(e["question"].items()), inventory, e["title_counts"]]
                            if any(
                                signature == digest([VERSION, e["model"], mode, *identity])
                                for mode in (True, False)
                            ):
                                links = ["*"]
                        if not links or not all(
                            db.execute("SELECT sha FROM papers WHERE id=?", (p,)).fetchone() == (sha,)
                            for p, sha in scope.items()
                        ):
                            continue
                        for p in links:
                            for text in e["reply"].get("caveats", []):
                                db.execute(
                                    "INSERT INTO annotations VALUES (?,?,?)", (p, e["question"]["id"], text)
                                )
                                counts["linked_notes"] += 1
            db.executemany(
                "INSERT INTO metadata VALUES (?,?)", [("schema", "1"), ("coverage", compact(counts))]
            )
    finally:
        db.close()
    return dict(counts)


@contextmanager
def connect(path):
    db = sqlite3.connect(Path(path).absolute().as_uri() + "?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA trusted_schema=OFF")
        row = db.execute("SELECT value FROM metadata WHERE key='schema'").fetchone()
        if not row or row[0] != "1":
            raise ValueError("incomplete or incompatible fact snapshot")
        yield db
    finally:
        db.close()


def find(db, term, *, paper=None, kind=None, limit=5):
    if not term.strip() or not 1 <= limit <= 100:
        raise ValueError("provide a term and limit 1–100")
    where = "instr(lower(text),lower(?)) AND (? IS NULL OR paper=?) AND (? IS NULL OR instr(kind,?))"
    args = (term, paper, paper, kind, kind)
    total = db.execute("SELECT count(*) FROM claims WHERE " + where, args).fetchone()[0]
    hits = db.execute("SELECT * FROM claims WHERE " + where + " LIMIT ?", (*args, limit))
    return {"total": total, "matches": [dict(r) for r in hits]}


def table(db, source):
    row = db.execute(
        "SELECT g.*,p.sha,p.title FROM grids g JOIN papers p ON p.id=g.paper WHERE source=?", (source,)
    ).fetchone()
    if not row:
        raise ValueError("unknown table " + source)
    if row["warning"]:
        raise ValueError(source + " " + row["warning"])
    t = dict(row)
    for k in ("body", "headers"):
        t[k] = json.loads(t[k])
    return t


def layout(t):
    """Row labels and column paths for a planner. Do not copy entire measurement columns."""
    rows = []
    for row in t["body"]:
        labels = []
        for j, (s, _) in enumerate(row):
            h = t["headers"][j]
            if (
                j
                and list(numbers(s, h))
                and not (j <= 2 and re.search("ratio|dose|age|level", h, re.IGNORECASE))
            ):
                break
            if s and s not in labels:
                labels.append(s[:90])
            if j >= 2:
                break
        rows.append(" / ".join(labels))
    return {
        "columns": {i: s for i, s in enumerate(t["headers"], 1)},
        "rows": {i: s for i, s in enumerate(rows, 1)},
    }
