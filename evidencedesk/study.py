"""Audit one study's local bundle, preserving file identities, measurements and pixel coordinates."""

import re
from collections import Counter, defaultdict
from pathlib import Path
from zipfile import BadZipFile

from lxml import etree

from . import compiler, data_checks, figure_checks, paper_checks

TABLES = {".csv", ".tsv", ".xlsx"}
PICTURES = {".jpg", ".jpeg", ".png", ".webp"}
SUPPORTED = TABLES | PICTURES | {".pdf", ".xml", ".nxml", ".txt", ".edc"}
DISCLOSURE = re.compile(
    r"\b(?:simulat(?:e[ds]?|ion[s]?)|synthetic data|random seed|random number generator|pseudo-?random)\b",
    re.IGNORECASE,
)


def _disclosures(text, source):
    match = DISCLOSURE.search(text)
    if match:
        return {"source": source, "mention": match[0], "offset": match.start()}


def _image(raw):
    import numpy as np
    import pymupdf

    if raw[:4] == b"RIFF":
        from .reuse_images import webp_rgb

        return _matches(webp_rgb(raw))
    # Inspect the advertised size before decoding a local raster.
    with pymupdf.open(stream=raw, filetype="png" if raw.startswith(b"\x89PNG") else "jpeg") as doc:
        obj = doc[0].get_image_info()[0]
        if obj["width"] * obj["height"] > figure_checks.MAX_PIXELS:
            raise ValueError("image exceeds size limit")
    p = pymupdf.Pixmap(raw)
    if p.colorspace.n != 3:
        p = pymupdf.Pixmap(pymupdf.csRGB, p)
    rgb = np.frombuffer(p.samples, dtype=np.uint8).reshape(p.height, p.width, p.n)[:, :, :3].copy()
    return _matches(rgb)


def _matches(rgb):
    gray = figure_checks.cv.cvtColor(rgb, figure_checks.cv.COLOR_RGB2GRAY)
    return [{"rule": "region-repeat", **m} for m in figure_checks.regions(gray)] + list(
        figure_checks.channel_regions(rgb)
    )


