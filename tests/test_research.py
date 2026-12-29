"""The research operations: findings, claims, certainty, pooling, versions, documents, audit, undo and the approval line.
Invented papers only."""
import io
import json
import shutil
import zipfile

import pytest

from evidencedesk import agent, ledger, service
from tests.conftest import rec

ABOUT = ["rapid sequencing in pneumonia", "metagenomic diagnosis of ventilated adults", "same-day respiratory pathogen testing", "nanopore profiling against culture", "long-read identification of lung bacteria",
         "point-of-care genomics on a ward"]
ROWS = [("Aster", 2020, 45, 3, 5, 47), ("Briar", 2021, 30, 6, 4, 60), ("Cedar", 2021, 80, 9, 20, 91), ("Dahlia", 2022, 22, 2, 8, 38),
        ("Elder", 2023, 61, 12, 6, 71), ("Fennel", 2024, 15, 1, 9, 40)]


def _abstract(n, tp, fp, fn, tn):
    return (f"We tested {tp + fp + fn + tn} adults with suspected pneumonia. Sequencing was positive in {tp} of {tp + fn} infected patients and "
            f"negative in {tn} of {tn + fp} patients without infection. The median time to result was {n + 5} hours. Funding came from a public body.")


@pytest.fixture()
def review(home):
    rid = service.create_review("Sequencing for pneumonia", "human")["review_id"]
    from evidencedesk.dedup import Deduper
    from evidencedesk.engine import store_record
    d = service.db()
    for n, (a, y, *t) in enumerate(ROWS):
        i, _ = store_record(d, rid, rec("pubmed", str(1000 + n), title=f"{a} study of {ABOUT[n]}", abstract=_abstract(n, *t), year=y, doi=f"10.1/{a.lower()}",
                                 pmid=str(1000 + n), journal="Journal of Invented Medicine", authors=[f"{a} A", "Moss B"]))
        Deduper(d, rid).attach(i)
    ids = [r["id"] for r in d.q("SELECT id FROM reports WHERE review_id=? ORDER BY id", (rid,))]
    assert len(ids) == len(ROWS)
    return rid, ids


def as_agent(fn, *a, **k):
    with ledger.acting("Wren", "agent", None, "test"):
        return fn(*a, **k)


def fill(rid, ids, bias=("low", "low", "high", "unclear", "high", "low")):
    for n, (i, (a, y, tp, fp, fn, tn), b) in enumerate(zip(ids, ROWS, bias)):
        as_agent(service.add_findings, rid, i, [{"kind": "accuracy", "label": "Sequencing for bacterial pneumonia", "target": "bacterial pneumonia", "reference": "culture", "counted": "patients",
                                                 "tp": tp, "fp": fp, "fn": fn, "tn": tn, "passage": f"Sequencing was positive in {tp} of {tp + fn} infected patients"},
                                                {"kind": "time", "label": "Time to result", "value": n + 5, "value_unit": "hours", "passage": f"The median time to result was {n + 5} hours."}])
        as_agent(service.add_facts, rid, i, {"n": {"value": str(tp + fp + fn + tn), "passage": f"We tested {tp + fp + fn + tn} adults"}, "design": "Diagnostic cohort", "industry": "yes: devices given" if n == 2 else "no"})
        as_agent(service.appraise, rid, i, "QUADAS-2", [{"domain": x, "judgement": b if x == "patient_selection" else "low", "why": "as described", "concern": "low"} if x != "flow_timing" else
                                                        {"domain": x, "judgement": "low", "why": "same day"} for x in ("patient_selection", "index_test", "reference_standard", "flow_timing")])


def test_findings_check_quotes_and_arithmetic(review):
    rid, ids = review
    fill(rid, ids)
    fs = service.list_findings(rid, ids[0])
    assert [f["status"] for f in fs] == ["proposed"] * 2 and all(f["passage_verified"] == 1 for f in fs)
    bad = as_agent(service.add_findings, rid, ids[0], [{"kind": "statement", "label": "x", "passage": "Sequencing cured every patient"}])
    assert "not found" in bad["notes"][0]
    with pytest.raises(ValueError, match="more than total"):
        service.add_findings(rid, ids[0], [{"kind": "proportion", "label": "x", "events": 5, "total": 3, "location": "Table 1"}])
    with pytest.raises(ValueError, match="derivation"):
        service.add_findings(rid, ids[0], [{"kind": "measure", "label": "x", "value": 3, "value_origin": "calculated", "location": "Table 1"}])
    with pytest.raises(ValueError, match="outside"):
        service.add_findings(rid, ids[0], [{"kind": "measure", "label": "x", "value": 3, "low": 4, "high": 5, "location": "Table 1"}])


