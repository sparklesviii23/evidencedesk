from collections import Counter

import cv2 as cv
import numpy as np
import pytest

from evidencedesk import panel_context, triage, triage_index


def paper(folder, name, rows=(), text="Data", graphic=None):
    path = folder / name
    path.mkdir(parents=True)
    table = "".join(f"<tr><td>{v}</td></tr>" for v in rows)
    fig = f'<fig><caption><p>Cells</p></caption><graphic xlink:href="{graphic}"/></fig>' if graphic else ""
    (path / "paper.xml").write_text(
        '<article xmlns:xlink="http://www.w3.org/1999/xlink">'
        f"<body><p>{text}</p>{fig}<table-wrap><table><thead><tr><th>Value</th></tr></thead>"
        f"<tbody>{table}</tbody></table></table-wrap></body></article>"
    )
    return path


def test_context_and_score():
    image = np.zeros((128, 400, 3), np.uint8)
    noise = np.random.default_rng(16).integers(0, 250, (128, 128), np.uint8)
    image[:, :128, 1] = image[:, -128:, 1] = noise
    hit = {"boxes": [[0, 0, 128, 128], [272, 0, 400, 128]], "patches": 34, "median_correlation": 0.99}
    ctx = panel_context.context("Cells (A) control, (B) vehicle")
    assert ctx["panels"] == ["A", "B"]
    signal = panel_context.assess(image, hit, ctx, [("control", 80, 17), ("vehicle", 327, 18)])
    assert signal["distinct_groups"] and signal["points"] == 3 and not signal["component"]
    image[:, -128:, 0] = noise[::-1]
    result = panel_context.assess(image, hit, ctx, [])
    assert result["component"] and result["points"] == 0
    assert panel_context.assess(image, hit, panel_context.context("Same control cells"), [])["points"] == 0
    weak = {"rule": "region-repeat", "file": "a", "points": 2}
    assert not triage.decision([weak, weak])["review"]
    assert triage.decision([weak, dict(weak, file="b")])["review"]


@pytest.mark.skipif(not panel_context.tessdata(), reason="no optional English OCR")
def test_local_ocr():
    img = np.full((220, 650), 255, np.uint8)
    cv.putText(img, "CONTROL", (30, 130), cv.FONT_HERSHEY_SIMPLEX, 3, 0, 5)
    counts = Counter()
    words = panel_context.labels(img, counts)
    assert counts["ocr_images"] and any(w[0] == "control" for w in words)


def test_texture():
    rng = np.random.default_rng(12)
    a, b = rng.integers(10, 240, (2, 220, 210), np.uint8)
    assert triage_index._texture_pairs(a, b) is None
    joined = np.column_stack([a, b, a])
    assert triage_index._texture_pairs(joined, joined, True)["patches"] > 9


def test_persistent_store(tmp_path):
    idx = tmp_path / "test.sqlite"
    arr = np.random.default_rng(1).integers(0, 256, (190, 186, 3), np.uint8)
    rows = [f"{i}.12 ± {i}.35" for i in range(1, 5)]
    for name in ("left", "right"):
        folder = tmp_path / name
        path = paper(folder, name, rows if name == "left" else rows[::-1], graphic="img.jpg")
        cv.imwrite(str(path / "img.jpg"), arr)
        report = triage.build(folder, idx)
        if name == "left":
            assert report["review"] == 0
    assert report["review"] == 2
    for v in report["records"].values():
        assert {"figure-link", "shared-summaries"} <= {h["rule"] for h in v["signals"]}
    twice = triage.build(folder, idx)
    assert twice["stats"]["unchanged"] == 1 and twice["records"] == report["records"]
    with (path / "paper.xml").open("a") as f:
        f.write(" ")
    with pytest.raises(ValueError, match="changed"):
        triage.build(folder, idx)


def test_no_traversal(tmp_path):
    path = paper(tmp_path, "a", graphic="../escape.jpg")
    with pytest.raises(ValueError, match="basenames"):
        triage.scan((path, None))


@pytest.mark.parametrize("text,points", [("Measured values", 3), ("We simulated these data", 0)])
def test_generated_numbers(tmp_path, text, points):
    values = [f"{v:.9f}" for v in np.random.default_rng(23).normal(17, 2, 18)]
    row = triage.scan((paper(tmp_path, "id", values, text), None))[2]
    assert any(s.get("seed") == 23 and s["points"] == points for s in row["signals"])


def test_digits_alone_never_trigger(tmp_path):
    series = [f"{i}.25" for i in range(1, 43)]
    row = triage.scan((paper(tmp_path, "id", series), None))[2]
    assert any(s["rule"] == "digit-concentration" for s in row["signals"])
    assert not triage.decision(row["signals"])["review"]
