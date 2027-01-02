"""Offline compiler checks. Inputs are invented, including all mutation pairs."""
import json
from pathlib import Path

import pytest

from evidencedesk import cli, compiled, compiler, fulltext, service
from tests.test_papers import insert

SOURCE = """<?xml version="1.0"?>
<article xmlns:x="urn:research"><body>
<sec id="s1"><title>Trial results</title>
<p>In subgroup A, <xref rid="t1">Table 1</xref> did not show a 2.5 mm increase.</p>
<p>95% CI includes zero.</p><p>95% confidence interval text.</p>
<p>Not statistically significant.</p><p>No significant difference in the group.</p>
<p>A non-significant difference in height.</p><p>95 %CI with spacing.</p>
<table-wrap id="t1"><table><tr><th>mean</th><td>3</td></tr></table>
<table-wrap-foot><fn><p>After adjustment only.</p></fn></table-wrap-foot></table-wrap>
<fig><label>Figure A</label><caption><p>Annual means.</p></caption></fig>
<disp-formula><x:math>y = 3</x:math></disp-formula>
<supplementary-material x:href="appendix.csv"/>
</sec></body><back><ref id="r1">Corrections pending</ref></back></article>""".replace("\n", "\r\n").encode()


def make(path, data=SOURCE, name="source.xml"):
    return compiler.compile_bytes(data, name, path / "paper.edc")


def test_typed_view_offsets_and_exact_restore(tmp_path):
    doc = make(tmp_path)
    assert doc.original() == SOURCE
    para = next(doc.nodes("paragraph"))
    assert para.text == "In subgroup A, Table 1 did not show a 2.5 mm increase."
    cue = para.evidence()["cues"]["negation"][0]
    assert para.text[slice(*cue)] == "not"
    q = para.evidence()["quantities"][-1]
    assert q["value"] == "2.5" and q["unit"] == "mm"
    assert para.text[q["start"]:q["end"]] == q["literal"]
    assert doc.resolve(para.ref) == para
    assert next(doc.nodes("link")).attrs["rid"] == "t1"
    assert next(doc.nodes("supplement")).attrs["{urn:research}href"] == "appendix.csv"
    assert next(doc.nodes("cell")).text == "3"
    assert next(doc.nodes("equation")).text == "y = 3"
    assert compiled.query(tmp_path, ref=para.ref)["parents"][0]["label"] == "Trial results"
    dest = tmp_path / "source.xml"
    assert doc.restore(dest) == len(SOURCE) and dest.read_bytes() == SOURCE
    with pytest.raises(FileExistsError):
        doc.restore(dest)
    with pytest.raises(FileExistsError):
        make(tmp_path)


@pytest.mark.parametrize("old,new", [
    ("did not", "did"), ("2.5", "25"), (" mm", " cm"), ("subgroup A", "subgroup B"),
    ("Figure A", "Figure B"), ("adjustment only", "no adjustment"), ("pending", "issued"),
    ('rid="t1"', 'rid="t2"'), ("<td>3", "<td>8"),
])
def test_one_change_changes_view_and_invalidates_references(tmp_path, old, new):
    doc = make(tmp_path)
    raw = SOURCE.replace(old.encode(), new.encode(), 1)
    changed = compiler.compile_bytes(raw, "v2.xml", tmp_path/"changed.edc")
    assert doc.tree != changed.tree and changed.original() == raw and doc.original() == SOURCE
    with pytest.raises(ValueError, match="unknown"):
        changed.resolve(next(doc.nodes("paragraph")).ref)


def test_packets_and_pagination(tmp_path):
    doc = make(tmp_path)
    short = compiled.packet(doc, "a", "statistics", 3)
    broad = compiled.packet(doc, "a")
    assert short[:3] == ["a", [1, 1, 1, 1, 1], 4] and len(short[3]) == 3
    assert broad[2] == len(broad[3]) == 6
    assert all(doc.resolve(ref).plain == text for ref, text in broad[3])
    q = compiled.query(tmp_path, rule="expanded", limit=2)
    assert q["omitted"] == 4 and q["next_offset"] == 2
    tail = compiled.query(tmp_path, rule="expanded", full=True, offset=q["next_offset"])
    assert tail["next_offset"] is None
    assert [r[1:] for r in q["hits"] + tail["hits"]] == broad[3]
    assert compiled.query(tmp_path, ["after   ADJUSTMENT"], kind="footnote")["matches"] == 1
    assert compiled.query(tmp_path, ["2.5 mm"])["matches"] == 1
    assert compiled.query(tmp_path, rule="expanded", source_format="pdf")["formats"] == {}
    with pytest.raises(ValueError):
        compiled.query(tmp_path, rule="expanded", phrases=["xyz"])


def test_same_short_answer_can_hide_a_material_change(tmp_path):
    d1 = make(tmp_path)
    d2 = compiler.compile_bytes(SOURCE.replace(b"did not", b"did"), "b.xml", tmp_path/"b.edc")
    a, b = [compiled.packet(doc, "a") for doc in (d1, d2)]
    # The source references change, even if a rule returns exactly the same excerpts.
    assert [t for _, t in a[3]] == [t for _, t in b[3]] and a[3][0][0] != b[3][0][0]
    assert len(list(d1.paragraphs(["did not"]))) == 1 and not list(d2.paragraphs(["did not"]))


