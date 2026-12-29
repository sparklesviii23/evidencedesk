"""Findings: the smallest unit of evidence. A finding is one result from one report, with the numbers, the sentence it
came from and where that sentence stands. Claims, analyses and documents are all built on findings.

Also here: study facts (who, where, which device, who paid) and structured critical appraisal. Everything an agent
enters is a proposal until a person confirms it. Quotations are checked against the stored text by this program."""
from __future__ import annotations

import json
import math
import re
import unicodedata

from .db import DB, now

KINDS = {"accuracy": "a two-by-two table: tp, fp, fn, tn", "proportion": "events out of total",
         "measure": "a value, with low and high when given (sensitivity, agreement, odds ratio...)",
         "time": "a duration", "cost": "an amount of money", "statement": "a result without a number"}
ORIGINS = ("reported", "calculated", "figure_derived", "author_provided")
FACTS = {
    "design": "Study design", "setting": "Setting", "country": "Country", "years": "When", "people": "Who was studied",
    "n": "How many", "test": "Test or intervention", "device": "Device", "flowcell": "Flow cell", "basecaller": "Basecaller",
    "reference": "Reference standard", "target": "Target condition", "registration": "Registration", "dataset": "Data accession",
    "funding": "Funding", "industry": "Maker involved (yes, no, unclear)", "limits": "Limits", "summary": "In one sentence",
    "licence": "Licence",
}


# ------------------------------------------------------------------------------------------------- quotations
_SAME = {ord(a): b for a, b in {"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-", "−": "-", "‐": "-", "‑": "-",
                                "·": ".", "\u00ad": "", "\u200b": ""}.items()}


def plain(text: str) -> str:
    """Typographic differences out, words and numbers kept."""
    return " ".join(unicodedata.normalize("NFKC", (text or "").translate(_SAME)).lower().split())


def find_quote(text: str, quote: str) -> bool:
    """True when the quotation stands in the text as whole words and whole numbers (5% is not found inside 95%)."""
    hay, q = plain(text), plain(quote).strip(" .\"'")
    if not any(ch.isalnum() for ch in q):
        return False
    at = hay.find(q)
    while at >= 0:
        a, b = hay[at - 1:at], hay[at + len(q):at + len(q) + 1]
        left = not (a.isalnum() and q[0].isalnum()) and not (q[0].isdigit() and re.search(r"\d[.,]$", hay[max(0, at - 2):at]))
        right = not (b.isalnum() and q[-1].isalnum()) and not (q[-1].isdigit() and re.match(r"[.,]\d", hay[at + len(q):at + len(q) + 2]))
        if left and right:
            return True
        at = hay.find(q, at + 1)
    return False


def locate(db: DB, report_id: int, quote: str | None) -> dict:
    """Where a quotation stands: {verified: True|False|None, location, segment}. None = nothing to check against."""
    if not (quote or "").strip():
        return {"verified": None, "location": None, "segment": None}
    from .fulltext import segments
    rep = db.one("SELECT title, abstract FROM reports WHERE id=?", (report_id,)) or {}
    segs = segments(db, report_id)
    if not segs and not rep.get("abstract"):
        return {"verified": None, "location": None, "segment": None}
    for i, s in enumerate(segs):
        if find_quote(s["text"], quote):
            return {"verified": True, "location": s["location"], "segment": i}
    for name in ("abstract", "title"):
        if find_quote(rep.get(name) or "", quote):
            return {"verified": True, "location": name.capitalize(), "segment": None}
    # a table row is often split into cells, so allow the pieces of one quotation to sit in one table
    parts = [p for p in re.split(r"\s*[|;…]\s*|\.\.\.", quote) if len(plain(p)) > 2]
    if len(parts) > 1:
        for i, s in enumerate(segs):
            if all(find_quote(s["text"], p) for p in parts):
                return {"verified": True, "location": s["location"], "segment": i}
    return {"verified": False, "location": None, "segment": None}


WORDS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split())}
TENS = {w: 10 * i for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}


