"""Offline regression tests. All records and passages are invented."""
import json
from pathlib import Path

import pytest

from evidencedesk import agent, claims, cloud, fulltext, integrity, ledger, papers, service
from evidencedesk.dedup import Deduper
from evidencedesk.engine import store_record
from tests.conftest import rec


def insert(review, **kwargs):
    d = service.db()
    kwargs.setdefault("title", "Bridge deflection under a load")
    i, _ = store_record(d, review, rec("test", str(review), **kwargs))
    return Deduper(d, review).attach(i)["report_id"]


@pytest.fixture()
def review(home):
    return service.create_review("Bridge monitoring")["review_id"]


def test_index_incremental_and_citation(review, home, monkeypatch):
    rep = insert(review, abstract="A single bridge was surveyed.")
    d = service.db()
    quote = "At dawn, the median deflection was 4 mm."
    fulltext.upload(d, review, rep, "bridge.txt", ("Unrelated details.\n\n" + quote).encode(), "upload", "person")
    result = papers.scan(d, review, home / "passages.jsonl")
    assert result["passages"] == 4 and result["reindexed"] == 1
    rows = [json.loads(x) for x in (home / "passages.jsonl").read_text().splitlines()]
    assert rows[-1]["text"] == quote
    ref = rows[-1]["ref"]
    with monkeypatch.context() as mp:
        mp.setattr(fulltext, "segments", lambda *a: pytest.fail("unchanged source was parsed again"))
        assert papers.scan(d, review)["reindexed"] == 0
        out = agent.paper(review, "deflection dawn | absent", budget=300)
        assert len(out) <= 300 and ref in out and "SOURCE TEXT" in out
        assert "Unrelated details" in agent.paper(review, ref=ref)
    with ledger.acting("Juniper", "agent", None, "test"):
        agent.take(review, rep, facts={"measurement": {"value": "4 mm", "ref": ref}})
    row = d.one("SELECT * FROM facts")
    assert (row["passage"], row["passage_verified"], row["status"]) == (quote, 1, "proposed")
    with pytest.raises(ValueError):
        agent.take(review, rep, facts={"measurement": {"value": "5", "ref": ref, "passage": "edited"}})
    other = service.create_review("Other")["review_id"]
    insert(other)
    with pytest.raises(ValueError):
        agent.paper(other, ref=ref)
    with pytest.raises(ValueError):
        agent.take(review, rep + 1, facts={"a": {"value": 2, "ref": ref}})
    p = Path(d.one("SELECT segments_path FROM text_extractions")["segments_path"])
    p.write_text(p.read_text().replace("deflection", "displacement"))
    with pytest.raises(ValueError, match="stale"):
        agent.paper(review, ref=ref)
    assert "displacement" in agent.paper(review, "displacement")
    p.unlink()
    assert "extraction issues" in agent.paper(review, "displacement")
    assert "unreadable" in agent.paper(review, "surveyed")
    assert service.verify_ledger()["ok"]


def test_budget_paging_and_filter(review):
    rep = insert(review, abstract="Pillars. " * 200)
    assert "offset=1" in agent.paper(review, "pillars", limit=1)
    assert "Raise budget" in agent.paper(review, "pillars", budget=200)
    assert len(agent.paper(review, report_id=rep, budget=600, offset=1)) <= 600
    for q in ["***)", "a" * 401]:
        with pytest.raises(ValueError):
            agent.paper(review, q)
    assert agent.paper(review, "gibberish OR *")[:8] == "No match"
    service.db().update("reports", rep, {"merged_into": rep})
    assert papers.scan(service.db(), review)["reports"] == 0
    assert "No match" in agent.paper(review, "pillars")


def test_crossref_direction_title_cache_and_restore(review, monkeypatch, respx_mock):
    monkeypatch.delenv("EVIDENCEDESK_OFFLINE", raising=False)
    doi = "10.1234/bridge"
    rep = insert(review, doi=doi)
    d = service.db()
    m = {"title": ["Something unrelated"], "DOI": doi,
         "updated-by": [{"type": "retraction", "DOI": "10.1234/r", "source": "retraction-watch"},
                        {"type": "correction", "DOI": "10.1234/c"},
                        {"type": "expression_of_concern", "DOI": "10.1234/e"}]}
    route = respx_mock.get("https://api.crossref.org/works/" + doi).respond(200, json={"message": m})
    assert "retraction" in agent.read(rep)
    assert "title-mismatch" in agent.paper(review, "bridge")
    assert "correction" in agent.find("bridge", review)
    assert route.call_count == 1
    assert {x["kind"] for x in claims.open_flags(d, review)} == {"title-mismatch", "retraction", "correction", "concern"}
    route.respond(503)
    assert papers.scan(d, review, refresh=True)["unresolved"] == 1
    assert "retraction" in agent.paper(review)
    assert len(claims.open_flags(d, review)) == 4
    route.respond(200, json={"message": {"DOI": doi, "title": ["BRIDGE deflection under a load."],
                                         "update-to": [{"type": "retraction", "DOI": "10.1234/another"}]}})
    papers.scan(d, review, refresh=True)
    assert not claims.open_flags(d, review)
    assert "title:match" in agent.read(rep)
    assert service.verify_ledger()["ok"]


