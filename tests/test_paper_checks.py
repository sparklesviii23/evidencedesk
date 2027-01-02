"""Offline screening. Generated arrays are fixtures, not data from a real paper."""

import json
import sqlite3

import cv2 as cv
import numpy as np
import pymupdf
import pytest

from evidencedesk import cli, compiler, facts, figure_checks, paper_checks, semantic

XML = """<article><front><article-meta>
<title-group><article-title>Mountain ecology</article-title></title-group>
<related-article related-article-type="correction-forward"/>
<related-article related-article-type="retracted-article"><article-title>RETRACTED: Other</article-title></related-article>
</article-meta></front>
<body>
<p>A total of 4 of 10 participants (70%) were observed.</p>
<p>The probability was <italic>p</italic> = 1.7.</p>
<p>95% CI [3.4, 1.2].</p>
<table-wrap><caption>Sampling</caption><table>
<thead><tr><th>Site</th><th>Height (cm)</th><th>P value</th><th>SD</th><th>Pearson r</th></tr></thead>
<tbody><tr><td>Maple</td><td>12.5</td><td>−0.2</td><td>-1</td><td>1.3</td></tr>
<tr><td>Oak</td><td>16.5</td><td>0.3</td><td>3</td><td>−0.9</td></tr></tbody>
</table></table-wrap></body>
<back><ref-list><ref><article-title>RETRACTED: Different article</article-title></ref></ref-list></back>
</article>"""


def archive(tmp_path, name="source", xml=XML):
    return compiler.compile_bytes(xml.encode(), name + ".xml", tmp_path / (name + ".xml.edc"))


def arrays():
    noise = np.random.default_rng(42).integers(0, 255, (340, 800), dtype="uint8")
    return cv.GaussianBlur(noise, (5, 5), 1)


def pdf_bytes(frame, pages=1):
    with pymupdf.open() as pdf:
        for i in range(pages):
            page = pdf.new_page()
            page.insert_image(pymupdf.Rect(10, 10, 550, 340), stream=cv.imencode(".png", frame)[1].tobytes())
        return pdf.tobytes()


def test_numeric_signals_are_resolvable_and_compact(tmp_path):
    doc = archive(tmp_path)
    path = tmp_path / "facts.db"
    facts.build(tmp_path, path)
    with facts.connect(path) as db:
        result = paper_checks.report(db, limit=9)
        assert result["signals"] == {
            "count-percent": 1,
            "p-value-range": 2,
            "interval-order": 1,
            "negative-spread": 1,
            "correlation-range": 1,
            "correction-forward": 1,
        }
        for item in result["matches"]:
            assert item["sha256"] == doc.sha256
            assert item.get("literal", "") in doc.resolve(item["ref"]).plain
        images = paper_checks.report(db, question="Which images look reused?")
        assert images["matches"] == []
        assert images["papers_with_checks"] == {"images": 0}
        assert paper_checks.report(db, question="Are there any corrections?")["signals"] == {
            "correction-forward": 1
        }
        page = paper_checks.report(db, question="Check percentages and p values", limit=2, offset=1)
        assert page["remaining"] == 3
        assert page["checks"] == ["numbers"]
        with pytest.raises(ValueError):
            paper_checks.report(db, paper="missing")
    q = 'In "Mountain ecology", what was "Height (cm)" for "Maple"?'
    answer = semantic.ask(path, q, None, None, brief=True, expect=">= 12.5")["answers"][0]
    assert answer["needs_review"] and answer["value"] == "12.5"
    assert answer["comparison"]["printed_value"] == "matches"
    assert answer["integrity"]["signals"]["negative-spread"] == 1
    assert doc.resolve(answer["cells"][0]).plain == "12.5"
    assert (
        semantic.ask(path, q, None, None, expect="< 12")["answers"][0]["comparison"]["printed_value"]
        == "differs"
    )
    bad = semantic.ask(path, "Unknown topic?", None, None, brief=True, expect="= 10")["answers"][0]
    assert bad["value"] is None and bad["comparison"]["printed_value"] == "unresolved"


def test_boundary_cases_no_verdict(tmp_path):
    xml = """<article><front><article-title>Unmarked</article-title></front>
    <body><p>1/3 (33.3%) and 2 out of 3 (67%)</p><p>1 of 8 (13%)</p>
    <p>Weighted 1 of 8 (90%).</p><p>p=1.1 × 10−5 and p = 2e-6 and p-value=0 and p-value=1</p>
    <p>Ca/P = 1.65. With the parameter p=4, power P = 140 W.</p>
    <p>95% CI −4.2 to −0.5.</p><p>We cite a retracted article.</p></body>
    <sub-article><body><p>p=2</p></body></sub-article></article>"""
    p = tmp_path / "study.xml"
    p.write_text(xml)
    out = paper_checks.audit_path(p, question="Is it fabricated?")
    assert out["coverage"]["count-percent"] == 3 and out["signals"] == {}
    assert out["coverage"]["interval-order"] == 1
    assert out["coverage"]["p-value-range"] == 2
    assert out["model_calls"] == 0 and set(tmp_path.iterdir()) == {p}


