"""Look for explanations of repeated signals before referring an image for review."""

import os
import re
from pathlib import Path

import cv2 as cv
import numpy as np
import pymupdf

from . import reuse_images

_MERGE = re.compile(
    r"\b(?:merg(?:e|ed)|overlay\w*|superimpos\w*|composite|co[- ]?locali[sz]\w*|fused)\b", re.IGNORECASE
)
_GRAPH = re.compile(
    r"\b(?:schematic\w*|flow[ -]?chart|illustration|network diagram|cartoon|reaction scheme|proposed mechanism|sequence alignment|heat ?map|forest plot|simulated curves?)\b",
    re.IGNORECASE,
)
_SHARED = re.compile(
    r"\b(?:(?:reused|same|shared|common|identical) (?:\w+ ){0,3}(?:control|field|sample|image|blot|gel|section)\w*|time[ -]?lapse|serial sections?)\b",
    re.IGNORECASE,
)
_ASSAY = re.compile(
    r"\b(?:stain\w*|cell\w*|microscop\w*|tissue\w*|tumou?r\w*|micrograph\w*|immuno\w*|histolog\w*|blot\w*|gel\w*|western|colon(?:y|ies)|migration|invasion|TEM|SEM|assay\w*|fluorescen\w*|H&E)\b",
    re.IGNORECASE,
)
_GROUP = re.compile(
    r"\b(?:controls?|ctrl|sham|mock|vehicle|untreated|treated|placebo|positive|negative|PBS|treatment|group\s*\w+|day\s*\d+|wild[- ]?type|WT|KO|mutant|saline|baseline)\b",
    re.IGNORECASE,
)
_BLOT = re.compile(r"\b(?:immunoblot\w*|western|blots?|gel electrophoresis|SDS-PAGE|RT-PCR)\b", re.IGNORECASE)


def context(caption):
    text = caption[:4096]
    return {
        "assay": bool(_ASSAY.search(text)),
        "merge": bool(_MERGE.search(text)),
        "diagram": bool(_GRAPH.search(text)),
        "shared": bool(_SHARED.search(text)),
        "blot": bool(_BLOT.search(text)),
        "groups": sorted({m[0].lower() for m in _GROUP.finditer(text)})[:12],
        "panels": sorted(set(re.findall(r"(?:\(|\bpanel )([A-Za-z])(?:\)|\b)", text)))[:26],
    }


def rgb(raw):
    if raw[:4] == b"RIFF":
        return reuse_images.webp_rgb(raw)
    # _asset already enforces image types, area and alpha bounds before this step.
    pix = pymupdf.Pixmap(raw)
    if pix.n != 3:
        pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
    return np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, 3)


def tessdata():
    for path in (
        os.getenv("TESSDATA_PREFIX"),
        "/usr/share/tesseract-ocr/5/tessdata",
        "/opt/homebrew/share/tessdata",
        "/usr/share/tessdata",
    ):
        if path and (Path(path) / "eng.traineddata").is_file():
            return path
    return None


def labels(gray, counts):
    """Read only a whitelist of layout/group words. Return no free OCR text."""
    data = tessdata()
    if not data:
        counts["ocr_unavailable"] += 1
        return []
    h, w = gray.shape
    scale = min(1.7, 1400 / max(h, w))
    small = cv.resize(gray, None, fx=scale, fy=scale, interpolation=cv.INTER_LINEAR)
    sh, sw = small.shape
    try:
        # Some MuPDF versions silently produce a blank OCR layer for grayscale pixmaps.
        pix = pymupdf.Pixmap(pymupdf.csRGB, sw, sh, cv.cvtColor(small, cv.COLOR_GRAY2RGB).tobytes(), False)
        pix.set_dpi(240, 240)
        with pymupdf.open(stream=pix.pdfocr_tobytes(tessdata=data), filetype="pdf") as doc:
            page = doc[0]
            result = []
            for x1, y1, x2, y2, word, *_ in page.get_text("words"):
                tag = word.lower().strip("()[]{}.,:;-")
                if (
                    _MERGE.fullmatch(tag)
                    or _GROUP.fullmatch(tag)
                    or tag in ("dapi", "gfp", "rfp", "fitc", "hoechst", "actin", "gapdh")
                ):
                    result.append(
                        (
                            tag,
                            round((x1 + x2) * w / 2 / page.rect.width),
                            round((y1 + y2) * h / 2 / page.rect.height),
                        )
                    )
        counts["ocr_images"] += 1
        counts["recognized_labels"] += len(result)
        return result[:128]
    except (RuntimeError, ValueError, TypeError, AttributeError, OSError):
        counts["ocr_errors"] += 1
        return []