def _numbers(text: str) -> set[float]:
    """The numbers a passage gives, in figures or in words, and times such as 7:18 h or 57 hours 30 minutes in hours."""
    t = plain(text).replace("·", ".")
    out = {float(x.replace(",", "")) for x in re.findall(r"(?<![\d.])\d[\d,]*(?:\.\d+)?", t)}
    out |= {round(int(h) + int(m) / 60, 1) for h, m in re.findall(r"\b(\d+):([0-5]\d)\b", t) + re.findall(r"\b(\d+) ?h(?:ours?|rs?)? (?:and )?(\d+) ?m", t)}
    ws = re.findall(r"[a-z]+", t)
    for a, b in zip(ws, ws[1:] + [""]):
        out |= {float(WORDS[a])} if a in WORDS else {float(TENS[a]), float(TENS[a] + WORDS.get(b, 0) % 10)} if a in TENS else set()
    return out


def _rates(f: dict) -> list[float]:
    """What a two-by-two table comes to, so a quoted rate can stand for the table it was worked out from."""
    tp, fp, fn, tn = (f[k] for k in ("tp", "fp", "fn", "tn"))
    return [100 * a / b for a, b in ((tp, tp + fn), (tn, tn + fp), (tp, tp + fp), (tn, tn + fn), (tp + tn, tp + fp + fn + tn)) if b]


# ------------------------------------------------------------------------------------------------------ entry
def _status(actor_type: str) -> dict:
    return {"status": "proposed"} if actor_type == "agent" else {"status": "confirmed"}


def _report(db: DB, review_id: int, report_id: int) -> dict:
    r = db.one("SELECT id, merged_into FROM reports WHERE id=? AND review_id=?", (report_id, review_id))
    if not r:
        raise ValueError(f"RPT-{report_id} is not in this review")
    if r["merged_into"]:
        raise ValueError(f"RPT-{report_id} was merged into RPT-{r['merged_into']}")
    return r


def add_facts(db: DB, review_id: int, report_id: int, facts: dict, actor: str, actor_type="agent") -> dict:
    """facts: {field: value | {value, passage, location}}"""
    _report(db, review_id, report_id)
    ids, unverified = [], []
    for field, v in facts.items():
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,40}", field):
            raise ValueError(f"bad fact name '{field}'")
        v = v if isinstance(v, dict) else {"value": v}
        val = v.get("value")
        if val in (None, "", []):
            continue
        val = "; ".join(map(str, val)) if isinstance(val, list) else str(val)
        at = locate(db, report_id, v.get("passage"))
        i = db.insert("facts", {"review_id": review_id, "report_id": report_id, "field": field, "value": val[:3000],
                                "passage": v.get("passage"), "location": v.get("location") or at["location"],
                                "passage_verified": None if at["verified"] is None else int(at["verified"]),
                                "actor_type": actor_type, "actor": actor, **_status(actor_type), "created_at": now()})
        db.x("UPDATE facts SET superseded_by=? WHERE report_id=? AND field=? AND id<>? AND superseded_by IS NULL",
             (i, report_id, field, i))
        ids.append(i)
        if at["verified"] is False:
            unverified.append(field)
    return {"facts": ids, "quotes_not_found": unverified}


def facts_of(db: DB, review_id: int, report_id: int | None = None) -> dict[int, dict]:
    out: dict[int, dict] = {}
    for f in db.q("SELECT * FROM facts WHERE review_id=? AND superseded_by IS NULL AND status<>'rejected'" +
                  (" AND report_id=?" if report_id else ""), (review_id, report_id) if report_id else (review_id,)):
        out.setdefault(f["report_id"], {})[f["field"]] = f
    return out


FIELDS = ("label", "target", "method", "reference", "counted", "tp", "fp", "fn", "tn", "events", "total", "value", "low", "high",
          "value_unit", "value_origin", "derivation", "passage", "location", "null_result", "note")


