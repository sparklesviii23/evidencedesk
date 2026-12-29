"""Claims: careful sentences the evidence is meant to support, each tied to the findings and passages behind it.

Kept here: links in both directions, certainty (GRADE), how many independent investigations stand behind a claim,
gaps, the adoption matrix, and the scan that looks for things that do not add up. The scan is plain arithmetic and
text comparison. Every flag it raises can be opened, answered or dismissed."""
from __future__ import annotations

import json
import math
import re
from collections import defaultdict

from . import findings as F
from .db import DB, loads, now
from .studies import study_map

STAGES = ["Analytical performance", "Clinical accuracy", "Clinical usefulness", "Patient outcomes", "Speed and workflow", "Cost"]
HOW = ("supports", "partly", "against", "context")
CERTAINTY = ["very low", "low", "moderate", "high"]
ADOPTION_PARTS = ["Need", "Analytical performance", "Clinical accuracy", "Clinical usefulness", "Turnaround", "Staff and workflow",
                  "Cost", "Regulation and quality", "Data governance", "Fairness"]
RATINGS = ("in place", "partial", "missing", "not assessed")


def get(db: DB, review_id: int, claim_id: int) -> dict:
    c = db.one("SELECT * FROM claims WHERE id=? AND review_id=?", (claim_id, review_id))
    if not c:
        raise ValueError(f"CLM-{claim_id} is not in this review")
    return c


def add(db: DB, review_id: int, text: str, actor: str, actor_type="agent", topic=None, stage=None, avoid=None, note=None,
        links: list[dict] | None = None) -> dict:
    if not (text or "").strip():
        raise ValueError("a claim needs text")
    if stage and stage not in STAGES:
        raise ValueError(f"stage must be one of {', '.join(STAGES)}")
    cid = db.insert("claims", {"review_id": review_id, "text": text.strip(), "topic": topic, "stage": stage, "avoid": avoid,
                               "note": note, "status": "proposed", "actor_type": actor_type, "actor": actor,
                               "created_at": now(), "updated_at": now()})
    try:
        res = link(db, review_id, cid, links or [], actor, actor_type)
    except ValueError:
        db.x("DELETE FROM claim_links WHERE claim_id=?", (cid,))
        db.x("DELETE FROM claims WHERE id=?", (cid,))
        raise
    return {"claim": f"CLM-{cid}", **res, "wording": wording(db, review_id, cid)}


def link(db: DB, review_id: int, claim_id: int, links: list[dict], actor: str, actor_type="agent") -> dict:
    """links: [{how, finding?|report?|analysis?, passage?, location?, why?}]"""
    get(db, review_id, claim_id)
    n = lambda x: int(re.search(r"(\d+)$", str(x)).group(1)) if x is not None else None
    ids, lost, rows = [], [], []
    for x in links:
        if x.get("how") not in HOW:
            raise ValueError(f"how must be one of {', '.join(HOW)}")
        rep, fnd, anl = n(x.get("report")), n(x.get("finding")), n(x.get("analysis"))
        if fnd:
            f = db.one("SELECT report_id, passage, location, passage_verified FROM findings WHERE id=? AND review_id=?", (fnd, review_id))
            if not f:
                raise ValueError(f"FND-{fnd} is not in this review")
            rep = f["report_id"]
            x = {"passage": f["passage"], "location": f["location"], **{k: v for k, v in x.items() if v}}
        elif rep:
            F._report(db, review_id, rep)
        elif anl:
            if not db.one("SELECT 1 FROM analysis_runs WHERE id=? AND review_id=?", (anl, review_id)):
                raise ValueError(f"ANL-{anl} is not in this review")
        else:
            raise ValueError("a link needs a finding, a report or an analysis")
        rows.append((x, rep, fnd, anl))
    for x, rep, fnd, anl in rows:
        at = F.locate(db, rep, x.get("passage")) if rep else {"verified": None, "location": None}
        i = db.insert("claim_links", {"review_id": review_id, "claim_id": claim_id, "report_id": rep, "finding_id": fnd,
                                      "analysis_id": anl, "how": x["how"], "passage": x.get("passage"),
                                      "location": x.get("location") or at["location"], "why": x.get("why"),
                                      "passage_verified": None if at["verified"] is None else int(at["verified"]),
                                      "actor_type": actor_type, "actor": actor, "created_at": now()})
        ids.append(i)
        if at["verified"] is False:
            lost.append(f"RPT-{rep}")
    if ids:
        db.update("claims", claim_id, {"updated_at": now()})
    return {"links": ids, "quotes_not_found": lost}


