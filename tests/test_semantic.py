"""Model-free English questions on a small, synthetic two-article snapshot."""

import json
import sqlite3

import pytest

from evidencedesk import cli, compiler, facts, semantic

XML = """<article><front><article-meta><article-title>Lake depth and ice</article-title></article-meta></front>
<body>
<p>This observational study has a small sample. Self-reported measurements could be biased.
Confounding cannot be ruled out. Small sample sizes limit reliability. Generalization is uncertain.</p>
<table-wrap><caption>Survey of frozen lakes</caption><table>
<thead><tr><th>Region</th><th>Mean depth (m)</th><th>Rate (%)</th><th>Estimate (95% CI)</th></tr></thead>
<tbody><tr><td>East</td><td>5 ± 1</td><td>10</td><td>0.1 (−0.5, 0.6)</td></tr>
<tr><td>West</td><td>0 ± 0</td><td>25</td><td>0.4 (0.1, 0.8)</td></tr></tbody>
</table><table-wrap-foot><p>Seasonal survey. Spread denotes SD.</p></table-wrap-foot></table-wrap>
<table-wrap><caption>Gravel class</caption><table>
<thead><tr><th>Property</th><th>Small (5 mm)</th><th>Large (12 mm)</th><th>Count</th></tr></thead>
<tbody><tr><td>Absorption (%)</td><td>2</td><td>3</td><td>100</td></tr>
<tr><td>Dry density (kg/m3)</td><td>40</td><td>50</td><td>90</td></tr></tbody></table></table-wrap>
</body></article>"""


@pytest.fixture
def snapshot(tmp_path):
    for name, xml in [("a", XML), ("b", XML.replace("Lake depth and ice", "Ocean salinity"))]:
        compiler.compile_bytes(xml.encode(), name + ".xml", tmp_path / (name + ".xml.edc"))
    db = tmp_path / "test.sqlite"
    facts.build(tmp_path, db)
    with sqlite3.connect(db) as con:
        con.execute("INSERT INTO annotations VALUES ('a','Q1','Preserve sampling caveat')")
    return db


def test_cited_difference(snapshot):
    with facts.connect(snapshot) as db:
        parser = semantic.Parser(db)
        a = parser.answer("In the lake ice study, how much higher was the rate in West than in East?")
        assert a["value"] == "15" and a["unit"] == "percentage points"
        assert a["expression"] == "A2C3-A1C3"
        assert a["context"]["source"] == "a:1"
        assert "Seasonal" in a["context"]["footnotes"]
        assert a["context"]["prior_question_notes"][0]["note"] == "Preserve sampling caveat"
        assert len(a["context"]["source_qualifications"]) == 5
        assert (
            parser.answer("In the ocean salinity paper, what rate was reported for East?")["context"][
                "source"
            ]
            == "b:1"
        )


def test_parts_and_quotes(snapshot):
    with facts.connect(snapshot) as db:
        p = semantic.Parser(db)
        assert p.answer("How wide was the 95% CI for East in the lake ice study?")["value"] == "1.1"
        assert p.answer("For lake ice, what was the spread for mean depth in East?")["value"] == "1"
        assert (
            p.answer('In "Lake depth and ice", how far apart were "East" and "West" on "Rate (%)"?')["value"]
            == "15"
        )
        assert p.answer('In "Lake depth and ice", what was the mean depth for West?')["value"] == "0"


@pytest.mark.parametrize(
    "question",
    [
        "What was the rate for East in the frozen lakes survey?",
        "What was the rate for Southwest in the lake ice study?",
        "Did ice cause the rate for East to increase?",
        "In the lake ice study, what was the rate in East for ages 10 to 20?",
        "What was the ratio of East to West in mean depth for lake ice?",
        "What was the median rate for East in the lake ice study?",
        'In "Lake depth and ice", what was "Rate (%)" in "East coast"?',
        "What was the rate in East and West in the lake ice study?",
    ],
)
def test_refuse_ambiguous_or_unsupported(snapshot, question):
    with facts.connect(snapshot) as db:
        result = semantic.Parser(db).answer(question)
        assert result["value"] is None and result["unresolved"]


def test_units(snapshot):
    for unit in ("kg/m2", "kg/m²", "kg m−2", "kg/m3"):
        assert list(facts.numbers("12", facts.measure_header("Group (n = 8)", f"Measure ({unit})"))) == [
            ("main", "12", unit)
        ]
    with facts.connect(snapshot) as db:
        p = semantic.Parser(db)
        for column, row, expected in [
            ("Small (5 mm)", "Absorption (%)", "%"),
            ("Large (12 mm)", "Dry density (kg/m3)", "kg/m3"),
            ("Count", "Dry density (kg/m3)", ""),
        ]:
            result = p.answer(f'In "Lake depth and ice", what was "{column}" for "{row}"?')
            assert result["unit"] == expected


@pytest.mark.parametrize("header", ["Sum of Squares", "Energy ratio", "Range"])
def test_subtraction_over_measurement_names(tmp_path, header):
    xml = XML.replace("Rate (%)", header)
    compiler.compile_bytes(xml.encode(), "example.xml", tmp_path / "example.xml.edc")
    path = tmp_path / "facts.db"
    facts.build(tmp_path, path)
    with facts.connect(path) as db:
        p = semantic.Parser(db)
        r = p.answer(f'In "Lake depth and ice", what was {header} for West minus that for East?')
        assert r["value"] == "15" and r["expression"] == "A2C3-A1C3"
        assert (
            p.answer("In the lake ice study, what was mean depth in West minus East plus East?")["value"]
            is None
        )


def test_batch_and_private_output(snapshot, tmp_path, capsys):
    batch = tmp_path / "input.json"
    out = tmp_path / "out.json"
    batch.write_text(json.dumps(["What rate did East have in the lake ice study?", "Why?"]))
    args = ["facts", "ask", str(snapshot), "--batch", str(batch), "--out", str(out)]
    cli.main(args)
    assert json.loads(capsys.readouterr().out) == {
        "total_tokens": 0,
        "model_calls": 0,
        "questions": 2,
        "answered": 1,
    }
    assert [r["value"] for r in json.loads(out.read_text())["answers"]] == ["10", None]
    assert out.stat().st_mode & 0o077 == 0
    with pytest.raises(SystemExit):
        cli.main(args)
    batch.write_text('[{"sources": ["a:1"]}]')
    with pytest.raises(SystemExit):
        cli.main(args[:-2])