def test_unknown_is_not_evidence_of_fraud(review, monkeypatch, respx_mock):
    monkeypatch.delenv("EVIDENCEDESK_OFFLINE", raising=False)
    rep = insert(review, doi="10.1234/absent")
    route = respx_mock.get("https://api.crossref.org/works/10.1234/absent").respond(404)
    assert "not-found" in agent.read(rep)
    assert [x["kind"] for x in claims.open_flags(service.db(), review)] == ["unresolved"]
    monkeypatch.setenv("EVIDENCEDESK_OFFLINE", "1")
    agent.paper(review)
    assert route.call_count == 1


def test_pmid_and_offline(review, monkeypatch, respx_mock):
    rep = insert(review, pmid="100")
    monkeypatch.setenv("EVIDENCEDESK_OFFLINE", "1")
    assert "offline" in agent.read(rep)
    monkeypatch.delenv("EVIDENCEDESK_OFFLINE")
    respx_mock.get(integrity.BASE + "search").respond(200, json={"resultList": {"result": [
        {"id": "100", "source": "MED", "title": "Bridge deflection under a load", "doi": "10.1234/d"}]}})
    respx_mock.get("https://api.crossref.org/works/10.1234/d").respond(200, json={
        "message": {"DOI": "10.1234/d", "title": ["Bridge deflection under a load"]}})
    assert "Crossref title:match" in agent.read(rep)


def test_web_cache_and_boundaries(review, monkeypatch, respx_mock):
    monkeypatch.delenv("EVIDENCEDESK_OFFLINE", raising=False)
    monkeypatch.setenv("EVIDENCEDESK_WEB_HOSTS", "publisher.example")
    monkeypatch.setenv("EVIDENCEDESK_WEB_PROVIDER", "direct")
    monkeypatch.setattr("socket.getaddrinfo", lambda *a, **k: [(0, 0, 0, 0, ("1.1.1.1", 443))])
    url = "https://publisher.example/bridge"
    for bad in [url + "?key=x", "https://publisher.example@evil.example/path", "http://publisher.example",
                "https://127.0.0.1/", "https://publisher.example:5000", url + "#secret"]:
        with pytest.raises(ValueError):
            agent.page(review, bad)
    doc = "<title>Bridge</title><article><script>hidden</script><p>" + "Deflection. " * 20 + "</p></article>"
    route = respx_mock.get(url).respond(200, text=doc, headers={"content-type": "text/html"})
    assert "RPT-" in agent.page(review, url)
    assert "cached" in agent.page(review, url)
    assert route.call_count == 1
    assert "Deflection" in agent.paper(review, "deflection")
    assert "No match" in agent.paper(review, "hidden")
    assert service.db().one("SELECT ft_status FROM reports")["ft_status"] == "not_sought"
    assert service.verify_ledger()["ok"]


def test_firecrawl_key_stays_at_provider(review, monkeypatch, respx_mock):
    monkeypatch.delenv("EVIDENCEDESK_OFFLINE", raising=False)
    monkeypatch.setenv("EVIDENCEDESK_WEB_HOSTS", "publisher.example")
    monkeypatch.setenv("EVIDENCEDESK_WEB_PROVIDER", "firecrawl")
    monkeypatch.setenv("EVIDENCEDESK_FIRECRAWL_API_KEY", "example-key")
    monkeypatch.setattr("socket.getaddrinfo", lambda *a, **k: [(0, 0, 0, 0, ("1.1.1.1", 443))])
    route = respx_mock.post("https://api.firecrawl.dev/v2/scrape").respond(200, json={
        "success": True, "data": {"metadata": {"title": "Bridge", "statusCode": 200}, "markdown": "Load. " * 25}})
    assert "example-key" not in agent.page(review, "https://publisher.example/bridge")
    req = route.calls.last.request
    assert req.headers["authorization"] == "Bearer example-key"
    assert "example-key" not in req.content.decode()
    assert "example-key" not in str(service.db().q("SELECT * FROM events"))