def unlink(db: DB, review_id: int, link_id: int) -> None:
    if not db.one("SELECT 1 FROM claim_links WHERE id=? AND review_id=?", (link_id, review_id)):
        raise ValueError(f"no link {link_id} in this review")
    db.x("DELETE FROM claim_links WHERE id=?", (link_id,))


def revise(db: DB, review_id: int, claim_id: int, actor: str, actor_type="agent", **new) -> dict:
    """New wording is a new version and has to be approved again. Earlier versions stay in the ledger."""
    c = get(db, review_id, claim_id)
    upd = {k: v for k, v in new.items() if k in ("text", "topic", "stage", "avoid", "note") and v is not None and v != c[k]}
    if not upd:
        return {"claim": f"CLM-{claim_id}", "version": c["version"], "changed": False}
    if upd.get("stage") and upd["stage"] not in STAGES:
        raise ValueError(f"stage must be one of {', '.join(STAGES)}")
    if "text" in upd:
        upd |= {"version": c["version"] + 1, "status": "proposed", "decided_by": None, "decided_at": None,
                "actor": actor, "actor_type": actor_type}
    db.update("claims", claim_id, {**upd, "updated_at": now()})
    return {"claim": f"CLM-{claim_id}", "version": upd.get("version", c["version"]), "changed": True,
            "wording": wording(db, review_id, claim_id)}


# ------------------------------------------------------------------------------------------------- wording
STRONG = [(r"\b(prov(e|es|en|ed)|definitive(ly)?|undoubtedly|guarantee[sd]?|always|never|perfect(ly)?|all patients)\b",
           "sounds certain; research rarely is"),
          (r"\b(best|superior|unmatched|gold[- ]standard|revolutionary|breakthrough|game[- ]chang\w+|only (test|method|platform))\b",
           "is a comparison or praise that needs its own evidence"),
          (r"\b(safe|effective|cost[- ]effective)\b(?! (?:to|if|when))", "is a conclusion that needs outcome or cost evidence"),
          (r"\b(100 ?%)", "is rarely true outside the sample that was tested")]
# "gave results in four hours" is about time, not about cause
CAUSAL = r"\b(cause[sd]?|lead[s]? to|led to|(?<!gave )(?<!earlier )(?<!final )(?<!test )(?<!confident )(?<!with )(?:results? in|resulted in)(?! (?:about|around|under|less|more than|time|small|large|most|some|all|\d|one|two|three|people|patients|children|adults|samples|these|groups|a few))|reduce[sd]?|improve[sd]?|prevent[s]?|save[sd]? lives|increase[sd]?)\b"


def wording(db: DB, review_id: int, claim_id: int) -> list[str]:
    """Plain rules, not judgement: words that promise more than the linked evidence can carry."""
    c = get(db, review_id, claim_id)
    t, out = c["text"], []
    if re.match(r"not (?:supported|shown|proven|established)\b", t, re.I):  # the claim itself says the evidence is not there
        return out
    for rx, why in STRONG:
        for m in re.finditer(rx, t, re.I):
            out.append(f"“{m.group(0)}” {why}")
    ls = db.q("SELECT * FROM claim_links WHERE claim_id=?", (claim_id,))
    facts = F.facts_of(db, review_id)
    designs = {(facts.get(x["report_id"], {}).get("design") or {}).get("value", "") for x in ls if x["how"] == "supports" and x["report_id"]}
    m = re.search(CAUSAL, t, re.I)
    if m and designs and not any("random" in d.lower() for d in designs):
        out.append(f"“{m.group(0)}” says one thing causes another, but no randomised trial supports this claim")
    have = set()
    for x in ls:
        have |= F._numbers(x["passage"] or "")
        if x["finding_id"]:
            f = db.one("SELECT * FROM findings WHERE id=?", (x["finding_id"],))
            have |= {float(f[k]) for k in ("tp", "fp", "fn", "tn", "events", "total", "value", "low", "high") if f[k] is not None}
            if f["kind"] == "accuracy":
                have |= {round(v * 100, d) for v in (_div(f["tp"], f["tp"] + f["fn"]), _div(f["tn"], f["tn"] + f["fp"])) if v is not None
                         for d in (0, 1)}
        if x["analysis_id"]:
            r = db.one("SELECT result_json FROM analysis_runs WHERE id=?", (x["analysis_id"],))
            have |= _all_numbers(loads(r["result_json"], {}) if r else {})
    for v in sorted(F._numbers(re.sub(r"\b(19|20)\d\d\b", " ", t))):
        if v > 10 or v != int(v):
            if not any(math.isclose(v, h, rel_tol=1e-6) or math.isclose(v, round(h), rel_tol=1e-9) or math.isclose(v, round(h, 1), rel_tol=1e-9)
                       for h in have):
                out.append(f"the number {v:g} is not in any passage, finding or analysis linked to this claim")
    if not [x for x in ls if x["how"] in ("supports", "partly")]:
        out.append("nothing is linked in support yet")
    return out


