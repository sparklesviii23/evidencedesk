"""Offline cross-paper benchmark and labelled controls. See benchmarks/forensics-1000/REPORT.md."""

import argparse
import json
import platform
import statistics
import sys
import time
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

import cv2 as cv
import numpy as np
import pymupdf

from evidencedesk import compiler, forensics


def offline(event, args):
    if event in {"socket.connect", "socket.getaddrinfo", "socket.sendto", "os.system", "subprocess.Popen"}:
        raise RuntimeError(f"offline benchmark attempted {event}")


def _article(folder, key, pixels, ext, values):
    image = cv.imencode(ext, pixels, [cv.IMWRITE_JPEG_QUALITY, 90] if ext == ".jpg" else [])[1].tobytes()
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        page.insert_text((32, 32), key)
        page.insert_image(pymupdf.Rect(40, 40, 520, 635), stream=image)
        compiler.compile_bytes(pdf.tobytes(), "test.pdf", folder / (key + ".pdf.edc"))
    cells = "".join(f"<tr><td>{v}</td></tr>" for v in values)
    data = f"<article><body><p>{key}</p><table-wrap><table><thead><tr><th>score</th></tr></thead><tbody>{cells}</tbody></table></table-wrap></body></article>"
    compiler.compile_bytes(data.encode(), "test.xml", folder / (key + ".xml.edc"))


def controls(root, n=20):
    found = Counter()
    unexpected = Counter()
    with TemporaryDirectory(dir=root) as work:
        folder = Path(work)
        for k in range(n):
            rng = np.random.default_rng(k + 170)
            pixels = rng.integers(10, 240, (510, 600), dtype=np.uint8)
            values = np.round(rng.normal(size=16), 5)
            _article(folder, f"{k}-a", pixels, ".png", values)
            _article(folder, f"{k}-b", pixels, ".png", values)
            _article(folder, f"{k}-c", cv.flip(pixels, 1), ".jpg", values * 1.7)
            _article(folder, f"{k}-d", pixels[54:442, 39:520], ".jpg", sorted(values))
            _article(
                folder,
                f"{k}-e",
                rng.integers(0, 255, pixels.shape, dtype=np.uint8),
                ".png",
                rng.normal(size=16),
            )
        dbfile = folder / "test.sqlite"
        forensics.build(folder, dbfile)
        with forensics.connect(dbfile) as db:
            for k in range(n):
                row = forensics.query(db, paper=f"{k}-a", limit=100)
                expected = {
                    "exact-image": "b",
                    "similar-image": "c",
                    "overlapping-image": "d",
                    "equal-values": "b",
                    "scaled-values": "c",
                    "reordered-values": "d",
                }
                for rule, peer in expected.items():
                    found[rule] += int(
                        any(
                            r["rule"] == rule and f"{k}-{peer}" in {p["paper"] for p in r["sources"]}
                            for r in row["matches"]
                        )
                    )
                unrelated = forensics.query(db, paper=f"{k}-e", limit=100)
                unexpected.update(r["rule"] for r in unrelated["matches"])
    return {"trials_per_rule": n, "detected": dict(found), "unrelated_control_hits": dict(unexpected)}


def rows(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def check(db, figures):
    original = rows(Path("manifest.jsonl"))
    extra = rows(Path("additional.jsonl"))
    expected = {
        (q["pmcid"], ext): q[ext + "_sha256"]
        for q in original
        for ext in ["xml", "pdf"]
        if q.get(ext + "_sha256")
    }
    added = {(q["pmcid"], "pdf"): q["pdf_sha256"] for q in extra if q.get("pdf_sha256")}
    if len(original) != 1000 or len(expected) != 1400 or len(added) != 369:
        raise ValueError("unexpected corpus sizes")
    actual = {(key, fmt): digest for key, fmt, digest in db.execute("SELECT paper,format,sha FROM inputs")}
    if expected | added != actual or db.execute("PRAGMA quick_check").fetchone() != ("ok",):
        raise ValueError("source map or database check failed")
    media = rows(Path("media.jsonl"))
    owners = {m["pmcid"] for m in media}
    if owners != {r["pmcid"] for r in original if (r["pmcid"], "pdf") not in actual}:
        raise ValueError("figure coverage mismatch")
    hashes = []
    for row in media:
        for name, digest in row["figures"].items():
            if (
                Path(name).name != name
                or compiler.digest((figures / row["pmcid"] / name).read_bytes()) != digest
            ):
                raise ValueError("changed media")
            hashes.append(digest)
    if (
        db.execute("SELECT count(*) FROM raster WHERE json_extract(loc,'$.file') IS NOT NULL").fetchone()[0]
        == 0
    ):
        raise ValueError("no linked images inspected")
    return {
        "frozen_sources": len(expected),
        "additional_pdfs": len(added),
        "verified_media": len(hashes),
        "media_sha256_list": compiler.digest(("\n".join(sorted(hashes)) + "\n").encode()),
        "manifest_sha256": compiler.digest(Path("manifest.jsonl").read_bytes()),
        "extra_pdfs": dict(sorted((k[0], v) for k, v in added.items())),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("figures", type=Path)
    parser.add_argument("database", type=Path)
    parser.add_argument("--previous", type=Path)
    a = parser.parse_args()
    if hasattr(pymupdf, "set_messages"):
        pymupdf.set_messages(stream=sys.stderr)
    cv.setNumThreads(1)
    sys.addaudithook(offline)
    controls_result = controls(a.folder.parent)
    start = time.monotonic()
    stats = forensics.build(a.folder, a.database, a.previous, a.figures)
    elapsed = time.monotonic() - start
    with forensics.connect(a.database) as db:
        source = check(db, a.figures)
        papers = [row[0] for row in db.execute("SELECT DISTINCT paper FROM inputs ORDER BY paper")]
        trials = []
        for _ in range(7):
            t = time.perf_counter()
            result = [forensics.query(db, paper=p, limit=0)["total"] for p in papers]
            trials.append((time.perf_counter() - t) * 1000)
        data = [
            forensics.query(db, offset=i, limit=100)["matches"]
            for i in range(0, sum(stats["groups"].values()), 100)
        ]
        hits = [r for page in data for r in page]
        for hit in hits:
            if len({s["paper"] for s in hit["sources"]}) < 2:
                raise ValueError("single paper match")
            for s in hit["sources"]:
                s.pop("context", None)
        if sum(result) != sum(len(r["sources"]) for r in hits):
            raise ValueError("inconsistent query counts")
    print(
        json.dumps(
            {
                "runtime": {
                    "system": platform.system(),
                    "machine": platform.machine(),
                    "python": platform.python_version(),
                    "numpy": np.__version__,
                    "opencv": cv.__version__,
                    "pymupdf": pymupdf.__version__,
                },
                "build_seconds": round(elapsed, 4),
                "median_1000_lookup_ms": round(statistics.median(trials), 3),
                "database_bytes": a.database.stat().st_size,
                "offline_guard": True,
                "summary": stats,
                "controls": controls_result,
                "source_check": source,
                "matches": hits,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
