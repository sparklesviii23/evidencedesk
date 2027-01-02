"""Small, auditable consistency tests. Absence of a hit never certifies a paper."""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

from . import compiler

SCHEMA = """
CREATE TABLE audit_papers(paper TEXT PRIMARY KEY, coverage TEXT, signals TEXT);
CREATE TABLE audit_hits(paper TEXT, category TEXT, rule TEXT, detail TEXT);
CREATE INDEX audit_lookup ON audit_hits(paper,category);
CREATE INDEX audit_rules ON audit_hits(category,rule);
"""
PRIORITY = ("publication", "numbers", "images")
NUMBER = r"[+−-]?(?:\d+(?:\.\d+)?|\.\d+)"
RATIO = re.compile(
    r"(?<![\w.,/])(\d{1,9})\s*(?:/|out of |of )\s*(\d{1,9})"
    r"(?:\s+(?:participants|patients|cases|samples|subjects|people|individuals|students))?"
    r"\s*\(\s*(\d{1,4}(?:\.\d{1,9})?)\s*%\s*\)",
    re.IGNORECASE,
)
P = re.compile(rf"(?<![\w/-])p(?:[ -]?value)?\s*=\s*({NUMBER})(?![\w%]|\.\d)", re.IGNORECASE)
STAT = re.compile(
    r"\b(?:p[ -]?value|significan\w*|statistic\w*|probabilit\w*|correlat\w*|t-test|ANOVA|CI|χ2|x2)\b", re.IGNORECASE
)
CI = re.compile(
    rf"\b(?:\d{{1,3}}(?:\.\d+)?\s*%\s*)?(?:CI|confidence interval)\s*[:=,]?\s*[\[(]?\s*({NUMBER})\s*(?:,|to|–|—)\s*({NUMBER})(?![\w%]|\.\d)",
    re.IGNORECASE,
)
LABEL = re.compile(r"^\s*(?:\[\s*retracted\s*\]|retracted(?:\s+article)?\s*[:\-])", re.IGNORECASE)
SCALAR = re.compile(rf"({NUMBER})[*†‡]*")
DOMAINS = {
    "p-value-range": (r"p(?:[ -]?value)?", 0, 1),
    "correlation-range": (r"(?:(?:pearson|spearman)(?:'s)?\s+(?:r|rho|correlation(?: coefficient)?))", -1, 1),
    "negative-spread": (r"(?:sd|standard deviation|standard error)", 0, None),
}


def _decimal(s):
    return Decimal(s.replace("−", "-"))


def _in_text(text, ref, check):
    # Only test literal, local operands. Never assume a denominator from another row.
    for m in RATIO.finditer(text):
        if re.search(
            r"\b(?:weighted|adjusted|estimated)\b",
            text[max(0, m.start() - 120) : m.end() + 60],
            re.IGNORECASE,
        ):
            continue
        a, b, p = m.groups()
        pct = Decimal(p)
        n, d = int(a), int(b)
        tolerance = Decimal(5).scaleb(pct.as_tuple().exponent - 1)
        bad = d == 0 or n > d or pct > 100 or abs(100 * n - pct * d) > tolerance * d
        check(
            "count-percent",
            bad,
            ref=ref,
            literal=m[0],
            expected=str(round(Decimal(n) * 100 / d, 8)) if d else None,
        )
    for m in P.finditer(text):
        context = text[max(0, m.start() - 120) : m.end() + 45]
        if re.match(r"\s*(?:[x×*·+]|,\d|%|(?:[kμnm]?W|kN|N|nm|mm|Hz|Pa)\b)", text[m.end() :]):
            continue
        if not STAT.search(context) and (
            "." not in m[1] or re.search(r"(?:[/\\]\s*|[$])$", text[: m.start()])
        ):
            continue
        check("p-value-range", not 0 <= _decimal(m[1]) <= 1, ref=ref, literal=m[0])
    for m in CI.finditer(text):
        check("interval-order", _decimal(m[1]) > _decimal(m[2]), ref=ref, literal=m[0])


