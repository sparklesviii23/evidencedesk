"""Cross-document raster fingerprints. Verify candidates against actual local image detail."""

import json
from collections import Counter, defaultdict
from functools import lru_cache
from itertools import combinations

import cv2 as cv
import numpy as np
import pymupdf

from . import compiler, figure_checks
from .compiler import compact

SCHEMA = """
CREATE TABLE raster(id INTEGER PRIMARY KEY, paper TEXT, sha TEXT, loc TEXT,
                    pixel TEXT, thumb BLOB, words BLOB);
CREATE INDEX pixel_lookup ON raster(pixel);
"""


def _reduce(gray):
    h, w = gray.shape
    scale = min(1.0, 800 / max(h, w))
    if scale == 1:
        return gray
    return cv.resize(gray, None, fx=scale, fy=scale, interpolation=cv.INTER_AREA)


def _features(frame):
    # Exclude type, white page backgrounds and line drawings in the partial-copy search.
    mask = figure_checks._texture(frame)
    if cv.countNonZero(mask) < 0.025 * mask.size:
        return [], None
    return cv.ORB_create(nfeatures=400, fastThreshold=12).detectAndCompute(frame, mask)


def _store(db, paper, sha, coverage, gray, digest, loc):
    view = _reduce(gray)
    thumb = cv.resize(view, (96, 96), interpolation=cv.INTER_AREA)
    _, desc = _features(view)
    # One vote per visual word per raster. Keep the 32-bit keys for future lookups.
    words = b"" if desc is None else np.unique(desc[:, :4].copy().view("<u4")).tobytes()
    db.execute(
        "INSERT INTO raster VALUES(NULL,?,?,?,?,?,?)",
        (paper, sha, compact(loc), digest, thumb.tobytes(), words),
    )
    coverage["fingerprinted"] += 1
    if words:
        coverage["local_features"] += 1


def index(db, paper, sha, raw, coverage):
    def collect(gray, digest, loc):
        _store(db, paper, sha, coverage, gray, digest, loc)

    stats, _, _ = figure_checks.scan(raw, collect=collect)
    coverage.update(stats)


def webp_rgb(raw):
    """Bound the canvas before decoding a static WebP from a public archive."""
    if len(raw) < 30 or raw[:4] != b"RIFF" or raw[8:12] != b"WEBP":
        raise ValueError("invalid WebP")
    kind = raw[12:16]
    if kind == b"VP8 ":
        w, h = (int.from_bytes(raw[i : i + 2], "little") & 16383 for i in (26, 28))
    elif kind == b"VP8L":
        value = int.from_bytes(raw[21:25], "little")
        w, h = (value & 16383) + 1, ((value >> 14) & 16383) + 1
    elif kind == b"VP8X" and not raw[20] & 2:
        w, h = (int.from_bytes(raw[i : i + 3], "little") + 1 for i in (24, 27))
    else:
        raise ValueError("unsupported WebP")
    if w * h > figure_checks.MAX_PIXELS or min(w, h) < 1:
        raise ValueError("oversized or empty raster")
    data = cv.imdecode(np.frombuffer(raw, dtype=np.uint8), cv.IMREAD_UNCHANGED)
    if data is None or data.shape != (h, w, 3):
        raise ValueError("inconsistent or masked WebP")
    return cv.cvtColor(data, cv.COLOR_BGR2RGB)


def _asset(raw):
    # A linked asset is an image file, never an arbitrary path or request from XML.
    if raw[:4] == b"RIFF":
        rgb = webp_rgb(raw)
        h, w = rgb.shape[:2]
        return cv.cvtColor(rgb, cv.COLOR_RGB2GRAY), compiler.digest(f"{w} {h} 3 ".encode() + rgb.tobytes())
    if not raw.startswith((b"\xff\xd8", b"\x89PNG", b"GIF8")):
        raise ValueError("unsupported raster encoding")
    with pymupdf.open(stream=raw) as img:
        info = img[0].get_image_info()[0]
        if info["width"] * info["height"] > figure_checks.MAX_PIXELS:
            raise ValueError("oversized raster")
    pix = pymupdf.Pixmap(raw)
    if pix.alpha or not pix.colorspace:
        raise ValueError("masked raster")
    w, h = pix.width, pix.height
    digest = compiler.digest(f"{w} {h} {pix.n} ".encode() + pix.samples)
    if pix.colorspace.n != 1:
        pix = pymupdf.Pixmap(pymupdf.csGRAY, pix)
    return np.frombuffer(pix.samples, dtype=np.uint8).reshape(h, w), digest