def _div(a, b):
    return a / b if b else None


def _all_numbers(o) -> set[float]:
    if isinstance(o, dict):
        return set().union(*map(_all_numbers, o.values())) if o else set()
    if isinstance(o, list):
        return set().union(*map(_all_numbers, o)) if o else set()
    if isinstance(o, (int, float)) and not isinstance(o, bool) and math.isfinite(o):
        return {float(o), round(o * 100, 1), float(round(o * 100))} if abs(o) <= 1 else {float(o)}
    return set()


# ------------------------------------------------------------------------------------------------ certainty
DOWN = ("bias", "inconsistency", "indirectness", "imprecision", "publication")
UP = ("large_effect", "dose_response", "confounding_against")


def grade(db: DB, review_id: int, claim_id: int, start: str, ratings: dict, actor: str, actor_type="agent") -> dict:
    """GRADE. start: high | low. ratings: {bias: {down: 0|1|2, why}, ..., large_effect: {up: 0|1|2, why}}. The final
    level is computed here from the ratings, never taken from the caller."""
    get(db, review_id, claim_id)
    if start not in ("high", "low"):
        raise ValueError("start must be high (randomised trials, or sound accuracy studies) or low (other observational evidence)")
    level, clean = 3 if start == "high" else 1, {}
    for k in DOWN:
        r = ratings.get(k)
        if r is None:
            raise ValueError(f"rate every reason for lowering certainty; '{k}' is missing")
        r = r if isinstance(r, dict) else {"down": r}
        d = int(r.get("down", 0))
        if d not in (0, 1, 2):
            raise ValueError(f"{k}.down must be 0, 1 or 2")
        if d and not (r.get("why") or "").strip():
            raise ValueError(f"{k}: say why certainty is lowered")
        clean[k] = {"down": d, "why": r.get("why") or ""}
        level -= d
    for k in UP:
        r = ratings.get(k)
        if r:
            u = int(r.get("up", 0))
            if u not in (0, 1, 2) or (u and not r.get("why")):
                raise ValueError(f"{k}.up must be 0, 1 or 2, with a reason")
            clean[k] = {"up": u, "why": r.get("why") or ""}
            level += u
    word = CERTAINTY[max(0, min(3, level))]
    gid = db.insert("grades", {"review_id": review_id, "claim_id": claim_id, "start": start, "ratings_json": json.dumps(clean),
                               "certainty": word, "actor_type": actor_type, "actor": actor,
                               "status": "proposed" if actor_type == "agent" else "confirmed", "created_at": now()})
    db.x("UPDATE grades SET superseded_by=? WHERE claim_id=? AND id<>? AND superseded_by IS NULL", (gid, claim_id, gid))
    return {"grade": gid, "certainty": word, "doubts": grade_doubts(db, review_id, claim_id, clean)}