def article(doc, coverage, add):
    def check(rule, bad, **detail):
        coverage[rule] += 1
        if bad:
            add("numbers", rule, **detail)

    def visit(t):
        tag = t[0].rsplit("}", 1)[-1]
        if tag in {
            "ref-list",
            "element-citation",
            "mixed-citation",
            "ref",
            "sub-article",
            "front-stub",
            "permissions",
            "related-object",
            "disp-quote",
        }:
            return
        if tag in {"p", "td", "th", "article-title", "related-article"}:
            attrs = t[1]
            text = " ".join("".join(compiler._content(t)).split())
            ref = refs[id(t)]
            if tag == "article-title":
                coverage["titles"] += 1
                if LABEL.match(text):
                    add("publication", "retracted-label", ref=ref)
            elif tag == "related-article":
                link = attrs.get("related-article-type", "")
                # A retraction notice pointing back at an article is not itself retracted.
                if link in {"retraction-forward", "correction-forward", "expression-of-concern-forward"}:
                    add(
                        "publication",
                        link,
                        ref=ref,
                        target=attrs.get("{http://www.w3.org/1999/xlink}href", "")[:300],
                    )
                elif link == "commentary" and any(
                    child[0].split("}")[-1] == "article-title"
                    and re.fullmatch(
                        r"Findings? of Research Misconduct\.?",
                        " ".join("".join(compiler._content(child)).split()),
                        re.IGNORECASE,
                    )
                    for child in t[4]
                ):
                    add(
                        "publication",
                        "linked-misconduct-notice",
                        ref=ref,
                        target=attrs.get("{http://www.w3.org/1999/xlink}href", "")[:300],
                    )
                return
            elif not any(c[0].split("}")[-1] in {"table-wrap", "table", "p", "fig"} for c in t[4]):
                _in_text(text, ref, check)
        for child in t[4]:
            visit(child)

    refs = {id(n._tree): n.ref for n in doc.nodes()}
    coverage["xml"] += 1
    visit(doc.tree)


def table(headers, body, source, coverage, add):
    for j, header in enumerate(headers):
        if (
            header.strip().lower() == "p"
            and len({"C", "O", "Si", "Mg", "Ca", "Na", "Fe"} & set(headers)) >= 2
        ):
            continue
        for rule, (pattern, lo, hi) in DOMAINS.items():
            if not re.fullmatch(pattern, header.strip(), re.IGNORECASE):
                continue
            for i, row in enumerate(body, 1):
                literal, ref = row[j]
                match = SCALAR.fullmatch(literal.strip())
                if match:
                    x = _decimal(match[1])
                    coverage[rule] += 1
                    if x < lo or (hi is not None and x > hi):
                        add(
                            "numbers",
                            rule,
                            source=source,
                            ref=ref,
                            cell=[i, j + 1],
                            header=header,
                            literal=literal,
                        )


def _links(source):
    path = Path(source) / "manifest.json"
    if not path.is_file():
        return {}
    files = json.loads(path.read_text(encoding="utf-8"))["files"]
    ids = defaultdict(set)
    for f in files:
        if f.get("format") == "xml" and f.get("report_id") is not None:
            ids[f["report_id"]].add(Path(f["archive"]).stem)
    links = defaultdict(set)
    for f in files:
        if f.get("format") == "pdf":
            links[f["archive"]].update(ids[f.get("report_id")])
    return {name: next(iter(group)) for name, group in links.items() if len(group) == 1}


