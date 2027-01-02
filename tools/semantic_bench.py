"""Run an offline question set in a fresh process. The answer key is unnecessary here."""

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("questions", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    blocked = []

    def audit(event, _args):
        if event.startswith("socket.") or event in {
            "subprocess.Popen",
            "os.exec",
            "os.system",
            "os.posix_spawn",
            "os.fork",
        }:
            blocked.append(event)
            raise RuntimeError("offline test blocked " + event)

    sys.addaudithook(audit)
    start = time.perf_counter()
    from evidencedesk import semantic

    stats = semantic.ask(args.database, None, args.questions, args.output)
    stats["seconds"] = round(time.perf_counter() - start, 4)
    if blocked:
        raise RuntimeError("unexpected network or process activity")
    stats["blocked_events"] = blocked
    for name, file in (
        ("parser", Path(semantic.__file__)),
        ("questions", args.questions),
        ("answers", args.output),
    ):
        stats[name + "_sha256"] = hashlib.sha256(file.read_bytes()).hexdigest()
    stats["python"] = sys.version.split()[0]
    print(json.dumps(stats))


if __name__ == "__main__":
    main()
