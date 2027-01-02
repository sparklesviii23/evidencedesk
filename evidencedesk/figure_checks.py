"""Offline screening of embedded rasters. All coordinates refer to the unscaled PDF image."""

import hashlib
from collections import Counter

import cv2 as cv
import numpy as np
import pymupdf

MAX_PIXELS = 24_000_000
MAX_IMAGES = 50
MAX_SIDE = 1600
MAX_POINTS = 4500


def _texture(gray):
    """Favor continuous detail over white margins, type, plot axes and solid fills."""
    tone = cv.inRange(gray, 9, 247)
    detail = cv.absdiff(gray, cv.GaussianBlur(gray, (7, 7), 1.4))
    return ((cv.blur(tone, (25, 25)) > 145) & (cv.blur(detail, (25, 25)) > 2)).astype("uint8") * 255


def _verify(a, b, points, offset):
    """Confirm a proposed translation with independent local pixel and detail correlations."""
    valid = []
    occupied = set()
    for x, y in points:
        key = (int(x // 9), int(y // 9))
        if key in occupied:
            continue
        tx, ty = (x, y) + offset
        if min(x, y, tx, ty, a.shape[1] - x, a.shape[0] - y, b.shape[1] - tx, b.shape[0] - ty) < 21:
            continue
        left = cv.getRectSubPix(a, (33, 33), (x, y))
        right = cv.getRectSubPix(b, (41, 41), (tx, ty))
        # Reject plot grids and repeated labels even when antialiasing and
        # compression spread a solid color across adjacent gray levels.
        band = np.convolve(np.bincount(left.ravel(), minlength=256), np.ones(13), "valid")
        if left.std() < 7 or band.max() > left.size * 0.56:
            continue
        variability = left[:32, :32].reshape(4, 8, 4, 8).std(axis=(1, 3))
        if np.count_nonzero(variability > 5) < 11:
            continue
        # A few long edges or broad smooth bands should not suffice.
        if (
            min(
                np.mean(cv.absdiff(left[1:], left[:-1]) > 6),
                np.mean(cv.absdiff(left[:, 1:], left[:, :-1]) > 6),
            )
            < 0.20
        ):
            continue
        _, r, _, (i, j) = cv.minMaxLoc(cv.matchTemplate(right, left, cv.TM_CCOEFF_NORMED))
        if r < 0.88:
            continue

        def detail(gray):
            x = gray.astype("float32")
            return x - cv.GaussianBlur(x, (7, 7), 1.4)

        texture = cv.matchTemplate(detail(right[j : j + 33, i : i + 33]), detail(left), cv.TM_CCORR_NORMED)
        if texture[0, 0] < 0.67:
            continue
        # A patch that also matches a nearby offset is often one tile in a
        # hatch fill, a repeated character, or a regularly spaced grid.
        around = cv.getRectSubPix(a, (65, 65), (x, y))
        nearby = cv.matchTemplate(around, left, cv.TM_CCOEFF_NORMED)
        nearby[12:21, 12:21] = 0
        if nearby.max() > 0.49:
            continue
        valid.append((x, y, r))
        occupied.add(key)
        if len(valid) >= 80:
            break
    if len(valid) < 8:
        return
    xy = np.float32(valid)[:, :2].copy()
    if min(np.ptp(xy, axis=0)) < 18 or cv.contourArea(cv.convexHull(xy)) < 540:
        return
    if len(xy) < 10 and max(np.ptp(xy, axis=0)) > 360:
        return
    return xy, round(float(np.median(np.array(valid)[:, 2])), 4)


def _votes(a, b, src, dst, mirror):
    # Compare coordinates in the pasted image's frame. Discard nearby self matches.
    delta = dst - src
    if not mirror:
        swap = np.where(np.abs(delta[:, 0]) >= np.abs(delta[:, 1]), delta[:, 0], delta[:, 1]) < 0
        src[swap], dst[swap] = dst[swap].copy(), src[swap].copy()
        delta = dst - src
    actual = dst.copy()
    if mirror:
        actual[:, 0] = b.shape[1] - 1 - actual[:, 0]
    keep = np.linalg.norm(actual - src, axis=1) > 48
    src, delta = src[keep], delta[keep]
    bins = Counter(map(tuple, np.rint(delta / 4).astype(int).tolist()))
    tested = []
    for key, n in bins.most_common(24):
        if n < 5:
            break
        near = np.linalg.norm(delta - np.asarray(key) * 4, axis=1) <= 4
        offset = np.median(delta[near], axis=0)
        if any(np.linalg.norm(offset - prior) < 5 for prior in tested):
            continue
        tested.append(offset)
        candidate = _verify(a, b, src[near][:300], offset)
        if candidate is None:
            continue
        xy, r = candidate
        other = xy + offset
        if mirror:
            other[:, 0] = b.shape[1] - 1 - other[:, 0]
        if np.linalg.norm(np.median(xy, axis=0) - np.median(other, axis=0)) < 42:
            continue
        yield xy, other, r


def regions(gray):
    """Find spatially separated, repeated textured regions in one composite figure."""
    h, w = gray.shape
    scale = min(1.0, MAX_SIDE / max(w, h))
    if scale < 1:
        gray = cv.resize(gray, None, fx=scale, fy=scale, interpolation=cv.INTER_AREA)
    mask = _texture(gray)
    if cv.countNonZero(mask) < 1600:
        return
    detector = cv.SIFT_create(contrastThreshold=0.022)
    keys, values = detector.detectAndCompute(gray, mask)
    if len(keys) < 12:
        return
    indices = np.random.default_rng(42).choice(len(keys), min(MAX_POINTS, len(keys)), replace=False)
    xy = np.float32([keys[i].pt for i in indices])
    values = values[indices]
    # SIFT's orientation histogram reflected about its local x-axis. A descriptor
    # has four spatial rows, four columns and eight angular bins.
    flipped = values.reshape(-1, 4, 4, 8)[:, ::-1, :, [0, 7, 6, 5, 4, 3, 2, 1]]
    flipped = np.ascontiguousarray(flipped.reshape(-1, 128))
    cv.setRNGSeed(7)
    matcher = cv.FlannBasedMatcher({"algorithm": 1, "trees": 3}, {"checks": 32})
    matcher.add([values])
    matcher.train()

    def box(points):
        factor = [w / gray.shape[1], h / gray.shape[0]]
        return (
            np.rint(np.concatenate(((points.min(0) - 16) * factor, (points.max(0) + 16) * factor)))
            .astype(int)
            .tolist()
        )

    for mirror in (False, True):
        matches = matcher.knnMatch(flipped if mirror else values, k=5)
        pairs = [
            (m.queryIdx, m.trainIdx)
            for row in matches
            for m in row
            if m.distance < 222 and m.queryIdx < m.trainIdx
        ]
        if len(pairs) < 6:
            continue
        i, j = np.array(pairs).T
        src, dst = xy[i], xy[j]
        b = gray
        if mirror:
            b = cv.flip(gray, 1)
            dst[:, 0] = gray.shape[1] - 1 - dst[:, 0]
            # Always verify from the left-hand copy for horizontal reflections.
            swap = src[:, 0] > xy[j, 0]
            src[swap] = xy[j[swap]]
            dst[swap] = xy[i[swap]]
            dst[swap, 0] = gray.shape[1] - 1 - dst[swap, 0]
        for left, right, r in _votes(gray, b, src, dst, mirror):
            boxes = [box(left), box(right)]
            # Interleaved repeated elements (for example grid lines) do not
            # establish two distinct regions.
            if all(abs(boxes[0][j] - boxes[1][j]) < 0.75 * (boxes[0][j + 2] - boxes[0][j]) for j in (0, 1)):
                continue
            yield {
                "transform": "mirror-x" if mirror else "translation",
                "boxes": boxes,
                "patches": len(left),
                "median_correlation": r,
            }


def scan(data, *, channels=False, collect=None):
    """Skip shared page furniture and bound decoded size. Never follow embedded links."""
    stats = Counter()
    hits = []
    hashes = []
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        if doc.needs_pass:
            raise ValueError("encrypted PDF")
        stats["pages"] = len(doc)
        pages = {}
        for page in doc:
            for xref, smask, w, h, *_ in page.get_images():
                if xref not in pages:
                    pages[xref] = (set(), w, h, smask)
                pages[xref][0].add(page.number + 1)
        for xref, (numbers, w, h, smask) in pages.items():
            stats["objects"] += 1
            if len(numbers) >= 3 and len(numbers) >= len(doc) * 0.75:
                stats["shared_background"] += 1
                continue
            if min(w, h) < 80:
                stats["small"] += 1
                continue
            limit = 800 if channels or collect is not None else MAX_IMAGES
            if not xref or w * h > MAX_PIXELS or stats["attempted"] >= limit:
                stats["skipped"] += 1
                continue
            stats["attempted"] += 1
            try:
                pix = pymupdf.Pixmap(doc, xref)
                if not pix.colorspace or pix.width != w or pix.height != h:
                    stats["skipped"] += 1
                    continue
                gray = pymupdf.Pixmap(pymupdf.csGRAY, pix) if pix.colorspace.n != 1 else pix
                frame = np.frombuffer(gray.samples, dtype=np.uint8).reshape(h, w, gray.n)[:, :, 0].copy()
                loc = {"page": min(numbers), "xref": xref, "size": [w, h]}
                if smask or pix.alpha:
                    stats["masked"] += 1
                if len(numbers) > 1:
                    stats["shared_objects"] += 1
                digest = None
                if frame.std() > 5 and not smask and not pix.alpha:
                    digest = hashlib.sha256(f"{w} {h} {pix.n} ".encode() + pix.samples).hexdigest()
                    hashes.append((digest, loc))
                if collect is not None:
                    if digest:
                        collect(frame, digest, loc)
                    else:
                        stats["masked_or_flat"] += 1
                    stats["scanned"] += 1
                    continue
                for match in regions(frame):
                    hits.append(dict(rule="region-repeat", **loc, **match))
                if channels and pix.colorspace.n == 3 and not pix.alpha:
                    rgb = np.frombuffer(pix.samples, dtype=np.uint8).reshape(h, w, 3)
                    hits.extend({**loc, **m} for m in channel_regions(rgb))
                    stats["rgb_checked"] += 1
                stats["scanned"] += 1
            except (ValueError, RuntimeError, cv.error, OverflowError):
                stats["errors"] += 1
    return dict(stats), hits, hashes


def channel_regions(rgb):
    """Match local features in individual color channels, then check native-resolution patches."""
    h, w, _ = rgb.shape
    scale = min(1.0, 2600 / max(h, w))
    small = cv.resize(rgb, None, fx=scale, fy=scale, interpolation=cv.INTER_AREA) if scale < 1 else rgb
    dark = cv.inRange(small, (0, 0, 0), (35, 35, 35))
    if cv.countNonZero(dark) < 0.025 * dark.size:
        return
    mean = cv.cvtColor(small, cv.COLOR_RGB2GRAY)
    for k, color in enumerate(("red", "green", "blue")):
        channel = small[:, :, k].copy()
        mask = cv.inRange(cv.subtract(channel, mean), 16, 255)
        if cv.countNonZero(mask) < max(500, 0.002 * mask.size):
            continue
        keys, desc = cv.SIFT_create(contrastThreshold=0.015).detectAndCompute(channel, mask)
        if len(keys) < 30:
            continue
        ix = np.random.default_rng(42).choice(len(keys), min(len(keys), 9000), replace=False)
        xy = np.array([keys[i].pt for i in ix])
        desc = desc[ix]
        cv.setRNGSeed(7)
        pairs = cv.FlannBasedMatcher({"algorithm": 1, "trees": 3}, {"checks": 36}).knnMatch(desc, desc, k=3)
        idx = [
            (m.queryIdx, m.trainIdx)
            for row in pairs
            for m in row
            if m.queryIdx < m.trainIdx and m.distance < 245
        ]
        if len(idx) < 12:
            continue
        a, b = np.array(idx).T
        reverse = np.where(
            abs(xy[b, 1] - xy[a, 1]) > abs(xy[b, 0] - xy[a, 0]), xy[b, 1] < xy[a, 1], xy[b, 0] < xy[a, 0]
        )
        a[reverse], b[reverse] = b[reverse].copy(), a[reverse].copy()
        delta = xy[b] - xy[a]
        keep = np.linalg.norm(delta, axis=1) > 60
        delta = delta[keep]
        start = xy[a[keep]]
        votes = Counter(map(tuple, np.rint(delta / 3).astype(int).tolist()))
        seen = []
        native = rgb[:, :, k].copy()
        factor = np.array([w / small.shape[1], h / small.shape[0]])
        for key, n in votes.most_common(10):
            if n < 12:
                break
            ok = np.linalg.norm(delta - np.array(key) * 3, axis=1) <= 2.5
            shift = np.median(delta[ok], axis=0) * factor
            if any(np.linalg.norm(prior - shift) < 8 for prior in seen):
                continue
            seen.append(shift)
            matches = []
            grid = set()
            for center in start[ok][:500] * factor:
                other = center + shift
                if np.any(np.minimum(center, other) < 27) or np.any(
                    np.maximum(center, other) > [w - 27, h - 27]
                ):
                    continue
                cell = tuple(np.floor(center / 14))
                if cell in grid:
                    continue
                template = cv.getRectSubPix(native, (41, 41), tuple(center))
                if template.std() < 8 or np.mean(template == 0) > 0.55:
                    continue
                search = cv.getRectSubPix(native, (51, 51), tuple(other))
                r = cv.matchTemplate(search, template, cv.TM_CCOEFF_NORMED)
                score = float(r.max())
                if score < 0.84:
                    continue
                nearby = cv.matchTemplate(
                    cv.getRectSubPix(native, (73, 73), tuple(center)), template, cv.TM_CCOEFF_NORMED
                )
                nearby[10:23, 10:23] = 0
                if nearby.max() > 0.72:
                    continue
                grid.add(cell)
                matches.append((*center, score))
            if len(matches) < 10:
                continue
            points = np.array(matches)
            area = points[:, :2]
            # Small repeated channel labels can be printed over every panel.
            if min(np.ptp(area, axis=0)) < max(45, min(h, w) * 0.04):
                continue
            if np.all(np.abs(shift) < np.ptp(area, axis=0) * 0.8):
                continue

            def box(x):
                return np.rint(np.r_[x.min(0) - 20, x.max(0) + 20]).astype(int).tolist()

            yield {
                "rule": "channel-repeat",
                "channel": color,
                "patches": len(matches),
                "median_correlation": round(float(np.median(points[:, 2])), 4),
                "shift": np.round(shift, 2).tolist(),
                "boxes": [box(area), box(area + shift)],
            }