def grade_doubts(db: DB, review_id: int, claim_id: int, ratings: dict) -> list[str]:
    """Where the ratings and the stored evidence seem to disagree. Hints for the person deciding."""
    s, out = support(db, review_id, claim_id), []
    if s["bias"].get("high", 0) * 2 >= max(1, sum(s["bias"].values())) and s["bias"] and not ratings["bias"]["down"]:
        out.append("half or more of the appraised studies are at high risk of bias, but certainty was not lowered for it")
    if s["how"].get("against") and not ratings["inconsistency"]["down"]:
        out.append("some evidence points the other way, but certainty was not lowered for inconsistency")
    if s["independent"] < 2 and not ratings["imprecision"]["down"]:
        out.append("only one independent investigation stands behind this, but certainty was not lowered for imprecision")
    if s["industry"] and s["industry"] == s["studies"] and not ratings["publication"]["down"] and not ratings["bias"]["down"]:
        out.append("every supporting study had the maker involved; consider bias or publication bias")
    return out


def grade_of(db: DB, claim_id: int) -> dict | None:
    g = db.one("SELECT * FROM grades WHERE claim_id=? AND superseded_by IS NULL AND status<>'rejected' ORDER BY id DESC LIMIT 1", (claim_id,))
    if g:
        g["ratings"] = loads(g.pop("ratings_json"), {})
    return g


# --------------------------------------------------------------------------------------------- independence
def _names(js) -> set[str]:
    """Surname with first initial: surnames alone would make strangers of the same common name look like one team."""
    from .dedup import surname
    out = set()
    for a in loads(js, []) or []:
        n = surname([a])
        if n:
            rest = re.sub(r"[^a-z]", "", re.sub(re.escape(n), "", str(a).lower(), count=1))
            out.add(f"{n} {rest[:1]}".strip())
    return out


def independence(db: DB, review_id: int) -> dict:
    """Which reports come from the same investigation. Certain links join reports into one group; likely overlaps are
    returned as pairs for a person to look at and count as separate until someone confirms them."""
    reps = db.q("SELECT id, title, year, authors_json, nct_ids_json, report_kind FROM reports WHERE review_id=? AND merged_into IS NULL",
                (review_id,))
    ids = [r["id"] for r in reps]
    up = {i: i for i in ids}

    def root(i):
        while up[i] != i:
            up[i] = up[up[i]]
            i = up[i]
        return i
    joined, maybe = [], []

    def join(a, b, why):
        if a in up and b in up:
            if root(a) != root(b):
                up[root(b)] = root(a)
            joined.append({"a": a, "b": b, "why": why})
    smap = study_map(db, review_id)
    by_study = defaultdict(list)
    for r in ids:
        if smap.get(r) and smap[r] > 0:
            by_study[smap[r]].append(r)
    for sid, rs in by_study.items():
        for b in rs[1:]:
            join(rs[0], b, f"linked to the same study (STU-{sid})")
    for cl in db.q("SELECT * FROM cohort_links WHERE review_id=?", (review_id,)):
        a, b = by_study.get(cl["study_a"]), by_study.get(cl["study_b"])
        if a and b:
            join(a[0], b[0], f"overlapping cohorts: {cl['notes'] or cl['kind']}")
    decided = {f["key"]: f["status"] for f in db.q("SELECT key, status FROM flags WHERE review_id=? AND kind='overlap'", (review_id,))}
    facts = F.facts_of(db, review_id)
    fact = lambda i, k: ((facts.get(i, {}).get(k) or {}).get("value") or "").strip()
    codes = {i: set(re.findall(r"\b(?:NCT\d{8}|ISRCTN\d+|PRJ[EDN][A-Z]\d+|EGA[SD]\d+|phs\d+|GSE\d+)\b",
                               " ".join([fact(i, "registration"), fact(i, "dataset")]))) for i in ids}
    for r in reps:
        codes[r["id"]] |= set(loads(r["nct_ids_json"], []) or [])
    au = {r["id"]: _names(r["authors_json"]) for r in reps if r["id"] in facts}
    info = {r["id"]: r for r in reps}
    keys = sorted(i for i in ids if i in facts or codes[i])
    for x, a in enumerate(keys):
        for b in keys[x + 1:]:
            if root(a) == root(b):
                continue
            why = []
            both = codes[a] & codes[b]
            if both:
                why.append(f"same registration or dataset {', '.join(sorted(both))}")
            shared = au.get(a, set()) & au.get(b, set())
            if len(shared) >= 3 and len(shared) >= 0.3 * min(len(au[a]), len(au[b])) and fact(a, "country") == fact(b, "country"):
                why.append(f"{len(shared)} authors in common and the same country")
            if fact(a, "n") and fact(a, "n") == fact(b, "n") and shared and (info[a]["year"] or 0) - (info[b]["year"] or 0) in (-2, -1, 0, 1, 2):
                why.append(f"both studied {fact(a, 'n')}")
            if why:
                key = f"overlap:RPT-{a}:RPT-{b}"
                if decided.get(key) == "accepted":
                    join(a, b, "; ".join(why) + " (confirmed)")
                elif decided.get(key) != "dismissed":
                    maybe.append({"a": a, "b": b, "why": "; ".join(why), "key": key})
    return {"group": {i: root(i) for i in ids}, "joined": joined, "maybe": maybe}