def audit(folder, *, seeds=None, factor=None, places=6):
    from tempfile import TemporaryDirectory

    import pymupdf

    folder = Path(folder)
    if not 0 <= places <= 12 or (
        factor is not None
        and (not re.fullmatch(r"[0-9]{1,9}(?:\.[0-9]{1,15})?", factor) or float(factor) <= 0)
    ):
        raise ValueError("use a positive decimal factor and 0–12 decimal places")
    seeds = sorted(set(seeds if seeds is not None else data_checks.SEEDS))
    if len(seeds) > 128 or not seeds or not all(0 <= s < 2**32 for s in seeds):
        raise ValueError("supply 1–128 distinct unsigned 32-bit simulation seeds")
    if not folder.exists() or folder.is_symlink():
        raise ValueError("provide a local study directory or file")
    files = sorted(folder.iterdir()) if folder.is_dir() else [folder]
    if len(files) > 512:
        raise ValueError("use one study folder of at most 512 entries")
    coverage = Counter()
    records = {}
    series = []
    images = []
    statements = []
    disclosures = []
    hashes = {}
    duplicates = defaultdict(list)
    for path in files:
        name = path.name
        suffix = path.suffix.lower()
        info = records[name] = {}
        if path.is_symlink() or not path.is_file() or suffix not in SUPPORTED:
            info["state"] = "unsupported"
            continue
        if path.stat().st_size > 256 * 1024**2:
            info["state"] = "size-limit"
            continue
        try:
            if suffix == ".edc":
                doc = compiler.load(path)
                raw = doc.original()
                suffix = {"xml": ".xml", "pdf": ".pdf"}.get(doc.format, Path(path.stem).suffix.lower())
                if suffix not in SUPPORTED - {".edc"}:
                    info["state"] = "unsupported"
                    continue
            else:
                raw = path.read_bytes()
            digest = compiler.digest(raw)
            info["sha256"] = digest
            if digest in hashes:
                info.update(state="duplicate-file", same_as=hashes[digest])
                continue
            sub = Counter()
            if suffix in TABLES:
                runs = list(data_checks.extract(name, raw, sub))
                if coverage["numeric_cells"] + sub["numeric_cells"] > 500000:
                    raise ValueError("study exceeds numeric cell budget")
                series.extend(runs)
            elif suffix == ".pdf":
                stats, hits, digests = figure_checks.scan(raw, channels=True)
                sub.update(stats)
                with pymupdf.open(stream=raw, filetype="pdf") as pdf:
                    for page in pdf:
                        text = page.get_text()
                        d = _disclosures(text, page.number + 1)
                        if d:
                            disclosures.append({"file": name, **d})
                        if page.number == 0 and re.search(r"(?m)^\s*RETRACTED(?: ARTICLE)?\s*$", text):
                            statements.append({"file": name, "rule": "pdf-retracted-label", "page": 1})
                images.extend({"file": name, **m} for m in hits)
                for sha, loc in digests:
                    duplicates[sha].append({"file": name, **loc})
            elif suffix in PICTURES:
                images.extend({"file": name, **m} for m in _image(raw))
                sub["scanned"] += 1
            elif suffix == ".txt":
                text = raw.decode("utf-8")
                row = _disclosures(text, "text")
                if row:
                    disclosures.append({"file": name, **row})

                def check(rule, bad, *, sub=sub, name=name, **detail):
                    sub[rule] += 1
                    if bad:
                        statements.append({"file": name, "rule": rule, **detail})

                paper_checks._in_text(text, "text", check)
            else:
                with TemporaryDirectory(prefix="study-xml-") as tmp:
                    src = Path(tmp) / "source.xml.edc"
                    doc = compiler.compile_bytes(raw, "source.xml", src)
                    if doc.format != "xml":
                        raise ValueError("expected XML")
                    for n in doc.nodes("paragraph"):
                        row = _disclosures(n.plain, n.ref)
                        if row:
                            disclosures.append({"file": name, **row})
                    report = paper_checks.audit_path(src, limit=100)
                    sub.update(report["coverage"])
                    sub["omitted_signals"] += report["remaining"]
                    statements.extend({"file": name, **m} for m in report["matches"])
            hashes[digest] = name
            info.update(state="scanned", coverage=dict(sub))
            coverage.update(sub)
        except (
            ValueError,
            RuntimeError,
            KeyError,
            IndexError,
            OverflowError,
            UnicodeError,
            OSError,
            BadZipFile,
            etree.XMLSyntaxError,
            figure_checks.cv.error,
            data_checks.csv.Error,
        ) as exc:
            info.update(state="unreadable", reason=type(exc).__name__)
    for digest, locations in duplicates.items():
        w, h = locations[0]["size"]
        unique = {(p["file"], p["page"]): p for p in locations}
        if 2 <= len(unique) < 8 and min(w, h) >= 150 and max(w, h) <= 5 * min(w, h):
            images.append(
                {"rule": "identical-raster", "sha256_pixels": digest, "locations": list(unique.values())}
            )
    numeric = data_checks.compare(series, coverage, seeds=seeds, factor=factor, places=places)
    return {
        "files": records,
        "coverage": dict(coverage),
        "seeds": seeds,
        "data": numeric,
        "images": images,
        "statements": statements,
        "simulation_mentions": disclosures,
        "total_tokens": 0,
        "model_calls": 0,
        "interpretation": "Review leads only. Shared controls, processing, rounding, graphics and disclosed simulations may explain matches. Unmatched or missing data are not authenticated.",
    }


def run(args):
    result = audit(args.source, seeds=args.seed, factor=args.factor, places=args.decimals)
    if not args.out:
        return result
    with compiler._create(args.out) as f:
        f.write(compiler.compact(result).encode())
    return {
        "file_states": dict(Counter(v["state"] for v in result["files"].values())),
        "signals": dict(
            Counter(m["rule"] for group in ("data", "images", "statements") for m in result[group])
        ),
        "coverage": result["coverage"],
        "model_calls": 0,
        "total_tokens": 0,
    }
