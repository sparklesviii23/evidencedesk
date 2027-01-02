"""Incremental, private inverted index of figure landmarks and numerical observations."""

import json
import sqlite3
from collections import Counter
from pathlib import Path

import cv2 as cv
import numpy as np

from . import compiler, reuse_images

SCHEMA = """
CREATE TABLE papers(id TEXT PRIMARY KEY, digest TEXT, data TEXT);
CREATE TABLE frames(id INTEGER PRIMARY KEY,paper TEXT, file TEXT, pixel TEXT, context TEXT, raster BLOB);
CREATE INDEX frame_lookup ON frames(pixel);
CREATE TABLE postings(word INTEGER, frame INTEGER,PRIMARY KEY(word,frame)) WITHOUT ROWID;
CREATE TABLE measurements(word TEXT,paper TEXT,ref TEXT,PRIMARY KEY(word,paper)) WITHOUT ROWID;
CREATE TABLE links(id INTEGER PRIMARY KEY, src TEXT,dst TEXT, evidence TEXT);
CREATE INDEX outgoing ON links(src);
CREATE INDEX incoming ON links(dst);
PRAGMA user_version=1;
"""


def connect(path):
    path = Path(path)
    fresh = not path.exists()
    if fresh:
        with compiler._create(path):
            pass
    db = sqlite3.connect(path)
    db.execute("PRAGMA trusted_schema=OFF")
    if fresh:
        db.executescript(SCHEMA)
    if (
        db.execute("PRAGMA user_version").fetchone()[0] != 1
        or not db.execute("SELECT 1 FROM sqlite_schema WHERE name='postings' AND type='table'").fetchone()
    ):
        db.close()
        raise ValueError("unexpected triage index")
    return db


