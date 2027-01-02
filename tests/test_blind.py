import json
from hashlib import sha256

import cv2 as cv
import numpy as np
import pytest

from evidencedesk import reuse_images, study
from tools import blind_evaluate as evaluate
from tools import blind_inputs as inputs
from tools import blind_screen as screen

RAW = b"""<article xmlns:xlink="http://www.w3.org/1999/xlink">
<front><article-title>RETRACTED: trial 2</article-title>
<related-article related-article-type="retraction-forward"/></front>
<body>
<p>Findings for 2/5 (30%) patients.</p>
<p>The editor retracted this in 2024.</p>
<p>Lit. 10.1234/5678</p>
<fig><caption><p>Figure 4 from a withdrawn paper</p></caption><graphic xlink:href="fig1.webp"/></fig>
<table-wrap><table><tbody><tr><td>12.5</td><td>PMC1234</td></tr></tbody></table></table-wrap>
</body>
<back><ref-list><ref><p>2025 notice</p></ref></ref-list></back>
</article>"""


def test_masked_xml_preserves_operands_and_drops_status():
    masked = inputs.masked(RAW, ["fig1.webp"])
    assert b"12.5" in masked and b"2/5 (30%)" in masked and b"000.img" in masked
    for needle in (b"trial", b"2024", b"2025", b"PMC1234", b"fig1", b"withdrawn", b"retract", b"10.1234"):
        assert needle not in masked.lower()
    with pytest.raises(ValueError, match="unlinked"):
        inputs.masked(RAW, ["different.webp"])


def test_webp_rgb_and_bounds():
    bgr = np.full((105, 117, 3), (10, 124, 255), np.uint8)
    raw = cv.imencode(".webp", bgr, [cv.IMWRITE_WEBP_QUALITY, 101])[1].tobytes()
    np.testing.assert_array_equal(reuse_images.webp_rgb(raw), bgr[:, :, ::-1])
    assert reuse_images._asset(raw)[0].shape == bgr.shape[:2]
    assert study._image(raw) == []
    for mode in (b"VP8X" + b"\x00" * 4 + b"\x02" + b"\x00" * 9, b"VP8 " + b"\xff" * 14):
        with pytest.raises(ValueError):
            reuse_images.webp_rgb(b"RIFF" + b"\x00" * 4 + b"WEBP" + mode)


def test_masked_scan_uses_linked_files_and_detects_tampering(tmp_path):
    source = tmp_path / "PMC25"
    source.mkdir()
    (source / "paper.xml").write_bytes(RAW)
    pixels = np.random.default_rng(16).integers(0, 256, (128, 120, 3), dtype=np.uint8)
    (source / "fig1.webp").write_bytes(cv.imencode(".webp", pixels)[1].tobytes())
    row = {"key": "B0000000000000001", "pmcid": "PMC25", "sha": sha256(RAW).hexdigest()}
    key = inputs.prepare(row, ["fig1.webp"], tmp_path, tmp_path / "masked")
    folder = tmp_path / "masked" / key
    _, counts, signals, rasters, _ = screen.scan(folder)
    assert counts["linked"] == counts["within_scanned"] == len(rasters) == 1
    assert [s["rule"] for s in signals] == ["count-percent"]
    (folder / "body.xml").write_bytes(RAW)
    with pytest.raises(ValueError, match="input changed"):
        screen.scan(folder)


def test_frozen_operating_points():
    assert screen.rule([]) == {"review": False, "broad": False, "strong_patch": False}
    assert screen.rule([{"rule": "count-percent"}]) == {"review": False, "broad": True, "strong_patch": False}
    for name in ("equal-values", "scaled-values", "reordered-values", "overlapping-image", "region-repeat"):
        assert screen.rule([{"rule": name}]) == {"review": True, "broad": True, "strong_patch": False}
    for n, corr, expected in ((19, 1, False), (20, 0.9499, False), (20, 0.95, True)):
        assert (
            screen.rule([{"rule": "channel-repeat", "patches": n, "median_correlation": corr}])[
                "strong_patch"
            ]
            is expected
        )


def fixture(tmp_path):
    groups = ({}, {})
    rows = []
    for i, label in enumerate([*evaluate.LABELS, "reference"]):
        key = f"B{i:016x}"
        row = {"key": key, "pmcid": f"PMC{i}", "sha": str(i), "doi": f"doi{i}", "names": [], "label": label}
        rows.append(row)
        linked = tmp_path / key / "hashes.json"
        linked.parent.mkdir()
        linked.write_text("{}")
        signals = [{"rule": "region-repeat"}] * 2 if i in (0, 2, 3) else []
        groups[int(label == "recent")][key] = dict(
            input_sha256=evaluate.digest(linked),
            coverage={"linked": 0},
            signals=signals,
            **screen.rule(signals),
        )
    paths = [tmp_path / "main", tmp_path / "recent"]
    for path, group in zip(paths, groups):
        path.write_text(
            json.dumps({"records": group, "model_calls": 0, "model_tokens": 0, "network_guard": True})
        )
    sealed = tmp_path / "sealed"
    sealed.write_text("\n".join(map(json.dumps, rows)))
    return sealed, tmp_path, *paths, evaluate.digest(sealed)


def test_evaluate_counts_papers_and_keeps_prospective_records_separate(tmp_path):
    rows, runs = evaluate.load_verified(*fixture(tmp_path))
    report = evaluate.summarize(rows, runs)
    scores = report["metrics"]["review"]
    assert scores["matrix_against_assumed_labels"] == {"tp": 1, "fn": 1, "fp": 1, "tn": 1}
    assert scores["by_label"]["recent"]["flagged"] == 1
    assert report["audit"]["fabrication"]["papers_by_rule"] == {"region-repeat": 1}
    assert evaluate.rate(0, 5)["wilson95"][0] == 0
    assert evaluate.rate(5, 5)["wilson95"][1] == 1
    assert "PMC" not in json.dumps(report)


def test_evaluate_rejects_mixed_cohorts_and_wrong_receipts(tmp_path):
    sealed, root, main, recent, key_sha = fixture(tmp_path)
    with pytest.raises(ValueError, match="answer key"):
        evaluate.load_verified(sealed, root, main, recent, "wrong")
    with pytest.raises(ValueError, match="misassigned"):
        evaluate.load_verified(sealed, root, recent, main, key_sha)
    row = json.loads(main.read_text())
    first = next(iter(row["records"].values()))
    first["review"] = False
    main.write_text(json.dumps(row))
    with pytest.raises(ValueError, match="inconsistent"):
        evaluate.load_verified(sealed, root, main, recent, key_sha)
    first["input_sha256"] = ""
    main.write_text(json.dumps(row))
    with pytest.raises(ValueError, match="receipt"):
        evaluate.load_verified(sealed, root, main, recent, key_sha)
