"""Offline checks for source-grounded numeric queries."""

import json
import sqlite3

import pytest

from evidencedesk import cli, compiler, facts, reader_session
from evidencedesk import fact_query as query

XML = """<article><front><article-meta><article-title>Split comparison</article-title></article-meta></front>
<body><p>This small sample was associated with lower scores in 8 observations.</p>
<table-wrap><label>Table I</label><caption>Test and training</caption><table>
<thead><tr><th rowspan="2">Group</th><th colspan="2">Pressure (kPa)</th><th rowspan="2">Length (cm)</th></tr>
<tr><th>Test</th><th>Training</th></tr></thead><tbody>
<tr><td>North</td><td>4.5 ± 1.2</td><td>7.5 (6.2–9.1)</td><td>0</td></tr>
<tr><td>South</td><td>6.1 ± 2</td><td>−1.0 (−1.8–−0.5)</td><td>2</td></tr>
</tbody></table><table-wrap-foot><p>Mean ± SD</p></table-wrap-foot></table-wrap>
<table-wrap><label>Table II</label><table><thead>
<tr><th>Group</th><th>Estimate</th><th>LLCI</th><th>ULCI</th></tr></thead><tbody>
<tr><td>X</td><td>−0.15</td><td>−0.45</td><td>−0.35</td></tr></tbody></table></table-wrap>
<table-wrap><graphic href="image.png"/></table-wrap>
<table-wrap><table><thead><tr><th>Measure</th><th>Percentage</th></tr></thead>
<tbody><tr><td rowspan="2">Shared</td><td>10% (8)<sup><xref ref-type="table-fn">b</xref></sup></td></tr>
<tr><td>20%</td></tr></tbody></table><table-wrap-foot><p>b Mean of 10</p></table-wrap-foot></table-wrap>
</body></article>"""


@pytest.fixture
def snapshot(tmp_path):
    doc = compiler.compile_bytes(XML.encode(), "Example.xml", tmp_path / "Example.xml.edc")
    db = tmp_path / "facts.db"
    report = facts.build(tmp_path, db)
    assert report["usable_tables"] == 3 and report["skipped_tables"] == 1 and report["papers"] == 1
    assert db.stat().st_mode & 0o077 == 0
    return doc, db


def test_source_statements_retained_and_immutable(snapshot):
    doc, path = snapshot
    with facts.connect(path) as db:
        hit = facts.find(db, "LOWER", kind="relationship")
        assert hit["total"] == 1 and doc.resolve(hit["matches"][0]["ref"]).plain == hit["matches"][0]["text"]
        assert facts.find(db, "sample", kind="limitation")["total"] == 1
        with pytest.raises(sqlite3.OperationalError):
            db.execute("DELETE FROM facts")
        with pytest.raises(ValueError):
            facts.table(db, "Example:3")
    with pytest.raises(FileExistsError):
        facts.build(doc.path, path)


def test_span_labels_calculation_and_evidence(snapshot):
    doc, path = snapshot
    with facts.connect(path) as db:
        r = query.compare(db, "Example:1", ["North", "South"], ["Test"])
        assert [x["value"] for x in r["fields"]] == ["4.5", "6.1", "1.6"]
        assert r["fields"][2]["unit"] == "kPa"
        for e in r["fields"][2]["evidence"]:
            assert doc.resolve(e["ref"]).plain == e["literal"]
        assert r["context"][0]["footnotes"] == "Mean ± SD"
        assert r["context"][0]["source_qualifications"]
        with pytest.raises(ValueError, match="matches 2"):
            query.compare(db, "Example:1", ["North"], ["Pressure"])
        with pytest.raises(ValueError, match="matches 2"):
            query.compare(db, "Example:4", ["Shared"], ["Percentage"])


def test_numeric_components_and_incompatible_measures(snapshot):
    _, path = snapshot
    with facts.connect(path) as db:
        t = {"A": facts.table(db, "Example:1"), "B": facts.table(db, "Example:4")}
        for expr, expected in [
            ("A1C2.spread", "1.2"),
            ("A2C3.lo", "-1.8"),
            ("A2C3.hi", "-0.5"),
            ("B1C2.second", "8"),
            ("B2C2-B1C2", "10"),
            ("B2C2/B1C2", "2"),
        ]:
            assert query.calculate(db, t, expr)["value"] == expected
        for expr in ["A1C2-A1C4", "A2C4/A1C4", "A1C2*5", "A1C2.hi", "Z1C2", "A1C1", "1", "open('x')", None]:
            with pytest.raises(ValueError):
                query.calculate(db, t, expr)
        assert not list(facts.numbers("<0.01", "p"))
        assert not list(facts.numbers("12 (10]", "N"))
        assert query.calculate(db, t, "B2C2-B1C2")["unit"] == "percentage points"


def test_outside_interval_flag_and_missing_field(snapshot):
    _, path = snapshot
    with facts.connect(path) as db:
        qs = [{"id": "x", "sources": ["Example:2"], "fields": ["estimate", "unknown"]}]
        result = query.execute(db, qs, query.prepare(db, qs), {"x": ["A1C2", None]})["x"]
        assert result["fields"][1]["value"] is None
        flag = result["context"][0]["interval_flags"][0]
        assert flag["bounds"] == ["-0.45", "-0.35"] and flag["estimate"] == "-0.15"
        with pytest.raises(ValueError):
            query.prepare(db, qs + qs)


def test_offline_cli_and_model_preview(snapshot, tmp_path, monkeypatch, capsys):
    _, path = snapshot
    q = tmp_path / "questions.json"
    q.write_text(
        json.dumps(
            [
                {
                    "id": "X",
                    "sources": ["Example:1"],
                    "question": "Difference in test pressures?",
                    "fields": ["South minus North"],
                }
            ]
        )
    )
    plan = tmp_path / "plan.json"
    plan.write_text(json.dumps({"X": ["A2C2-A1C2"]}))
    monkeypatch.setattr(reader_session, "ReaderSession", lambda *a, **k: pytest.fail("unexpected model call"))
    args = ["facts", "run", str(path), str(q), "--out"]
    cli.main(args + [str(tmp_path / "preview.json"), "--preview"])
    preview = json.loads((tmp_path / "preview.json").read_text())
    assert "South" in preview["prompt"] and "4.5 ±" not in preview["prompt"]
    output = tmp_path / "output.json"
    cli.main(args + [str(output), "--plan", str(plan)])
    assert json.loads(output.read_text())["answers"]["X"]["fields"][0]["value"] == "1.6"
    assert all(json.loads(line)["total_tokens"] == 0 for line in capsys.readouterr().out.splitlines())
    with pytest.raises(SystemExit):
        cli.main(args + [str(output), "--plan", str(plan)])
    with pytest.raises(SystemExit):
        cli.main(args + [str(tmp_path / "nomodel.json")])


def test_previous_notes_bound_to_source(snapshot, tmp_path):
    from evidencedesk.evidence_store import open_store

    doc, _ = snapshot
    store = tmp_path / "store.sqlite"
    with open_store(store) as db, db:
        for i, sha in enumerate((doc.sha256, "0" * 64)):
            entry = {
                "question": {"id": "PX"},
                "fingerprints": {"Example": sha},
                "reply": {"caveats": ["valid" if not i else "stale"]},
            }
            db.execute("INSERT INTO readings VALUES (?,?,?)", (str(i), 1, json.dumps(entry)))
    out = tmp_path / "linked.sqlite"
    facts.build(doc.path, out, store)
    with facts.connect(out) as db:
        assert [r[0] for r in db.execute("SELECT note FROM annotations")] == ["valid"]
