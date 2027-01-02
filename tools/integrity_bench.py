"""Reproduce the two offline case checks and time cached lookups. No network or model."""

import argparse
import json
import sys
import time
from collections import Counter
from pathlib import Path

import cv2 as cv
import numpy as np
import pymupdf

from evidencedesk import compiler, facts, figure_checks, paper_checks

CASES = {
    "PONE0314544.pdf.edc": "7ec8f573dde92fadc29547754f1eefd888830f5d57cb35b915bc47d7dfe13ae1",
    "PONE0314544.xml.edc": "64840dbef5ac60533003514e2ec34aba0cdd91887a23f32f715cabfa833b3d27",
    "PMC8521584.pdf.edc": "7087a977c0175849e679045498e34c119469398ae877cfd5f5b2fd53b05e9c8c",
    "PMC8521584.xml.edc": "a5d6272e547604c118e519302f62c7fdac61cc851402343b34de58717578cdc4",
}


def fixtures():
    counts = Counter()
    for seed in range(20):
        rng = np.random.default_rng(seed)
        noise = rng.integers(0, 256, (340, 800), dtype="uint8")
        base = cv.GaussianBlur(noise, (5, 5), 1)
        for mode in ("original", "copy", "mirrored"):
            frame = base.copy()
            if mode != "original":
                frame[100:280, 500:690] = base[60:240, 80:270][:, :: -1 if mode == "mirrored" else 1]
            jpeg = cv.imencode(".jpg", frame, [cv.IMWRITE_JPEG_QUALITY, 90])[1]
            frame = cv.imdecode(jpeg, cv.IMREAD_GRAYSCALE)
            hits = list(figure_checks.regions(frame))
            expected = "translation" if mode == "copy" else "mirror-x"

            def covers(box, x, y):
                return box[0] <= x <= box[2] and box[1] <= y <= box[3]

            counts[mode] += 1
            if mode == "original":
                counts["unmodified_with_hit"] += bool(hits)
            else:
                counts[mode + "_located"] += any(
                    h["transform"] == expected
                    and covers(h["boxes"][0], 175, 150)
                    and covers(h["boxes"][1], 595, 190)
                    for h in hits
                )
    return dict(counts)


def bench(args):
    def offline(event, _args):
        if event.startswith("socket.") or event in {
            "subprocess.Popen",
            "os.system",
            "os.exec",
            "os.posix_spawn",
            "os.fork",
        }:
            raise RuntimeError("offline benchmark blocked " + event)

    sys.addaudithook(offline)
    if {p.name for p in args.cases.glob("*.edc")} != CASES.keys():
        raise ValueError("use only the four case files in this directory")
    for item, digest in CASES.items():
        doc = compiler.load(args.cases / item)
        if compiler.digest(doc.original()) != digest:
            raise ValueError("source version mismatch: " + item)
    start = time.perf_counter()
    facts.build(args.cases, args.database)
    elapsed = time.perf_counter() - start
    # Pixel path receives raw original PDFs only, without article records,
    # captions, keys or notices. Verify it reproduces the cached image hits.
    result = {
        "sources": CASES,
        "opencv": cv.__version__,
        "pymupdf": pymupdf.__version__,
        "cold_case_build_seconds": round(elapsed, 4),
        "cases": {},
    }
    with facts.connect(args.database) as db:
        for name in ("PONE0314544", "PMC8521584"):
            doc = compiler.load(args.cases / (name + ".pdf.edc"))
            stats, hits, _ = figure_checks.scan(doc.original())
            cached = paper_checks.report(db, name, "Do images repeat?", limit=100)
            if cached["matches"] != [dict(paper=name, sha256=doc.sha256, **h) for h in hits]:
                raise ValueError("pixel scan differs from cached result")
            notices = paper_checks.report(db, name, "Was this retracted?")
            result["cases"][name] = {"images": stats, "matches": hits, "publication": notices["signals"]}
    result["synthetic"] = fixtures()
    if args.collection:
        with facts.connect(args.collection) as db:
            manifest = Path("benchmarks/compiler-1000/manifest.jsonl")
            expected = {
                r["pmcid"]: r["xml_sha256"] for r in map(json.loads, manifest.read_text().splitlines())
            }
            if len(expected) != 1000 or dict(db.execute("SELECT id,sha FROM papers")) != expected:
                raise ValueError("expected the original 1000 papers")
            result["collection"] = paper_checks.report(db)
            result["collection"].pop("matches")
            result["collection"].pop("remaining")
            timings = []
            for _ in range(11):
                start = time.perf_counter()
                states = Counter(paper_checks.brief(db, p)["state"] for p in expected)
                timings.append(time.perf_counter() - start)
            result["briefs"] = {
                "trials": len(timings),
                "papers": len(expected),
                "states": states,
                "median_seconds": round(float(np.median(timings)), 6),
            }
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("cases", type=Path)
    p.add_argument("database", type=Path)
    p.add_argument("--collection", type=Path)
    bench(p.parse_args())