def test_agents_cannot_approve(review):
    rid, ids = review
    fill(rid, ids)
    for name in ("settle", "reviewer_decision", "adjudicate", "verify_extraction", "import_project"):
        assert "for people" in agent.op(name, {})
        assert name not in [x.split("(")[0] for x in agent.ops().splitlines()]
    with pytest.raises(ValueError, match="only a person"):
        as_agent(service.settle, rid, [f"RPT-{ids[0]}"], "approve", "Robin")
    q = service.approvals(rid)
    assert {x["kind"] for x in q} == {"paper"} and len(q) == 6
    service.settle(rid, [f"RPT-{ids[0]}"], "approve", "Robin")
    assert all(f["status"] == "confirmed" and f["verified_by"] == "Robin" for f in service.list_findings(rid, ids[0]))
    assert len(service.approvals(rid)) == 5
    # a correction while approving keeps the arithmetic rules
    f = service.list_findings(rid, ids[1], "accuracy")[0]
    with pytest.raises(ValueError):
        service.settle(rid, [f"FND-{f['id']}"], "approve", "Robin", edits={"tp": -1})
    service.settle(rid, [f"FND-{f['id']}"], "approve", "Robin", edits={"fp": 7})
    g = service.list_findings(rid, ids[1], "accuracy")[0]
    assert (g["fp"], g["edited"], g["status"]) == (7, 1, "confirmed")


def test_pool_what_if_and_stale(review):
    rid, ids = review
    fill(rid, ids)
    r = as_agent(service.run_analysis, rid, {"name": "Accuracy", "kind": "accuracy", "where": {"target": "pneumonia"}, "line": {"sensitivity": 0.8}})
    res = r["result"]
    assert res["k"] == 6 and 0.7 < res["sensitivity"]["est"] < 0.95
    if shutil.which("Rscript"):
        assert r["r_check"]["ok"] in (True, None), r["r_check"]
    w = service.what_if(rid, r["analysis"])
    names = [s["name"] for s in w["scenarios"]]
    assert any("high" in n.lower() for n in names) and any("maker" in n.lower() for n in names), names
    one = service.what_if(rid, r["analysis"], {"drop": [f"RPT-{ids[2]}"]})["scenarios"][0]
    assert one["k"] == 5
    use = service.predict_use(rid, r["analysis"], 0.1)
    assert abs(sum(use[k] for k in ("tp", "fp", "fn", "tn")) - 1000) < 2 if "tp" in use else use
    assert not service.list_analyses(rid)[0]["stale"]
    f = service.list_findings(rid, ids[1], "accuracy")[0]
    service.settle(rid, [f"FND-{f['id']}"], "approve", "Robin", edits={"fp": 20})
    assert service.list_analyses(rid)[0]["stale"]
    for n, i in enumerate(ids):
        as_agent(service.add_findings, rid, i, [{"kind": "proportion", "label": "Treatment changed", "events": 10 + 3 * n, "total": 60 + n, "location": "Table 2"}])
    p = service.run_analysis(rid, {"name": "Treatment changed", "kind": "proportion", "where": {"label": "Treatment"}})
    assert p["result"]["k"] == 6 and 0.15 < p["result"]["pooled"]["est"] < 0.5
    for k in ("forest", "sroc", "funnel", "baujat", "whatif"):
        for theme in ("paper", "night"):
            s = service.figure(rid, k, p["analysis"] if k in ("funnel", "baujat") else r["analysis"], theme)
            assert s.startswith("<svg") and s.rstrip().endswith("</svg>") and "nan" not in s.lower(), k
    for k in ("bias", "timeline", "prisma"):
        assert service.figure(rid, k).startswith("<svg"), k
    assert {"data.csv", "analysis.R", "analysis.py", "stats.py"} <= set(service.analysis_scripts(rid, r["analysis"]))


