"""A worked example: what is known about using nanopore sequencing in the clinic. 41 published papers, with the numbers
taken from them.

The papers themselves are not in this repository. Their records come from PubMed and their open full texts from Europe
PMC when the example is loaded. Everything goes in through the tools any agent uses, so every quotation is looked up in
the text it came from, every table is checked, and all of it waits for a person. The set was picked by hand and is not
a systematic search."""
from __future__ import annotations

import base64
import json
from pathlib import Path

from . import agent as A
from . import service

DATA = Path(__file__).parent / "examples" / "nanopore.json"
TOPIC = {"infection": "Infection", "cancer": "Cancer", "genetics": "Rare disease"}
READER = {"infection": "Infection reader", "cancer": "Cancer reader", "genetics": "Genome reader"}
PICOS = {
    "question": "Where does nanopore sequencing help patients today, how sure is that, and what is still missing?",
    "criteria": [
        {"id": "P", "element": "population", "status": "required", "label": "Population", "include": "People tested for infection, cancer or a suspected genetic disease, or samples taken from them", "exclude": "Animal, plant or environmental samples only"},
        {"id": "I", "element": "intervention", "status": "required", "label": "Test", "include": "Nanopore sequencing used, or tested for use, in care", "exclude": "Nanopore sequencing for basic research only"},
        {"id": "C", "element": "comparator", "status": "optional", "label": "Reference", "include": "Culture, PCR, standard genetic or pathology tests, or the doctors' final diagnosis", "exclude": ""},
        {"id": "O", "element": "outcomes", "status": "optional", "label": "Outcomes", "include": "Accuracy, time to result, change in treatment, patient outcomes, cost", "exclude": ""},
        {"id": "S", "element": "study_design", "status": "required", "label": "Study design", "include": "Accuracy studies, trials, cohorts, case series, cost studies, guidelines, reviews", "exclude": "Opinion pieces"}],
    "notes": "41 papers picked by hand for this example. It is not a systematic search, so nothing can be said about what is missing from it."}
QUADAS = {"selection": ("patient_selection", "applySelection"), "index": ("index_test", "applyIndex"), "reference": ("reference_standard", "applyReference"), "flow": ("flow_timing", None)}


# how far the example goes along the path of its recipe, step by step
STEPS = [("done", None), ("blocked", "The papers were picked by hand. A real review would collect the ones it must find first."), ("blocked", "No systematic search was made for this example."), ("done", None),
         ("doing", "Proposed by the readers; two people decide."), ("done", None), ("", None), ("done", None), ("done", None), ("done", None), ("done", None), ("done", None), ("done", None), ("done", None),
         ("doing", "The brief is a first draft; the white paper is not begun."), ("", None), ("done", None)]


def _records(pmids: list[str]) -> bytes:
    import httpx
    r = httpx.get("https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi", timeout=60, params={"db": "pubmed", "rettype": "medline", "retmode": "text", "id": ",".join(pmids)})
    r.raise_for_status()
    return r.content


def _kind(n: dict) -> str:
    u, w = (n.get("unit") or "").lower(), (n.get("what") or "").lower()
    if any(x in u for x in ("hour", "minute", "day", "week")):
        return "time"
    if any(x in u for x in ("$", "£", "€", "usd", "eur", "gbp", "dollar", "pound", "euro")) or "cost" in w:
        return "cost"
    return "measure"


def _place(where: str, quote: str) -> dict:
    return {"location": where or "Text", "passage": quote or None}


def _findings(s: dict) -> list[dict]:
    out = []
    for n, t in enumerate(s["twoByTwo"] or []):
        eye = "figure" in (t.get("where") or "").lower()
        out.append({"kind": "accuracy", "label": t["label"], "target": f"{TOPIC[s['field']]}" + ("" if n == 0 else ", second table"), "method": s["test"], "reference": s["reference"], "counted": t["unit"],
                    **{k: t[k] for k in ("tp", "fp", "fn", "tn")}, "value_origin": "figure_derived" if eye else "calculated" if t.get("worked") else "reported", "derivation": t.get("worked"), **_place(t["where"], t["quote"])})
    for n in s["numbers"]:
        out.append({"kind": _kind(n), "label": n["what"], "target": s["target"], "value": n["value"], "low": n["low"], "high": n["high"], "value_unit": n["unit"], **_place(n["where"], n["quote"])})
    return out


