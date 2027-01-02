"""VM-side driver and offline verifier for the persistent reader study."""

import argparse
import json
import sys
from pathlib import Path

from evidencedesk import compiler, reading
from tools.agent_study import ROOT, TERMS, inventory, read, sha, string

QUESTIONS_HASH = "60b6dda747fbe4b8814ca95c04cfb82e92f7c36b025d3d9ee4af40ddb004cba7"


def questions():
    path = ROOT / "questions.json"
    if sha(path.read_bytes()) != QUESTIONS_HASH:
        raise ValueError("use the frozen questions")
    tasks = read(path)
    for t in tasks:
        if not t["select"]:
            t["title_terms"] = list(TERMS)
    return tasks


def documents(folder=Path("compiled")):
    for item in inventory():
        doc = compiler.load(folder / (item["pmcid"] + ".xml.edc"))
        if doc.format != "xml" or doc.sha256 != item["xml_sha256"]:
            raise ValueError("unexpected source")
        yield doc


def request_fn(output, replay):
    calls = []

    def ask(prompt):
        index = len(calls) + 1
        path = output / f"turn{index}.json"
        stamp = sha(prompt.encode())
        if replay:
            record = read(path)
        else:
            print(string({"prompt": prompt}), flush=True)
            record = json.loads(sys.stdin.readline())
            with path.open("x") as f:
                f.write(string(record) + "\n")
        if stamp != record["usage"]["prompt_sha256"] or record["usage"]["turn"] != index:
            raise ValueError("request mismatch")
        if calls and calls[0]["thread_digest"] != record["usage"]["thread_digest"]:
            raise ValueError("agent changed threads")
        calls.append(record["usage"])
        print(f"turn {index} cumulative {calls[-1]['cumulative']}", file=sys.stderr, flush=True)
        return record["reply"]

    return ask, calls


def run(output, replay, turns, initial, followup):
    output.mkdir(mode=0o700, parents=True, exist_ok=replay)
    agent = reading.BatchReader(documents(), questions(), initial=initial, followup=followup)
    ask, calls = request_fn(output, replay)
    print(f"screened {agent.coverage} documents, selected {len(agent.docs)}", file=sys.stderr, flush=True)
    data = agent.run(ask, turns)
    data["usage"] = calls
    data["questions_sha256"] = QUESTIONS_HASH
    data["manifest_sha256"] = sha(Path("benchmarks/compiler-1000/manifest.jsonl").read_bytes())
    data["reader_sha256"] = sha(Path(reading.__file__).read_bytes())
    data["settings"] = {"initial": agent.initial, "followup": agent.followup, "max_turns": turns}
    data["title_terms"] = list(TERMS)
    save(output, replay, data)


def save(output, replay, data):
    name = output / "record.json"
    if replay:
        old = read(name)
        if {k: v for k, v in old.items() if k != "reader_sha256"} != {
            k: v for k, v in data.items() if k != "reader_sha256"
        }:
            raise ValueError("replay changed the responses or evidence")
        print("verified all prompt hashes and outputs", file=sys.stderr)
    else:
        name.write_text(string(data) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("out", type=Path)
    p.add_argument("--replay", action="store_true")
    p.add_argument("--turns", type=int, default=3)
    p.add_argument("--initial", type=int, default=3800)
    p.add_argument("--followup", type=int, default=6800)
    args = p.parse_args()
    run(args.out, args.replay, args.turns, args.initial, args.followup)
