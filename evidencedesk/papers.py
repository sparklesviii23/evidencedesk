"""Rebuildable local passage index. No model, embeddings or source-code execution."""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from collections import defaultdict
from contextlib import closing, contextmanager
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from . import fulltext, integrity

SCHEMA = """
CREATE TABLE IF NOT EXISTS docs(report INTEGER PRIMARY KEY, stamp TEXT, problem TEXT);
CREATE VIRTUAL TABLE IF NOT EXISTS blocks USING fts5(
    text, report UNINDEXED, seq UNINDEXED, ref UNINDEXED, location UNINDEXED,
    kind UNINDEXED, section UNINDEXED, file_id UNINDEXED, method UNINDEXED,
    segment UNINDEXED, start UNINDEXED, tokenize='porter unicode61'
);
"""


def _digest(obj):
    return hashlib.sha256(json.dumps(obj, ensure_ascii=False).encode()).hexdigest()


def _pieces(text):
    """Split at sentence or word boundaries, retaining offsets into the original segment."""
    pos = 0
    while pos < len(text):
        end = min(len(text), pos + 360)
        if end < len(text):
            stops = list(re.finditer(r"(?<=[.!?])\s+", text[pos:end]))
            cut = pos + stops[-1].start() if stops else text.rfind(" ", pos, end)
            if cut > pos:
                end = cut
        part = text[pos:end]
        if part.strip():
            yield pos + len(part) - len(part.lstrip()), part.strip()
        pos = end
        while pos < len(text) and text[pos].isspace():
            pos += 1


def _blocks(review, report, segments):
    rep = report["id"]
    seq = 0
    for i, s in enumerate(segments, -2):
        if i >= 0 and s.get("kind") in {"title", "abstract"} and s["text"] == report[s["kind"]]:
            continue  # identical metadata already has a citable row
        for start, text in _pieces(s["text"] or ""):
            fields = (s["location"], s.get("kind"), s.get("section"), s.get("file_id"),
                      s.get("method"), i, start)
            key = _digest([review, rep, *fields, text])[:12]
            yield (text, rep, seq, f"{rep}.{seq}.{key}", *fields)
            seq += 1


def _sync(db, review, index):
    if not db.one("SELECT 1 FROM reviews WHERE id=?", (review,)):
        raise ValueError("review not found")
    reports = {r["id"]: r for r in db.q("SELECT * FROM reports WHERE review_id=? AND merged_into IS NULL ORDER BY id", (review,))}
    files = defaultdict(list)
    for row in db.q("""SELECT t.report_id,t.id,t.file_id,t.segments_path,t.status,t.method,
                              f.sha256,f.kind,f.original_name FROM text_extractions t JOIN files f ON f.id=t.file_id
                       WHERE f.review_id=? ORDER BY t.id""", (review,)):
        try:
            st = Path(row["segments_path"]).stat()
            row["stat"] = (st.st_size, st.st_mtime_ns)
        except (OSError, TypeError):
            row["stat"] = None
        files[row["report_id"]].append(row)
    old = {r["report"]: r["stamp"] for r in index.execute("SELECT report,stamp FROM docs")}
    updates = 0
    for rep in old.keys() - reports.keys():
        index.execute("DELETE FROM blocks WHERE report=?", (rep,))
        index.execute("DELETE FROM docs WHERE report=?", (rep,))
    for rep, r in reports.items():
        stamp = _digest([r["title"], r["abstract"], files[rep]])
        if old.get(rep) == stamp:
            continue
        chunks = [dict(kind=k, text=r[k], location=k.capitalize(), method="metadata") for k in ("title", "abstract")]
        problem = "partial" if any(f["status"] in ("partial", "failed") for f in files[rep]) else None
        try:
            chunks.extend(fulltext.segments(db, rep))
        except (OSError, ValueError, TypeError, KeyError):
            problem = "unreadable"
        if rep in old:
            index.execute("DELETE FROM blocks WHERE report=?", (rep,))
        index.executemany("INSERT INTO blocks VALUES(?,?,?,?,?,?,?,?,?,?,?)", _blocks(review, r, chunks))
        index.execute("INSERT OR REPLACE INTO docs VALUES(?,?,?)", (rep, stamp, problem))
        updates += 1
    return reports, updates


