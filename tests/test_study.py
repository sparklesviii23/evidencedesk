import json
from types import SimpleNamespace
from zipfile import ZipFile

import numpy as np
import pytest

from evidencedesk import figure_checks, study


def _write(path, values):
    path.write_text("group\n" + "".join(f"{n}\n" for n in values))


def test_measurement_locations_and_missing_row(tmp_path):
    a = [2.632415, 1.837482, 1.245678, 2.526743, 3.456789, 2.987654, 2.554321, 3.654321]
    _write(tmp_path / "a.tsv", a)
    # First value is an exact half in decimal. The workbook convention rounds it up.
    _write(tmp_path / "b.csv", [4.475106, 3.123719, 2.117653, 4.295463, 5.079012, 4.342346, 6.212346])
    _write(tmp_path / "c.csv", a[:3])
    auto = study.audit(tmp_path)
    assert {m["rule"] for m in auto["data"]} == {"scaled-run", "equal-run"}
    result = study.audit(tmp_path, factor="1.7")
    scaled, exact = result["data"]
    assert scaled["length"] == scaled["hypothesis"]["matched"] == 7
    assert "A6" not in scaled["left"]["cells"]
    assert exact["left"]["range"] == "A2:A4"
    assert result["total_tokens"] == result["model_calls"] == 0


def test_repeated_axes_are_counted_separately(tmp_path):
    a = np.arange(20) * 0.0432567 + 1.235674
    _write(tmp_path / "a.csv", a)
    _write(tmp_path / "b.csv", a * 2)
    result = study.audit(tmp_path)
    assert not result["data"]
    assert result["coverage"]["monotone_scale_runs"]


def test_disclosed_simulation_and_wrong_seed(tmp_path):
    x = 2 + 5 * np.random.default_rng(23).normal(size=20)
    _write(tmp_path / "a.csv", x)
    (tmp_path / "method.txt").write_text("Measurements were simulated.")
    result = study.audit(tmp_path)
    assert result["simulation_mentions"][0]["mention"] == "simulated"
    assert result["data"][0]["seed"] == 23
    assert result["data"][0]["rule"] == "simulation-prefix"
    assert not study.audit(tmp_path, seeds=[13])["data"]


def test_rounded_predictions_require_later_rows(tmp_path):
    z = np.random.RandomState(26).normal(size=180)
    a = np.rint(200 + 15 * z[:90] + 4 * z[90:])
    b = np.rint(300 + 17 * z[:90] + 5 * z[90:])
    # Trailing unrelated integers in first column. Discover the common length from the second.
    f = tmp_path / "dataset.csv"
    f.write_text("left,right\n" + "".join(f"{x},{y}\n" for x, y in zip(a, b, strict=True)) + "210,\n110,\n")
    hits = study.audit(f)["data"]
    assert len(hits) == 2
    assert {v["length_source"] for v in hits} == {"matching-block-in-sheet", "integer-run-or-cap"}
    assert all(v["seed"] == 26 and v["check_rows"] == v["within_one"] == 30 for v in hits)
    _write(f, np.r_[a[:60], a[60:][::-1]])
    assert not study.audit(f)["data"]
    _write(f, np.random.default_rng(12345).integers(20, 300, 1000))
    assert not study.audit(f)["data"]


def test_hidden_worksheet_excludes_formulas_and_duplicates(tmp_path):
    f = tmp_path / "table.xlsx"
    with ZipFile(f, "w") as z:
        z.writestr(
            "xl/workbook.xml",
            '<workbook xmlns:r="urn:test"><sheet name="H" state="hidden" r:id="w"/></workbook>',
        )
        z.writestr(
            "xl/_rels/workbook.xml.rels",
            '<rels><rel Id="w" Type="urn:test/worksheet" Target="worksheets/s.xml"/></rels>',
        )
        z.writestr(
            "xl/worksheets/s.xml",
            '<sheet><c r="A1"><v>27</v></c><c r="B2"><f>SUM(A1)</f><v>27</v></c></sheet>',
        )
    (tmp_path / "copy.xlsx").write_bytes(f.read_bytes())
    (tmp_path / "bad.xlsx").write_bytes(b"bad")
    (tmp_path / "other.zip").write_bytes(b"")
    r = study.audit(tmp_path)
    assert r["coverage"]["numeric_cells"] == r["coverage"]["excluded_formulas"] == 1
    assert sorted(x["state"] for x in r["files"].values()) == [
        "duplicate-file",
        "scanned",
        "unreadable",
        "unsupported",
    ]


def test_local_png_blue_match(tmp_path):
    cv = figure_checks.cv
    rng = np.random.default_rng(15)
    p = np.zeros((340, 720, 3), np.uint8)
    p[20:320, 20:320, 0] = rng.integers(10, 250, (300, 300))
    p[20:320, 400:700, 0] = p[20:320, 20:320, 0]
    f = tmp_path / "figure.png"
    assert cv.imwrite(str(f), p)
    r = study.audit(f)
    assert any(q.get("channel") == "blue" and abs(q["shift"][0] - 380) < 1 for q in r["images"])


def test_one_time_private_output_and_limits(tmp_path):
    f = tmp_path / "paper.txt"
    f.write_text("We used synthetic data.")
    dest = tmp_path / "audit.json"
    args = SimpleNamespace(source=f, factor=None, seed=None, decimals=6, out=dest)
    assert "simulation_mentions" not in study.run(args)
    assert json.loads(dest.read_bytes())["simulation_mentions"]
    assert dest.stat().st_mode & 0o077 == 0
    with pytest.raises(FileExistsError):
        study.run(args)
    for kwargs in ({"factor": "0"}, {"seeds": [-1]}, {"places": -1}):
        with pytest.raises(ValueError):
            study.audit(tmp_path, **kwargs)
