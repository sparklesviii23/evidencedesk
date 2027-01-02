"""Conservative English disambiguation using table evidence only."""

import pytest

from evidencedesk import compiler, facts, semantic


def test_preserve_measurement_scale():
    def unit(header, number):
        return next(facts.numbers(number, facts.measure_header(header, "")))[2]

    assert unit("Specificity", "0.91") == "proportion"
    assert unit("Specificity", "91.0") == ""
    assert unit("Specificity (%)", "91.0") == "%"
    assert unit("Group (10 ms)", "25") == ""
    assert unit("Time/ms", "25") == "ms"
    assert unit("Memory (GB)", "2.5") == "GB"
    assert unit("Area (km²)", "25") == "km²"


def table(caption, headers, rows, foot=""):
    head = "".join(f"<th>{s}</th>" for s in headers)
    body = "".join("<tr>" + "".join(f"<td>{s}</td>" for s in row) + "</tr>" for row in rows)
    return (
        f"<table-wrap><caption>{caption}</caption><table><thead><tr>{head}</tr></thead>"
        f"<tbody>{body}</tbody></table><table-wrap-foot><p>{foot}</p></table-wrap-foot></table-wrap>"
    )


@pytest.fixture
def parser(tmp_path):
    headers = ["Site", "Winter", "Summer"]
    dry = [["Maple", "12 (9–13)", "15 (11–18)"], ["Birch", "4 (1–7)", "12 (8–21)"]]
    wet = [["Maple", "18 ± 5", "22 ± 7"], ["Birch", "12 ± 3", "16 ± 4"]]
    contents = [
        table("Dry season", headers, dry, "Values presented as median (interquartile range)."),
        table("Wet season", headers, wet, "Data reported as mean ± SD."),
        table(
            "Cohort",
            [
                "Measure",
                "Female trial (n=50)",
                "Male trial (n=40)",
                "Female control (n=30)",
                "Male control (n=35)",
            ],
            [["Age (yr)", "28", "25", "32", "31"]],
        ),
        table("Monitor", ["Site", "Central / Before", "Central / After"], [["Linden", "12", "14"]]),
        table("Survey", ["Site", "Rainfall", "Elevation"], [["Sycamore", "32", "94"], ["Laurel", "4", "5"]]),
        table(
            "Repeated samples",
            ["Site", "Coast"],
            [["Oaks", "33 ± 6"]],
            "Some data are reported as mean ± SD, others as median (IQR).",
        ),
    ]
    doc = (
        "<article><front><article-meta><article-title>Mountain ecology</article-title></article-meta></front><body>"
        + "".join(contents)
        + "</body></article>"
    )
    compiler.compile_bytes(doc.encode(), "field.xml", tmp_path / "field.xml.edc")
    db = tmp_path / "field.db"
    facts.build(tmp_path, db)
    with facts.connect(db) as con:
        yield semantic.Parser(con)


def test_tie_shows_candidates_without_choosing(parser):
    a = parser.answer("In the mountain ecology study, what was the winter value for Maple?")
    assert a["value"] is None
    assert {t["caption"] for t in a["alternatives"]} == {"Dry season", "Wet season"}
    assert "evidence" not in a


def test_author_comments_keep_provenance(tmp_path):
    grid = table("Winter", ["Site", "Rainfall"], [["Maple", "8"], ["Oak", "4"]])
    xml = f"""<article><front><article-title>Mountain ecology</article-title></front>
      <body><p>Small sample.</p>{grid}</body>
      <sub-article article-type="editor-report"><body><p>Potential bias.</p></body></sub-article>
      <sub-article article-type="author-comment"><body><sec>
        <p>A limitation is the training cost. We used 12 inputs.</p>
      </sec></body></sub-article></article>"""
    archive = tmp_path / "field.xml.edc"
    compiler.compile_bytes(xml.encode(), "field.xml", archive)
    facts.build(tmp_path, tmp_path / "field.db")
    with facts.connect(tmp_path / "field.db") as con:
        answer = semantic.Parser(con).answer('In "Mountain ecology", what was "Rainfall" for "Maple"?')
        ctx = answer["context"]
        assert [q["text"] for q in ctx["source_qualifications"]] == ["Small sample."]
        (reply,) = ctx["author_comment_qualifications"]
        assert reply["text"] == "A limitation is the training cost."
        assert reply["text"] in compiler.load(archive).resolve(reply["ref"]).plain
        assert facts.find(con, "inputs")["total"] == 0
        assert facts.find(con, "bias")["total"] == 0