def claimed(rid, ids):
    fill(rid, ids)
    a = as_agent(service.run_analysis, rid, {"name": "Accuracy", "kind": "accuracy", "where": {"target": "pneumonia"}}, check_in_r=False)["analysis"]
    c = as_agent(service.add_claim, rid, "In adults with suspected pneumonia, sequencing may find most bacterial infections.", "Lung infection", "Clinical accuracy", "Do not say it replaces culture.", None,
                 [{"how": "supports", "analysis": a}, *[{"how": "supports", "report": i, "passage": f"Sequencing was positive in {ROWS[n][2]} of {ROWS[n][2] + ROWS[n][4]} infected patients"} for n, i in enumerate(ids[:4])],
                  {"how": "against", "report": ids[5], "passage": "Sequencing was positive in 15 of 24 infected patients"}])["claim"]
    as_agent(service.grade_claim, rid, c, "high", {"bias": {"down": 1, "why": "two of six at high risk"}, "inconsistency": {"down": 1, "why": "wide spread"},
                                                      "indirectness": {"down": 0, "why": "the right people"}, "imprecision": {"down": 0, "why": "narrow"}, "publication": {"down": 0, "why": "registered"}})
    return a, c


def test_claims_grade_and_lineage(review):
    rid, ids = review
    a, c = claimed(rid, ids)
    got = service.get_claim(rid, c)
    assert got["grade"]["certainty"] == "low" and got["support"]["how"]["against"] == 1
    w = as_agent(service.add_claim, rid, "Sequencing proves that every patient is cured and is always better.", links=[])["claim"]
    assert service.get_claim(rid, w)["wording"]
    t = service.lineage(rid, c)
    kinds = set()

    def walk(n):
        kinds.add(n["kind"])
        for x in n.get("children", []):
            walk(x)
    walk(t)
    assert {"claim", "analysis", "finding", "paper", "passage"} <= kinds
    service.settle(rid, [c], "approve", "Robin")
    assert service.get_claim(rid, c)["status"] == "approved" and service.get_claim(rid, c)["grade"]["status"] == "confirmed"
    # an agent that changes an approved claim puts it back in the queue
    as_agent(service.revise_claim, rid, c, "In adults with suspected pneumonia, sequencing may find many bacterial infections.")
    assert service.get_claim(rid, c)["status"] == "proposed"
    as_agent(service.add_gap, rid, "Does it change what doctors prescribe?", "Lung infection", "Clinical usefulness")
    from evidencedesk.claims import ADOPTION_PARTS
    as_agent(service.assess_adoption, rid, "Rapid diagnosis in intensive care", [{"part": ADOPTION_PARTS[0], "rating": "partial", "summary": "six studies", "missing": "a trial", "refs": [c]}])
    assert service.adoption_matrix(rid)["cells"][0]["refs"] == [c]
    for k in ("gaps", "adoption", "overlap"):
        assert service.figure(rid, k, theme="night").startswith("<svg"), k
    service.scan_discrepancies(rid)
    service.scan_discrepancies(rid)
    fl = service.list_flags(rid)
    assert len({(f["kind"], f["title"], tuple(f["refs"])) for f in fl}) == len(fl)


def test_undo_and_chain(review):
    rid, ids = review
    fill(rid, ids[:1])
    before = service.list_findings(rid)
    as_agent(service.add_findings, rid, ids[1], [{"kind": "statement", "label": "Extra", "location": "Text"}])
    e = service.events(rid, newest=True, limit=1)[0]
    assert e["actor_kind"] == "agent" and e["can_undo"]
    as_agent(service.undo_event, e["id"])
    assert service.list_findings(rid) == before
    service.settle(rid, [f"RPT-{ids[0]}"], "approve", "Robin")
    e = service.events(rid, newest=True, limit=1)[0]
    with pytest.raises(ValueError, match="a person did that"):
        as_agent(service.undo_event, e["id"])
    service.undo_event(e["id"], "Robin")
    assert service.list_findings(rid)[0]["status"] == "proposed"
    assert service.verify_ledger()["ok"]
    service.db().x("UPDATE events SET summary='something else' WHERE id=?", (e["id"],))
    assert service.verify_ledger() == {**service.verify_ledger(), "ok": False, "first_bad_event": e["id"]}