def check_finding(f: dict) -> list[str]:
    """Arithmetic and logic problems in one finding. Used on entry (they block) and again when scanning a review."""
    bad = []
    k = f.get("kind")
    if k not in KINDS:
        return [f"kind must be one of {', '.join(KINDS)}"]
    if not f.get("label"):
        bad.append("a finding needs a label")
    if f.get("value_origin", "reported") not in ORIGINS:
        bad.append(f"value_origin must be one of {', '.join(ORIGINS)}")
    if f.get("value_origin") == "calculated" and not f.get("derivation"):
        bad.append("a calculated value needs its derivation")
    ints = [x for x in ("tp", "fp", "fn", "tn", "events", "total") if f.get(x) is not None]
    for x in ints:
        if isinstance(f[x], bool) or float(f[x]) != int(f[x]) or f[x] < 0:
            bad.append(f"{x} must be a whole number, zero or more")
    if k == "accuracy":
        if any(f.get(x) is None for x in ("tp", "fp", "fn", "tn")):
            bad.append("an accuracy finding needs tp, fp, fn and tn")
        elif f["tp"] + f["fn"] + f["fp"] + f["tn"] == 0:
            bad.append("the two-by-two table is empty")
    if k == "proportion":
        if f.get("events") is None or f.get("total") is None:
            bad.append("a proportion needs events and total")
        elif f["events"] > f["total"]:
            bad.append("events cannot be more than total")
    if k in ("measure", "time", "cost") and f.get("value") is None:
        bad.append(f"a {k} finding needs a value")
    lo, hi, v = f.get("low"), f.get("high"), f.get("value")
    if lo is not None and hi is not None and lo > hi:
        bad.append("low is above high")
    if v is not None and ((lo is not None and v < lo - 1e-9) or (hi is not None and v > hi + 1e-9)):
        bad.append("the value lies outside its own interval")
    return bad


def add_findings(db: DB, review_id: int, report_id: int, items: list[dict], actor: str, actor_type="agent") -> dict:
    _report(db, review_id, report_id)
    ids, notes = [], []
    clean = []
    for n, it in enumerate(items):
        f = {k: it.get(k) for k in FIELDS} | {"kind": it.get("kind")}
        f["value_origin"] = f["value_origin"] or "reported"
        bad = check_finding(f)
        if not f["location"] and not f["passage"]:
            bad.append("say where it stands: location, and a verbatim passage when there is one")
        if bad:
            raise ValueError(f"finding {n + 1} ({it.get('label')}): " + "; ".join(bad))
        clean.append(f)
    for f in clean:
        at = locate(db, report_id, f["passage"])
        f["location"] = f["location"] or at["location"]
        f["null_result"] = int(bool(f["null_result"])) if f["null_result"] is not None else None
        i = db.insert("findings", {"review_id": review_id, "report_id": report_id, **f,
                                   "passage_verified": None if at["verified"] is None else int(at["verified"]),
                                   "actor_type": actor_type, "actor": actor, **_status(actor_type), "created_at": now()})
        ids.append(i)
        if at["verified"] is False:
            notes.append(f"FND-{i}: the passage was not found word for word in the stored text")
        elif f["passage"] and f["value_origin"] == "reported":
            have = _numbers(f["passage"])
            gone = [x for x in ("value", "events", "total", "tp", "fp", "fn", "tn") if f[x] is not None and have
                    and not any(math.isclose(float(f[x]), h, rel_tol=1e-9) for h in have)]
            if f["kind"] == "accuracy" and any(abs(r - h) < .06 or abs(r / 100 - h) < .006 for r in _rates(f) for h in have):
                gone = []
            if gone and len(gone) == sum(f[x] is not None for x in ("value", "events", "total", "tp", "fp", "fn", "tn")):
                notes.append(f"FND-{i}: none of its numbers appear in the quoted passage")
    return {"findings": [f"FND-{i}" for i in ids], "notes": notes}


