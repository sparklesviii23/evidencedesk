"""Offline regression checks for the persistent reader. No live Codex, files or web required."""

import json

import pytest

from evidencedesk import cli, compiler, reader_session, reading


def paper(folder, name="A", title="Example trial"):
    data = f"""<article><front><article-meta><title-group><article-title>{title}</article-title></title-group>
    <abstract><p>We compared initial data from 7 participants in each cohort.</p></abstract>
    </article-meta></front><body><sec><title>Results</title><p>Measurements of heat were stable.</p>
    <table-wrap><label>Table one</label><caption>Water loss</caption><table>
    <tr><th>group</th><th>litres</th></tr><tr><td>red</td><td>31.5</td></tr>
    <tr><td>blue</td><td>29.3</td></tr></table><table-wrap-foot>After 10 days</table-wrap-foot></table-wrap>
    </sec></body></article>""".encode()
    return compiler.compile_bytes(data, name + ".xml", folder / (name + ".xml.edc"))


TASK = {
    "id": "Q",
    "select": ["example trial"],
    "fields": ["initial participants in each cohort", "water loss in red group in litres"],
    "prompt": "Compare these studies.",
}


def answer(values, refs=None, seek=None):
    return {"answers": values, "sources": refs or ["A"], "reason": "Small trial.", "seek": seek or {}}


def test_only_missing_fields_and_unseen_data(tmp_path):
    a = paper(tmp_path)
    b = paper(tmp_path, "B", "Example trial B")
    other = dict(TASK, id="Q2", select=["example trial b"])
    r = reading.BatchReader([a, b], [TASK, other], initial=88)
    p = r.request()
    assert p == r.request() and p.count("7 participants") == 2 and "31.5" not in p
    r.accept({"Q": answer([7, None], seek={"A": "water loss, red, litres"}), "Q2": answer([7, 31.5], ["B"])})
    more = r.request()
    assert "31.5" in more and "7 participants" not in more
    assert "initial participants" not in more and "Q2" not in more and '"B"' not in more
    with pytest.raises(ValueError):
        r.accept({"Q": answer([100, 31.5])})
    assert r.request() == more and r.replies["Q"]["answers"] == [7, None]
    r.accept({"Q": answer([31.5])})
    assert r.request() is None
    assert r.replies["Q"]["answers"] == [7, 31.5]
    assert set(r.history[0]["refs"]["A"]).isdisjoint(r.history[1]["refs"]["A"])
    for row in r.history:
        for ref in row["refs"]["A"]:
            assert a.resolve(ref).ref == ref


def test_reject_out_of_scope_and_invalid_values(tmp_path):
    r = reading.BatchReader([paper(tmp_path)], [TASK])
    r.request()
    for payload in [
        answer([1, 2], ["other"]),
        answer([None, 1], seek={"other": "request"}),
        answer([1, float("nan")]),
        answer([True, False]),
        answer([1, {}]),
    ]:
        with pytest.raises(ValueError):
            r.accept({"Q": payload})
    assert not r.history and not r.replies and not any(r.seen.values())


def test_title_counts_are_disjoint_and_no_invented_answer(tmp_path):
    a = paper(tmp_path)
    b = paper(tmp_path, "B", "Example survey")
    q = dict(TASK, select=[], title_terms=["example", "trial"])
    r = reading.BatchReader([a, b], [q])
    prompt = r.request()
    assert '[["example"],1]' in prompt and '[["example","trial"],1]' in prompt
    assert "participants in each cohort." not in prompt.split("SOURCE DATA")[-1]
    result = r.run(lambda _: {"Q": answer([2, None], ["corpus"])})
    assert result["unresolved"] == {"Q": [2]} and len(result["history"]) == 1


def test_missing_source_and_duplicate_ids(tmp_path):
    doc = paper(tmp_path)
    result = reading.BatchReader([doc], [dict(TASK, select=["unrelated"])]).run(lambda _: pytest.fail())
    assert result["unresolved"] == {"Q": [1, 2]}
    with pytest.raises(ValueError):
        reading.BatchReader([doc], [TASK, TASK])
    with pytest.raises(ValueError):
        reading.BatchReader([doc], [dict(TASK, select=[])])
    with pytest.raises(ValueError):
        reading.BatchReader([doc], [TASK], max_chars=5).request()


def test_session_telemetry_counts_history_only_once_per_call():
    first = {
        "inputTokens": 11,
        "cachedInputTokens": 0,
        "outputTokens": 5,
        "reasoningOutputTokens": 1,
        "totalTokens": 16,
    }
    second = {
        "inputTokens": 51,
        "cachedInputTokens": 10,
        "outputTokens": 15,
        "reasoningOutputTokens": 3,
        "totalTokens": 66,
    }
    change = reader_session.usage_delta(second, first)
    assert change["inputTokens"] == 40 and change["totalTokens"] == 50 and change["cachedInputTokens"] == 10
    assert first["totalTokens"] + change["totalTokens"] == second["totalTokens"]
    with pytest.raises(ValueError):
        reader_session.usage_delta(first, second)


def test_cli_offline_preview_private_file_and_mock_session(tmp_path, monkeypatch, capsys):
    paper(tmp_path)
    source = tmp_path / "q.json"
    source.write_text(json.dumps([TASK]))
    out = tmp_path / "preview.json"
    calls = []

    class MockSession:
        def __init__(self, model):
            self.turns = []
            calls.append(model)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def ask(self, prompt):
            self.turns.append({"usage": {"totalTokens": 12}})
            return {"Q": answer([7, 31.5])}

    monkeypatch.setattr(reader_session, "ReaderSession", MockSession)
    args = ["read-batch", str(tmp_path), str(source), "--out"]
    cli.main(args + [str(out), "--preview"])
    assert not calls and json.loads(out.read_text())["first_prompt"]
    assert out.stat().st_mode & 0o077 == 0
    with pytest.raises(SystemExit):
        cli.main(args + [str(out)])
    assert not calls
    cli.main(args + [str(tmp_path / "answers.json"), "--model", "example"])
    assert calls == ["example"] and json.loads(capsys.readouterr().out.splitlines()[-1])["total_tokens"] == 12


def test_prior_interpretation_survives_followup(tmp_path):
    reader = reading.BatchReader([paper(tmp_path)], [TASK], initial=88)
    answers = iter(
        [
            {"Q": dict(answer([7, None]), reason="The two estimates disagree.")},
            {"Q": dict(answer([31.5]), reason="Follow-up lasted ten days.")},
        ]
    )
    result = reader.run(lambda _: next(answers))
    reading.retain_interpretations(result)
    entry = result["answers"]["Q"]
    assert entry["earlier_reasons"] == [{"turn": 1, "reason": "The two estimates disagree."}]
    assert entry["reason"] == "Follow-up lasted ten days."
    assert entry["answers"] == [7, 31.5]


def test_failure_marks_private_record_incomplete(tmp_path, monkeypatch):
    paper(tmp_path)
    questions = tmp_path / "questions.json"
    questions.write_text(json.dumps([TASK]))
    out = tmp_path / "broken.json"

    def fail(_):
        raise RuntimeError("sensitive error")

    monkeypatch.setattr(reader_session.ReaderSession, "__enter__", fail)
    with pytest.raises(RuntimeError):
        reading.run_file(tmp_path, questions, out)
    data = json.loads(out.read_text())
    assert data["incomplete"] and data["error_type"] == "RuntimeError"
    assert "sensitive error" not in out.read_text() and "answers" not in data
    assert out.stat().st_mode & 0o077 == 0