def linked(db, folder, paper, doc, counts, paths, previous=None):
    if paper in {".", ".."} or not folder.is_dir() or folder.is_symlink():
        return
    seen = set()
    counts["figure_folders"] += 1
    for node in doc.nodes("image"):
        name = next((v for a, v in node.attrs.items() if a.endswith("}href") or a == "href"), "")
        if not name or name in seen:
            continue
        seen.add(name)
        path = folder / name
        if name != path.name or path.is_symlink() or not path.is_file() or path.stat().st_size > 32 * 1024**2:
            counts["missing_assets"] += 1
            continue
        raw = path.read_bytes()
        sha = compiler.digest(raw)
        counts["linked_assets"] += 1
        if previous is not None:
            row = previous.execute(
                "SELECT loc,pixel,thumb,words FROM raster WHERE sha=? LIMIT 1", (sha,)
            ).fetchone()
            if row:
                loc = {
                    "size": json.loads(row[0])["size"],
                    "file": name,
                    "ref": node.ref,
                    "xml_sha256": doc.sha256,
                }
                db.execute(
                    "INSERT INTO raster VALUES(NULL,?,?,?,?,?,?)", (paper, sha, compact(loc), *row[1:])
                )
                paths[sha] = path
                counts["fingerprinted"] += 1
                counts["indexed_assets"] += 1
                counts["reused_assets"] += 1
                if row[3]:
                    counts["local_features"] += 1
                continue
        try:
            frame, digest = _asset(raw)
            h, w = frame.shape
            if min(w, h) < 80 or frame.std() <= 5:
                counts["small_or_flat_assets"] += 1
                continue
            loc = {"size": [w, h], "file": name, "ref": node.ref, "xml_sha256": doc.sha256}
            _store(db, paper, sha, counts, frame, digest, loc)
            paths[sha] = path
            counts["indexed_assets"] += 1
        except (ValueError, RuntimeError, IndexError, cv.error, OverflowError):
            counts["asset_errors"] += 1


def _hash(gray):
    d = cv.dct(cv.resize(gray, (32, 32), interpolation=cv.INTER_AREA).astype(np.float32))[:8, :8]
    d[0, 0] = 0
    return int.from_bytes(np.packbits(d > np.median(d)).tobytes(), "little")


def _corr(a, b):
    if min(a.std(), b.std()) < 2:
        return 0.0
    return float(cv.matchTemplate(a, b, cv.TM_CCOEFF_NORMED)[0, 0])


def _detail(a):
    x = a.astype(np.float32)
    return x - cv.GaussianBlur(x, (7, 7), 1.2)


def _whole(a, b):
    # A perceptual hash only shortlists. Check both raw intensities and high frequencies.
    for flip in (False, True):
        v = cv.flip(b, 1) if flip else b
        score = _corr(a, v)
        if score < 0.985:
            continue
        detail = _corr(_detail(a), _detail(v))
        if detail >= 0.94:
            return {"mirror": flip, "correlation": round(score, 5), "detail_correlation": round(detail, 5)}