def _texture_pairs(left, right, same=False):
    """Vote on translations, requiring separated matches in both signal and fine structure."""

    def features(gray):
        mask = cv.inRange(gray, 7, 246)
        if cv.countNonZero(mask) < 700:
            return [], None
        return cv.SIFT_create(nfeatures=1100, contrastThreshold=0.016).detectAndCompute(gray, mask)

    ka, a = features(left)
    kb, b = (ka, a) if same else features(right)
    if min(len(ka), len(kb)) < 10:
        return None
    cv.setRNGSeed(71)
    nn = cv.FlannBasedMatcher({"algorithm": 1, "trees": 3}, {"checks": 24}).knnMatch(a, b, k=3)
    pairs = [
        (ka[m.queryIdx].pt, kb[m.trainIdx].pt)
        for row in nn
        for m in row
        if m.distance < 180 and (not same or m.queryIdx < m.trainIdx)
    ]
    if len(pairs) < 6:
        return None
    x, y = np.float32(pairs).transpose(1, 0, 2).copy()
    delta = y - x
    if same:
        reverse = np.where(abs(delta[:, 0]) >= abs(delta[:, 1]), delta[:, 0], delta[:, 1]) < 0
        x[reverse], y[reverse] = y[reverse].copy(), x[reverse].copy()
        delta = y - x
    votes = Counter(map(tuple, np.rint(delta / 3).astype(int).tolist()))
    for cell, n in votes.most_common(12):
        if n < 5:
            break
        if same and np.linalg.norm(cell) < 15:
            continue
        matched = np.linalg.norm(delta - np.array(cell) * 3, axis=1) < 3
        shift = np.median(delta[matched], axis=0)
        verified = {}
        for u, v in x[matched][:160]:
            tx, ty = np.array([u, v]) + shift
            if (
                min(
                    u,
                    v,
                    tx,
                    ty,
                    left.shape[0] - v,
                    left.shape[1] - u,
                    right.shape[0] - ty,
                    right.shape[1] - tx,
                )
                < 15
            ):
                continue
            zone = (int(u // 12), int(v // 12))
            if zone in verified:
                continue
            first = cv.getRectSubPix(left, (23, 23), (u, v))
            if first.std() < 10 or np.mean((first < 5) | (first > 250)) > 0.42:
                continue
            if np.mean(cv.absdiff(first, cv.GaussianBlur(first, (5, 5), 1.0)) > 3) < 0.18:
                continue
            search = cv.getRectSubPix(right, (27, 27), (tx, ty))
            _, r, _, (i, j) = cv.minMaxLoc(cv.matchTemplate(search, first, cv.TM_CCOEFF_NORMED))
            if r < 0.93:
                continue
            second = search[j : j + 23, i : i + 23]
            if reuse_images._corr(reuse_images._detail(first), reuse_images._detail(second)) < 0.75:
                continue
            verified[zone] = (float(u), float(v), r)
        if len(verified) < 6:
            continue
        pts = np.float32(list(verified.values()))
        extent = np.ptp(pts[:, :2], axis=0)
        if min(extent) < 14 or max(extent) < 44:
            continue
        if same and np.all(abs(shift) < 0.85 * extent):
            continue

        def box(coords, frame):
            rect = np.r_[coords.min(0) - 11, coords.max(0) + 11] / np.tile(frame.shape[::-1], 2)
            return np.round(np.clip(rect, 0, 1), 6).tolist()

        return {
            "patches": len(verified),
            "median_correlation": round(float(np.median(pts[:, 2])), 4),
            "normalized_boxes": [box(pts[:, :2], left), box(pts[:, :2] + shift, right)],
        }
    return None


def features(gray, pixel, file, ctx):
    small = reuse_images._reduce(gray)
    _, desc = reuse_images._features(small)
    words = []
    if desc is not None:
        # Two independent descriptor prefixes. The high bit of the namespace is a band id.
        for band in range(2):
            values = desc[:, 4 * band : 4 * band + 4].copy().view("<u4")
            words.extend(int(v) + (band << 32) for v in np.unique(values))
    buf = cv.imencode(".png", small, [cv.IMWRITE_PNG_COMPRESSION, 1])[1].tobytes()
    return file, pixel, ctx, buf, words


def _link(db, a, b, rule, **details):
    db.execute(
        "INSERT INTO links(src,dst,evidence) VALUES(?,?,?)",
        (a, b, compiler.compact({"rule": rule, **details})),
    )


def insert_frame(db, key, feature, stats):
    file, pixel, ctx, buf, words = feature
    matches = {i for (i,) in db.execute("SELECT id FROM frames WHERE pixel=? LIMIT 16", (pixel,))}
    votes = Counter()
    for start in range(0, len(words), 400):
        keys = words[start : start + 400]
        marks = ",".join("?" for _ in keys)
        # Exclude very common landmarks and cap candidate verification work.
        sql = f"""WITH rare AS (SELECT word FROM postings WHERE word IN ({marks})
        GROUP BY word HAVING count(*)<=12) SELECT frame,count(*) FROM rare JOIN postings USING(word) GROUP BY frame"""
        votes.update(dict(db.execute(sql, keys)))
    matches.update(i for i, n in votes.most_common(12) if n >= 5)
    frame = None
    for i in sorted(matches):
        peer, name, other, raw, blob = db.execute(
            "SELECT paper,file,pixel,context,raster FROM frames WHERE id=?", (i,)
        ).fetchone()
        prior = json.loads(raw)
        if other == pixel:
            evidence = {"identical_pixels": True}
        else:
            stats["landmark_comparisons"] += 1
            if frame is None:
                frame = cv.imdecode(np.frombuffer(buf, np.uint8), 0)
            ref = cv.imdecode(np.frombuffer(blob, np.uint8), 0)
            evidence = reuse_images._partial(frame, ref) or _texture_pairs(frame, ref)
            if not evidence:
                continue
        discounted = any(t["diagram"] or t["shared"] for t in (prior, ctx))
        if other != pixel and not (prior["assay"] or ctx["assay"]):
            discounted = True
        if key == peer and (prior["merge"] or ctx["merge"]):
            discounted = True
        _link(
            db,
            key,
            peer,
            "figure-link",
            files=[file, name],
            points=1 if discounted else 3,
            reason="possible-shared-source" if discounted else "matching-figures",
            **evidence,
        )
    ident = db.execute(
        "INSERT INTO frames(paper,file,pixel,context,raster) VALUES(?,?,?,?,?)",
        (key, file, pixel, compiler.compact(ctx), buf),
    ).lastrowid
    db.executemany("INSERT INTO postings VALUES(?,?)", ((word, ident) for word in words))
    stats["indexed_images"] += 1
    stats["postings"] += len(words)


def insert_values(db, key, values, stats):
    """Join high-information mean/spread pairs even across reordered or split tables."""
    peers = {}
    for word, ref in sorted(values.items()):
        others = db.execute("SELECT paper,ref FROM measurements WHERE word=? LIMIT 10", (word,)).fetchall()
        if len(others) < 10:
            for peer, loc in others:
                peers.setdefault(peer, []).append([ref, loc])
        db.execute("INSERT INTO measurements VALUES(?,?,?)", (word, key, ref))
    for peer, refs in peers.items():
        if len(refs) >= 4:
            _link(
                db,
                key,
                peer,
                "shared-summaries",
                points=3,
                matched=len(refs),
                refs=refs[:12],
                reason="shared-summary-statistics",
            )
    stats["distinct_summary_pairs"] += len(values)


def links(db, key):
    for src, dst, s in db.execute(
        "SELECT src,dst,evidence FROM links WHERE src=? OR dst=? ORDER BY id", (key, key)
    ):
        record = json.loads(s)
        if key != src:
            for name in ("files", "normalized_boxes"):
                if name in record:
                    record[name].reverse()
            if "refs" in record:
                record["refs"] = [pair[::-1] for pair in record["refs"]]
        yield {**record, "peer": dst if key == src else src}