@contextmanager
def opened(db, review):
    path = Path(f"{db.path}.papers-v1-{review}.sqlite")
    if not path.exists():
        path.touch(mode=0o600, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=30)) as index:
        index.row_factory = sqlite3.Row
        try:
            index.executescript(SCHEMA)
        except sqlite3.OperationalError as e:
            if "fts5" in str(e):
                raise ValueError("paper search needs SQLite FTS5") from e
            raise
        with index:
            index.execute("BEGIN IMMEDIATE")
            reports, changed = _sync(db, review, index)
        yield index, reports, changed


def scan(db, review, out=None, refresh=False):
    """Index once, check each active report and optionally stream JSON Lines locally."""
    with opened(db, review) as (index, reports, changed):
        checks = integrity.inspect_many(db, reports.values(), refresh)
        problems = {r[0]: r[1] for r in index.execute("SELECT report,problem FROM docs WHERE problem IS NOT NULL")}
        if out:
            # Never truncate an existing path or silently make a world-readable copy.
            import os
            with open(out, "x", encoding="utf-8", opener=lambda path, flags: os.open(path, flags, 0o600)) as f:
                for row in index.execute("SELECT * FROM blocks ORDER BY report,seq"):
                    rep = row["report"]
                    r = reports[rep]
                    f.write(json.dumps(dict(row, review=review, doi=r["doi"], pmid=r["pmid"], check=checks[rep],
                                            problem=problems.get(rep)), ensure_ascii=False) + "\n")
        return {"reports": len(reports), "reindexed": changed,
                "passages": index.execute("SELECT count(*) FROM blocks").fetchone()[0],
                "extraction_warnings": problems,
                "flagged": {i: x["flags"] for i, x in checks.items() if x["flags"]},
                "titles_unknown": sum(x["title"] == "unknown" for x in checks.values()),
                "updates_unknown": sum(x["updates"] == "unknown" for x in checks.values()),
                "unresolved": sum(x["state"] != "found" or x["stale"] for x in checks.values())}


def _query(q):
    if len(q) > 400:
        raise ValueError("use at most 400 characters of keywords")
    groups = []
    for group in q.split("|"):
        words = re.findall(r"[^\W_]+", group)
        if words:
            groups.append("(" + " AND ".join(f'"{w}"' for w in words) + ")")
    if not groups:
        raise ValueError("give words to search for")
    return " OR ".join(groups)


def _get(index, ref, report=None):
    if not re.fullmatch(r"[1-9]\d{0,14}\.\d{1,15}\.[0-9a-f]{12}", ref):
        raise ValueError("invalid passage reference")
    rep, seq, _ = ref.split(".")
    row = index.execute("SELECT * FROM blocks WHERE report=? AND seq=? AND ref=?",
                        (int(rep), int(seq), ref)).fetchone()
    if not row or (report is not None and row["report"] != report):
        raise ValueError("stale passage or wrong report/review; search again")
    return row


def resolve(db, review, report, facts, findings):
    """Expand references before proposing anything. The usual quote and arithmetic checks still apply."""
    facts = {k: dict(v) if isinstance(v, dict) else v for k, v in (facts or {}).items()}
    findings = [dict(f) for f in findings or []]
    items = [v for v in [*facts.values(), *findings] if isinstance(v, dict) and "ref" in v]
    if items:
        with opened(db, review) as (index, _, _):
            for item in items:
                if "passage" in item or "location" in item:
                    raise ValueError("use ref alone or passage and location")
                row = _get(index, item.pop("ref"), report)
                item.update(passage=row["text"], location=row["location"])
    return facts, findings


# Templates are data. Only this fixed numeric slot is interpreted. All other
# characters, including punctuation used in regular expressions, are literal.
_NUMBER = (r"(?<![\w.,+\-−–/^×])(?P<number>[+−-]?"
           r"(?:(?:\d{1,3}(?:,\d{3})++|\d++)(?:\.\d++)?|\.\d++)"
           r"(?:[eE][+−-]?\d{1,6}+)?)(?!\w|[.,]\d)")
_BREAK = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"“])")