class Index:
    def __init__(self, source, images=True):
        self.links = _links(source)
        self.images = images
        self.coverage = defaultdict(Counter)
        self.hits = defaultdict(list)
        self.identical = defaultdict(list)

    def inspect(self, db, doc):
        paper = doc.path.stem.removesuffix(".xml")
        if doc.format == "pdf":
            paper = self.links.get(doc.path.name, doc.path.stem.removesuffix(".pdf"))
        if doc.format not in {"xml", "pdf"}:
            return
        coverage = self.coverage[paper]

        def add(category, rule, **detail):
            self.hits[paper].append((category, rule, dict(sha256=doc.sha256, **detail)))

        if doc.format == "xml":
            doc.original()  # verify the preserved bytes before attributing a signal
            article(doc, coverage, add)
            for s, h, b, warning in db.execute(
                "SELECT source,headers,body,warning FROM grids WHERE paper=?", (paper,)
            ):
                if warning:
                    coverage["skipped_tables"] += 1
                else:
                    table(json.loads(h), json.loads(b), s, coverage, add)
            return
        coverage["pdf"] += 1
        first = next(doc.nodes("page"), None)
        if first and re.search(r"(?m)^\s*RETRACTED(?: ARTICLE)?\s*$", first.text):
            add("publication", "pdf-retracted-label", page=1)
        if not self.images:
            coverage["images_disabled"] += 1
            return
        from . import figure_checks

        data = doc.original()
        try:
            stats, hits, hashes = figure_checks.scan(data)
        except (RuntimeError, ValueError):
            coverage["pdf_errors"] += 1
            return
        coverage.update(stats)
        for hit in hits:
            add("images", **hit)
        for sha, loc in hashes:
            self.identical[sha].append((paper, dict(sha256=doc.sha256, **loc)))

    def finish(self, db, counts):
        # Store only one peer per occurrence, even for frequently repeated artwork.
        for digest, locations in self.identical.items():
            if len(locations) < 2:
                continue
            # One PDF page can refer to an image many times through clipping.
            # Retain counts, suppress tiny artwork and very common publisher marks.
            w, h = locations[0][1]["size"]
            if min(w, h) < 150 or max(w, h) > 5 * min(w, h) or len({p for p, _ in locations}) >= 8:
                for p, _ in locations:
                    self.coverage[p]["small_or_common_repeats"] += 1
                continue
            unique = {}
            for p, loc in locations:
                key = p, loc["sha256"], loc["page"]
                if key in unique:
                    self.coverage[p]["same_page_repeats"] += 1
                unique[key] = p, loc
            locations = list(unique.values())
            if len(locations) < 2:
                continue
            for idx, (paper, loc) in enumerate(locations):
                peer, other = locations[(idx + 1) % len(locations)]
                self.hits[paper].append(
                    (
                        "images",
                        "identical-raster",
                        dict(
                            **loc,
                            pixel_sha256=digest,
                            occurrences=len(locations),
                            peer=dict(paper=peer, **other),
                        ),
                    )
                )
        for paper, c in self.coverage.items():
            hits = self.hits[paper]
            signals = Counter(rule for _, rule, _ in hits)
            db.execute(
                "INSERT INTO audit_papers VALUES(?,?,?)",
                (paper, compiler.compact(c), compiler.compact(signals)),
            )
            db.executemany(
                "INSERT INTO audit_hits VALUES(?,?,?,?)",
                [(paper, k, r, compiler.compact(d)) for k, r, d in hits],
            )
            counts["checked_papers"] += 1
            counts["image_objects_scanned"] += c["scanned"]
            if hits:
                counts["papers_with_signals"] += 1


def _present(db):
    return bool(
        db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='audit_papers'").fetchone()
    )


def brief(db, paper):
    if not _present(db):
        return {"state": "not-indexed"}
    row = db.execute("SELECT coverage,signals FROM audit_papers WHERE paper=?", (paper,)).fetchone()
    if not row:
        return {"state": "not-indexed"}
    c, signals = map(json.loads, row)
    return {
        "state": "review" if signals else "no-signal",
        "signals": signals,
        "numeric_tests": sum(c.get(k, 0) for k in (*DOMAINS, "count-percent", "interval-order")),
        "images_scanned": c.get("scanned", 0),
    }


