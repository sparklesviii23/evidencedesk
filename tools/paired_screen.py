"""Run a masked, offline second screen using only cached within-figure measurements."""

import argparse
import json
import time
from pathlib import Path

from evidencedesk import compiler, triage
from tools.blind_screen import setup


def screen(folder, first, index, out, jobs):
    setup()
    started = time.monotonic()
    if index.exists() or out.exists():
        raise ValueError("use a new index and output for each blind run")
    raw = first.read_bytes()
    baseline = json.loads(raw)["records"]
    if {p.name for p in folder.iterdir() if p.is_dir()} != set(baseline):
        raise ValueError("unpaired folders")
    primitives = {}
    for key, row in baseline.items():
        if row["coverage"].get("raster_errors"):
            raise ValueError("baseline raster failure")
        primitives[key] = {
            "input_sha256": row["input_sha256"],
            "signals": [s for s in row["signals"] if s["rule"] in ("region-repeat", "channel-repeat")],
        }

    def progress(done, total):
        print(done, total, round(time.monotonic() - started, 2), flush=True)

    report = triage.build(folder, index, jobs, primitives, progress, setup)
    report.update(
        baseline_sha256=compiler.digest(raw),
        workers=jobs,
        network_guard=True,
        wall_seconds=round(time.monotonic() - started, 3),
    )
    with compiler._create(out) as f:
        f.write(compiler.compact(report).encode())
    print(compiler.digest(out.read_bytes()), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("folder", "first", "index", "out"):
        p.add_argument(name, type=Path)
    p.add_argument("--jobs", type=int, default=4)
    screen(**vars(p.parse_args()))
