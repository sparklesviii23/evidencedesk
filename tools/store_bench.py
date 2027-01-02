"""Fresh model calls from a private VM store. No answer key or benchmark annotations needed."""

import argparse
import json
import sys
import tempfile
from pathlib import Path

from evidencedesk.evidence_store import (
    DEFAULT_FOLLOWUP,
    DEFAULT_INITIAL,
    StoredReader,
    open_store,
)
from tools.agent_study import MANIFEST, read, sha, string
from tools.reader_bench import QUESTIONS_HASH, documents, questions

MODEL = "gpt-6.3-astra"


def request_fn(output=None, saved=None):
    calls = []

    def ask(prompt):
        index = len(calls) + 1
        if saved is not None:
            record = saved[index - 1]
        else:
            print(string({"prompt": prompt}), flush=True)
            record = json.loads(sys.stdin.readline())
            with (output / f"turn{index}.json").open("x") as f:
                f.write(string(record) + "\n")
        meta = record["usage"]
        if meta["prompt_sha256"] != sha(prompt.encode()) or meta["turn"] != 1:
            raise ValueError("unexpected evidence payload or thread reuse")
        if any(c["thread_digest"] == meta["thread_digest"] for c in calls):
            raise ValueError("expected independent contexts")
        calls.append(meta)
        print(f"request {index} {meta['usage']}", file=sys.stderr, flush=True)
        return record["reply"], meta

    return ask, calls


def solve(dbfile, folder, ask, initial, followup, measurements=False):
    settings = {"initial": initial, "followup": followup}
    with open_store(dbfile) as db:
        reader = StoredReader(
            documents(folder), questions(), db, model=MODEL, measurements=measurements, **settings
        )
        print("verified", reader.coverage, "selected", len(reader.docs), file=sys.stderr, flush=True)
        record = reader.run(ask)
    with open_store(dbfile) as db:
        reader = StoredReader(
            documents(folder), questions(), db, model=MODEL, measurements=measurements, **settings
        )
        if reader.request() is None:
            warm = reader.result()
            for k in ("answers", "sources_by_turn", "unresolved", "fingerprints"):
                if record[k] != warm[k]:
                    raise ValueError("changed on reopening")
            record["warm"] = {
                "cached": warm["cached"],
                "requests": len(warm["usage"]),
                "answer_sha256": sha(string(warm["answers"]).encode()),
            }
    if measurements:
        settings["measurements"] = True
    record.update(
        settings=settings, questions_sha256=QUESTIONS_HASH, manifest_sha256=sha(MANIFEST.read_bytes())
    )
    return record


def replay(record, folder, keep=None):
    calls = [
        {"reply": turn["reply"], "usage": usage}
        for turn, usage in zip(record["history"], record["usage"], strict=True)
    ]
    with tempfile.TemporaryDirectory() as temp:
        temp_db = Path(temp) / "replay.db"
        result = solve(temp_db, folder, request_fn(saved=calls)[0], **record["settings"])
        if result != record:
            raise ValueError("source replay did not reproduce the study")
        if keep is not None:
            from evidencedesk.compiler import _create

            with _create(keep) as out:
                out.write(temp_db.read_bytes())


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument("--initial", type=int, default=DEFAULT_INITIAL)
    p.add_argument("--followup", type=int, default=DEFAULT_FOLLOWUP)
    p.add_argument("--replay", action="store_true")
    p.add_argument("--measurements", action="store_true")
    args = p.parse_args()
    if args.replay:
        replay(read(args.out / "record.json"), Path("compiled"))
    else:
        args.out.mkdir(mode=0o700)
        result = solve(
            args.out / "evidence.db",
            Path("compiled"),
            request_fn(args.out)[0],
            args.initial,
            args.followup,
            args.measurements,
        )
        (args.out / "record.json").write_text(string(result) + "\n")