def findings_of(db: DB, review_id: int, report_id: int | None = None, kind: str | None = None, confirmed_only=False) -> list[dict]:
    sql, p = "SELECT * FROM findings WHERE review_id=? AND status<>'rejected'", [review_id]
    if report_id:
        sql, p = sql + " AND report_id=?", p + [report_id]
    if kind:
        sql, p = sql + " AND kind=?", p + [kind]
    if confirmed_only:
        sql += " AND status='confirmed'"
    return db.q(sql + " ORDER BY id", p)


# -------------------------------------------------------------------------------------------------- appraisal
RISK3 = ["low", "high", "unclear"]
YNU = ["yes", "no", "unclear", "not applicable"]
TOOLS = {
    "QUADAS-2": {"name": "QUADAS-2", "for": "Diagnostic accuracy studies", "judgements": RISK3, "concern": RISK3, "domains": {
        "patient_selection": {"label": "Patient selection", "concern": True, "ask": [
            "Were patients enrolled one after another or at random?", "Was a case-control design avoided?",
            "Were exclusions reasonable?"]},
        "index_test": {"label": "Index test", "concern": True, "ask": [
            "Was the test read without knowing the reference result?", "Was the cut-off fixed in advance?"]},
        "reference_standard": {"label": "Reference standard", "concern": True, "ask": [
            "Is the reference likely to be right about the condition?", "Was it read without knowing the index result?"]},
        "flow_timing": {"label": "Flow and timing", "concern": False, "ask": [
            "Was the time between the two tests short enough?", "Did everyone get the same reference standard?",
            "Was everyone counted in the analysis?"]}}},
    "RoB 2": {"name": "RoB 2", "for": "Randomised trials", "judgements": ["low", "some concerns", "high"], "domains": {
        "randomisation": {"label": "Randomisation", "ask": ["Was the order random and hidden?", "Were the groups alike at the start?"]},
        "deviations": {"label": "Departures from the plan", "ask": ["Were people blinded?", "Was everyone analysed as assigned?"]},
        "missing_data": {"label": "Missing outcome data", "ask": ["Were outcomes known for nearly everyone?"]},
        "measurement": {"label": "Measuring the outcome", "ask": ["Could knowing the group have changed the measurement?"]},
        "reporting": {"label": "Choosing what to report", "ask": ["Does the report match the plan made before the data were seen?"]}}},
    "ROBINS-I": {"name": "ROBINS-I", "for": "Non-randomised comparisons",
                 "judgements": ["low", "moderate", "serious", "critical", "no information"], "domains": {
        "confounding": {"label": "Confounding", "ask": ["Were the important differences between groups handled?"]},
        "selection": {"label": "Selection into the study", "ask": ["Did entry depend on anything after the intervention began?"]},
        "classification": {"label": "Classifying the intervention", "ask": ["Was it clear, and recorded at the start, who got what?"]},
        "deviations": {"label": "Departures from the plan", "ask": ["Were there departures that could change the outcome?"]},
        "missing_data": {"label": "Missing data", "ask": ["Were outcome data reasonably complete and alike in both groups?"]},
        "measurement": {"label": "Measuring the outcome", "ask": ["Could knowing the group have changed the measurement?"]},
        "reporting": {"label": "Choosing what to report", "ask": ["Could the result have been picked from several?"]}}},
    "JBI case series": {"name": "JBI checklist, case series", "for": "Case series", "judgements": YNU, "domains": {
        "criteria": {"label": "Clear criteria for inclusion", "ask": []}, "condition": {"label": "Condition measured in a standard way", "ask": []},
        "valid_id": {"label": "Valid way of identifying the condition", "ask": []}, "consecutive": {"label": "Consecutive cases", "ask": []},
        "complete": {"label": "Complete inclusion", "ask": []}, "demographics": {"label": "Clear description of the people", "ask": []},
        "clinical": {"label": "Clear clinical information", "ask": []}, "outcomes": {"label": "Outcomes clearly reported", "ask": []},
        "site": {"label": "Site described", "ask": []}, "statistics": {"label": "Suitable statistics", "ask": []}}},
    "AMSTAR 2": {"name": "AMSTAR 2, critical domains", "for": "Systematic reviews", "judgements": ["yes", "partly", "no"], "domains": {
        "protocol": {"label": "Protocol registered first", "ask": []}, "search": {"label": "Thorough search", "ask": []},
        "exclusions": {"label": "Excluded studies listed with reasons", "ask": []}, "bias": {"label": "Risk of bias assessed well", "ask": []},
        "methods": {"label": "Suitable statistical pooling", "ask": []}, "bias_used": {"label": "Risk of bias used in the conclusions", "ask": []},
        "publication": {"label": "Publication bias considered", "ask": []}}},
}
BAD = {"high", "no", "serious", "critical"}
UNSURE = {"unclear", "some concerns", "moderate", "partly", "no information"}