def _facts(s: dict) -> dict:
    n = f"{s['n']} {s['nUnit']}" if s.get("n") else None
    f = {"design": s["design"], "setting": s["setting"], "country": s["country"], "years": s["years"], "people": s["people"], "n": n, "test": s["test"], "device": s["device"], "flowcell": s["flowcell"], "basecaller": s["basecaller"],
         "reference": s["reference"], "target": s["target"], "funding": s["money"], "industry": s["maker"], "limits": "; ".join(s["limits"]), "summary": s["summary"], "licence": s["licence"]}
    return {k: v for k, v in f.items() if v}


def _grade(c: dict) -> dict:
    """The reader gave a level and the reasons for it. Reasons beyond the steps needed are kept, marked as not enough on their own."""
    start = "low" if c["kind"] in ("Clinical usefulness", "Cost") else "high"
    steps = {"high": 3, "low": 1}[start] - ["very low", "low", "moderate", "high"].index(c["certainty"])
    r = {k: {"down": 0, "why": v} for k, v in c["reasons"].items()}
    why = [k for k, v in c["reasons"].items() if v]
    for i in range(max(0, steps)):
        r[why[i % len(why)]]["down"] += 1
    return {"start": start, "ratings": r}


def load(say=print) -> int:
    """Builds the example review and returns its number."""
    d, doors = json.loads(DATA.read_text()), {}

    def door(name):
        if name not in doors:
            doors[name] = A._Door("example")
            doors[name].call("join", A.join, {"name": name, "doing": "reading"})
        return doors[name]
    chief = door("Librarian")
    chief.call("setup_review", A.setup_review, {"title": "Nanopore sequencing in the clinic", "evidence_type": "human", "picos": PICOS})
    rid = max(r["review_id"] for r in service.overview()["reviews"])
    say(f"review {rid}")
    pmids = [s["pmid"] for s in d["studies"]]
    data = base64.b64encode(_records(pmids)).decode()
    chief.call("op", A.op, {"name": "import_records", "args": {"review_id": rid, "file_name": "pubmed.nbib", "content_b64": data, "platform": "PubMed", "native_query": " OR ".join(f"{p}[uid]" for p in pmids)}})
    at = {r["pmid"]: r["id"] for r in service.db().q("SELECT id, pmid FROM reports WHERE review_id=? AND merged_into IS NULL", (rid,))}
    gone = [p for p in pmids if p not in at]
    say(f"{len(at)} records from PubMed" + (f", missing {gone}" if gone else ""))
    mine = {f: [s for s in d["studies"] if s["field"] == f and s["pmid"] in at] for f in TOPIC}
    chief.call("op", A.op, {"name": "start_recipe", "args": {"review_id": rid, "recipe_id": "claims_library"}})
    for f, ss in mine.items():
        door(READER[f]).call("decide", A.decide, {"review_id": rid, "stage": "title_abstract", "agent": READER[f], "decisions": [{"id": at[s["pmid"]], "d": "include", "why": s["summary"]} for s in ss]})
    r = service.retrieve_fulltext(rid, [f"RPT-{i}" for i in at.values()], routes=["pmc_cloud", "europepmc_xml"])  # the text is enough here; supplements and PDFs would take minutes
    say(f"open full text for {sum(x['ft_status'] == 'retrieved' for x in r['results'])}")
    notes = []
    for f, ss in mine.items():
        for s in ss:
            a = s["appraisal"]
            ap = a and {"tool": "QUADAS-2", "domains": [{"domain": dom, "judgement": a[k]["risk"], "why": a[k]["why"], **({"concern": a[ap_]["concern"]} if ap_ and a.get(ap_) else {})} for k, (dom, ap_) in QUADAS.items()]}
            said = door(READER[f]).call("take", A.take, {"review_id": rid, "report_id": f"RPT-{at[s['pmid']]}", "facts": _facts(s), "findings": _findings(s), "appraisal": ap})
            if "LOOK AGAIN" in said:
                notes.append(f"{s['short']}: {said.split('LOOK AGAIN: ')[1]}")
    refs = []
    for c in d["claims"]:
        w = door(READER[c["field"]])
        links = [{"how": x["how"], "report": f"RPT-{at[x['pmid']]}", "passage": x["quote"] or None, "location": x["where"], "why": x["why"]} for x in c["links"] if x["pmid"] in at]
        for x in links:  # a claim stands on the finding itself when the same words were taken out as one
            f = next((y for y in service.list_findings(rid, x["report"]) if y["passage"] and y["passage"] == x["passage"]), None)
            if f:
                x["finding"] = f"FND-{f['id']}"
        said = w.call("claim", A.claim, {"review_id": rid, "text": c["text"], "topic": TOPIC[c["field"]], "stage": c["kind"], "avoid": c["avoid"], "links": links, "grade": _grade(c)})
        ref = said.split()[0]
        refs.append(ref)
        if "not found" in said:
            notes.append(f"{ref}: {said}")
        for g in c["gaps"]:
            w.call("op", A.op, {"name": "add_gap", "args": {"review_id": rid, "question": g, "topic": TOPIC[c["field"]], "stage": c["kind"], "claim": ref}})
    for spec in ANALYSES:
        said = door("Statistician").call("pool", A.pool, {"review_id": rid, "spec": spec(rid, at, d)})
        say(said.split("\n")[0])
    for u in d["readiness"]:
        items = [{**{k: v for k, v in x.items() if k != "claims"}, "refs": [refs[i] for i in x.get("claims", [])]} for x in u["items"]]
        door(READER[u["field"]]).call("op", A.op, {"name": "assess_adoption", "args": {"review_id": rid, "use_case": u["use_case"], "items": items}})
    door("Statistician").call("check", A.check, {"review_id": rid})
    chief.call("op", A.op, {"name": "write_document", "args": {"review_id": rid, "kind": "clinical_brief", "title": "Nanopore sequencing: what a hospital should know"}})
    doc = service.list_documents(rid)[-1]["id"]
    body = service.get_document(rid, doc)["body"].replace("[to write: what a hospital would be deciding]", "Whether to set up nanopore sequencing, for which patients first, and what to measure from the first day.")
    chief.call("op", A.op, {"name": "write_document", "args": {"review_id": rid, "document": doc, "body": body}})
    for t, (state, note) in zip(service.list_tasks(rid), STEPS):
        if state:
            chief.call("op", A.op, {"name": "update_task", "args": {"review_id": rid, "task_id": t["id"], "status": state, **({"note": note} if note else {})}})
    chief.call("version", A.version, {"review_id": rid, "keep": "Everything read once", "note": "41 papers read by agents; nothing confirmed by a person yet"})
    for x in doors.values():
        x.close()
    for n in notes:
        say("look again: " + n)
    return rid


def _lung(rid, at, d, keep=lambda s: True):
    ids = {at[s["pmid"]] for s in d["studies"] if s["field"] == "infection" and s["twoByTwo"] and s["pmid"] in at and keep(s)}
    first = {}
    for f in service.list_findings(rid, kind="accuracy"):
        if f["report_id"] in ids:
            first.setdefault(f["report_id"], f["id"])
    return [f"FND-{i}" for i in first.values()]


CULTURE = {"31235920", "34737971", "34784976", "36259361", "37938162"}  # judged against culture; the rest against the doctors' diagnosis or a mix
ANALYSES = [
    lambda rid, at, d: {"name": "Lung infection: nanopore sequencing against culture", "kind": "accuracy", "findings": _lung(rid, at, d, lambda s: s["pmid"] in CULTURE), "line": {"sensitivity": 0.9, "specificity": 0.8}},
    lambda rid, at, d: {"name": "Lung infection: nanopore sequencing against any reference", "kind": "accuracy", "findings": _lung(rid, at, d), "line": {"sensitivity": 0.9, "specificity": 0.8}}]