def support(db: DB, review_id: int, claim_id: int, ind: dict | None = None) -> dict:
    """Counted, not judged: what stands behind a claim."""
    ls = db.q("SELECT * FROM claim_links WHERE claim_id=?", (claim_id,))
    ind = ind or independence(db, review_id)
    how, sup = defaultdict(int), set()
    for x in ls:
        how[x["how"]] += 1
        if x["how"] in ("supports", "partly") and x["report_id"]:
            sup.add(x["report_id"])
    facts, bias = F.facts_of(db, review_id), F.bias_by_report(db, review_id)
    b = defaultdict(int)
    for r in sup:
        if bias.get(r):
            b[bias[r]] += 1
    quotes = [x["passage_verified"] for x in ls if x["passage"]]
    return {"how": dict(how), "studies": len(sup), "independent": len({ind["group"].get(r, r) for r in sup}), "bias": dict(b),
            "industry": sum(((facts.get(r, {}).get("industry") or {}).get("value") or "").lower().startswith("yes") for r in sup),
            "quotes": len(quotes), "quotes_verified": sum(1 for q in quotes if q)}


# ------------------------------------------------------------------------------------------ gaps, adoption
def add_gap(db: DB, review_id: int, question: str, actor: str, actor_type="agent", topic=None, stage=None, why=None, claim=None) -> int:
    if not (question or "").strip():
        raise ValueError("a gap needs a question")
    if stage and stage not in STAGES:
        raise ValueError(f"stage must be one of {', '.join(STAGES)}")
    cid = int(re.search(r"(\d+)$", str(claim)).group(1)) if claim else None
    if cid:
        c = get(db, review_id, cid)
        topic, stage = topic or c["topic"], stage or c["stage"]
    return db.insert("gaps", {"review_id": review_id, "claim_id": cid, "topic": topic, "stage": stage, "question": question.strip(),
                              "why": why, "actor_type": actor_type, "actor": actor,
                              "status": "proposed" if actor_type == "agent" else "confirmed", "created_at": now()})


def gap_map(db: DB, review_id: int) -> dict:
    """Topic by kind of evidence: how much there is and how sure it is. Empty squares are the point."""
    ind = independence(db, review_id)
    cl = db.q("SELECT * FROM claims WHERE review_id=? AND status NOT IN ('rejected','retired')", (review_id,))
    gs = db.q("SELECT * FROM gaps WHERE review_id=? AND status<>'rejected'", (review_id,))
    topics = list(dict.fromkeys([c["topic"] for c in cl if c["topic"]] + [g["topic"] for g in gs if g["topic"]]))
    cells = {}
    for t in topics:
        for s in STAGES:
            mine = [c for c in cl if c["topic"] == t and c["stage"] == s]
            groups, best = set(), None
            for c in mine:
                for x in db.q("SELECT report_id FROM claim_links WHERE claim_id=? AND report_id IS NOT NULL AND how IN "
                              "('supports','partly','against')", (c["id"],)):
                    groups.add(ind["group"].get(x["report_id"], x["report_id"]))
                g = grade_of(db, c["id"])
                if g and (best is None or CERTAINTY.index(g["certainty"]) > CERTAINTY.index(best)):
                    best = g["certainty"]
            cells[f"{t}|{s}"] = {"claims": [c["id"] for c in mine], "studies": len(groups), "certainty": best,
                                 "gaps": [g["id"] for g in gs if g["topic"] == t and g["stage"] == s]}
    return {"topics": topics, "stages": STAGES, "cells": cells}


