"""Conservative English disambiguation using table evidence only."""

import pytest

from evidencedesk import compiler, facts, semantic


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