def _template(pattern):
    pattern = " ".join(pattern.split())
    if not pattern or len(pattern) > 160 or pattern.count("{n}") > 1:
        raise ValueError("use a literal phrase up to 160 characters with at most one {n}")
    if re.search(r"[{}]", pattern.replace("{n}", "")):
        raise ValueError("only {n} is a supported slot")
    if re.search(r"\w\{n\}|\{n\}\w", pattern):
        raise ValueError("separate {n} from words with spaces or punctuation")
    parts = pattern.split("{n}")
    expr = _NUMBER.join(re.escape(p).replace(r"\ ", r"\s++") for p in parts)
    if pattern[0].isalnum():
        expr = r"(?<!\w)" + expr
    if pattern[-1].isalnum():
        # A literal unit must not silently match the numerator of a compound unit.
        expr += r"(?!\w|\s*[/·^⁻])" if len(parts) == 2 else r"(?!\w)"
    words = re.findall(r"[^\W_]+", " ".join(parts))
    return re.compile(expr), " ".join(words)


def _sentences(text):
    """Preserve the exact extraction, including uncertainty, units and negation."""
    start = 0
    for at in _BREAK.finditer(text):
        # Keep common abbreviations and authors' initials with what follows.
        if re.search(r"(?:\b[A-Z]|\b(?:Fig|Eq|Dr|Mr|Ms|vs|al|No|e\.g|i\.e))\.$", text[:at.start()]):
            continue
        yield text[start:at.start()]
        start = at.end()
    yield text[start:]


@dataclass(frozen=True)
class Match:
    report: int
    ref: str
    location: str
    text: str
    number: Decimal | None
    status: str
    method: str


class PaperLibrary:
    """One review snapshot for a batch of trusted Python queries. Open with library()."""

    def __init__(self, db, index, reports):
        self.db, self.index, self.reports = db, index, reports
        self.warnings = dict(index.execute("SELECT report,problem FROM docs WHERE problem IS NOT NULL"))
        self._checks = {}

    def _where(self, query, report, words=""):
        clauses, params = [], []
        if report is not None:
            if report not in self.reports:
                raise ValueError("report not found in this review")
            clauses.append("report=?")
            params.append(report)
        terms = [_query(q) for q in (query, words) if q]
        if terms:
            clauses.append("blocks MATCH ?")
            params.append(" AND ".join(f"({t})" for t in terms))
        return " AND ".join(clauses) or "1", params

    def count(self, query="", *, report=None):
        """Count lexical hits before pagination. No source text or registry requests."""
        where, params = self._where(query, report)
        row = self.index.execute(f"SELECT count(DISTINCT report), count(*) FROM blocks WHERE {where}", params).fetchone()
        return dict(reports=row[0], passages=row[1],
                    extraction_warnings=len(self.warnings) if report is None else int(report in self.warnings))

    def _sentences_matching(self, pattern, query, report, offset):
        if offset < 0:
            raise ValueError("offset must be nonnegative")
        rx, words = _template(pattern)
        if not words and not query and report is None:
            raise ValueError("include a word in the template, supply query or choose a report")
        where, params = self._where(query, report, words)
        rows = self.index.execute(f"SELECT * FROM blocks WHERE {where} ORDER BY rowid", params)
        for row in rows:
            for sentence in _sentences(row["text"]):
                matches = list(rx.finditer(sentence))
                if not matches:
                    continue
                if offset:
                    offset -= 1
                    continue
                yield row, sentence, matches

    def _status(self, rep):
        if rep not in self._checks:
            check = integrity.inspect_report(self.db, self.reports[rep])
            self._checks[rep] = integrity.label(check)
            if rep in self.warnings:
                self._checks[rep] += f" extraction:{self.warnings[rep]}"
        return self._checks[rep]

    def matches(self, pattern, *, query="", report=None):
        """Stream one candidate per literal match. A ref identifies the whole parent passage."""
        for row, sentence, matches in self._sentences_matching(pattern, query, report, 0):
            rep = row["report"]
            for match in matches:
                raw = match.groupdict().get("number")
                number = Decimal(raw.replace(",", "").replace("−", "-")) if raw else None
                yield Match(rep, row["ref"], row["location"], sentence, number, self._status(rep), row["method"])

    def render(self, pattern, query, report, limit, budget, offset):
        from .agent import SRC
        if pattern == "count":
            if offset:
                raise ValueError("count uses all matches, omit offset")
            return json.dumps(self.count(query, report=report), separators=(",", ":"))
        out, seen, n = SRC, set(), 0
        for row, sentence, _ in self._sentences_matching(pattern, query, report, offset):
            if n == limit:
                return out + f"\nMore at offset={offset + n}"
            rep = row["report"]
            status = "" if rep in seen else f" {self._status(rep)}"
            loc = " ".join(row["location"].split())[:110]
            tag = " OCR" if "ocr" in row["method"] else ""
            line = f"\n{row['ref']} [{loc}{tag}{status}] {json.dumps(sentence, ensure_ascii=False)}"
            if len(out) + len(line) > budget - 40:
                if not n:
                    return "Raise budget to read the matching sentence with its citation."
                return out + f"\nMore at offset={offset + n}"
            seen.add(rep)
            out += line
            n += 1
        if not n:
            problems = len(self.warnings) if report is None else int(report in self.warnings)
            return "No literal match. Try a broader query." + (f" {problems} extraction warnings." if problems else "")
        return out


