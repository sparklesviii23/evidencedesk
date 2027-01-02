"""Token-free JATS and figure screening. Preserve both escalated and discounted evidence."""

import json
import re
import sqlite3
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from contextlib import closing
from multiprocessing import get_context
from pathlib import Path
from tempfile import TemporaryDirectory

import cv2 as cv
from lxml import etree

from . import (
    compiler,
    panel_context,
    paper_checks,
    reuse_data,
    reuse_images,
    study,
    triage_index,
    triage_numbers,
)

THRESHOLD = 3
NOTE = "Review signals are leads. Check the original panels, independent observations and disclosures."
LINK = "{http://www.w3.org/1999/xlink}href"


def decision(evidence):
    """Use one contribution per figure or family. More color channels are not independent."""
    groups = {}
    for hit in evidence:
        if hit["points"] < 2:
            continue
        family = hit.get("file") or ("linked-images" if hit["rule"] == "figure-link" else "measurements")
        groups[family] = max(groups.get(family, 0), hit["points"])
    total = sum(sorted(groups.values(), reverse=True)[:2])
    return {"score": total, "review": total >= THRESHOLD, "contributions": groups}


def _local(path, limit):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > limit:
        raise ValueError(f"missing or invalid input {path.name}")
    return path.read_bytes()


def _manifest(path, blind):
    if path.is_symlink() or not path.is_dir():
        raise ValueError("invalid study directory")
    if blind:
        raw = _local(path / "hashes.json", 4_000_000)
        files = json.loads(raw)
        cap = _local(path / "captions.json", 16_000_000)
        captions = json.loads(cap)
        if set(captions) != {f"{i:03}.img" for i in range(len(files) - 1)} or set(files) != set(captions) | {
            "body.xml"
        }:
            raise ValueError("unexpected masked filenames")
        xml = _local(path / "body.xml", 32 * 1024**2)
        if compiler.digest(xml) != files["body.xml"]:
            raise ValueError("input changed")
        return xml, captions, files, compiler.digest(raw), compiler.digest(cap)
    xml = _local(path / "paper.xml", 32 * 1024**2)
    root = etree.fromstring(xml, etree.XMLParser(load_dtd=False, no_network=True, resolve_entities=False))
    captions = {}
    for fig in root.findall(".//fig"):
        text = " ".join(" ".join(n.itertext()) for n in fig.findall("caption"))[:4096]
        for g in fig.findall(".//graphic"):
            name = g.get(LINK, "")
            if not name or Path(name).name != name or name in (".", ".."):
                raise ValueError("expected local figure basenames")
            captions[name] = text
    if len(captions) > 512:
        raise ValueError("too many linked figures")
    return xml, captions, {}, compiler.digest(xml), compiler.digest(compiler.compact(captions).encode())


def _asset_signals(raw, gray, context, hits, counts, file):
    h, w = gray.shape
    if context["assay"] and not context["diagram"]:
        frame = reuse_images._reduce(gray)
        counts["additional_texture_checks"] += 1
        match = triage_index._texture_pairs(frame, frame, True)
        if match:
            boxes = [
                [round(z * d) for z, d in zip(box, [w, h, w, h])] for box in match.pop("normalized_boxes")
            ]
            hits.append({**match, "rule": "texture-repeat", "boxes": boxes})
    if not hits:
        return []
    image = panel_context.rgb(raw)
    words = panel_context.labels(gray, counts)
    return [
        dict(panel_context.assess(image, hit, context, words), file=file, size=[w, h], context=context)
        for hit in hits
    ]


def scan(task):
    path, baseline = task
    cv.setNumThreads(1)
    key = path.name
    xml, captions, hashes, receipt, cap_sha = _manifest(path, baseline is not None)
    if baseline is not None and receipt != baseline["input_sha256"]:
        raise ValueError("wrong baseline receipt")
    counts = Counter()
    evidence = []
    frames = []
    snapshot = [receipt, cap_sha]
    nums = []
    with TemporaryDirectory() as tmp, closing(sqlite3.connect(":memory:")) as db:
        db.executescript(reuse_data.SCHEMA)
        doc = compiler.compile_bytes(xml, "paper.xml", Path(tmp) / "source.edc")
        if doc.format != "xml":
            raise ValueError("expected JATS XML")
        reuse_data.index(db, key, doc, counts)
        numhits, summaries = triage_numbers.inspect(db, doc, counts)
        evidence.extend(numhits)

        def record(category, rule, **detail):
            if category == "numbers":
                nums.append({"rule": rule, **detail})

        paper_checks.article(doc, counts, record)
        series = list(db.execute("SELECT id,paper,sha,loc,numbers FROM series"))
        windows = list(db.execute("SELECT digest,series_id,pos FROM windows"))
    for n in nums:
        evidence.append({**n, "points": 1, "reason": "check-notation"})
    if len({s["ref"] for s in nums}) >= 3:
        evidence.append(
            {"rule": "multiple-arithmetic-anomalies", "points": 2, "reason": "check-denominators"}
        )
    old = defaultdict(list)
    if baseline is not None:
        for s in baseline["signals"]:
            if s["rule"] in ("channel-repeat", "region-repeat"):
                old[s["file"]].append(s)
    counts["linked"] = len(captions)
    for file, caption in sorted(captions.items()):
        asset = path / file
        if not hashes and not asset.exists():
            counts["missing_images"] += 1
            snapshot.append([file, None])
            continue
        raw = _local(asset, 32 * 1024**2)
        sha = compiler.digest(raw)
        if hashes and sha != hashes[file]:
            raise ValueError("asset changed")
        snapshot.append([file, sha])
        try:
            gray, digest = reuse_images._asset(raw)
            if min(gray.shape) < 80 or gray.std() <= 5:
                counts["small_or_flat"] += 1
                continue
            ctx = panel_context.context(caption)
            hits = old[file] if baseline is not None else list(study._image(raw))
            evidence.extend(_asset_signals(raw, gray, ctx, hits, counts, file))
            frames.append(triage_index.features(gray, digest, file, ctx))
            counts["scanned_images"] += 1
        except (ValueError, RuntimeError, IndexError, cv.error, OverflowError):
            if hashes:
                raise
            counts["raster_errors"] += 1
    data = {"input_sha256": receipt, "caption_sha256": cap_sha, "signals": evidence, "coverage": dict(counts)}
    return key, compiler.digest(compiler.compact(snapshot).encode()), data, frames, summaries, series, windows


