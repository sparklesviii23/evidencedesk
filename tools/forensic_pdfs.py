"""Extend the frozen public corpus with missing PDFs for the same PMC versions."""

import argparse
import hashlib
import json
import re
import ssl
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx

from evidencedesk import compiler
from tools.compiler_corpus import PMC, get


def fetch(client, folder, row):
    paper = row["pmcid"]
    if not re.fullmatch("PMC[0-9]+", paper) or row["version"] != 1:
        raise ValueError("unexpected paper identifier")
    stem = f"{paper}.1/{paper}.1"
    output = folder / f"{paper}.pdf.edc"
    meta = json.loads(get(client, PMC + stem + ".json"))
    if (
        meta["pmcid"] != paper
        or meta["version"] != 1
        or not meta["is_pmc_openaccess"]
        or meta.get("license_code") != "CC BY"
        or meta["doi"].strip().lower() != row["doi"]
    ):
        raise ValueError("metadata differs")
    for kind in ("xml", "pdf"):
        expected = urlparse(meta[kind + "_url"])
        if expected.path != f"/{stem}.{kind}":
            raise ValueError("version differs")
        if kind == "pdf" and output.exists():
            raw = compiler.load(output).original()
        else:
            raw = get(client, PMC + stem + "." + kind, max_bytes=128 * 1024**2)
        if hashlib.md5(raw, usedforsecurity=False).hexdigest() != parse_qs(expected.query)["md5"][0]:
            raise ValueError("PMC checksum differs")
        if kind == "xml" and compiler.digest(raw) != row["xml_sha256"]:
            raise ValueError("XML differs from frozen corpus")
    if not raw.startswith(b"%PDF"):
        raise ValueError("missing PDF header")
    return output, raw


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("folder", type=Path)
    a = parser.parse_args()
    a.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    rows = [json.loads(line) for line in a.manifest.read_text().splitlines()]
    with (
        httpx.Client(
            timeout=55,
            verify=ssl.create_default_context(),
            headers={"User-Agent": "EvidenceDesk/0.2 (open literature benchmark)"},
        ) as client,
        ThreadPoolExecutor(6) as pool,
    ):

        def retrieve(row):
            try:
                return fetch(client, a.folder, row)
            except (KeyError, ValueError, httpx.HTTPError) as exc:
                return str(exc)[:96], None

        # PDF decoding is single threaded. Limit outstanding source buffers.
        pending = [r for r in rows if not r.get("pdf_sha256")]
        for row, (path, raw) in zip(pending, batched(pool, retrieve, pending), strict=True):
            result = {"pmcid": row["pmcid"]}
            if raw is None:
                result["error"] = path
            else:
                doc = compiler.load(path) if path.exists() else compiler.compile_bytes(raw, path.stem, path)
                if doc.format != "pdf" or doc.original() != raw:
                    raise ValueError("source did not round-trip")
                result.update(pdf_sha256=doc.sha256, pdf_bytes=len(raw))
            print(json.dumps(result), flush=True)


def batched(pool, fn, items):
    for i in range(0, len(items), 16):
        yield from pool.map(fn, items[i : i + 16])


if __name__ == "__main__":
    main()
