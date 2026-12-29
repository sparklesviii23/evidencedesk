"""Regression tests for file-scoped positional import identifiers."""
import base64
import hashlib

import pytest

TITLES = {
    "A": "Synthetic alpha measurement during follow up",
    "B": "Synthetic beta intervention and control",
    "C": "Synthetic gamma population outcomes",
}


def _ris(letters, *, doi=True, accession=False):
    return "".join(
        f"TY  - JOUR\nTI  - {TITLES[x]}\nAU  - Author{x}, A\nPY  - 2020\n"
        + (f"DO  - 10.99999/fictional-{x.lower()}\n" if doi else "")
        + (f"AN  - stable-{x}\n" if accession else "")
        + "ER  -\n"
        for x in letters
    )


def _export(fmt, letters):
    if fmt == "ris":
        return _ris(letters)
    if fmt == "csv":
        # DOIs are native CSV IDs, so omit them to exercise the fallback.
        return "Title,Authors,Year\n" + "".join(
            f"{TITLES[x]},Author{x} A,2020\n" for x in letters
        )
    if fmt == "bibtex":
        return "\n".join(
            f"@article{{, title={{{TITLES[x]}}}, author={{Author{x} A}}, year={{2020}}, doi={{10.99999/fictional-{x.lower()}}}}}"
            for x in letters
        )
    if fmt == "endnote_xml":
        return "<xml><records>" + "".join(
            f"<record><titles><title>{TITLES[x]}</title></titles>"
            f"<electronic-resource-num>10.99999/fictional-{x.lower()}</electronic-resource-num></record>"
            for x in letters
        ) + "</records></xml>"
    raise AssertionError(fmt)


def _import(S, review, name, contents, *, platform="Zotero RIS", fmt=None):
    data = contents.encode()
    result = S.import_records(
        review, file_name=name, content_b64=base64.b64encode(data).decode(),
        platform=platform, fmt=fmt,
    )
    hits = S.db().q(
        """SELECT h.rank, r.id, r.title, r.source_record_id, rr.report_id
             FROM record_hits h JOIN records r ON r.id=h.record_id
             JOIN record_report rr ON rr.record_id=r.id
             WHERE h.import_id=? ORDER BY h.rank""", (result["import_id"],)
    )
    assert result["sha256"] == hashlib.sha256(data).hexdigest()
    assert result["records"] == len(hits)
    return result, hits


@pytest.mark.parametrize("fmt,extension", [
    ("ris", "ris"), ("csv", "csv"), ("bibtex", "bib"), ("endnote_xml", "xml"),
])
def test_positional_ids_are_file_scoped(home, fmt, extension):
    from evidencedesk import service as S
    rid = S.create_review("Fictional repeat exports")["review_id"]
    first = None
    for i, letters in enumerate(("AB", "BA", "C", "AB")):
        result, hits = _import(S, rid, f"export-{i}.{extension}", _export(fmt, letters), fmt=fmt)
        assert [h["title"] for h in hits] == [TITLES[x] for x in letters]
        assert [h["rank"] for h in hits] == list(range(1, len(letters)+1))
        assert result["new_records"] == (2, 2, 1, 0)[i]
        assert all(h["source_record_id"] == f"file-sha256:{result['sha256']}:row{h['rank']}" for h in hits)
        if i == 0:
            first = hits
        if i == 3:
            assert hits == first  # identical bytes despite a different file name
    assert {r["title"] for r in S.list_reports(rid)} == set(TITLES.values())
    counts = S.prisma_counts(rid)
    assert counts["identification"]["records_total"] == 5
    assert counts["identification"]["duplicates_removed"] == 2
    assert counts["screening"]["records_screened"] == 3
    assert all(c["ok"] for c in counts["checks"][:-1])


def test_ris_stable_accessions_still_reuse_records(home):
    from evidencedesk import service as S
    rid = S.create_review("Fictional stable accessions")["review_id"]
    first = None
    for i, letters in enumerate(("AB", "BA", "C", "AB")):
        result, hits = _import(S, rid, f"stable-{i}.ris", _ris(letters, accession=True))
        assert [h["title"] for h in hits] == [TITLES[x] for x in letters]
        assert [h["source_record_id"] for h in hits] == [f"stable-{x}" for x in letters]
        assert result["new_records"] == (2, 0, 1, 0)[i]
        if i == 0:
            first = [h["id"] for h in hits]
        if i == 1:
            assert [h["id"] for h in hits] == first[::-1]
    assert len(S.list_reports(rid)) == 3