def adopt(db: DB, review_id: int, use_case: str, items: list[dict], actor: str, actor_type="agent") -> dict:
    """items: [{part, rating, summary, missing, refs}] for one use of a test in a hospital."""
    for it in items:
        if it.get("part") not in ADOPTION_PARTS:
            raise ValueError(f"part must be one of {', '.join(ADOPTION_PARTS)}")
        if it.get("rating") not in RATINGS:
            raise ValueError(f"rating must be one of {', '.join(RATINGS)}")
        if it["rating"] in ("in place", "partial") and not it.get("refs"):
            raise ValueError(f"{it['part']}: '{it['rating']}' needs refs to the claims, findings or reports behind it")
    for it in items:
        row = {"rating": it["rating"], "summary": it.get("summary"), "missing": it.get("missing"),
               "refs_json": json.dumps(it.get("refs") or []), "actor_type": actor_type, "actor": actor,
               "status": "proposed" if actor_type == "agent" else "confirmed", "decided_by": None, "decided_at": None}
        old = db.one("SELECT id FROM adoption WHERE review_id=? AND use_case=? AND part=?", (review_id, use_case, it["part"]))
        if old:
            db.update("adoption", old["id"], row)
        else:
            db.insert("adoption", {"review_id": review_id, "use_case": use_case, "part": it["part"], **row, "created_at": now()})
    have = {r["part"] for r in db.q("SELECT part FROM adoption WHERE review_id=? AND use_case=?", (review_id, use_case))}
    return {"use_case": use_case, "still_to_assess": [p for p in ADOPTION_PARTS if p not in have]}


# ---------------------------------------------------------------------------------------- things that disagree
def add_flag(db: DB, review_id: int, kind: str, title: str, refs: list[str], found_by: str, detail=None, a=None, b=None,
             severity="look", key: str | None = None) -> int | None:
    if severity not in ("note", "look", "serious"):
        raise ValueError("severity must be note | look | serious")
    if key:
        old = db.one("SELECT id, status, title, detail FROM flags WHERE review_id=? AND key=?", (review_id, key))
        if old:
            if old["status"] == "gone" or (old["status"] == "open" and (old["title"], old["detail"]) != (title, detail)):
                db.update("flags", old["id"], {"status": "open", "title": title, "detail": detail, "side_a": a, "side_b": b})
            return old["id"]
    return db.insert("flags", {"review_id": review_id, "kind": kind, "key": key, "refs_json": json.dumps(refs), "title": title,
                               "detail": detail, "side_a": a, "side_b": b, "severity": severity, "found_by": found_by,
                               "created_at": now()})


