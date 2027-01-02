from tools.paired_evaluate import matched, paired


def test_paired_keeps_gains_and_losses():
    r = paired([(False, True), (True, True), (True, False), (False, False), (False, True)])
    assert r["baseline"]["flagged"] == 2 and r["upgraded"]["flagged"] == 3
    assert (r["added"], r["removed"], r["net"], r["delta_percentage_points"]) == (2, 1, 1, 20)
    assert r["paired_exact_p"] == 1
    assert paired([(True, False)] * 5)["paired_exact_p"] == 0.0625


def test_other_papers_figures_cannot_count_as_case_matches():
    row = {
        "key": "self",
        "map": {"mapped_main_figures": [2, 3], "figure_numbers": [1, 2, 3]},
        "upgraded": {
            "review": True,
            "signals": [
                {"points": 3, "peer": "another", "files": ["000.img", "001.img"]},
                {"points": 0, "file": "002.img"},
            ],
        },
    }
    assert matched(row, "upgraded") == []
    row["upgraded"]["signals"][0]["peer"] = "self"
    assert matched(row, "upgraded") == [2]
    row["upgraded"]["review"] = False
    assert matched(row, "upgraded") == []
