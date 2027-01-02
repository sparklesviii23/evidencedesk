"""Operator side of the study. Connect a trusted VM driver to ephemeral, read-only Codex sessions."""

import argparse
import hashlib
import json
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import tiktoken


def execute(request, model, enc, folder):
    name = request["name"]
    prompt = request["prompt"]
    if (
        not re.fullmatch(r"Q(0[1-9]|10)-(compiled|full|keyword|recheck)|C[12]-(raw|compiled)-(plan|answer)", name)
        or len(prompt) > 400000
    ):
        raise ValueError("unexpected study request")
    start = time.monotonic()
    with tempfile.TemporaryDirectory() as work:
        result = subprocess.run(
            [
                "codex",
                "exec",
                "--ephemeral",
                "--ignore-user-config",
                "--skip-git-repo-check",
                "--sandbox",
                "read-only",
                "--json",
                "-m",
                model,
                "-c",
                'model_reasoning_effort="low"',
                "-",
            ],
            cwd=work,
            input=prompt,
            text=True,
            capture_output=True,
            timeout=360,
            check=False,
        )
    if result.returncode:
        print(result.stderr[-400:], file=sys.stderr)
        raise RuntimeError(f"model call failed for {name}: {result.stdout[-300:]}")
    events = [json.loads(s) for s in result.stdout.splitlines() if s]
    messages = [e["item"] for e in events if e["type"] == "item.completed"]
    if any(m["type"] not in {"agent_message", "reasoning"} for m in messages):
        raise ValueError("tool use invalidated the blind comparison")
    (usage,) = [e["usage"] for e in events if e["type"] == "turn.completed"]
    msg = [m["text"] for m in messages if m["type"] == "agent_message"][-1]
    (folder / (name + ".event")).write_text(json.dumps({"text": msg, "usage": usage}) + "\n")
    answer = json.loads(msg.strip().removeprefix("```json").removesuffix("```"))
    if not name.endswith("-plan") and (
        not isinstance(answer["answers"], list) or len(answer["answers"]) != 10
    ):
        raise ValueError("invalid answer count")
    row = {
        "name": name,
        "model": model,
        "effort": "low",
        "answer": answer,
        "usage": usage,
        "prompt_o200k": len(enc.encode_ordinary(prompt)),
        "response_sha256": hashlib.sha256(msg.encode()).hexdigest(),
        "elapsed_s": round(time.monotonic() - start, 2),
    }
    print(name, usage["input_tokens"], usage["output_tokens"], row["elapsed_s"], file=sys.stderr, flush=True)
    return row


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", required=True)
    parser.add_argument("--log", required=True, type=Path)
    parser.add_argument(
        "driver", nargs=argparse.REMAINDER, help="-- followed by SSH command and trusted VM driver"
    )
    args = parser.parse_args()
    args.log.mkdir(mode=0o700, parents=True, exist_ok=True)
    enc = tiktoken.get_encoding("o200k_base")
    driver = args.driver[1:] if args.driver[:1] == ["--"] else args.driver
    with subprocess.Popen(driver, stdout=subprocess.PIPE, stdin=subprocess.PIPE, text=True) as proc:
        seen = set()
        try:
            for line in proc.stdout:
                request = json.loads(line)
                if request["name"] in seen or len(seen) >= 30:
                    raise ValueError("repeated or excess requests")
                seen.add(request["name"])
                record = execute(request, args.model, enc, args.log)
                print(json.dumps(record), file=proc.stdin, flush=True)
        finally:
            proc.stdin.close()
        if proc.wait():
            raise SystemExit("VM study failed. Inspect the error and resume using the same output directory.")


if __name__ == "__main__":
    main()