def test_versions_branch_and_project_file(review, home):
    rid, ids = review
    a, c = claimed(rid, ids)
    doc = as_agent(service.write_document, rid, None, "white_paper", "What sequencing can do")["document"]
    as_agent(service.write_document, rid, doc, body=f"## Findings\n\nSequencing found {{{{{a}.sensitivity}}}} of infections [@{c}].\n\nNothing else changed.\n\n![[references]]", base_version=1)
    service.take_snapshot(rid, "First", None, "Robin")
    as_agent(service.revise_claim, rid, c, "Sequencing may find some infections in adults.")
    d = service.compare_versions(rid, "First")
    assert [x["ref"] for x in d["claims"]] == [c]
    assert any(p["ref"] == doc and c in p["because"] for p in d["paragraphs"])
    b = service.create_branch(rid, "Only low risk", "to see", None)["review_id"]
    assert len(service.list_claims(b)) == 1 and b != rid
    n = service.list_findings(b)[0]
    service.settle(b, [f"FND-{n['id']}"], "reject", "Robin")
    assert service.list_findings(rid)[0]["status"] == "proposed"  # the original is untouched
    assert service.compare_branch(b)["summary"]
    assert service.lineage(b, f"CLM-{service.list_claims(b)[0]['id']}")["children"]
    f = service.export_project(rid, password="moss and fern")
    from pathlib import Path
    raw = Path(f["file"]).read_bytes()
    assert raw[:9] == b"EVIDENCE1" and b"pneumonia" not in raw
    with pytest.raises(ValueError):
        service.import_project(path=f["file"], password="wrong")
    r = service.import_project(path=f["file"], password="moss and fern")
    assert len(service.list_findings(r["review_id"])) == len(service.list_findings(rid))
    assert service.get_claim(r["review_id"], service.list_claims(r["review_id"])[0]["id"])["support"]["studies"] == service.get_claim(rid, c)["support"]["studies"]


def test_documents_stay_tied_to_the_evidence(review):
    rid, ids = review
    a, c = claimed(rid, ids)
    doc = as_agent(service.write_document, rid, None, "manuscript", "Sequencing for pneumonia")["document"]
    body = service.get_document(rid, doc)["body"]
    assert "[@" in body and "![[" in body
    good = f"## Results\n\nPooled sensitivity was {{{{{a}.sensitivity}}}} [@{c}].\n\n![[forest {a}]]\n\n## References\n\n![[references]]"
    as_agent(service.write_document, rid, doc, body=good, base_version=1)
    with pytest.raises(ValueError):
        as_agent(service.write_document, rid, doc, body="other", base_version=1)
    got = service.get_document(rid, doc, rendered=True)
    assert not [x for x in got["checks"] if x["level"] == "problem"], got["checks"]
    assert "{{" not in got["html"] and got["references"] >= 4
    bad = as_agent(service.write_document, rid, doc, body=good + "\n\nThis is supported [@CLM-999].", base_version=2)
    assert any(x["level"] == "problem" for x in bad["checks"])
    with pytest.raises(ValueError, match="problem"):
        as_agent(service.submit_document, rid, doc)
    as_agent(service.write_document, rid, doc, body=good, base_version=3)
    as_agent(service.submit_document, rid, doc)
    assert any(x["ref"] == doc for x in service.approvals(rid))
    from pathlib import Path
    for fmt in ("docx", "pptx", "html", "md", "tex", "bib", "ris"):
        p = Path(service.export_document(rid, doc, fmt)["file"])
        assert p.stat().st_size > 100, fmt
        if fmt in ("docx", "pptx"):
            z = zipfile.ZipFile(io.BytesIO(p.read_bytes()))
            assert z.testzip() is None
            from lxml import etree
            for n in z.namelist():
                if n.endswith((".xml", ".rels")):
                    etree.fromstring(z.read(n))
    x = Path(service.export_tables_xlsx(rid)["file"])
    assert "xl/workbook.xml" in zipfile.ZipFile(x).namelist()
    as_agent(service.reporting_checklist, rid, doc, "PRISMA 2020", [{"item": 1, "answer": "yes", "place": "Title"}])
    assert "@article" in service.references(rid, "bibtex", "findings") and "TY  - " in service.references(rid, "ris", "all")


