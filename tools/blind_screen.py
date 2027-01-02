"""Score masked papers without labels, metadata lookups, network or model calls."""

import argparse
import json
import re
import sqlite3
import sys
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

import cv2 as cv
import pymupdf

from evidencedesk import compiler, paper_checks, reuse_data, reuse_images, study
from tools.forensic_bench import offline


def setup():
    cv.setNumThreads(1)
    if hasattr(pymupdf, "set_messages"):
        pymupdf.set_messages(stream=sys.stderr)
    sys.addaudithook(offline)


def scan(path):
    key = path.name
    hashes = json.loads((path / "hashes.json").read_bytes())
    counts = Counter()
    signals = []

    def read(name):
        p = path / name
        if p.is_symlink() or p.stat().st_size > 32 * 1024**2:
            raise ValueError("unexpected file")
        data = p.read_bytes()
        if compiler.digest(data) != hashes[name]:
            raise ValueError("input changed")
        return data

    with TemporaryDirectory(dir=path.parent.parent) as tmp, sqlite3.connect(":memory:") as db:
        db.executescript(reuse_images.SCHEMA)
        doc = compiler.compile_bytes(read("body.xml"), "body.xml", Path(tmp) / "masked.edc")
        if doc.format != "xml" or next(doc.nodes("title"), None):
            raise ValueError("expected masked XML")

        def add(category, rule, **detail):
            if category == "publication":
                raise ValueError("unexpected publication status")
            signals.append({"rule": rule, **detail})

        paper_checks.article(doc, counts, add)
        counts["linked"] = len(hashes) - 1
        for i in range(len(hashes) - 1):
            name = f"{i:03}.img"
            raw = read(name)
            try:
                gray, digest = reuse_images._asset(raw)
                h, w = gray.shape
                if min(w, h) < 80 or gray.std() <= 5:
                    counts["small_or_flat"] += 1
                    continue
                loc = {"file": name, "size": [w, h]}
                reuse_images._store(db, key, hashes[name], counts, gray, digest, loc)
                for hit in study._image(raw):
                    signals.append({**loc, **hit})
                counts["within_scanned"] += 1
            except (ValueError, RuntimeError, IndexError, cv.error, OverflowError):
                counts["raster_errors"] += 1
        rows = list(db.execute("SELECT paper,sha,loc,pixel,thumb,words FROM raster"))
    return key, counts, signals, rows, hashes


def rule(signals):
    # Pre-specified paper-level triage. No identities, dates, status or benchmark names.
    image = [
        s
        for s in signals
        if s["rule"]
        in {"region-repeat", "channel-repeat", "overlapping-image", "exact-image", "similar-image"}
    ]
    numeric = [s for s in signals if s["rule"] in {"scaled-values", "equal-values", "reordered-values"}]
    strict = any(s.get("patches", 0) >= 20 and s.get("median_correlation", 0) >= 0.95 for s in image)
    return {"review": bool(image or numeric), "strong_patch": strict, "broad": bool(signals)}


def finish(db, paths, records):
    def link(rule, detail, locations):
        if rule in {"dataset-name", "accession", "repository-doi"} or detail.get("layout_hint"):
            return
        for r in locations:
            row = records[r["paper"]]
            row["signals"].append(
                {
                    "rule": rule,
                    "peers": [x["paper"] for x in locations if x["paper"] != r["paper"]],
                    **r,
                    **detail,
                }
            )

    stats = Counter()
    reuse_data.match(db, link, stats)
    reuse_images.match(db, paths, link, stats)
    for record in records.values():
        record.update(rule(record["signals"]))
    return stats


def batch(a):
    from multiprocessing import get_context

    start = time.monotonic()
    keys = (a.keys).read_text().splitlines()
    if len(set(keys)) != len(keys) or not all(re.fullmatch(r"B[0-9a-f]{16}", x) for x in keys):
        raise ValueError("invalid or duplicate ID")
    inputs = sorted(a.folder / key for key in keys)
    setup()
    with TemporaryDirectory(dir=a.out.parent) as tmp, sqlite3.connect(Path(tmp) / "index") as db:
        db.executescript(reuse_data.SCHEMA + reuse_images.SCHEMA)
        paths = {}
        records = {}
        available = set()
        cpu = 0.0
        with ProcessPoolExecutor(
            max_workers=a.jobs,
            mp_context=get_context("fork" if sys.platform == "linux" else "spawn"),
            initializer=setup,
        ) as pool:
            while len(available) < len(inputs):
                todo = [p for p in inputs if p.name not in available and (p / "hashes.json").exists()]
                if not todo:
                    if time.monotonic() - start > a.timeout:
                        raise ValueError("missing inputs")
                    time.sleep(2)
                    continue
                before = time.monotonic()
                for key, counts, hits, rasters, digests in pool.map(scan, todo[:32]):
                    available.add(key)
                    path = a.folder / key
                    for name, sha in digests.items():
                        if name != "body.xml":
                            paths[sha] = path / name
                    raw = (path / "body.xml").read_bytes()
                    if compiler.digest(raw) != digests["body.xml"]:
                        raise ValueError("masked XML changed")
                    doc = compiler.compile_bytes(raw, "body.xml", Path(tmp) / (key + ".edc"))
                    reuse_data.index(db, key, doc, counts)
                    db.executemany("INSERT INTO raster VALUES(NULL,?,?,?,?,?,?)", rasters)
                    records[key] = {
                        "coverage": dict(counts),
                        "signals": hits,
                        "input_sha256": compiler.digest((path / "hashes.json").read_bytes()),
                    }
                db.commit()
                cpu += time.monotonic() - before
                print(len(available), len(inputs), round(cpu, 2), flush=True)
        t = time.monotonic()
        stats = finish(db, paths, records)
        result = {
            "records": records,
            "comparisons": dict(stats),
            "processing_seconds": round(cpu + time.monotonic() - t, 3),
            "wall_seconds": round(time.monotonic() - start, 3),
            "workers": a.jobs,
            "network_guard": True,
            "model_tokens": 0,
            "model_calls": 0,
        }
        with compiler._create(a.out) as f:
            f.write(compiler.compact(result).encode())
        print(compiler.digest(a.out.read_bytes()))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("keys", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--jobs", type=int, default=3)
    p.add_argument("--timeout", type=int, default=1800)
    batch(p.parse_args())
