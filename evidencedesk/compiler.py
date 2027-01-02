"""Lossless source storage and typed views for trusted local programs.

An .edc contains the entire acquired byte stream plus a versioned, independently
checksummed interpretation. Never execute embedded content. All matches are candidates.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import zlib

from lxml import etree

MAGIC = b"EDC\x01"
HEADER = struct.Struct(">4sQQ32s32s")  # version, original length, view length on disk, two SHA-256 digests
KINDS = {
    "article-title": "title", "title": "heading", "p": "paragraph", "sec": "section",
    "abstract": "abstract", "table-wrap": "table", "table": "grid", "tr": "row", "th": "header", "td": "cell",
    "fn": "footnote", "table-wrap-foot": "table_notes", "fig": "figure", "caption": "caption",
    "inline-formula": "equation", "disp-formula": "equation", "xref": "link", "ref": "reference",
    "article-id": "identifier", "pub-id": "identifier", "supplementary-material": "supplement",
    "graphic": "image", "page": "page", "contrib": "contributor", "media": "media",
}
# Keep exact spans and lexical cues. A number is never silently converted into a study result.
QUANTITY = re.compile(
    r"(?<![\w.])(?P<op><=|>=|[≈≤≥<>]=?|=)?[ \t]*"
    r"(?P<value>[+−-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][+−-]?\d+)?)"
    r"(?:[ \t]*(?P<unit>%|(?:mmHg|mg|kg|µg|μg|mL|mm|cm|km|hours?|days?|weeks?|months?|years?|"
    r"participants?|respondents?|patients?|individuals?|students?|subjects?)\b))?")
CUES = {
    "randomization": re.compile(r"\brandomi[sz](?:ed|ation)\b", re.I),
    "allocation": re.compile(r"\b(?:assigned|allocated|enrolled|recruited)\b", re.I),
    "completion": re.compile(r"\b(?:completed|withdrew|lost to follow.up)\b", re.I),
    "negation": re.compile(r"\b(?:not|no|never|neither|without)\b", re.I),
    "uncertainty": re.compile(r"\b(?:confidence interval|CI|uncertain|may|might)\b", re.I),
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def compact(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def _xml(el):
    # Keep expanded tag names, attributes, child order, text and *tails*. Skipping
    # a tail silently drops e.g. the word immediately after an inline citation.
    if not isinstance(el.tag, str):
        if isinstance(el, etree._Entity):
            raise ValueError("unresolved XML entity")
        return ["#annotation", {}, "", el.tail or "", []]
    return [el.tag, dict(el.attrib), el.text or "", el.tail or "", [_xml(c) for c in el]]


def _ocr(page):
    """Recognize pages with no text, including forms made of vector paths."""
    import pymupdf
    if not shutil.which("tesseract"):
        return ""
    scale = min(180 / 72, 3200 / max(1, page.rect.width, page.rect.height))
    try:
        pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), colorspace=pymupdf.csGRAY)
        result = subprocess.run(["tesseract", "stdin", "stdout", "-l", "eng"],
                                input=pix.tobytes("png"), capture_output=True, timeout=60)
        return result.stdout.decode("utf-8", "replace").strip() if not result.returncode else ""
    except (RuntimeError, ValueError, OSError, subprocess.TimeoutExpired):
        return ""


def _pdf(data, warnings):
    import pymupdf
    pages = []
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        if doc.needs_pass:
            raise ValueError("encrypted PDF")
        for i, page in enumerate(doc, 1):
            blocks = []
            for x0, y0, x1, y1, text, _, kind in page.get_text("blocks", flags=pymupdf.TEXTFLAGS_TEXT):
                if not kind:
                    blocks.append(["p", {"box": [x0, y0, x1, y1]}, text, "", []])
            info = {"number": i, "bounds": list(page.rect), "image_objects": len(page.get_images())}
            if not any(row[2].strip() for row in blocks):
                text = _ocr(page)
                info["text_source"] = "ocr" if text else "empty"
                if text:
                    blocks = [["p", {"method": "ocr"}, text, "", []]]
                    warnings.append(f"page {i} uses English OCR. Verify text, layout and checkbox states visually.")
                else:
                    warnings.append(f"page {i} has no readable text. Inspect the source.")
            pages.append(["page", info, "", "", blocks])
    warnings.append("PDF interpretation covers text blocks and positions. Inspect the source for visual data.")
    return ["pdf", {}, "", "", pages]


def _interpret(data, name):
    warnings = []
    suffix = Path(name).suffix.lower()
    try:
        if data.startswith(b"%PDF") or suffix == ".pdf":
            return "pdf", _pdf(data, warnings), warnings
        if data.lstrip().startswith(b"<") or suffix in (".xml", ".nxml"):
            parser = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False, recover=False)
            root = etree.fromstring(data, parser)
            return "xml", _xml(root), warnings
        if suffix in (".txt", ".md", ".csv", ".json"):
            return "text", ["text", {}, "", "", [["p", {}, s, "", []]
                                                    for s in data.decode().splitlines(keepends=True)]], warnings
        warnings.append("unrecognized format")
    except (ValueError, RuntimeError, etree.XMLSyntaxError, RecursionError, OSError) as exc:
        warnings.append(f"parse failed ({type(exc).__name__})")
    return "opaque", ["opaque", {}, "", "", []], warnings


def _walk(tree):
    yield tree
    for child in tree[4]:
        yield from _walk(child)


def _content(tree):
    yield tree[2]
    for child in tree[4]:
        yield from _content(child)
        yield child[3]


@dataclass(frozen=True)
class Node:
    ref: str
    tag: str
    kind: str
    attrs: dict
    _tree: list

    @property
    def text(self):
        return "".join(_content(self._tree))

    @property
    def plain(self):
        return " ".join(self.text.split())

    def evidence(self):
        """Offsets refer to node.text before whitespace normalization."""
        text = self.text
        return {"ref": self.ref, "quantities": [
            dict(m.groupdict(), start=m.start(), end=m.end(), literal=m.group()) for m in QUANTITY.finditer(text)
        ], "cues": {k: [m.span() for m in rx.finditer(text)] for k, rx in CUES.items() if rx.search(text)}}


@dataclass
class Document:
    sha256: str
    size: int
    format: str
    tree: list
    warnings: list
    path: Path

    def nodes(self, kind=None):
        for i, el in enumerate(_walk(self.tree)):
            tag = el[0].rsplit("}", 1)[-1]
            role = KINDS.get(tag, tag)
            if kind is None or role == kind:
                yield Node(f"{self.sha256[:16]}.{i}", tag, role, el[1], el)

    def resolve(self, ref):
        for node in self.nodes():
            if node.ref == ref:
                return node
        raise ValueError("unknown source reference")

    def paragraphs(self, phrases):
        """All matching source paragraphs, in document order. Phrases are literals."""
        needles = tuple(" ".join(term.casefold().split()) for term in phrases)
        if not needles or not all(needles):
            raise ValueError("supply non-empty literal phrases")
        for node in self.nodes("paragraph"):
            text = node.plain.casefold()
            if any(term in text for term in needles):
                yield node

    def counts(self):
        return dict(Counter(n.kind for n in self.nodes()))

    def original(self):
        """Decode straight from the archive, with no reference to the source directory."""
        with self.path.open("rb") as f:
            magic, size, offset, expected, _ = HEADER.unpack(f.read(HEADER.size))
            if magic != MAGIC or expected.hex() != self.sha256 or size != self.size:
                raise ValueError("source header mismatch")
            f.seek(offset, 1)
            raw = _unpack(f.read())
        if len(raw) != size or digest(raw) != self.sha256:
            raise ValueError("source checksum mismatch")
        return raw

    def restore(self, new_path):
        raw = self.original()
        with _create(new_path) as f:
            f.write(raw)
        return len(raw)


def _create(path):
    return open(path, "xb", opener=lambda name, flags: os.open(name, flags, 0o600))


def _unpack(data):
    try:
        obj = zlib.decompressobj()
        decoded = obj.decompress(data)
        if not obj.eof or obj.unused_data:
            raise ValueError("incomplete or trailing data")
        return decoded
    except zlib.error as exc:
        raise ValueError("corrupt compressed stream") from exc


def load(path):
    """Read the typed view without inflating the original file."""
    path = Path(path)
    with path.open("rb") as f:
        header = f.read(HEADER.size)
        if len(header) != HEADER.size:
            raise ValueError("incomplete archive header")
        magic, size, offset, sha, view_sha = HEADER.unpack(header)
        if magic != MAGIC or offset > path.stat().st_size - HEADER.size:
            raise ValueError("invalid archive header")
        encoded = f.read(offset)
    if hashlib.sha256(encoded).digest() != view_sha:
        raise ValueError("view checksum mismatch")
    view = json.loads(_unpack(encoded))
    if view["sha256"] != sha.hex() or view["size"] != size:
        raise ValueError("source and view disagree")
    return Document(sha.hex(), size, view["format"], view["tree"], view["warnings"], path)


def compile_bytes(data, name, output):
    """Write a new immutable file in a private directory. The caller owns the source bytes."""
    path = Path(output)
    sha = hashlib.sha256(data)
    kind, tree, warnings = _interpret(data, name)
    view = dict(sha256=sha.hexdigest(), size=len(data), format=kind, tree=tree, warnings=warnings)
    packed = zlib.compress(compact(view).encode(), 3)
    with _create(path) as f:
        f.write(HEADER.pack(MAGIC, len(data), len(packed), sha.digest(), hashlib.sha256(packed).digest()))
        f.write(packed)
        f.write(zlib.compress(data, 1))
    return load(path)


def compile_review(db, review, folder):
    """A local snapshot including every acquired attachment, even unsupported supplements."""
    if not db.one("SELECT 1 FROM reviews WHERE id=?", (review,)):
        raise ValueError("review not found")
    folder = Path(folder)
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    rows = db.q("SELECT * FROM files WHERE review_id=? ORDER BY id", (review,))
    records = db.q("SELECT id,title,abstract,doi,pmid,merged_into FROM reports WHERE review_id=? ORDER BY id", (review,))
    issues = []
    files = []
    for row in rows:
        rec = {k: row[k] for k in ("id", "report_id", "original_name", "mime", "license", "kind", "sha256", "origin_url")}
        files.append(rec)
        path = Path(row["path"])
        if not path.is_file():
            rec["error"] = "missing source"
            issues.append(row["id"])
            continue
        data = path.read_bytes()
        if row["sha256"] and row["sha256"] != digest(data):
            rec["error"] = "changed source"
            issues.append(row["id"])
            continue
        archive = folder / (digest(data) + ".edc")
        doc = load(archive) if archive.exists() else compile_bytes(data, row["original_name"] or path.name, archive)
        if doc.original() != data:
            raise ValueError("round trip failed")
        rec.update(archive=archive.name, sha256=doc.sha256, format=doc.format, warnings=doc.warnings, counts=doc.counts())
    (folder / "manifest.json").write_text(compact(dict(review=review, reports=records, files=files)), encoding="utf-8")
    return dict(reports=len(records), files=len(files), verified=len(files)-len(issues),
                missing_or_changed=issues, opaque=sum(x.get("format") == "opaque" for x in files))


def threshold(yes, unresolved, minimum):
    """Bound a threshold question using only established binary decisions."""
    if any(type(n) is not int or n < 0 for n in (yes, unresolved, minimum)):
        raise ValueError("counts must be nonnegative integers")
    return dict(lower=yes, upper=yes+unresolved,
                answer=True if yes >= minimum else False if yes+unresolved < minimum else None)
