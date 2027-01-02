"""Offline storage, reuse, and caveat regression tests."""

import json

import pytest

from evidencedesk import cli, compiler, reader_session
from evidencedesk.evidence_store import StoredReader, measurement_context, open_store
from evidencedesk.reading import Block


def article(folder, name="A", title="Trial of exercise", n=27):
    folder.mkdir(exist_ok=True)
    data = f"""<article><front><article-meta><title-group><article-title>{title}</article-title></title-group>
    <abstract><p>{n} people enrolled.</p></abstract>
    </article-meta></front><body><sec><title>Results</title>
    <p>At follow-up 21 people completed a survey about daily activity.</p>
    </sec></body></article>""".encode()
    return compiler.compile_bytes(data, name + ".xml", folder / (name + ".xml.edc"))


TASK = {
    "id": "A1",
    "select": ["Trial of exercise"],
    "prompt": "How many enrolled and finished?",
    "fields": ["number enrolled", "people completing follow-up survey"],
}


def answer(values, note="Attrition is possible.", source="A"):
    return {
        "answers": values,
        "reason": "Check denominators.",
        "caveats": [note],
        "sources": [source],
        "seek": {source: "follow-up survey"} if None in values else {},
    }


def test_commit_and_resume_only_unseen_blocks(tmp_path):
    path = tmp_path / "local.db"
    paper = article(tmp_path)
    with open_store(path) as db:
        reader = StoredReader([paper], [TASK], db, initial=44)
        first = reader.request()
        assert "27 people" in first and "21 people" not in first
        reader.accept({"A1": answer([27, None])})
        assert db.execute("SELECT COUNT(*) FROM blocks").fetchone() == (1,)
    assert path.stat().st_mode & 0o077 == 0
    with open_store(path) as db:
        reader = StoredReader([paper], [TASK], db)
        second = reader.request()
        assert "27 people" not in second and "21 people" in second
        assert '"ask":{"2":' in second and '"known":{"1":' in second
        with pytest.raises(ValueError):
            reader.accept({"A1": answer([42, 21])})
        reader.accept({"A1": answer([21], "Completion differs from enrollment.")})
        result = reader.result()
    with open_store(path) as db:
        warm = StoredReader([paper], [TASK], db).run(lambda _: pytest.fail("charged on replay"))
        assert warm["answers"] == result["answers"] and warm["cached"] == ["A1"]
        assert warm["answers"]["A1"]["answers"] == [27, 21]
        assert warm["answers"]["A1"]["caveats"] == [
            "Attrition is possible.",
            "Completion differs from enrollment.",
        ]
        assert warm["usage"] == warm["history"] == []
        assert warm["sources_by_turn"] == result["sources_by_turn"]
        assert db.execute("SELECT COUNT(*) FROM blocks").fetchone() == (2,)


def test_selective_invalidation(tmp_path):
    a = article(tmp_path)
    b = article(tmp_path, "B", "Trial of sleep")
    changed = article(tmp_path / "new", n=29)
    tasks = [TASK, dict(TASK, id="B1", select=["sleep"])]
    with open_store(tmp_path / "results.sqlite") as db:
        r = StoredReader([a, b], tasks, db, model="x")
        r.request()
        r.accept({"A1": answer([27, 21]), "B1": answer([27, 21], source="B")})
        assert StoredReader([b, a], tasks, db, model="x").request() is None
        r = StoredReader([changed, b], tasks, db, model="x")
        assert r.cached == ["B1"] and "29 people" in r.request() and "Trial of sleep" not in r.request()
        assert not StoredReader([a], [TASK], db, model="y").cached
        assert not StoredReader([a], [dict(TASK, prompt="Changed")], db, model="x").cached
        assert StoredReader([b], [TASK], db, model="x").result()["unresolved"] == {"A1": [1, 2]}