def test_publisher_labels_do_not_prove_intent(tmp_path):
    xml = XML.replace("Mountain ecology", "RETRACTED ARTICLE: Mountain ecology").replace(
        "correction-forward", "retraction-forward"
    )
    doc = archive(tmp_path, xml=xml)
    result = paper_checks.audit_path(doc.path, question="Was this retracted?")
    assert result["signals"] == {"retracted-label": 1, "retraction-forward": 1}
    with pytest.raises(ValueError):
        paper_checks.compile_question("__import__('os')")
    with pytest.raises(ValueError):
        semantic.check_expectation({"value": "1"}, "= 1+1")
    with pytest.raises(ValueError):
        semantic.ask(None, None, "batch", None, expect="= 0")


@pytest.mark.parametrize("mirror", [False, True])
def test_localized_copy_survives_compression(tmp_path, mirror):
    frame = arrays()
    frame[100:280, 500:690] = frame[60:240, 80:270][:, :: -1 if mirror else 1]
    frame = cv.imdecode(cv.imencode(".jpg", frame, [cv.IMWRITE_JPEG_QUALITY, 90])[1], cv.IMREAD_GRAYSCALE)
    pdf = tmp_path / "test.pdf"
    pdf.write_bytes(pdf_bytes(frame))
    result = paper_checks.audit_path(pdf, question="Did the figures reuse pixels?")
    assert result["coverage"]["scanned"] == 1
    hits = result["matches"]
    assert len(hits) == 1 and hits[0]["page"] == 1 and hits[0]["patches"] >= 8
    assert hits[0]["transform"] == ("mirror-x" if mirror else "translation")
    a, b = hits[0]["boxes"]
    assert a[0] < 155 < a[2] and b[0] < 580 < b[2]


def test_unrelated_images_and_page_furniture():
    frame = arrays()
    assert not list(figure_checks.regions(frame))
    assert not list(figure_checks.regions(np.full_like(frame, 255)))
    stats, hits, digests = figure_checks.scan(pdf_bytes(frame, 3))
    assert not hits and not digests and stats["shared_background"] == 1


def test_cross_paper_digest_and_no_rescan(tmp_path, monkeypatch, capsys):
    for name in ("first", "second"):
        compiler.compile_bytes(pdf_bytes(arrays()), name + ".pdf", tmp_path / (name + ".pdf.edc"))
    db = tmp_path / "index.db"
    stats = facts.build(tmp_path, db)
    assert stats["image_objects_scanned"] == 2 and stats["checked_papers"] == 2
    monkeypatch.setattr(figure_checks, "scan", lambda *_: pytest.fail("unexpected rescan"))
    cli.main(["facts", "audit", str(db), "--paper", "first", "--question", "Are any pictures duplicated?"])
    result = json.loads(capsys.readouterr().out)
    assert result["signals"] == {"identical-raster": 1}
    assert result["matches"][0]["peer"]["paper"] == "second"
    skipped = tmp_path / "skip.db"
    facts.build(tmp_path, skipped, images=False)
    assert paper_checks.audit_path(skipped)["coverage"]["images_disabled"] == 2


def test_review_manifest_and_old_snapshots(tmp_path):
    manifest = []
    for name, raw in [("A.pdf", pdf_bytes(arrays())), ("B.xml", XML.encode())]:
        sha = compiler.digest(raw)
        doc = compiler.compile_bytes(raw, name, tmp_path / (sha + ".edc"))
        manifest.append({"sha256": sha, "archive": doc.path.name, "format": doc.format, "report_id": 5})
    (tmp_path / "manifest.json").write_text(json.dumps({"files": manifest}))
    path = tmp_path / "index.db"
    facts.build(tmp_path, path)
    audit = paper_checks.audit_path(path, paper=manifest[1]["sha256"])
    assert audit["papers"] == 1 and audit["coverage"]["scanned"] == 1
    with sqlite3.connect(path) as db:
        db.execute("DROP TABLE audit_papers")
    with facts.connect(path) as db:
        assert paper_checks.brief(db, "A")["state"] == "not-indexed"
        with pytest.raises(ValueError, match="rebuild"):
            paper_checks.report(db)
