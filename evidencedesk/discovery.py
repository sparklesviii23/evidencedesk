"""Finding things: ranked passage search over everything stored, who cites whom, landmark papers, how much each search still
adds, papers already handled in other reviews, and searches that repeat on a schedule."""
from __future__ import annotations

import json
import math
import re
from collections import Counter
from datetime import datetime, timedelta, timezone

from . import findings as F
from .db import DB, loads, now
from .pooling import label_of

STOP = set("a an and are as at be by for from had has have in is it its of on or that the their this to was were with we our not but which who than then these those can may".split())


def _stem(w: str) -> str:
    for s in ("ations", "ation", "ities", "ings", "ing", "ies", "ity", "ed", "es", "s"):
        if w.endswith(s) and len(w) - len(s) >= 4:
            return w[:-len(s)]
    return w


def terms(text: str) -> list[str]:
    return [_stem(w) for w in re.findall(r"[a-z0-9]+", F.plain(text)) if w not in STOP and len(w) > 1]


def search(db: DB, review_id: int | None, query: str, limit=12, reports: list[int] | None = None) -> list[dict]:
    """BM25 over titles, abstracts and full-text paragraphs. It matches words and their stems, not meaning: an agent that
    wants meaning should ask with several wordings, separated by |, which are searched together."""
    from .fulltext import segments
    qs = [terms(q) for q in query.split("|") if terms(q)]
    if not qs:
        return []
    want = set().union(*qs)
    docs = []
    for r in db.q("SELECT id, review_id, title, abstract, year, authors_json FROM reports WHERE merged_into IS NULL" + (" AND review_id=?" if review_id else ""), (review_id,) if review_id else ()):
        if reports and r["id"] not in reports:
            continue
        parts = [("Title", r["title"], None), ("Abstract", r["abstract"], None)] + [(s["location"], s["text"], i) for i, s in enumerate(segments(db, r["id"])) if s.get("kind") != "abstract"]
        for loc, t, seg in parts:
            if t:
                ts = terms(t)
                c = Counter(x for x in ts if x in want)
                docs.append((r, loc, t, seg, c, len(ts)))
    if not docs:
        return []
    avg, n = sum(d[5] for d in docs) / len(docs), len(docs)
    df = Counter(k for d in docs for k in d[4])
    idf = {k: math.log(1 + (n - v + .5) / (v + .5)) for k, v in df.items()}

    def score(d, q):
        s = sum(idf.get(k, 0) * d[4][k] * 2.2 / (d[4][k] + 1.2 * (.25 + .75 * d[5] / avg)) for k in set(q) if d[4][k])
        return s * (1.15 if d[1] == "Title" else 1) * (.5 + .5 * len({k for k in q if d[4][k]}) / len(set(q)))
    ranked = sorted(((max(score(d, q) for q in qs), i) for i, d in enumerate(docs)), reverse=True)
    out, per = [], Counter()
    for s, i in ranked:
        r, loc, t, seg, *_ = docs[i]
        if s <= 0 or len(out) >= limit:
            break
        if per[r["id"]] >= 3:
            continue
        per[r["id"]] += 1
        at = min((m.start() for k in want for m in [re.search(r"\b" + re.escape(k), t, re.I)] if m), default=0)
        a = max(0, at - 160)
        out.append({"report": r["id"], "review_id": r["review_id"], "label": label_of(r), "location": loc, "segment": seg, "score": round(s, 2), "text": ("…" if a else "") + t[a:a + 480].strip() + ("…" if len(t) > a + 480 else "")})
    return out