def test_manuscript_audit(review, tmp_path):
    rid, ids = review
    p = tmp_path / "draft.md"
    p.write_text("# Draft\n\n## Introduction\n\nSequencing was positive in 45 of 50 infected patients (1). It is widely used in every hospital (2).\n\n## References\n\n"
                 "1. Aster A. Aster study of rapid sequencing in pneumonia. Journal of Invented Medicine. 2020. doi:10.1/aster\n2. Unknown U. A paper nobody has. 1999.\n")
    r = as_agent(service.import_manuscript, rid, "draft.md", str(p))
    todo = service.manuscript_todo(rid, r["manuscript"])
    assert len(todo) == 2 and todo[0]["report_id"] == ids[0]
    out = as_agent(service.judge_assertions, rid, [{"id": todo[0]["id"], "verdict": "supported", "report": ids[0], "passage": "Sequencing was positive in 45 of 50 infected patients"},
                                                   {"id": todo[1]["id"], "verdict": "cannot tell", "note": "the paper is not here"}])
    assert out["judged"] == 2 and not out["passages_not_found"]
    assert service.manuscript_report(rid, r["manuscript"])["counts"]["supported"] == 1


def test_a_draft_is_read_against_what_not_to_say(review, tmp_path):
    rid, _ = review
    service.add_claim(rid, "Sequencing finds most of what culture finds.", "Infection", "Clinical accuracy", "Sequencing cuts deaths by half.")
    p = tmp_path / "short.md"
    p.write_text("# Draft\n\n## Results\n\nSequencing cuts deaths by half. We tested 41 people. It rained.\n")
    r = service.import_manuscript(rid, "short.md", str(p))
    said = {s["text"]: s for s in service.manuscript_report(rid, r["manuscript"])["sentences"]}
    assert any("says not to write this" in n for n in said["Sequencing cuts deaths by half."]["notes"])
    assert said["We tested 41 people."]["factual"] and not said["It rained."]["factual"]


def test_group_numbers_wait_and_are_settled_with_the_paper(review):
    rid, ids = review
    agent.extract(rid, ids[1], [{"outcome": "Time to result", "arm": "Sequencing", "arm_role": "intervention", "n": 20, "mean": 5.1, "sd": 1.2, "unit": "hours", "value_origin": "reported", "source_passage": "5.1 (1.2)", "source_location": "Table 1"}])
    w = [x for x in service.approvals(rid) if x["ref"] == f"RPT-{ids[1]}"]
    assert w and "1 group number" in w[0]["detail"]
    service.settle(rid, [f"RPT-{ids[1]}"], "approve", "Ada")
    assert service.list_extraction(rid)[0]["status"] == "verified"
    assert not [x for x in service.approvals(rid) if x["ref"] == f"RPT-{ids[1]}"]


def test_texts_are_asked_for_once_a_paper_is_kept(review, monkeypatch):
    rid, ids = review
    with pytest.raises(ValueError, match="No reports"):
        service.fetch_texts(rid)
    agent.protocol(rid, {"question": "q", "criteria": [{"id": "P", "element": "population", "status": "required", "label": "P", "include": "adults", "exclude": "mice"}]})
    for who in ("Ada", "Ben"):
        service.reviewer_decision(rid, ids[0], "title_abstract", "include", who)
    assert service.library(rid)["counts"]["no text"] == 1
    from evidencedesk import fulltext, jobs
    monkeypatch.setattr(fulltext, "retrieve", lambda d, r, i, routes=None: d.update("reports", i, {"ft_status": "retrieved"}) or {"ft_status": "retrieved"})
    j = service.fetch_texts(rid)
    jobs.wait(j["job"], 10)
    assert j["papers"] == 1 and "no text" not in service.library(rid)["counts"]