def compile_question(question):
    if question is None:
        return list(PRIORITY)
    if not question.strip() or len(question) > 1000:
        raise ValueError("supply a short integrity question")
    patterns = {
        "publication": r"retract\w*|correct(?:ed|ions?)|notices?|withdraw\w*|expressions? of concern",
        "numbers": r"numbers?|statistics?|counts?|percent\w*|proportion\w*|p[ -]?values?|confidence intervals?|intervals?|correlations?|sd|arithmetic|add up",
        "images": r"imag\w*|figures?|photos?|panels?|micrographs?|pictures?|pixels?|blots?|rasters?",
    }
    selected = [
        key
        for key, pattern in patterns.items()
        if re.search(r"\b(?:" + pattern + r")\b", question, re.IGNORECASE)
    ]
    if not selected and not re.search(
        r"\b(?:fake|fabricat\w*|fraud\w*|integrity|genuine|real|reliable)\b", question, re.IGNORECASE
    ):
        raise ValueError("ask about publication labels, numbers or figures")
    return selected or list(PRIORITY)


def audit_path(source, paper=None, question=None, limit=5, offset=0):
    """Direct scans use disposable private storage. A cached snapshot avoids all parsing."""
    from tempfile import TemporaryDirectory

    from . import facts

    path = Path(source)
    if path.suffix.lower() not in {".pdf", ".nxml", ".xml", ".edc"}:
        with facts.connect(path) as db:
            return report(db, paper, question, limit, offset)
    tests = compile_question(question)
    with TemporaryDirectory(prefix="evidencedesk-") as tmp:
        archive = path
        if path.suffix.lower() != ".edc":
            archive = Path(tmp) / (path.name + ".edc")
            compiler.compile_bytes(path.read_bytes(), path.name, archive)
        snapshot = Path(tmp) / "checks.sqlite"
        facts.build(archive, snapshot, images="images" in tests)
        with facts.connect(snapshot) as db:
            return report(db, paper, question, limit, offset)


def report(db, paper=None, question=None, limit=5, offset=0):
    if not _present(db):
        raise ValueError("rebuild this snapshot to index integrity signals")
    if not 1 <= limit <= 100 or offset < 0:
        raise ValueError("use limit 1–100 and a nonnegative offset")
    tests = compile_question(question)
    clause = "category IN (" + ",".join("?" for _ in tests) + ")"
    values = tests.copy()
    if paper is not None:
        clause += " AND paper=?"
        values.append(paper)
    rows = db.execute(
        "SELECT coverage FROM audit_papers" + (" WHERE paper=?" if paper is not None else ""),
        (paper,) if paper is not None else (),
    )
    coverage = Counter()
    tested = Counter()
    papers = 0
    for row in rows:
        c = json.loads(row[0])
        coverage.update(c)
        if c.get("titles") or c.get("pdf"):
            tested["publication"] += 1
        if any(c.get(k) for k in (*DOMAINS, "count-percent", "interval-order")):
            tested["numbers"] += 1
        if c.get("scanned"):
            tested["images"] += 1
        papers += 1
    if not papers:
        raise ValueError("no papers indexed for that selection")
    query = " FROM audit_hits WHERE " + clause
    rules = dict(db.execute("SELECT rule,count(*)" + query + " GROUP BY rule", values))
    flagged = db.execute("SELECT count(DISTINCT paper)" + query, values).fetchone()[0]
    rows = db.execute(
        "SELECT paper,rule,detail"
        + query
        + " ORDER BY CASE category WHEN 'publication' THEN 0 WHEN 'numbers' THEN 1 ELSE 2 END, paper,rowid LIMIT ? OFFSET ?",
        (*values, limit, offset),
    )
    hits = [dict(paper=p, rule=rule, **json.loads(d)) for p, rule, d in rows]
    return {
        "checks": tests,
        "papers_with_checks": {k: tested[k] for k in tests},
        "papers": papers,
        "review_papers": flagged,
        "signals": rules,
        "coverage": dict(coverage),
        "matches": hits,
        "remaining": max(0, sum(rules.values()) - offset - len(hits)),
        "interpretation": "Screening signals only. Missing evidence and no matches do not establish authenticity.",
        "total_tokens": 0,
        "model_calls": 0,
    }