def scan(db: DB, review_id: int) -> dict:
    """Look for discrepancies. Runs as often as you like: known flags stay as they were answered, and an open flag
    whose cause has gone is closed."""
    from . import stats
    seen: set[str] = set()

    def flag(key, kind, title, refs, **kw):
        seen.add(key)
        add_flag(db, review_id, kind, title, refs, "EvidenceDesk check", key=key, **kw)
    fs, facts = F.findings_of(db, review_id), F.facts_of(db, review_id)
    by_rep = defaultdict(list)
    for f in fs:
        by_rep[f["report_id"]].append(f)
        if f["passage_verified"] == 0:
            flag(f"quote:FND-{f['id']}", "quote", "A quotation is not in the stored text", [f"FND-{f['id']}", f"RPT-{f['report_id']}"],
                 detail=f"“{f['passage']}”", severity="serious")
    for r, items in by_rep.items():
        tables = [f for f in items if f["kind"] == "accuracy"]
        for m in (f for f in items if f["kind"] == "measure" and f["value"] is not None and "%" in (f["value_unit"] or "")):
            which = "sensitivity" if re.search(r"\bsensitivity\b", m["label"], re.I) else "specificity" if re.search(r"\bspecificity\b", m["label"], re.I) else None
            if not which or not tables:
                continue
            vals = [100 * (_div(t["tp"], t["tp"] + t["fn"]) if which == "sensitivity" else _div(t["tn"], t["tn"] + t["fp"])) for t in tables
                    if (t["tp"] + t["fn"] if which == "sensitivity" else t["tn"] + t["fp"])]
            stated = [f["value"] for f in items if f["kind"] == "measure" and f["value"] is not None and re.search(rf"\b{which}\b", f["label"], re.I)]
            fits = any(abs(v - x) <= 1.0 for v in vals for x in stated)  # one stated figure fits the table, so this one belongs to another comparison
            same = [] if fits else [v for t, v in zip(tables, vals) if (t["label"] or "").lower() in m["label"].lower() or len(tables) == 1]
            if same and min(abs(v - m["value"]) for v in vals) > 1.0:
                flag(f"2x2:{which}:FND-{m['id']}", "arithmetic", f"The table and the stated {which} differ", [f"FND-{m['id']}", f"RPT-{r}"],
                     a=f"stated {m['value']:g}%", b=f"from the table {same[0]:.1f}%", severity="serious")
        n = re.sub(r"[^\d]", "", ((facts.get(r, {}).get("n") or {}).get("value") or "").split(";")[0].split(" ")[0])
        for t in tables + [f for f in items if f["kind"] == "proportion"]:
            tot = (t["tp"] + t["fp"] + t["fn"] + t["tn"]) if t["kind"] == "accuracy" else t["total"]
            if n and tot > int(n):
                flag(f"n:FND-{t['id']}", "sample size", "More were counted than were studied", [f"FND-{t['id']}", f"RPT-{r}"],
                     a=f"study size {n}", b=f"counted {tot} {t['counted'] or ''}".strip(),
                     detail="Often samples against patients. Check what was counted.")
            if t["kind"] == "proportion" and t["low"] is not None and t["high"] is not None and t["total"]:
                lo, hi = stats.wilson(t["events"], t["total"])
                k = 100 if (t["high"] or 0) > 1 else 1
                if abs(t["low"] / k - lo) > 0.06 or abs(t["high"] / k - hi) > 0.06:
                    flag(f"ci:FND-{t['id']}", "interval", "A confidence interval does not fit its own numbers", [f"FND-{t['id']}", f"RPT-{r}"],
                         a=f"stated {t['low']:g} to {t['high']:g}", b=f"expected about {lo * k:.3g} to {hi * k:.3g}")
    reps = {r["id"]: r for r in db.q("SELECT * FROM reports WHERE review_id=? AND merged_into IS NULL", (review_id,))}
    for r in db.q("""SELECT DISTINCT rr.report_id id FROM records r JOIN record_report rr ON rr.record_id=r.id WHERE r.review_id=? AND
                     (r.pub_types_json LIKE '%Retracted Publication%' OR r.title LIKE 'RETRACTED%')""", (review_id,)):
        if r["id"] in reps:
            flag(f"retracted:RPT-{r['id']}", "retraction", "This paper has been retracted", [f"RPT-{r['id']}"], severity="serious",
                 detail=reps[r["id"]]["title"])
    # versions of the same work: a preprint and its article
    ind = independence(db, review_id)
    groups = defaultdict(list)
    for i, g in ind["group"].items():
        groups[g].append(reps[i])
    for g in groups.values():
        pre, pub = [x for x in g if x["report_kind"] == "preprint"], [x for x in g if x["report_kind"] == "journal_article"]
        for p in pre:
            for q in pub:
                a, b = F._numbers(p["abstract"] or ""), F._numbers(q["abstract"] or "")
                if a and b and (a - b or b - a):
                    show = lambda s: ", ".join(f"{v:g}" for v in sorted(s)[:12]) or "none"
                    flag(f"version:RPT-{p['id']}:RPT-{q['id']}", "versions", "Numbers changed between the preprint and the article",
                         [f"RPT-{p['id']}", f"RPT-{q['id']}"], a=f"only in the preprint: {show(a - b)}", b=f"only in the article: {show(b - a)}",
                         severity="note")
        regs = [x for x in g if x["report_kind"] == "registry"]
        for x in regs:
            rec = db.one("SELECT r.other_ids_json FROM records r JOIN record_report rr ON rr.record_id=r.id WHERE rr.report_id=? LIMIT 1", (x["id"],))
            planned = (loads(rec["other_ids_json"], {}) if rec else {}).get("enrollment")
            for q in pub:
                got = re.sub(r"[^\d]", "", ((facts.get(q["id"], {}).get("n") or {}).get("value") or "").split(" ")[0])
                if planned and got and abs(int(got) - planned) > 0.1 * planned:
                    flag(f"enrol:RPT-{x['id']}:RPT-{q['id']}", "registration", "Registered and published sizes differ",
                         [f"RPT-{x['id']}", f"RPT-{q['id']}"], a=f"registered {planned}", b=f"published {got}")
    for m in ind["maybe"]:
        flag(m["key"], "overlap", "Two papers may describe the same patients", [f"RPT-{m['a']}", f"RPT-{m['b']}"], detail=m["why"])
    # the same thing measured in two studies, with intervals that do not touch
    same = defaultdict(list)
    for f in fs:
        if f["kind"] == "accuracy":
            same[(f["target"] or f["label"] or "").lower(), "sensitivity"].append((f, *stats.wilson(f["tp"], f["tp"] + f["fn"]))) if f["tp"] + f["fn"] else None
            same[(f["target"] or f["label"] or "").lower(), "specificity"].append((f, *stats.wilson(f["tn"], f["tn"] + f["fp"]))) if f["tn"] + f["fp"] else None
    for (what, which), xs in same.items():
        xs = [x for x in xs if x[1] is not None]
        if len(xs) > 1:
            lo, hi = min(xs, key=lambda x: x[2]), max(xs, key=lambda x: x[1])
            if lo[2] < hi[1] and lo[0]["report_id"] != hi[0]["report_id"]:
                flag(f"spread:{which}:{what[:60]}", "disagreement", f"Studies disagree on {which}", [f"FND-{lo[0]['id']}", f"FND-{hi[0]['id']}"],
                     detail=what, a=f"RPT-{lo[0]['report_id']}: {lo[1] * 100:.0f} to {lo[2] * 100:.0f}%",
                     b=f"RPT-{hi[0]['report_id']}: {hi[1] * 100:.0f} to {hi[2] * 100:.0f}%")
    for c in db.q("SELECT * FROM claims WHERE review_id=? AND status NOT IN ('rejected','retired')", (review_id,)):
        ls = db.q("SELECT * FROM claim_links WHERE claim_id=?", (c["id"],))
        ref = f"CLM-{c['id']}"
        pro, con = [x for x in ls if x["how"] == "supports"], [x for x in ls if x["how"] == "against"]
        if pro and con:
            flag(f"conflict:{ref}", "disagreement", "Evidence points both ways", [ref] + [f"RPT-{x['report_id']}" for x in (pro[0], con[0]) if x["report_id"]],
                 a=pro[0]["passage"] or pro[0]["why"], b=con[0]["passage"] or con[0]["why"], detail=c["text"])
        for x in ls:
            if x["passage_verified"] == 0:
                flag(f"quote:LNK-{x['id']}", "quote", "A quotation is not in the stored text", [ref, f"RPT-{x['report_id']}"],
                     detail=f"“{x['passage']}”", severity="serious")
        ws = wording(db, review_id, c["id"])
        if ws:  # one flag for one claim; it comes back after a dismissal only when something new is wrong
            flag(f"wording:{ref}:{re.sub(r'[^a-z0-9]+', '-', ' '.join(sorted(w[:24] for w in ws)).lower())[:90]}", "wording", "A claim may say more than its evidence", [ref],
                 detail=" ".join(f"{w[0].upper()}{w[1:]}." for w in ws), a=c["text"], severity="note" if all(w.startswith("nothing") for w in ws) else "look")
    gone = 0
    for f in db.q("SELECT id, key FROM flags WHERE review_id=? AND status='open' AND found_by='EvidenceDesk check'", (review_id,)):
        if f["key"] not in seen:
            db.update("flags", f["id"], {"status": "gone"})
            gone += 1
    rows = open_flags(db, review_id)
    return {"open": len(rows), "closed_now": gone, "by_kind": {k: sum(r["kind"] == k for r in rows) for k in dict.fromkeys(r["kind"] for r in rows)}}


def open_flags(db: DB, review_id: int, status="open") -> list[dict]:
    rows = db.q("SELECT * FROM flags WHERE review_id=? AND (?='all' OR status=?) ORDER BY CASE severity WHEN 'serious' THEN 0 WHEN 'look' "
                "THEN 1 ELSE 2 END, id", (review_id, status, status))
    for r in rows:
        r["refs"] = loads(r.pop("refs_json"), [])
    return rows
