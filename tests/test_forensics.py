"""Cross-paper positive and negative controls. Inputs are generated entirely offline."""

import json

import cv2 as cv
import numpy as np
import pymupdf
import pytest

from evidencedesk import cli, compiler, forensics


def _xml(folder, key, rows, body="", refs=""):
    cells = "".join(f"<tr><td>{v}</td></tr>" for v in rows)
    data = f"""<article xmlns:xlink="http://www.w3.org/1999/xlink">
    <body><p>{key}</p>{body}<table-wrap><table><thead><tr><th>score</th></tr></thead>
    <tbody>{cells}</tbody></table></table-wrap></body>
    <back><ref-list><ref><p>{refs}</p></ref></ref-list></back></article>"""
    return compiler.compile_bytes(data.encode(), "study.xml", folder / (key + ".xml.edc"))


def _pdf(folder, key, pixels, ext=".png", repeat=False):
    data = cv.imencode(ext, pixels, [cv.IMWRITE_JPEG_QUALITY, 90] if ext == ".jpg" else [])[1].tobytes()
    with pymupdf.open() as pdf:
        for i in range(2 if repeat else 1):
            page = pdf.new_page()
            page.insert_text((32, 32), f"Report {key} {i}")
            page.insert_image(pymupdf.Rect(40, 50, 550, 690), stream=data)
        return compiler.compile_bytes(pdf.tobytes(), "study.pdf", folder / (key + ".pdf.edc"))


def _all(path, **kwargs):
    with forensics.connect(path) as db:
        return forensics.query(db, **kwargs)


def test_values_identifiers_and_citations(tmp_path):
    a = [23.41, 12.88, 55.91, 7.77, 18.05, 69.8, 43.53, 10.33]
    _xml(tmp_path, "one", a, "<p>Used GSE12345 and ImageNet.</p>", "GSE98765")
    _xml(tmp_path, "two", a, "<p>Shared gse12345.</p>", "GSE98765")
    _xml(tmp_path, "three", [2 * v for v in a], "<p>Only ImageNet weights.</p>")
    _xml(tmp_path, "other", [*a[:4], "missing", *a[4:]])
    output = tmp_path / "evidence.sqlite"
    r = forensics.build(tmp_path, output)
    assert r["groups"]["equal-values"] == 1 and r["groups"]["scaled-values"] == 2
    assert r["groups"]["accession"] == r["groups"]["dataset-name"] == 1
    assert r["model_calls"] == r["model_tokens"] == 0 and output.stat().st_mode & 0o077 == 0
    assert _all(output, paper="other")["total"] == 0
    assert _all(output, focus=True)["total"] == 4
    match = _all(output, rule="equal-values")["matches"][0]
    assert match["length"] == 8 and len(match["sources"][0]["refs"]) == 8
    for src in match["sources"]:
        doc = compiler.load(tmp_path / (src["paper"] + ".xml.edc"))
        assert [float(doc.resolve(ref).plain) for ref in src["refs"]] == a
    with pytest.raises(FileExistsError):
        forensics.build(tmp_path, output)
    with pytest.raises(ValueError):
        _all(output, paper="missing")


def test_cross_paper_controls_and_incremental_build(tmp_path):
    rng = np.random.default_rng(128)
    original = rng.integers(10, 240, (510, 600), dtype=np.uint8)
    _pdf(tmp_path, "first", original, repeat=True)
    _pdf(tmp_path, "unrelated", rng.integers(0, 255, original.shape, dtype=np.uint8))
    old = tmp_path / "old.sqlite"
    assert not any(forensics.build(tmp_path, old)["groups"].values())
    _pdf(tmp_path, "repeated", original)
    _pdf(tmp_path, "cropped", original[54:442, 39:520], ".jpg")
    _pdf(tmp_path, "mirrored", cv.flip(original, 1), ".jpg")
    new = tmp_path / "new.sqlite"
    result = forensics.build(tmp_path, new, old)
    assert result["coverage"]["reused_pdf_indexes"] == 2
    assert result["groups"]["exact-image"] == 1
    assert result["groups"]["similar-image"] == 1
    assert result["groups"]["overlapping-image"] >= 1
    assert _all(new, paper="unrelated")["total"] == 0
    cold = tmp_path / "cold.sqlite"
    forensics.build(tmp_path, cold)
    assert _all(new)["matches"] == _all(cold)["matches"]


def test_linked_files_and_summary_cli(tmp_path, capsys):
    pics = tmp_path / "media"
    asset = cv.imencode(".jpg", np.random.default_rng(18).integers(3, 200, (350, 283, 3), dtype=np.uint8))[
        1
    ].tobytes()
    for name in ["foo", "bar"]:
        folder = pics / name
        folder.mkdir(parents=True)
        _xml(
            tmp_path,
            name,
            [1, 2, 3, 4, 5, 6],
            '<fig><graphic xlink:href="sample.jpg"/><graphic xlink:href="../foreign.jpg"/></fig>',
        )
        (folder / "sample.jpg").write_bytes(asset)
    (pics / "foreign.jpg").write_bytes(asset)
    out = tmp_path / "index.sqlite"
    cli.main(["facts", "forensics", str(tmp_path), "--out", str(out), "--figures", str(pics)])
    s = json.loads(capsys.readouterr().out)
    assert s["groups"]["exact-image"] == 1 and s["coverage"]["missing_assets"] == 2
    assert s["coverage"]["windows"] == 0
    cli.main(["facts", "reuse", str(out), "--limit", "0"])
    brief = json.loads(capsys.readouterr().out)
    assert brief["remaining"] == 1 and not brief["matches"]
    assert _all(out, rule="exact-image")["matches"][0]["sources"][0]["file"] == "sample.jpg"
    cached = tmp_path / "repeat.sqlite"
    repeat = forensics.build(tmp_path, cached, out, pics)
    assert repeat["coverage"]["reused_assets"] == 2
    assert _all(out)["matches"] == _all(cached)["matches"]


def test_layout_hints_stay_queryable(tmp_path):
    data = cv.imencode(".png", np.random.default_rng(42).integers(0, 255, (100, 140), dtype=np.uint8))[
        1
    ].tobytes()
    for name in ("left", "right"):
        with pymupdf.open() as pdf:
            p = pdf.new_page()
            p.insert_text((60, 180), name)
            p.insert_image(pymupdf.Rect(10, 12, 52, 42), stream=data)
            compiler.compile_bytes(pdf.tobytes(), "test.pdf", tmp_path / (name + ".pdf.edc"))
    out = tmp_path / "small.sqlite"
    forensics.build(tmp_path, out)
    assert _all(out)["matches"][0]["layout_hint"] == "small-page-element"
    assert _all(out, focus=True)["total"] == 0


def test_corrupt_source_fails_closed(tmp_path):
    doc = _xml(tmp_path, "bad", [1, 2, 3])
    doc.path.write_bytes(doc.path.read_bytes()[:-2])
    db = tmp_path / "failed.sqlite"
    with pytest.raises(ValueError):
        forensics.build(tmp_path, db)
    assert not db.exists()


def test_sorted_reuse_and_common_integer_axes(tmp_path):
    samples = [1.234, 8.52, -0.36, 3.8, 2.1, 7.63, 9.3, 1.3, 12.41]
    _xml(tmp_path, "a", samples)
    _xml(tmp_path, "b", sorted(samples))
    _xml(tmp_path, "c", range(1, 21))
    _xml(tmp_path, "d", range(20, 0, -1))
    r = forensics.build(tmp_path, tmp_path / "reordered.sqlite")
    assert r["groups"]["reordered-values"] == 1 and sum(r["groups"].values()) == 1
