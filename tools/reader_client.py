"""Connect a trusted VM driver to operator-side Codex sessions over a private stdio pipe."""

import argparse
import json
import subprocess
import sys
from contextlib import ExitStack
from pathlib import Path

import tiktoken

from evidencedesk.reader_session import ReaderSession


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", required=True)
    parser.add_argument("--log", required=True, type=Path)
    parser.add_argument("--limit", type=int, default=3)
    parser.add_argument("--independent", action="store_true", help="use a fresh evidence thread per request")
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    args.log.mkdir(mode=0o700, parents=True, exist_ok=False)
    enc = tiktoken.get_encoding("o200k_base")
    with subprocess.Popen(
        command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8"
    ) as vm:
        try:
            with ExitStack() as stack:
                agent = None
                for i, line in enumerate(vm.stdout, 1):
                    prompt = json.loads(line)["prompt"]
                    if i > args.limit or len(prompt) > 260000:
                        raise ValueError("study request beyond configured limits")
                    print(
                        f"session turn {i} new prompt {len(enc.encode_ordinary(prompt))} tokens",
                        file=sys.stderr,
                        flush=True,
                    )
                    if agent is None or args.independent:
                        stack.close()
                        agent = stack.enter_context(ReaderSession(args.model, standalone=args.independent))
                        if agent.model != args.model:
                            raise RuntimeError("model mismatch")
                    reply = agent.ask(prompt)
                    usage = agent.turns[-1]
                    usage["new_prompt_o200k"] = len(enc.encode_ordinary(prompt))
                    result = json.dumps({"usage": usage, "reply": reply}, ensure_ascii=False, allow_nan=False)
                    (args.log / f"turn{i}.json").write_text(result + "\n")
                    print(result, file=vm.stdin, flush=True)
        finally:
            vm.stdin.close()
        if vm.wait():
            raise SystemExit("VM driver stopped before completion")


if __name__ == "__main__":
    main()