def test_caption_changes_source(parser):
    a = parser.answer("In the wet season table, what was the winter value for Maple?")
    assert a["value"] == "18" and a["resolution"] == ["Caption: wet season"]
    b = parser.answer('In "Mountain ecology", using the dry season table, what was "Winter" for "Maple"?')
    assert b["value"] == "12" and "median" in b["context"]["footnotes"]


def test_notes_resolve_statistic_and_component(parser):
    for term, value, part in [
        ("median", "12", "main"),
        ("mean", "18", "main"),
        ("standard deviation", "5", "spread"),
    ]:
        r = parser.answer(f"In the mountain ecology study, what was the {term} for Maple in winter?")
        assert r["value"] == value and r["evidence"][0]["component"] == part
        assert r["resolution"][0].startswith("Table footnote")


def test_shared_group_and_demographic_alias(parser):
    r = parser.answer(
        "In the mountain ecology study, what is the age difference between women and men in the trial?"
    )
    assert r["value"] == "3" and "trial" in r["resolution"][0]


def test_fallback_is_local_and_repeatable(parser):
    assert parser.axes is None
    r = parser.answer("How much rainfall was listed for Sycamore?")
    assert r["value"] == "32"
    assert parser.axes is not None
    assert parser.answer(r["question"]) == r


def test_timing_is_not_a_filler_word(parser):
    assert (
        parser.answer("In mountain ecology, what value was reported for Linden in Central?")["value"] is None
    )
    assert (
        parser.answer("In mountain ecology, what value was reported for Linden in Central after?")["value"]
        == "14"
    )


@pytest.mark.parametrize(
    "q",
    [
        "In the mountain ecology paper, what was the median for Oaks at the coast?",
        "In the summer season table, what was the winter value for Maple?",
        "In the dry season table, what was the mean winter value for Maple?",
        "In the mountain ecology study, give the standard error for Maple in winter.",
        "In the mountain ecology study, how much higher was age for men than for women?",
        "How much rainfall was listed for Sycamore at night?",
    ],
)
def test_unresolved_when_context_is_insufficient(parser, q):
    assert parser.answer(q)["value"] is None


def test_report_distinct_contexts_for_an_unresolved_table(parser):
    r = parser.answer("In the mountain ecology study, what winter value was reported for Maple?")
    assert r["value"] is None and r["candidate_count"] == 2
    answers = {m["caption"]: m["answer"] for m in r["alternatives"]}
    assert answers["Dry season"]["value"] == "12"
    assert answers["Wet season"]["value"] == "18"
    assert "median" in answers["Dry season"]["context"]["footnotes"]
    assert "mean" in answers["Wet season"]["context"]["footnotes"]


def test_study_title_must_not_trigger_arithmetic(tmp_path):
    data = table(
        "Results",
        ["Site", "Group 2A", "Group 2B"],
        [["Weight (kg)", "50", "42"], ["Height (cm)", "160", "150"]],
    )
    xml = (
        "<article><front><article-meta><article-title>Combined interval training study</article-title></article-meta></front><body>"
        + data
        + "</body></article>"
    )
    compiler.compile_bytes(xml.encode(), "field.xml", tmp_path / "field.xml.edc")
    db = tmp_path / "field.db"
    facts.build(tmp_path, db)
    with facts.connect(db) as con:
        parser = semantic.Parser(con)
        a = parser.answer("In the combined interval training study, what was the weight of group 2A?")
        assert a["value"] == "50" and a["operation"] == "lookup"
        b = parser.answer(
            "How much heavier was group 2A than group 2B in the combined interval training study?"
        )
        assert b["value"] == "8"
        assert (
            parser.answer("In the combined interval training study, give weight for group 2.")["value"]
            is None
        )