def add(db, packet, stats):
    key, sha, record, frames, values, series, windows = packet
    prior = db.execute("SELECT digest FROM papers WHERE id=?", (key,)).fetchone()
    if prior:
        if prior[0] != sha:
            raise ValueError(f"{key} changed. Build a fresh index for replacements.")
        stats["unchanged"] += 1
        return
    db.execute("INSERT INTO papers VALUES(?,?,?)", (key, sha, compiler.compact(record)))
    for f in frames:
        triage_index.insert_frame(db, key, f, stats)
    triage_index.insert_values(db, key, values, stats)
    ids = {}
    for sid, *fields in series:
        ids[sid] = db.execute("INSERT INTO series(paper,sha,loc,numbers) VALUES(?,?,?,?)", fields).lastrowid
    db.executemany("INSERT INTO windows VALUES(?,?,?)", ((word, ids[s], pos) for word, s, pos in windows))
    stats["added"] += 1


def finish(db, stats):
    # Rebuild small numerical joins over all stored series. No image rescanning.
    records = {k: json.loads(v) for k, v in db.execute("SELECT id,data FROM papers ORDER BY id")}

    def link(rule, detail, locs):
        for i, loc in enumerate(locs):
            weight = 3 if detail["length"] >= 8 else 2
            records[loc["paper"]]["signals"].append(
                {
                    "rule": rule,
                    "points": weight,
                    "reason": "compare-measurements",
                    **detail,
                    **loc,
                    "peer": locs[1 - i]["paper"],
                }
            )

    reuse_data.match(db, link, stats)
    for key, r in records.items():
        r["signals"].extend(triage_index.links(db, key))
        r.update(decision(r["signals"]))
    return {
        "records": records,
        "stats": dict(stats),
        "review": sum(r["review"] for r in records.values()),
        "papers": len(records),
        "threshold": THRESHOLD,
        "model_tokens": 0,
        "model_calls": 0,
        "interpretation": NOTE,
    }


def build(source, index, jobs=1, baseline=None, progress=None, initializer=None):
    if not 1 <= jobs <= 16:
        raise ValueError("use 1–16 workers")
    source = Path(source)
    if baseline is None:
        paths = sorted(p for p in source.iterdir() if (p / "paper.xml").is_file())
    else:
        if not all(re.fullmatch("B[0-9a-f]{16}", s) for s in baseline):
            raise ValueError("bad masked IDs")
        paths = [source / k for k in sorted(baseline)]
    if not paths:
        raise ValueError("no papers")
    stats = Counter()
    with closing(triage_index.connect(index)) as db:
        if not db.execute("SELECT 1 FROM sqlite_schema WHERE name='series'").fetchone():
            db.executescript(reuse_data.SCHEMA)
        # A fork after a threaded OpenCV call can inherit a locked native worker pool.
        with ProcessPoolExecutor(
            max_workers=jobs, initializer=initializer, mp_context=get_context("spawn")
        ) as pool:
            for start in range(0, len(paths), 16):
                tasks = [
                    (p, baseline[p.name] if baseline is not None else None) for p in paths[start : start + 16]
                ]
                with db:
                    for packet in pool.map(scan, tasks):
                        add(db, packet, stats)
                if progress:
                    progress(start + len(tasks), len(paths))
        return finish(db, stats)


def _worker_messages():
    """Spawned workers do not inherit the CLI's MuPDF message stream."""
    import sys

    import pymupdf

    if hasattr(pymupdf, "set_messages"):
        pymupdf.set_messages(stream=sys.stderr)


def run(args):
    with compiler._create(Path(args.out)) as f:
        report = build(args.source, args.index, args.jobs, initializer=_worker_messages)
        f.write(compiler.compact(report).encode())
    return {k: v for k, v in report.items() if k != "records"}