@pytest.mark.parametrize("data,name", [
    (b"\x00\xff\x01", "supplement.bin"), (b"<unfinished>", "paper.xml"),
    (b'<!DOCTYPE x [<!ENTITY e SYSTEM "file:///untrusted">]><x>&e;</x>', "article.xml"),
    (b"%PDF-truncated", "paper.pdf"),
])
def test_opaque_is_preserved_and_flagged(tmp_path, data, name):
    doc = make(tmp_path, data, name)
    assert doc.original() == data and doc.format == "opaque" and doc.warnings
    assert compiled.query(tmp_path)["sources_with_warnings"] == 1


def test_text_and_corruption(tmp_path):
    source = "± 1\tunit\r\n世界\n".encode()
    doc = make(tmp_path, source, "paper.txt")
    assert next(doc.nodes()).text.encode() == source
    data = doc.path.read_bytes()
    for bad in (data[:-2], data + b"extra", data[:-1] + bytes([data[-1] ^ 1])):
        doc.path.write_bytes(bad)
        with pytest.raises(ValueError):
            compiler.load(doc.path).original()
    for bad in (data[:2], b"0000" + data[4:], data[:compiler.HEADER.size] + b"?" + data[compiler.HEADER.size+1:]):
        doc.path.write_bytes(bad)
        with pytest.raises(ValueError):
            compiler.load(doc.path)


@pytest.mark.parametrize("text", ["Reconstructed text", ""])
def test_pdf_page_box_and_ocr_warning(tmp_path, monkeypatch, text):
    import pymupdf
    monkeypatch.setattr(compiler, "_ocr", lambda page: text)
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((60, 60), "Readable text")
        pdf.new_page().draw_rect((40, 40, 100, 100))
        source = pdf.tobytes()
    doc = make(tmp_path, source, "paper.pdf")
    first, second = doc.nodes("page")
    assert first.plain == "Readable text" and next(doc.nodes("paragraph")).attrs["box"]
    assert second.plain == text and second.attrs["text_source"] == ("ocr" if text else "empty")
    assert "page 2" in doc.warnings[0] and doc.original() == source


def test_review_and_cli(home, capsys):
    review = service.create_review("Sample")["review_id"]
    rep = insert(review)
    db = service.db()
    fulltext.upload(db, review, rep, "review.xml", SOURCE, "upload", "User")
    folder = home/"compiled"
    cli.main(["compile", str(review), "--out", str(folder)])
    assert json.loads(capsys.readouterr().out)["verified"] == 1
    doc, = compiled.documents(folder)
    cli.main(["compiled", str(folder), "--rule", "expanded", "--all"])
    q = json.loads(capsys.readouterr().out)
    assert q["matches"] == 6 and q["omitted"] == 0
    cli.main(["compiled", str(folder), "--ref", q["hits"][0][1]])
    assert json.loads(capsys.readouterr().out)["text"] == q["hits"][0][-1]
    cli.main(["restore-source", str(doc.path), "--out", str(home/"restored")])
    assert (home/"restored").read_bytes() == SOURCE
    source = Path(db.one("SELECT path FROM files")["path"])
    source.write_bytes(b"altered")
    assert compiler.compile_review(db, review, home/"changed")["missing_or_changed"]
    source.unlink()
    assert compiler.compile_review(db, review, home/"missing")["verified"] == 0
    assert compiled.query(home/"missing")["missing_or_changed"]
    with pytest.raises(ValueError):
        list(compiled.documents(home/"changed"))
    assert doc.original() == SOURCE


def test_review_rejects_archive_path_outside_folder(tmp_path):
    manifest = {"files": [{"sha256": "1"*64, "archive": "../elsewhere.edc"}]}
    (tmp_path/"manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="bad archive"):
        compiled.query(tmp_path)


def test_threshold_does_not_guess():
    assert compiler.threshold(98, 5, 100) == {"lower": 98, "upper": 103, "answer": None}
    assert compiler.threshold(100, 2, 100)["answer"] is True
    assert compiler.threshold(96, 3, 100)["answer"] is False
    with pytest.raises(ValueError):
        compiler.threshold(98, -1, 100)


def test_table_without_any_matching_paragraph(tmp_path, capsys):
    data = b"""<article><table-wrap><caption>Uncertainty</caption><table>
    <tr><th colspan="2">95% CI</th></tr><tr><td>1</td><td>3</td></tr>
    </table><table-wrap-foot>adjusted</table-wrap-foot></table-wrap></article>"""
    doc = make(tmp_path, data)
    cli.main(["compiled", str(tmp_path), "--packets", "--tables", "--all"])
    packet = json.loads(capsys.readouterr().out)
    assert packet == compiled.packet(doc, "paper", tables=True)
    assert packet[2:4] == [0, []]
    (ref, rows), = packet[4]
    assert doc.resolve(ref).kind == "table"
    assert rows == [["caption", "Uncertainty"], ["tr"], ["th", "95% CI", {"colspan": "2"}],
                    ["tr"], ["td", "1"], ["td", "3"], ["table-wrap-foot", "adjusted"]]
    with pytest.raises(SystemExit):
        cli.main(["compiled", str(tmp_path), "--packets", "--tables"])