def test_sibling_conditions_are_preserved(tmp_path):
    data = table(
        "Classifier", ["Metric", "RF"], [["Error (training)", 1], ["Error (test)", 2], ["Recall", 0.9]]
    )
    xml = (
        "<article><front><article-meta><article-title>Mountain ecology</article-title></article-meta></front><body>"
        + data
        + "</body></article>"
    )
    compiler.compile_bytes(xml.encode(), "field.xml", tmp_path / "field.xml.edc")
    db = tmp_path / "field.db"
    facts.build(tmp_path, db)
    with facts.connect(db) as con:
        result = semantic.Parser(con).answer("In the mountain ecology study, give recall for RF.")
        ctx = result["context"]
        assert list(ctx["condition_labels"].values()) == ["Error (training)", "Error (test)"]
        assert any("unseen data" in text for text in ctx["checks"])
        assert len(ctx["row_context"]) == 1


def test_mixed_column_scope_and_disagreement(tmp_path):
    headers = ["Statistic", "East", "West"]
    data = table("Autumn", headers, [["Yield", "60", "61"]])
    data += table("Spring and autumn", headers, [["Condition", "Spring", "Autumn"], ["Yield", "50", "62"]])
    xml = (
        "<article><front><article-meta><article-title>Mountain ecology</article-title></article-meta></front><body>"
        + data
        + "</body></article>"
    )
    compiler.compile_bytes(xml.encode(), "field.xml", tmp_path / "field.xml.edc")
    db = tmp_path / "field.db"
    facts.build(tmp_path, db)
    with facts.connect(db) as con:
        p = semantic.Parser(con)
        a = p.answer("In the autumn table, what yield was reported for East?")
        assert a["value"] == "60" and "related_tables" not in a
        b = p.answer("In the autumn table, what yield was reported for West?")
        assert b["value"] == "61" and b["related_tables"][0]["value"] == "62"
        assert b["related_tables"][0]["context"]["column_conditions"] == [["Condition", "Spring", "Autumn"]]
        assert p.answer("In the spring table, what yield was reported for West?")["value"] is None


def test_source_defect_preserved_and_flagged(tmp_path):
    from evidencedesk import fact_query

    data = table(
        "Yield",
        ["Site", "Autumn", "Spring"],
        [["Maple", "13.50(+0.23", "4.1(+0.7"], ["Ash", "11.40(+0.20)", "1"], ["Oak", "14.50(+0.33)", "2"]],
    )
    xml = (
        "<article><front><article-meta><article-title>Mountain ecology</article-title></article-meta></front><body>"
        + data
        + "</body></article>"
    )
    compiler.compile_bytes(xml.encode(), "field.xml", tmp_path / "field.xml.edc")
    db = tmp_path / "field.db"
    facts.build(tmp_path, db)
    with facts.connect(db) as con:
        p = semantic.Parser(con)
        a = p.answer("In the mountain ecology study, what was autumn for Maple minus Ash?")
        assert a["value"] == "2.10" and a["needs_review"]
        assert a["evidence"][0]["literal"] == "13.50(+0.23"
        assert "Unclosed" in a["context"]["checks"][-1]
        t = {"A": facts.table(con, "field:1")}
        with pytest.raises(ValueError):
            fact_query.calculate(con, t, "A1C2")
        for a in ["A1C3", "A1C2.second", "A1C2.spread"]:
            with pytest.raises(ValueError):
                fact_query.calculate(con, t, a, allow_leading=True)


def test_prefix_ties_and_repeated_short_names(tmp_path):
    data = table(
        "Annual survey",
        ["Site", "Average rank", "Rank"],
        [["Delta", "2.1", "3"], ["South Delta", "1.7", "2"], ["West", "1.1", "1"]],
    )
    xml = (
        "<article><front><article-meta><article-title>Mountain ecology</article-title></article-meta></front><body>"
        + data
        + "</body></article>"
    )
    compiler.compile_bytes(xml.encode(), "field.xml", tmp_path / "field.xml.edc")
    db = tmp_path / "field.db"
    facts.build(tmp_path, db)
    with facts.connect(db) as con:
        p = semantic.Parser(con)
        assert p.answer("In the mountain ecology study, what rank was listed for Delta?")["value"] == "3"
        assert p.answer("In the mountain ecology study, give average rank for Delta.")["value"] == "2.1"
        assert p.answer("In the mountain ecology study, give average rank for South Delta.")["value"] == "1.7"
