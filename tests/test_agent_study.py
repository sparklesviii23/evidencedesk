"""Offline checks for the matched evidence experiments. No model or internet calls."""

from xml.etree import ElementTree as ET

import pytest

from evidencedesk import compiler
from tools import agent_census as census
from tools import agent_results as totals
from tools import agent_study as study


def test_grade_numbers_and_abstention():
    assert study.classify(-4.938, "-4.938") == "correct"
    assert study.classify(-4.938, 4.938) == "wrong"
    assert study.classify(0.9022, 0.902) == "wrong"
    assert study.classify("yes", " YES ") == "correct"
    assert study.classify(0, None) == "abstain"
    assert study.classify(1, True) == "wrong"


def test_retrieval_inputs_preserve_mixed_text_and_limits(tmp_path):
    data = b"""<article><front><article-meta>
    <title-group><article-title>Title</article-title></title-group>
    <abstract><p>Abstract</p></abstract></article-meta></front>
    <body><sec><title>Results</title><p>It did <italic>not</italic> change.</p>
    <table-wrap><caption>Rates</caption><table><tr><th>group</th><th>years</th></tr>
    <tr><td>red</td><td>12</td></tr></table></table-wrap></sec></body></article>"""
    root = ET.fromstring(data)
    doc = compiler.compile_bytes(data, "example.xml", tmp_path / "x.edc")
    q = "Did red change in years?"
    views = [study.plain_read(root, q, True), study.plain_read(root, q, False), study.typed_read(doc, q)]
    for s in views:
        assert "did not change" in s and "red" in s
    assert "red | 12" in views[2] and "group | years" in views[2]
    assert len(study.excerpt(["x" * 1000 + " alpha", "alpha"], "alpha", 100)) <= 100


def test_census_plan_evaluates_conjunctions_and_deduplicates():
    plan = {
        "L": [{"fields": ["main_title"], "pattern": "random"}],
        "R": [
            {"fields": ["paragraph"], "pattern": "random"},
            {"fields": ["paragraph"], "pattern": "registry"},
        ],
    }
    inputs = [
        ("one", "x", {("main_title", "random"), ("paragraph", "random")}),
        ("two", "x", {("paragraph", "random"), ("paragraph", "registry")}),
    ]
    assert census.query(inputs, plan, "compiled") == {"x": {"L only": 1, "R only": 1}}
    plan["L"][0]["pattern"] = "bad"
    with pytest.raises(ValueError):
        census.query(inputs, plan, "compiled")


def test_usage_includes_cached_and_counts_reasoning_once():
    row = {
        "usage": {
            "input_tokens": 100,
            "cached_input_tokens": 50,
            "output_tokens": 30,
            "reasoning_output_tokens": 15,
        },
        "prompt_o200k": 20,
    }
    cost = totals.usage(row)
    assert cost["total"] == 130 and cost["uncached_input"] == 50 and cost["reasoning"] == 15
    row["usage"]["cached_input_tokens"] = 200
    with pytest.raises(ValueError):
        totals.usage(row)


def test_wider_read_includes_qualifying_sections_and_tables(tmp_path):
    from tools.agent_recheck import wider

    data = b"""<article><front><abstract><p>Summary</p></abstract></front>
    <body><sec><title>Results</title><p>Change in subgroup A.</p></sec>
    <sec><title>Discussion</title><p>Unrelated description.</p>
    <table-wrap><caption>End points</caption><table><tr><th>group</th><th>years</th></tr>
    <tr><td>red</td><td>12</td></tr></table></table-wrap></sec></body></article>"""
    doc = compiler.compile_bytes(data, "example.xml", tmp_path / "x.edc")
    response = wider(doc)
    assert "Summary" in response and "Change in subgroup A." in response
    assert "red | 12" in response and "Unrelated description." not in response