def near(box, words):
    x, y, r, b = box
    return sorted(
        {
            tag
            for tag, u, v in words
            if (x <= u <= r and y - max(52, (b - y) * 0.45) <= v <= b + 16)
            or (y <= v <= b and x - max(42, (r - x) * 0.4) <= u <= r)
        }
    )[:12]


def aligned(image, hit):
    a, b = hit["boxes"]
    w, h = image.shape[1], image.shape[0]
    dx, dy = b[0] - a[0], b[1] - a[1]
    if hit.get("transform") == "mirror-x":
        other = cv.flip(image, 1)
        dx = w - b[2] - a[0]
    else:
        other = image
    x, y = max(a[0], 0, -dx), max(a[1], 0, -dy)
    r, t = min(a[2], w, w - dx), min(a[3], h, h - dy)
    if min(r - x, t - y) < 16:
        return None
    return image[y:t, x:r], other[y + dy : t + dy, x + dx : r + dx]


def measure(image, hit):
    pair = aligned(image, hit)
    if pair is None:
        return {}
    left, right = pair
    # Compare all three color components, including channels absent from one view.
    size = (min(left.shape[1], 320), min(left.shape[0], 320))
    a, b = (cv.resize(p, size, interpolation=cv.INTER_AREA) for p in (left, right))
    active = []
    corrs = []
    for i in range(3):
        x, y = a[:, :, i], b[:, :, i]
        active.append((float(x.std()), float(y.std())))
        corrs.append(round(reuse_images._corr(x, y), 4) if min(active[-1]) >= 4 else 0.0)
    mono = [cv.cvtColor(p, cv.COLOR_RGB2GRAY) for p in (a, b)]
    saturation = [float(np.mean(np.ptp(p, axis=2) > 28)) for p in (a, b)]
    texture = min(float(np.mean(cv.absdiff(g, cv.GaussianBlur(g, (5, 5), 1.2)) > 3)) for g in mono)
    # An additional color appearing in only one view is typical of composites.
    extra = any(max(x, y) > max(11, 2.4 * min(x, y)) and min(x, y) < 12 for x, y in active)
    component = max(corrs) > 0.68 and (
        extra
        or (max(saturation) > 0.045 and any(r < 0.38 and min(amps) >= 4 for r, amps in zip(corrs, active)))
    )
    return {
        "rgb_correlation": corrs,
        "component": component,
        "texture": round(texture, 4),
        "gray_correlation": round(reuse_images._corr(*mono), 4),
    }


def assess(image, hit, ctx, words):
    sides = [near(b, words) for b in hit["boxes"]]
    metrics = measure(image, hit)
    corr = metrics.get("gray_correlation", 0.0)
    groups = [{s for s in side if _GROUP.fullmatch(s)} for side in sides]
    distinct = bool(groups[0] and groups[1] and groups[0].isdisjoint(groups[1]))
    overlay = any(_MERGE.fullmatch(s) for side in sides for s in side)
    component = metrics.get("component", False)
    texture = metrics.get("texture", 0.0)
    quality = hit.get("median_correlation", 0.0)
    # Each hit remains in the audit even if discounted. Scores are ordinal.
    if ctx["shared"] and not distinct:
        weight, reason = 0, "possible-shared-source"
    elif ctx["diagram"] and not distinct:
        weight, reason = 0, "possible-illustration"
    elif (component or overlay or (ctx["merge"] and corr < 0.82)) and not distinct:
        weight, reason = 0, "possible-composite"
    elif not ctx["assay"] and not distinct:
        weight, reason = 1, "uncertain-layout"
    elif texture < 0.09 or corr < 0.58:
        weight, reason = 1, "limited-texture-or-alignment"
    elif quality >= 0.90 and hit["patches"] >= 10 and (corr >= 0.76 or distinct):
        weight, reason = 3, "matching-signal-across-panels"
    else:
        weight, reason = 2, "partial-support"
    return {
        **hit,
        **metrics,
        "labels": sides,
        "distinct_groups": distinct,
        "points": weight,
        "reason": reason,
    }