def appraise(db: DB, review_id: int, report_id: int, tool: str, domains: list[dict], actor: str, actor_type="agent") -> dict:
    """domains: [{domain, judgement, why, passage?, location?, concern?}]"""
    _report(db, review_id, report_id)
    t = TOOLS.get(tool)
    if not t:
        raise ValueError(f"tool must be one of {', '.join(TOOLS)}")
    ids, missing = [], []
    for d in domains:
        dom = t["domains"].get(d.get("domain"))
        if not dom:
            raise ValueError(f"{tool} has no domain '{d.get('domain')}'; use {', '.join(t['domains'])}")
        if d.get("judgement") not in t["judgements"]:
            raise ValueError(f"{dom['label']}: judgement must be one of {', '.join(t['judgements'])}")
        if d.get("concern") and d["concern"] not in (t.get("concern") or []):
            raise ValueError(f"{dom['label']}: concern must be one of {', '.join(t.get('concern') or ['(not used)'])}")
        if not (d.get("why") or "").strip():
            raise ValueError(f"{dom['label']}: say why")
        at = locate(db, report_id, d.get("passage"))
        if at["verified"] is False:
            missing.append(d["domain"])
        i = db.insert("rob_assessments", {
            "review_id": review_id, "report_id": report_id, "tool": tool, "domain": d["domain"], "judgement": d["judgement"],
            "concern": d.get("concern"), "support": d["why"], "passage": d.get("passage"),
            "passage_verified": None if at["verified"] is None else int(at["verified"]),
            "location": d.get("location") or at["location"], "actor_type": actor_type, "actor": actor,
            "status": _status(actor_type)["status"], "created_at": now()})
        db.x("UPDATE rob_assessments SET superseded_by=? WHERE report_id=? AND tool=? AND domain=? AND id<>? AND superseded_by "
             "IS NULL", (i, report_id, tool, d["domain"], i))
        ids.append(i)
    done = {r["domain"] for r in appraisal_of(db, review_id, report_id) if r["tool"] == tool}
    return {"ids": ids, "still_to_judge": [k for k in t["domains"] if k not in done], "quotes_not_found": missing}


def appraisal_of(db: DB, review_id: int, report_id: int | None = None) -> list[dict]:
    return db.q("SELECT * FROM rob_assessments WHERE review_id=? AND superseded_by IS NULL AND status<>'rejected'" +
                (" AND report_id=?" if report_id else "") + " ORDER BY report_id, id",
                (review_id, report_id) if report_id else (review_id,))


def overall_bias(rows: list[dict]) -> str | None:
    """Worst domain decides: any bad domain makes the study high, else any unsure one makes it unclear."""
    if not rows:
        return None
    js = {r["judgement"] for r in rows}
    return "high" if js & BAD else "unclear" if js & UNSURE else "low"


def bias_by_report(db: DB, review_id: int) -> dict[int, str]:
    by: dict[int, list] = {}
    for r in appraisal_of(db, review_id):
        by.setdefault(r["report_id"], []).append(r)
    return {k: overall_bias(v) for k, v in by.items()}


def dumps(x) -> str:
    return json.dumps(x, ensure_ascii=False)