@contextmanager
def library(review_id):
    """Synchronize once for a batch of local reads. Reopen after changing the review."""
    from . import service
    db = service.db()
    with opened(db, service._id(review_id)) as (index, reports, _):
        yield PaperLibrary(db, index, reports)


def search(db, review, query="", report=None, ref=None, limit=3, budget=1100, offset=0, select=None):
    """Bound the complete response, including provenance. Never cut a quote in half."""
    from .agent import SRC
    if not 200 <= budget <= 8000 or not 1 <= limit <= 20 or offset < 0:
        raise ValueError("budget 200..8000 characters, limit 1..20, offset >= 0")
    if ref and (query or offset or select is not None):
        raise ValueError("use ref alone for surrounding passages")
    with opened(db, review) as (index, reports, _):
        if report is not None and report not in reports:
            raise ValueError("report not found in this review")
        if select is not None:
            if not isinstance(select, str):
                raise ValueError("select must be a phrase or count")
            return PaperLibrary(db, index, reports).render(select, query, report, limit, budget, offset)
        if ref:
            center = _get(index, ref, report)
            rows = index.execute("""SELECT * FROM blocks WHERE report=? AND file_id IS ?
                                  ORDER BY abs(seq-?),seq LIMIT ?""",
                                 (center["report"], center["file_id"], center["seq"], limit))
        else:
            where, params, order = [], [], "report, seq"
            if query:
                where.append("blocks MATCH ?")
                params.append(_query(query))
                order = "rank, report, seq"
            elif report is None:
                where.append("kind='title'")
            if report is not None:
                where.append("report=?")
                params.append(report)
            rows = index.execute("SELECT * FROM blocks WHERE " + " AND ".join(where)
                                 + " ORDER BY " + order + " LIMIT ? OFFSET ?", (*params, limit + 1, offset))
        hits = list(rows)
        warnings = dict(index.execute("SELECT report,problem FROM docs WHERE problem IS NOT NULL"))
    out, seen, n = SRC, set(), 0
    for row in hits[:limit]:
        rep = row["report"]
        head = ""
        if rep not in seen:
            check = integrity.inspect_report(db, reports[rep])
            head = f"\nRPT-{rep} {integrity.label(check)}"
            if rep in warnings:
                head += f" extraction:{warnings[rep]}"
            seen.add(rep)
        loc = " ".join(row["location"].split())[:110]
        tag = " OCR" if "ocr" in row["method"] else ""
        line = f"{head}\n{row['ref']} [{loc}{tag}] {json.dumps(row['text'], ensure_ascii=False)}"
        if len(out) + len(line) > budget - 40:
            if not n:
                return (out + head + "\nRaise budget to read this passage.")[:budget]
            if ref:
                continue
            break
        out += line
        n += 1
    if not hits:
        return "No match. Try synonyms with |." + (f" {len(warnings)} reports have extraction issues." if warnings else "")
    if n < len(hits):
        out += "\nRaise budget for context." if ref else f"\nMore at offset={offset + n}"
    return out[:budget]