# ------------------------------------------------------------------------------------------------ who cites whom
def fetch_citations(db: DB, review_id: int, reports: list[int] | None = None) -> dict:
    """Reference lists from Europe PMC, stored once per paper."""
    from .http import client
    ids = reports or [r["report_id"] for r in db.q("SELECT DISTINCT report_id FROM facts WHERE review_id=?", (review_id,))]
    by_pmid = {r["pmid"]: r["id"] for r in db.q("SELECT id, pmid FROM reports WHERE review_id=? AND merged_into IS NULL AND pmid IS NOT NULL", (review_id,))}
    by_doi = {r["doi"]: r["id"] for r in db.q("SELECT id, doi FROM reports WHERE review_id=? AND merged_into IS NULL AND doi IS NOT NULL", (review_id,))}
    got, failed = 0, []
    for rid in ids:
        r = db.one("SELECT pmid FROM reports WHERE id=? AND review_id=?", (rid, review_id))
        if not r or not r["pmid"] or db.one("SELECT 1 FROM citations WHERE from_report=? AND source='europepmc'", (rid,)):
            continue
        try:
            resp = client().get(f"https://www.ebi.ac.uk/europepmc/webservices/rest/MED/{r['pmid']}/references", params={"format": "json", "pageSize": 1000})
            resp.raise_for_status()
            refs = ((resp.json().get("referenceList") or {}).get("reference")) or []
        except Exception as e:
            failed.append(f"RPT-{rid}: {type(e).__name__}")
            continue
        for x in refs:
            pm = str(x["id"]) if x.get("source") == "MED" and x.get("id") else None
            doi = (x.get("doi") or "").lower() or None
            db.x("INSERT OR IGNORE INTO citations (review_id, from_report, to_report, to_doi, to_pmid, to_title, to_year, source, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                 (review_id, rid, by_pmid.get(pm) or by_doi.get(doi), doi, pm, x.get("title"), x.get("pubYear"), "europepmc", now()))
            got += 1
    return {"references": got, "failed": failed}


def landmarks(db: DB, review_id: int, limit=20) -> list[dict]:
    """Works that the papers in this review cite most, whether or not they are in the review themselves."""
    rows = db.q("""SELECT COALESCE(to_pmid, to_doi, to_title) k, MAX(to_title) title, MAX(to_year) year, MAX(to_pmid) pmid, MAX(to_doi) doi, MAX(to_report) report, COUNT(DISTINCT from_report) cited_by
                   FROM citations WHERE review_id=? GROUP BY k HAVING cited_by>1 ORDER BY cited_by DESC, year LIMIT ?""", (review_id, limit))
    for r in rows:
        r.pop("k")
    return rows


def frontier(db: DB, review_id: int, limit=15) -> list[dict]:
    """Words that have become more common in recent titles and abstracts than in earlier ones."""
    reps = db.q("SELECT id, title, abstract, year FROM reports WHERE review_id=? AND merged_into IS NULL AND year IS NOT NULL", (review_id,))
    if len(reps) < 20:
        return []
    ys = sorted(r["year"] for r in reps)
    cut = ys[int(len(ys) * .7)]
    new, old, where = Counter(), Counter(), {}
    nn = no = 0
    for r in reps:
        ws = re.findall(r"[a-z][a-z0-9-]+", F.plain(f"{r['title']} {r['abstract'] or ''}"))
        grams = {" ".join(ws[i:i + 2]) for i in range(len(ws) - 1) if ws[i] not in STOP and ws[i + 1] not in STOP and len(ws[i]) > 2 and len(ws[i + 1]) > 2}
        late = r["year"] >= cut
        nn, no = nn + late, no + (not late)
        (new if late else old).update(grams)
        if late:
            for g in grams:
                where.setdefault(g, []).append(r["id"])
    out = [(new[g] / nn - old[g] / max(1, no), g) for g in new if new[g] >= 3]
    return [{"phrase": g, "recent": new[g], "earlier": old[g], "since": cut, "reports": where[g][:8]} for s, g in sorted(out, reverse=True)[:limit] if s > 0.03]


def saturation(db: DB, review_id: int) -> list[dict]:
    """For each search in order: how many papers it found, how many were new, and how many of the new ones were included."""
    from .versions import _final, pack
    seen: set[int] = set()
    p = pack(db, review_id)
    fin = _final(p)
    out = []
    for run in db.q("SELECT id, substr(query_text,1,160) query, finished_at FROM search_runs WHERE review_id=? ORDER BY id", (review_id,)):
        ids = {r["rep"] for r in db.q("""SELECT DISTINCT COALESCE(rp.merged_into, rp.id) rep FROM record_hits h JOIN record_report rr ON rr.record_id=h.record_id JOIN reports rp ON rp.id=rr.report_id WHERE h.run_id=?""", (run["id"],))}
        new = ids - seen
        seen |= ids
        kept = [i for i in new if fin.get(i, {}).get("full_text") == "include" or (fin.get(i, {}).get("title_abstract") == "include" and "full_text" not in fin.get(i, {}))]
        out.append({"run": run["id"], "query": run["query"], "at": run["finished_at"], "found": len(ids), "new": len(new), "kept": len(kept)})
    return out


# --------------------------------------------------------------------------------- the same paper in other reviews
def elsewhere(db: DB, review_id: int, report_id: int) -> list[dict]:
    r = db.one("SELECT doi, pmid FROM reports WHERE id=? AND review_id=?", (report_id, review_id))
    if not r or not (r["doi"] or r["pmid"]):
        return []
    return db.q("""SELECT rp.id report, rp.review_id, rv.title review, (SELECT COUNT(*) FROM findings f WHERE f.report_id=rp.id AND f.status<>'rejected') findings,
                   (SELECT COUNT(*) FROM facts f WHERE f.report_id=rp.id AND f.superseded_by IS NULL) facts, (SELECT COUNT(*) FROM files f WHERE f.report_id=rp.id) files
                   FROM reports rp JOIN reviews rv ON rv.id=rp.review_id WHERE rp.review_id<>? AND rp.merged_into IS NULL AND ((rp.doi IS NOT NULL AND rp.doi=?) OR (rp.pmid IS NOT NULL AND rp.pmid=?))""",
                (review_id, r["doi"], r["pmid"]))


def reuse(db: DB, review_id: int, report_id: int, from_report: int, actor: str) -> dict:
    """Bring over what another review took from the same paper. It arrives as proposals; eligibility and appraisal stay
    with each review."""
    if from_report not in {x["report"] for x in elsewhere(db, review_id, report_id)}:
        raise ValueError(f"RPT-{from_report} is not the same paper in another review")
    ff = [{k: f[k] for k in ("kind", *F.FIELDS)} for f in db.q("SELECT * FROM findings WHERE report_id=? AND status<>'rejected'", (from_report,))]
    facts = {f["field"]: {k: f[k] for k in ("value", "passage", "location")} for f in db.q("SELECT * FROM facts WHERE report_id=? AND superseded_by IS NULL AND status<>'rejected'", (from_report,))}
    n = 0
    have = {x["file_id"] for x in db.q("SELECT file_id FROM text_extractions WHERE report_id=?", (report_id,))}
    if not have:
        for f in db.q("SELECT * FROM files WHERE report_id=?", (from_report,)):
            old = f.pop("id")
            new = db.insert("files", {**f, "report_id": report_id, "review_id": review_id})
            for t in db.q("SELECT * FROM text_extractions WHERE file_id=?", (old,)):
                t.pop("id")
                db.insert("text_extractions", {**t, "file_id": new, "report_id": report_id})
            n += 1
    a = F.add_facts(db, review_id, report_id, facts, actor, "agent") if facts else {"facts": []}
    b = F.add_findings(db, review_id, report_id, ff, actor, "agent") if ff else {"findings": []}
    return {"facts": len(a["facts"]), "findings": len(b["findings"]), "files": n}


# ------------------------------------------------------------------------------------------ searches that repeat
def watch(db: DB, review_id: int, query: str, every_days: int, approve: list[str] | None = None) -> dict:
    from .query.parser import parse
    parse(query)
    if not 1 <= int(every_days) <= 366:
        raise ValueError("every_days must be between 1 and 366")
    nxt = (datetime.now(timezone.utc) + timedelta(days=int(every_days))).replace(microsecond=0).isoformat()
    wid = db.insert("watches", {"review_id": review_id, "query": query, "approve_json": json.dumps(approve or []), "every_days": int(every_days), "next_at": nxt, "created_at": now()})
    return {"watch": wid, "next": nxt}


def due(db: DB) -> list[dict]:
    return db.q("SELECT * FROM watches WHERE active=1 AND next_at<=?", (now(),))


def run_watch(db: DB, w: dict) -> dict:
    """Keep the state before, search again, and leave a task when something new turned up."""
    from . import engine, versions, workspace
    rid = w["review_id"]
    nxt = (datetime.now(timezone.utc) + timedelta(days=w["every_days"])).replace(microsecond=0).isoformat()
    db.update("watches", w["id"], {"next_at": nxt})
    before = {r["id"] for r in db.q("SELECT id FROM reports WHERE review_id=? AND merged_into IS NULL", (rid,))}
    versions.snapshot(db, rid, f"Before the search of {now()[:10]}", "system", "made by a repeating search")
    run = engine.start_run(db, rid, w["query"], approve=loads(w["approve_json"], []), actor="system:watch", background=False)
    new = [r["id"] for r in db.q("SELECT id FROM reports WHERE review_id=? AND merged_into IS NULL", (rid,)) if r["id"] not in before]
    db.update("watches", w["id"], {"last_run_id": run, "last_new": len(new)})
    if new:
        workspace.add_tasks(db, rid, [{"title": f"Screen {len(new)} new paper{'s' if len(new) != 1 else ''}", "detail": "Found by a repeating search: " + ", ".join(f"RPT-{i}" for i in new[:40])}])
    return {"run": run, "new": len(new)}