def test_titles_depend_on_whole_screen(tmp_path):
    q = dict(TASK, select=[], title_terms=["trial"])
    a = article(tmp_path)
    b = article(tmp_path, "B", "Survey of exercise")
    with open_store(tmp_path / "readings.db") as db:
        r = StoredReader([a], [q], db)
        r.request()
        r.accept({"A1": answer([1, 1], source="corpus")})
        assert StoredReader([a], [q], db).cached == ["A1"]
        assert not StoredReader([a, b], [q], db).cached


def test_reject_unsupported_request_and_no_silent_caveat_loss(tmp_path):
    with open_store(tmp_path / "readings.db") as db:
        r = StoredReader([article(tmp_path)], [TASK], db)
        r.request()
        with pytest.raises(ValueError):
            r.accept({"A1": dict(answer([27, 21]), caveats=[])})
        with pytest.raises(ValueError):
            r.accept({"A1": answer([27, None], source="outside")})
        assert db.execute("SELECT COUNT(*) FROM readings").fetchone() == (0,)
        assert not r.history


def test_cli_reuses_answers_without_signin_and_previews_offline(tmp_path, monkeypatch, capsys):
    article(tmp_path)
    q = tmp_path / "q.json"
    q.write_text(json.dumps([TASK]))
    store = tmp_path / "ledger.sqlite"
    calls = []

    class Session:
        def __init__(self, model, standalone):
            assert standalone
            calls.append(model)
            self.turns = [{"usage": {"totalTokens": 15}}]

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def ask(self, prompt):
            return {"A1": answer([27, 21])}

    monkeypatch.setattr(reader_session, "ReaderSession", Session)
    args = ["read-batch", str(tmp_path), str(q), "--store", str(store), "--out"]
    cli.main(args + [str(tmp_path / "preview.json"), "--preview"])
    assert not calls and not store.exists()
    cli.main(args + [str(tmp_path / "cold.json")])
    cli.main(args + [str(tmp_path / "warm.json")])
    assert calls == [None]
    stats = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [s["total_tokens"] for s in stats] == [0, 15, 0]
    assert stats[-1]["cached_questions"] == 1
    assert json.loads((tmp_path / "warm.json").read_text())["answers"]["A1"]["caveats"]
    with pytest.raises(SystemExit):
        cli.main(args + [str(tmp_path / "warm.json")])


def test_refuse_public_or_linked_database(tmp_path):
    store = tmp_path / "public.sqlite"
    store.touch(mode=0o600)
    store.chmod(0o644)
    link = tmp_path / "link.sqlite"
    link.symlink_to(store)
    for path in (store, link):
        with pytest.raises(ValueError), open_store(path):
            pytest.fail("unsafe permissions")


def test_units_and_thresholds_keep_the_context():
    sample = Block(
        "a.1", "Results", "Sample pressure was 3 kPa, 5 kPa and 6 kPa across test conditions.", "paragraph"
    )
    rule = Block("a.2", "Classification", "A sample was defined as valid for pressure ≥1 kPa.", "paragraph")
    assert measurement_context([sample], ["test sample pressure in kPa"]) == [sample]
    assert measurement_context([rule], ["minimum sample pressure"]) == [rule]
    assert not measurement_context([sample], ["test sample pressure in mg"])


def test_reopen_checks_for_lost_caveats_and_changed_passages(tmp_path):
    doc = article(tmp_path)
    path = tmp_path / "ledger.db"
    with open_store(path) as db:
        r = StoredReader([doc], [TASK], db)
        r.run(lambda _: ({"A1": answer([27, 21])}, None))
        original = db.execute("SELECT entry FROM readings").fetchone()[0]
        changed = json.loads(original)
        changed["answer"]["caveats"] = []
        db.execute("UPDATE readings SET entry=?", (json.dumps(changed),))
        with pytest.raises(ValueError, match="qualification changed"):
            StoredReader([doc], [TASK], db)
        db.execute("UPDATE readings SET entry=?", (original,))
        db.execute("UPDATE blocks SET evidence='changed'")
        with pytest.raises(ValueError, match="passage missing or changed"):
            StoredReader([doc], [TASK], db)