def _partial(a, b):
    ka, da = _features(a)
    kb, db = _features(b)
    if min(len(ka), len(kb)) < 12:
        return
    matches = cv.BFMatcher(cv.NORM_HAMMING).knnMatch(da, db, k=2)
    pairs = [
        (ka[m.queryIdx].pt, kb[m.trainIdx].pt) for m, n in matches if m.distance < min(52, 0.76 * n.distance)
    ]
    if len(pairs) < 12:
        return
    x, y = np.float32(pairs).transpose(1, 0, 2).copy()
    mat, inliers = cv.estimateAffinePartial2D(x, y, method=cv.RANSAC, ransacReprojThreshold=2.5)
    if mat is None or inliers.sum() < 12 or not 0.35 <= np.linalg.norm(mat[0, :2]) <= 3:
        return
    aligned = cv.warpAffine(b, mat, (a.shape[1], a.shape[0]), flags=cv.INTER_LINEAR | cv.WARP_INVERSE_MAP)
    # Reject border padding and spatially concentrated, repetitive matches.
    mask = cv.warpAffine(
        np.full_like(b, 255), mat, (a.shape[1], a.shape[0]), flags=cv.INTER_NEAREST | cv.WARP_INVERSE_MAP
    )
    cells = set()
    accepted = []
    for i in np.flatnonzero(inliers):
        u, v = np.rint(x[i]).astype(int)
        cell = (u // 20, v // 20)
        if cell in cells or min(u, v, a.shape[1] - u, a.shape[0] - v) < 20:
            continue
        sl = np.s_[v - 16 : v + 17, u - 16 : u + 17]
        if mask[sl].min() == 0:
            continue
        left, right = a[sl], aligned[sl]
        if left.std() < 9 or _corr(left, right) < 0.89 or _corr(_detail(left), _detail(right)) < 0.66:
            continue
        cells.add(cell)
        accepted.append(int(i))
    if len(accepted) < 10:
        return
    boxes = []
    for pts, frame in [(x[accepted], a), (y[accepted], b)]:
        if min(np.ptp(pts, axis=0)) < 45 or cv.contourArea(cv.convexHull(pts)) < 3000:
            return
        boxes.append(np.round(np.r_[pts.min(0), pts.max(0)] / np.tile(frame.shape[::-1], 2), 5).tolist())
    return {"patches": len(accepted), "normalized_boxes": boxes}


def _rare_pairs(words, counts):
    # Sort postings without retaining millions of Python dictionary entries.
    if not words:
        return
    keys = np.concatenate(list(words.values()))
    ids = np.repeat(list(words), [len(v) for v in words.values()])
    order = np.argsort(keys)
    keys, ids = keys[order], ids[order]
    breaks = np.r_[0, np.flatnonzero(np.diff(keys)) + 1, len(keys)]
    sizes = np.diff(breaks)
    counts["common_word_buckets"] = int((sizes > 12).sum())
    votes = Counter()
    for pos in np.flatnonzero((sizes >= 2) & (sizes <= 12)):
        bucket = sorted(ids[breaks[pos] : breaks[pos + 1]].tolist())
        votes.update(combinations(bucket, 2))
    yield from sorted(pair for pair, n in votes.items() if n >= 5)


def _placement(paths, rec):
    """Look up printed extent, since a high-resolution logo can be physically tiny."""
    if "file" in rec:
        return
    doc = compiler.load(paths[rec["sha256"]])
    if doc.sha256 != rec["sha256"]:
        raise ValueError("PDF changed during comparison")
    try:
        with pymupdf.open(stream=doc.original(), filetype="pdf") as handle:
            page = handle[rec["page"] - 1]
            rects = [
                page.get_image_bbox(item) for item in page.get_images(full=True) if item[0] == rec["xref"]
            ]
            if not rects or any(r.is_infinite or r.is_empty for r in rects):
                return
            r = max(rects, key=lambda box: box.get_area())
            area = r.get_area() / page.rect.get_area()
            return {
                "page_fraction": round(area, 6),
                "top": round(r.y0 / page.rect.height, 5),
                "bottom": round(r.y1 / page.rect.height, 5),
            }
    except (ValueError, RuntimeError, ZeroDivisionError):
        return


def _bands(key):
    # Six disjoint bands. Five differing bits leave at least one band unchanged.
    for offset in (0, 11, 22, 33, 44, 54):
        yield offset, (key >> offset) & (2047 if offset < 44 else 1023)


def match(db, paths, emit, counts):
    def add(rule, detail, sources):
        if len(sources) >= 8:
            detail["layout_hint"] = "common-across-papers"
        elif all("page" in r for r in sources):
            sources = [dict(r, placement=_placement(paths, r)) for r in sources]
            if all(r["placement"] for r in sources):
                if all(r["placement"]["page_fraction"] < 0.015 for r in sources):
                    detail["layout_hint"] = "small-page-element"
                elif all(r["page"] == 1 and r["placement"]["bottom"] < 0.14 for r in sources):
                    detail["layout_hint"] = "first-page-header"
        if "layout_hint" in detail:
            counts["layout_groups"] += 1
        emit(rule, detail, sources)

    records = {}
    exact = defaultdict(list)
    words = {}
    hashes = {}
    buckets = defaultdict(list)
    thumbs = {}
    for i, p, sha, loc, digest, thumb, features in db.execute("SELECT * FROM raster ORDER BY id"):
        info = json.loads(loc)
        records[i] = dict(paper=p, sha256=sha, **info)
        exact[digest].append(i)
        if len(exact[digest]) > 1:
            continue
        if features:
            words[i] = np.frombuffer(features, dtype="<u4")
        a = thumbs[i] = np.frombuffer(thumb, dtype=np.uint8).reshape(96, 96)
        hashes[i] = _hash(a)
        for band in _bands(hashes[i]):
            buckets[band].append(i)
    for digest, ids in exact.items():
        by_paper = {records[i]["paper"]: records[i] for i in ids}
        if len(by_paper) > 1:
            add("exact-image", {"pixel_sha256": digest, "occurrences": len(ids)}, list(by_paper.values()))

    def groups(a, b):
        # Pixel-identical copies already form one group. Compare representatives of distinct papers.
        return records[a]["paper"] != records[b]["paper"]

    done = set()
    for i, a in thumbs.items():
        for key in (hashes[i], _hash(cv.flip(a, 1))):
            possibles = set()
            for band in _bands(key):
                candidates = buckets.get(band, ())
                if len(candidates) <= 160:
                    possibles.update(candidates)
                else:
                    counts["busy_hash_probes"] += 1
            for other in sorted(possibles):
                if (
                    other >= i
                    or (other, i) in done
                    or not groups(i, other)
                    or (hashes[other] ^ key).bit_count() > 9
                ):
                    continue
                w, h = records[i]["size"]
                u, v = records[other]["size"]
                if abs((w * v) / (h * u) - 1) > 0.05:
                    continue
                counts["whole_comparisons"] += 1
                hit = _whole(thumbs[other], a)
                if hit:
                    add("similar-image", hit, [records[other], records[i]])
                    done.add((other, i))

    @lru_cache(maxsize=32)
    def frame(i):
        rec = records[i]
        if "file" in rec:
            raw = paths[rec["sha256"]].read_bytes()
            if compiler.digest(raw) != rec["sha256"]:
                raise ValueError("linked image changed during comparison")
            return _reduce(_asset(raw)[0])
        doc = compiler.load(paths[rec["sha256"]])
        if doc.sha256 != rec["sha256"]:
            raise ValueError("PDF changed during comparison")
        with pymupdf.open(stream=doc.original(), filetype="pdf") as handle:
            pix = pymupdf.Pixmap(handle, rec["xref"])
            if pix.colorspace.n != 1:
                pix = pymupdf.Pixmap(pymupdf.csGRAY, pix)
            return _reduce(np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width))

    for pair in _rare_pairs(words, counts):
        a, b = pair
        if not groups(a, b) or pair in done:
            continue
        counts["partial_comparisons"] += 1
        hit = _partial(frame(a), frame(b))
        if hit:
            boxes = hit.pop("normalized_boxes")
            add(
                "overlapping-image",
                hit,
                [dict(records[a], normalized_box=boxes[0]), dict(records[b], normalized_box=boxes[1])],
            )
    frame.cache_clear()