def test_an_answer_that_trickles_is_dropped_on_time(monkeypatch):
    import threading
    import time
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from evidencedesk import http

    class Slow(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            try:
                for _ in range(60):
                    self.wfile.write(b".")
                    self.wfile.flush()
                    time.sleep(0.1)
            except OSError:
                pass

        def log_message(self, *a):
            pass
    s = HTTPServer(("127.0.0.1", 0), Slow)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    t = time.monotonic()
    with pytest.raises(http.SourceError, match="no complete answer"):
        http.request("GET", f"http://127.0.0.1:{s.server_port}/", source="slow", policy=http.RetryPolicy(attempts=1), deadline=0.5)
    assert time.monotonic() - t < 2
    s.shutdown()


def test_a_wrong_call_says_what_the_right_one_takes(review):
    rid, _ = review
    assert "It takes: review_id, question" in agent.op("add_gap", {"review": rid})
    assert "created" in agent.setup_review("Another", "diagnostic_accuracy")
    c = service.add_claim(rid, "Sequencing finds most of what culture finds.", "Infection", "Clinical accuracy", "It cures.")["claim"]
    said = agent.claim(rid, claim_id=c)
    assert "do not say: It cures." in said and "To leave a remark" in said


def test_a_recording_leaves_out_names_and_texts(review, tmp_path):
    rid, ids = review
    fill(rid, ids)
    c = as_agent(service.add_claim, rid, "Sequencing finds most of what culture finds.", "Infection", "Clinical accuracy", None, None, [{"how": "supports", "report": f"RPT-{ids[0]}", "passage": "Sequencing was positive in 45 of 50 infected patients"}])["claim"]
    service.settle(rid, [c], "approve", "Ada Realname")
    out = service.make_exhibit(rid, str(tmp_path / "site"))
    site = tmp_path / "site"
    said = (site / "recording.js").read_text()
    assert (site / "index.html").exists() and out
    assert "Sequencing finds most" in said and "45 of 50 infected patients" in said
    assert "Ada Realname" not in said and "Funding came from a public body" not in said and str(tmp_path) not in said
    assert "Ada Realname" in (service.make_exhibit(rid, str(tmp_path / "named"), names=True) and (tmp_path / "named" / "recording.js").read_text())


def test_work_is_shared_and_handed_over(review):
    rid, ids = review
    r = agent.plan(rid, recipe="diagnostic_accuracy")
    assert "Set the question" in r and "ready" in r
    with ledger.acting("Wren", "agent", None, "test"):
        agent.note(rid, [{"kind": "decision", "text": "Children are left out because reference values differ."}])
    t = service.list_tasks(rid)
    with pytest.raises(ValueError, match="waits"):
        service.update_task(rid, t[2]["id"], "doing")
    service.update_task(rid, t[0]["id"], "done")
    h = agent.resume(rid)
    assert "Children are left out" in h and f"T{t[1]['id']} [ready]" in h
    from evidencedesk import workspace
    d = service.db()
    one, two = workspace.open_session(d, "one"), workspace.open_session(d, "two")
    a = workspace.lease(d, rid, "screen:x", ids[:3], one)
    b = workspace.lease(d, rid, "screen:x", ids, two)
    assert a == ids[:3] and b == ids[3:]


def test_every_recipe_reads(home):
    from evidencedesk import documents, findings, pooling
    for r in service.list_recipes():
        f = service.get_recipe(r["id"])
        assert f["version"] and f["for"] and f["deliverables"]
        assert not f["checklist"] or f["checklist"] in documents.LISTS
        assert all(t in findings.TOOLS for t in f["tools"])
        rid = service.create_review(r["name"], "human")["review_id"]
        assert len(service.start_recipe(rid, r["id"])["tasks"]) == len(f["steps"])


def test_rest_tokens_live_and_files(review, monkeypatch):
    monkeypatch.setenv("EVIDENCEDESK_NO_WATCH", "1")
    from fastapi.testclient import TestClient
    from evidencedesk.api import agent_token, create_app, token
    rid, ids = review
    a, c = claimed(rid, ids)
    me, bot = {"x-evidencedesk-token": token(), "x-evidencedesk-name": "Robin"}, {"x-evidencedesk-token": agent_token(), "x-evidencedesk-agent": "Wren"}
    with TestClient(create_app()) as t:
        assert t.post("/api/op/scene", json={"review_id": rid}).status_code == 401
        assert t.post("/api/op/settle", json={"review_id": rid, "refs": [c], "decision": "approve", "reviewer": "Robin"}, headers=bot).status_code == 403
        s = t.post("/api/op/scene", json={"review_id": rid}, headers=me).json()["result"]
        assert s["claims"] == 1 and s["waiting"]
        assert t.post("/api/op/settle", json={"review_id": rid, "refs": [c], "decision": "approve", "reviewer": "Robin"}, headers=me).json()["ok"]
        r = t.post("/api/op/add_gap", json={"review_id": rid, "question": "What does it cost?"}, headers=bot).json()
        assert r["ok"]
        ev = service.events(rid, newest=True, limit=2)
        assert (ev[0]["actor"], ev[0]["actor_kind"], ev[0]["channel"]) == ("Wren", "agent", "rest")
        assert (ev[1]["actor"], ev[1]["actor_kind"], ev[1]["channel"]) == ("Robin", "reviewer", "page")
        assert "resume" in t.post("/api/agent/guide", headers=bot).text
        for path, kind in ((f"figure/forest.svg?analysis={a}", "image/svg+xml"), (f"figure/forest.pdf?analysis={a}", "application/pdf"), (f"figure/bias.png", "image/png"), ("evidence.xlsx", None), ("references.bib", None),
                           (f"analyses/{a.split('-')[1]}/scripts.zip", "application/zip")):
            x = t.get(f"/api/reviews/{rid}/{path}", headers=me)
            assert x.status_code == 200 and len(x.content) > 50 and (not kind or x.headers["content-type"].startswith(kind)), path
        assert t.get(f"/api/reviews/{rid}/figure/forest.svg", headers=me).status_code == 400
        x = t.post(f"/api/reviews/{rid}/project", data={"texts": "none"}, headers=me)
        assert x.content[:2] == b"PK"
        y = t.post("/api/open", files={"file": ("a.evidence", x.content)}, headers=me).json()
        assert y["ok"], y
        assert t.post("/api/open", files={"file": ("a.evidence", b"nonsense")}, headers=me).status_code == 400


def test_cli_agent_keeps_one_session(review, capsys):
    from evidencedesk.cli import main
    rid, _ = review
    main(["agent", "status", str(rid), "--as", "Finch"])
    main(["agent", "note", json.dumps({"review_id": rid, "notes": ["hello"]}), "--as", "Finch"])
    assert "noted 1" in capsys.readouterr().out
    assert len([s for s in service.sessions() if s["name"] == "Finch"]) == 1
    main(["agent", "resume", str(rid), "--as", "Finch"])
    assert "hello" in capsys.readouterr().out


def test_old_database_is_kept_before_upgrade(home):
    import sqlite3
    from evidencedesk.db import DB
    p = home / "old.db"
    d = DB(p)
    d.insert("reviews", {"title": "Old", "evidence_type": "human", "created_at": "2025-01-01", "archived": 0}) if "archived" in {r["name"] for r in d.q("PRAGMA table_info(reviews)")} else \
        d.insert("reviews", {"title": "Old", "evidence_type": "human", "created_at": "2025-01-01"})
    c = sqlite3.connect(p)
    for t in ("events", "changes", "sessions", "leases", "tasks", "memory", "facts", "findings", "claims", "claim_links"):
        c.execute(f"DROP TABLE IF EXISTS {t}")
    c.execute("PRAGMA user_version=1")
    c.commit()
    c.close()
    d2 = DB(p)
    assert d2.one("SELECT title FROM reviews")["title"] == "Old"
    assert d2.one("SELECT COUNT(*) c FROM findings")["c"] == 0


def test_mcp_door_names_the_agent_and_refuses_approval(review):
    import asyncio
    import os
    import sys
    from pathlib import Path
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    rid, ids = review
    env = {**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parent.parent)}

    async def go():
        async with stdio_client(StdioServerParameters(command=sys.executable, args=["-B", "-m", "evidencedesk", "mcp"], env=env)) as (r, w):
            async with ClientSession(r, w) as s:
                await s.initialize()
                names = {t.name for t in (await s.list_tools()).tools}
                assert {"join", "resume", "take", "claim", "pool", "write", "audit"} <= names and "settle" not in names

                async def call(tool, **kw):
                    return (await s.call_tool(tool, kw)).content[0].text
                assert "You are Wren" in await call("join", name="Wren", doing="testing")
                assert "FND-" in await call("take", review_id=rid, report_id=f"RPT-{ids[0]}", findings=[{"kind": "statement", "label": "Funding", "passage": "Funding came from a public body."}])
                assert "for people" in await call("op", name="settle", args={"review_id": rid, "refs": ["FND-1"], "decision": "approve", "reviewer": "Robin"})
                assert f"RPT-{ids[0]}" in await call("waiting", review_id=rid)
    asyncio.run(go())
    e = service.events(rid, newest=True, limit=1)[0]
    assert (e["actor"], e["actor_kind"], e["channel"], e["op"]) == ("Wren", "agent", "mcp", "add_findings")
    assert service.list_findings(rid)[0]["status"] == "proposed"
