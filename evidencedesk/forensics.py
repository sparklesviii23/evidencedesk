"""Private cross-paper reuse index. No transfer, external API or inference step."""

import json
import sqlite3
from collections import Counter
from contextlib import closing, contextmanager
from pathlib import Path

from . import compiled, compiler, paper_checks, reuse_data, reuse_images
from .compiler import compact

VERSION = "reuse-v1"
SCHEMA = """
CREATE TABLE meta(version TEXT, summary TEXT);
CREATE TABLE inputs(sha TEXT PRIMARY KEY,paper TEXT,format TEXT,coverage TEXT);
CREATE INDEX inputs_by_paper ON inputs(paper);
CREATE TABLE findings(id INTEGER PRIMARY KEY,rule TEXT,detail TEXT);
CREATE TABLE members(finding INTEGER, paper TEXT, src TEXT, PRIMARY KEY(finding,paper)) WITHOUT ROWID;
CREATE INDEX member_lookup ON members(paper,finding);
CREATE INDEX finding_lookup ON findings(rule,id);
"""
RULES = (
    "exact-image",
    "similar-image",
    "overlapping-image",
    "accession",
    "repository-doi",
    "dataset-name",
    "equal-values",
    "scaled-values",
    "reordered-values",
)
NOTE = "Check artwork, benchmarks and disclosed reuse in context. This screen cannot establish authenticity or intent."


@contextmanager
def connect(path):
    uri = Path(path).resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        row = db.execute("SELECT version FROM meta").fetchone()
        if not row or row[0] != VERSION:
            raise ValueError("incomplete or incompatible forensic index")
        yield db


def _cached(db, previous, paper, sha):
    if previous is None:
        return
    row = previous.execute("SELECT coverage FROM inputs WHERE sha=? AND format='pdf'", (sha,)).fetchone()
    if not row:
        return
    features = previous.execute("SELECT loc,pixel,thumb,words FROM raster WHERE sha=? ORDER BY id", (sha,))
    db.executemany("INSERT INTO raster VALUES(NULL,?,?,?,?,?,?)", ((paper, sha, *rec) for rec in features))
    return json.loads(row[0])


def _build(db, source, previous, figures):
    links = paper_checks._links(source)
    db.executescript(
        SCHEMA + reuse_data.SCHEMA + reuse_images.SCHEMA + "CREATE INDEX raster_source ON raster(sha);"
    )
    counts = Counter(windows=0, fingerprinted=0, pdf=0, xml=0)
    paths = {}
    rules = Counter()
    for doc in compiled.documents(source):
        if doc.format not in {"xml", "pdf"}:
            counts["unsupported"] += 1
            continue
        raw = doc.original()
        if doc.sha256 in paths:
            counts["duplicate_sources"] += 1
            continue
        paper = doc.path.stem.removesuffix("." + doc.format)
        if doc.format == "pdf":
            paper = links.get(doc.path.name, paper)
            paper = paper.removesuffix(".xml")
        if not paper:
            raise ValueError("missing paper identifier")
        paths[doc.sha256] = doc.path
        sub = Counter()
        if doc.format == "xml":
            reuse_data.index(db, paper, doc, sub)
            if figures is not None:
                reuse_images.linked(db, Path(figures) / paper, paper, doc, sub, paths, previous)
            if sub["windows"]:
                counts["papers_with_windows"] += 1
        else:
            cached = _cached(db, previous, paper, doc.sha256)
            if cached is None:
                reuse_images.index(db, paper, doc.sha256, raw, sub)
            else:
                counts["reused_pdf_indexes"] += 1
                sub.update(cached)
        counts[doc.format] += 1
        counts.update(sub)
        db.execute("INSERT INTO inputs VALUES(?,?,?,?)", (doc.sha256, paper, doc.format, compact(sub)))
    if not paths:
        raise ValueError("no compiled XML or PDF")
    counts["papers"] = db.execute("SELECT count(DISTINCT paper) FROM inputs").fetchone()[0]
    counts["papers_with_images"] = db.execute("SELECT count(DISTINCT paper) FROM raster").fetchone()[0]

    def add(rule, detail, locations):
        if len({s["paper"] for s in locations}) < 2:
            raise ValueError("expected separate papers")
        ident = db.execute("INSERT INTO findings(rule,detail) VALUES(?,?)", (rule, compact(detail))).lastrowid
        db.executemany(
            "INSERT INTO members VALUES(?,?,?)", ((ident, m["paper"], compact(m)) for m in locations)
        )
        rules[rule] += 1

    reuse_data.match(db, add, counts)
    reuse_images.match(db, paths, add, counts)
    summary = {
        "coverage": dict(counts),
        "groups": {k: rules[k] for k in RULES},
        "interpretation": NOTE,
        "model_calls": 0,
        "model_tokens": 0,
    }
    db.execute("INSERT INTO meta VALUES(?,?)", (VERSION, compact(summary)))
    return summary


def build(source, out, previous=None, figures=None):
    from contextlib import nullcontext

    if figures is not None and not Path(figures).is_dir():
        raise ValueError("linked figure directory not found")
    with connect(previous) if previous else nullcontext() as old:
        with compiler._create(out):
            pass
        try:
            with closing(sqlite3.connect(out)) as db, db:
                return _build(db, source, old, figures)
        except BaseException:
            Path(out).unlink(missing_ok=True)
            raise


def query(db, *, paper=None, rule=None, limit=5, offset=0, focus=False):
    if not 0 <= limit <= 100 or offset < 0:
        raise ValueError("use a limit of 0–100 and a nonnegative offset")
    if rule and rule not in RULES:
        raise ValueError("unknown forensic rule")
    sql = " FROM findings f"
    params = []
    where = []
    if paper:
        if not db.execute("SELECT 1 FROM inputs WHERE paper=?", (paper,)).fetchone():
            raise ValueError("paper not indexed")
        sql += " JOIN members m ON m.finding=f.id"
        where.append("m.paper=?")
        params.append(paper)
    if rule:
        where.append("f.rule=?")
        params.append(rule)
    if focus:
        where.append("f.rule != 'dataset-name' AND json_extract(f.detail,'$.layout_hint') IS NULL")
    if where:
        sql += " WHERE " + " AND ".join(where)
    total = db.execute("SELECT count(*)" + sql, params).fetchone()[0]
    result = []
    for i, typ, detail in db.execute(
        "SELECT f.*" + sql + " ORDER BY f.id LIMIT ? OFFSET ?", (*params, limit, offset)
    ):
        hits = db.execute("SELECT src FROM members WHERE finding=? ORDER BY paper=? DESC,paper", (i, paper))
        result.append(
            {"id": i, "rule": typ, **json.loads(detail), "sources": [json.loads(r[0]) for r in hits]}
        )
    answer = {"total": total, "remaining": max(0, total - offset - len(result)), "matches": result}
    if not paper and not rule and not focus:
        answer.update(json.loads(db.execute("SELECT summary FROM meta").fetchone()[0]))
    else:
        answer.update(interpretation=NOTE, model_calls=0, model_tokens=0)
    return answer
