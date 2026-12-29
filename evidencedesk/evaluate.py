"""How well did the agents do? Everything here compares what an agent proposed with what people decided."""
from __future__ import annotations

from collections import defaultdict

from . import stats
from .db import DB


def _rate(a, b):
    lo, hi = stats.wilson(a, b)
    return {"n": a, "of": b, "rate": a / b if b else None, "low": lo, "high": hi}


def agents(db: DB, review_id: int) -> list[dict]:
    """One entry per agent name. Rates carry a 95% interval, because small numbers say little."""
    out: dict[str, dict] = defaultdict(dict)
    final = {}
    for d in db.q("SELECT report_id, stage, decision, actor_type FROM screening_decisions WHERE review_id=? AND actor_type<>'agent' AND superseded_by IS NULL ORDER BY CASE actor_type WHEN 'reviewer' THEN 0 ELSE 1 END, id", (review_id,)):
        final[d["report_id"], d["stage"]] = d["decision"]
    pairs = defaultdict(list)
    for d in db.q("SELECT * FROM screening_decisions WHERE review_id=? AND actor_type='agent' AND superseded_by IS NULL", (review_id,)):
        o = out[d["actor"]]
        o["screened"] = o.get("screened", 0) + 1
        h = final.get((d["report_id"], d["stage"]))
        if h:
            pairs[d["actor"]].append((d["decision"], h, d["report_id"], d["stage"]))
    keep = ("include", "unclear")
    for a, ps in pairs.items():
        k = stats.kappa([(x in keep, y in keep) for x, y, *_ in ps])
        wanted = [p for p in ps if p[1] in keep]
        out[a]["screening"] = {"compared": len(ps), "agreement": k["agree"], "kappa": k["kappa"], "kept_what_people_kept": _rate(sum(p[0] in keep for p in wanted), len(wanted)),
                               "left_out_rightly": _rate(sum(p[0] not in keep for p in ps if p[1] not in keep), len(ps) - len(wanted)),
                               "missed": [{"report": f"RPT-{p[2]}", "stage": p[3]} for p in wanted if p[0] not in keep]}
    quotes = defaultdict(lambda: [0, 0])
    for t in ("findings", "facts", "rob_assessments", "claim_links", "screening_decisions"):
        who = "actor"
        for r in db.q(f"SELECT {who} a, passage_verified v FROM {t} WHERE review_id=? AND actor_type='agent' AND passage_verified IS NOT NULL", (review_id,)):
            quotes[r["a"]][1] += 1
            quotes[r["a"]][0] += r["v"]
    for a, (ok, n) in quotes.items():
        out[a]["quotes_found"] = _rate(ok, n)
    for t, label in (("findings", "findings"), ("facts", "facts"), ("rob_assessments", "appraisals"), ("extraction_rows", "extracted_rows")):
        c = defaultdict(lambda: defaultdict(int))
        for r in db.q(f"SELECT actor a, status s, {'edited' if t in ('findings', 'extraction_rows') else 'NULL'} e FROM {t} WHERE review_id=? AND actor_type='agent'", (review_id,)):
            c[r["a"]]["accepted" if r["s"] in ("confirmed", "verified") and not r["e"] else "corrected" if r["s"] in ("confirmed", "verified") else r["s"]] += 1
        for a, m in c.items():
            seen = m["accepted"] + m["corrected"] + m["rejected"]
            out[a][label] = {"waiting": m["proposed"], "right_first_time": _rate(m["accepted"], seen), "corrected": m["corrected"], "rejected": m["rejected"]}
    return [{"agent": a, **v} for a, v in sorted(out.items())]


def people(db: DB, review_id: int) -> list[dict]:
    """Agreement between each pair of reviewers who screened the same papers."""
    by = defaultdict(dict)
    for d in db.q("SELECT report_id, stage, decision, actor FROM screening_decisions WHERE review_id=? AND actor_type='reviewer' AND superseded_by IS NULL", (review_id,)):
        by[d["actor"]][d["report_id"], d["stage"]] = d["decision"]
    names, out = sorted(by), []
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            both = by[a].keys() & by[b].keys()
            if both:
                out.append({"a": a, "b": b, **stats.kappa([(by[a][k], by[b][k]) for k in both])})
    return out


def score_against(db: DB, review_id: int, truth_review: int, agent: str | None = None) -> dict:
    """Benchmark: compare the findings an agent took out here with the confirmed findings of a reference review that holds
    the same papers. Matched by paper, kind and label; numbers must be equal."""
    key = lambda r: r["doi"] or r["pmid"]
    ref = db.q("SELECT f.*, r.doi, r.pmid FROM findings f JOIN reports r ON r.id=f.report_id WHERE f.review_id=? AND f.status='confirmed'", (truth_review,))
    mine = db.q("SELECT f.*, r.doi, r.pmid FROM findings f JOIN reports r ON r.id=f.report_id WHERE f.review_id=?" + (" AND f.actor=?" if agent else ""), (review_id, agent) if agent else (review_id,))
    nums = ("tp", "fp", "fn", "tn", "events", "total", "value")
    pool = defaultdict(list)
    for m in mine:
        pool[key(m), m["kind"]].append(m)
    right, wrong, missed = 0, [], []
    for f in ref:
        c = pool.get((key(f), f["kind"]), [])
        hit = next((m for m in c if all(m[k] == f[k] for k in nums)), None)
        if hit:
            right += 1
            c.remove(hit)
        elif c:
            wrong.append({"finding": f["label"], "paper": key(f), "expected": {k: f[k] for k in nums if f[k] is not None}, "got": [{k: m[k] for k in nums if m[k] is not None} for m in c][:3]})
        else:
            missed.append({"finding": f["label"], "paper": key(f)})
    return {"reference": len(ref), "right": _rate(right, len(ref)), "wrong": wrong, "missed": missed, "extra": sum(map(len, pool.values()))}