def test_ris_distinct_rows_without_dois_and_exact_replay(home):
    from evidencedesk import service as S
    rid = S.create_review("Fictional RIS without DOIs")["review_id"]
    for i, letters in enumerate(("AB", "BA", "C", "AB")):
        result, hits = _import(S, rid, f"no-doi-{i}.ris", _ris(letters, doi=False))
        assert [h["title"] for h in hits] == [TITLES[x] for x in letters]
        assert result["new_records"] == (2, 2, 1, 0)[i]
    assert len(S.list_reports(rid)) == 3
    assert all(r["doi"] is None for r in S.list_reports(rid))


def test_ris_preserves_legacy_rows_and_distinct_reviews(home):
    from evidencedesk import service as S
    from evidencedesk.importers import parse_ris
    from evidencedesk.engine import store_record
    from evidencedesk.dedup import Deduper
    rid = S.create_review("Fictional legacy review")["review_id"]
    old = parse_ris(_ris("A"), "zotero_ris")[0]
    # Simulate the legacy storage key; the patch must never update this row.
    old["source_record_id"] = "row1"
    old_id, _ = store_record(S.db(), rid, old)
    Deduper(S.db(), rid).attach(old_id)
    snapshot = S.db().one("SELECT * FROM records WHERE id=?", (old_id,))
    result, hits = _import(S, rid, "new.ris", _ris("C"))
    assert result["new_records"] == 1
    assert hits[0]["id"] != old_id and hits[0]["title"] == TITLES["C"]
    assert S.db().one("SELECT * FROM records WHERE id=?", (old_id,)) == snapshot
    assert len(S.list_reports(rid)) == 2
    other = S.create_review("Fictional separate review")["review_id"]
    result, hits2 = _import(S, other, "new.ris", _ris("C"))
    assert result["new_records"] == 1
    assert hits2[0]["id"] != hits[0]["id"]
    assert len(S.list_reports(other)) == 1


def test_web_import_preserves_hits_and_uncertain_duplicates(home):
    from fastapi.testclient import TestClient
    from evidencedesk import api, service as S
    rid = S.create_review("Fictional browser upload")["review_id"]
    # Similar citation, but missing author/DOI: no evidence for an automatic merge.
    a = "TY  - JOUR\nTI  - A fictional long bibliographic title without identifiers\nER  -\n"
    b = a.replace("without identifiers", "without an identifier")
    with TestClient(api.create_app(), headers={"X-EvidenceDesk-Token": api.token()}) as client:
        for i, contents in enumerate((a, b, a)):
            response = client.post(
                f"/api/reviews/{rid}/import",
                files={"file": (f"web-{i}.ris", contents.encode(), "application/x-research-info-systems")},
                data={"platform": "Zotero RIS"},
            )
            assert response.status_code == 200 and response.json()["ok"]
            result = response.json()["result"]
            assert result["new_records"] == (1, 1, 0)[i]
            hit = S.db().one(
                "SELECT r.title FROM records r JOIN record_hits h ON h.record_id=r.id WHERE h.import_id=?",
                (result["import_id"],),
            )
            assert hit["title"] == contents.splitlines()[1].removeprefix("TI  - ")
    assert len(S.list_reports(rid)) == 2
    assert S.prisma_counts(rid)["dedup"]["pending_uncertain_matches"] == 1


def test_books_from_pubmed_keep_their_title():
    """Guidelines are stored as books, with other field names than articles have."""
    from evidencedesk.adapters.pubmed import parse_pubmed_xml
    from evidencedesk.importers import parse_medline
    text = "PMID- 1\nPB  - Some Health Body\nDP  - 2024\nBTI - Guidelines on a made-up illness: \n      Module 3\nPT  - Practice Guideline\n"
    xml = (b"<PubmedArticleSet><PubmedBookArticle><BookDocument><PMID>1</PMID><Book><Publisher><PublisherName>Some Health Body"
           b"</PublisherName></Publisher><BookTitle>Guidelines on a made-up illness: Module 3</BookTitle><PubDate><Year>2024</Year>"
           b"</PubDate></Book><PublicationType>Practice Guideline</PublicationType></BookDocument></PubmedBookArticle></PubmedArticleSet>")
    for rec in (parse_medline(text, "PubMed")[0], parse_pubmed_xml(xml)[0]):
        assert rec["title"] == "Guidelines on a made-up illness: Module 3"
        assert (rec["year"], rec["journal"], rec["authors"], rec["pub_types"]) == (2024, "Some Health Body", [], ["Practice Guideline"])