@pytest.mark.parametrize("dest", ["drive:QA", "onedrive:QA"])
def test_backup_and_restore(review, home, monkeypatch, dest):
    rep = insert(review)
    fulltext.upload(service.db(), review, rep, "paper.txt", b"Specific text.", "upload", "person")
    monkeypatch.setenv("EVIDENCEDESK_BACKUP_PASSWORD", "test-pass")
    remote = {}
    def copy(src, dst):
        if src in remote:
            Path(dst).write_bytes(remote[src])
        else:
            remote[dst] = Path(src).read_bytes()
    monkeypatch.setattr(cloud, "_transfer", copy)
    obj = cloud.backup(review, dest)
    assert obj["texts_left_out"] == 1 and obj["encrypted"]
    assert remote[obj["remote"]].startswith(b"EVIDENCE1")
    new = cloud.restore(obj["remote"])["review_id"]
    assert new != review and "No match" in agent.paper(new, "specific")
    key = cloud.backup(review, dest, "all")["remote"]
    assert "Specific text." in agent.paper(cloud.restore(key)["review_id"], "specific")
    remote[key] += b"corrupted"
    with pytest.raises(ValueError, match="checksum"):
        cloud.restore(key)


def test_destinations_and_ssh(monkeypatch):
    for remote in [":local:/tmp", "a:etc", "drive:../alice", "drive:/", "--flag:dir", "drive,key=secret:"]:
        with pytest.raises(ValueError):
            cloud._remote(remote)
    calls = []
    def run(argv):
        calls.append(argv)
        return type("Exit", (), {"returncode": 7})
    monkeypatch.setattr(cloud.subprocess, "run", run)
    assert cloud.vm("cloud", ["agent", "paper", "1", "x; touch /tmp/y"], "/workspace/ed") == 7
    assert "StrictHostKeyChecking=yes" in calls[0] and "'x; touch /tmp/y'" in calls[0][-1]


def test_offline_after_restore_keeps_publisher_warning(review, home, monkeypatch, respx_mock):
    monkeypatch.delenv("EVIDENCEDESK_OFFLINE")
    insert(review, doi="10.1234/abc")
    respx_mock.get("https://api.crossref.org/works/10.1234/abc").respond(200, json={
        "message": {"DOI": "10.1234/abc", "title": ["Bridge deflection under a load"],
                    "updated-by": [{"DOI": "10.1234/z", "type": "retraction"}]}})
    assert "retraction" in agent.paper(review)
    service.export_project(review, str(home / "x.evidence"))
    new = service.import_project(path=str(home / "x.evidence"))["review_id"]
    service.db().x("DELETE FROM citation_cache")
    monkeypatch.setenv("EVIDENCEDESK_OFFLINE", "1")
    out = agent.paper(new)
    assert "retraction" in out and "offline" in out


def test_parallel_scan_and_numerical_title_conflict(review, monkeypatch, respx_mock):
    monkeypatch.delenv("EVIDENCEDESK_OFFLINE")
    for number in [20, 33]:
        doi = f"10.1234/bridge{number}"
        r = rec("invented", str(number), doi=doi, year=2000 + number,
                title=f"Structural monitoring of {number} bridges across the northern district")
        Deduper(service.db(), review).attach(store_record(service.db(), review, r)[0])
        respx_mock.get("https://api.crossref.org/works/" + doi).respond(200, json={
            "message": {"DOI": doi, "title": [r["title"].replace("33", "34")]}})
    result = papers.scan(service.db(), review)
    assert result["reports"] == 2 and list(result["flagged"].values()) == [["title-mismatch"]]
    assert service.verify_ledger()["ok"]


def test_reader_mcp_and_rest(review, monkeypatch):
    import asyncio
    from fastapi.testclient import TestClient
    from evidencedesk.api import agent_token, create_app
    from evidencedesk.mcp_server import build
    monkeypatch.setenv("EVIDENCEDESK_MCP_READER", "1")
    monkeypatch.setenv("EVIDENCEDESK_NO_WATCH", "1")
    assert [t.name for t in asyncio.run(build(full=True).list_tools())] == ["paper"]
    insert(review, abstract="The gauge recorded six millimetres.")
    with TestClient(create_app()) as client:
        headers = {"x-evidencedesk-token": agent_token(), "x-evidencedesk-agent": "Lark"}
        res = client.post("/api/agent/paper", headers=headers, json={"review_id": review, "query": "gauge"})
        assert res.status_code == 200 and "six millimetres" in res.text
        counts = client.post("/api/agent/paper", headers=headers,
                             json={"review_id": review, "query": "gauge", "select": "count"})
        assert counts.json()["reports"] == 1
        line = client.post("/api/agent/paper", headers=headers,
                           json={"review_id": review, "select": "gauge recorded"})
        assert "six millimetres" in line.text
        assert client.post("/api/agent/backup", headers=headers, json={}).status_code == 404
