"""Recover public figure assets linked from a verified PMC corpus, without fetching a full PDF."""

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


def collect(client, source, dest, row):
    pmc = row["pmcid"]
    if not re.fullmatch("PMC[0-9]+", pmc) or row["version"] != 1:
        raise ValueError("invalid PMC identifier")
    folder = dest / pmc
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    doc = compiler.load(source / (pmc + ".xml.edc"))
    if compiler.digest(doc.original()) != row["xml_sha256"]:
        raise ValueError("changed XML")
    assets = {
        v
        for n in doc.nodes("image")
        for k, v in n.attrs.items()
        if k.endswith("}href") and re.fullmatch(r"[\w.-]+\.(?:jpg|jpeg|png|gif)", v, re.IGNORECASE)
    }
    result = {"pmcid": pmc, "expected": len(assets), "figures": {}}
    if not assets:
        return result
    meta = json.loads(get(client, PMC + pmc + ".1/" + pmc + ".1.json"))
    if (
        meta["pmcid"] != pmc
        or meta["version"] != 1
        or meta["license_code"] != "CC BY"
        or meta["doi"].strip().lower() != row["doi"]
    ):
        raise ValueError("changed metadata")
    for item in meta.get("media_urls", []):
        target = urlparse(item)
        name = Path(target.path).name
        if name not in assets or target.path != "/" + pmc + ".1/" + name:
            continue
        path = folder / name
        try:
            raw = path.read_bytes() if path.exists() else get(client, PMC + pmc + ".1/" + name)
            if hashlib.md5(raw, usedforsecurity=False).hexdigest() != parse_qs(target.query)["md5"][0]:
                raise ValueError("different bytes")
            if not path.exists():
                with compiler._create(path) as f:
                    f.write(raw)
            result["figures"][name] = compiler.digest(raw)
        except (ValueError, httpx.HTTPError):
            continue
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rows", type=Path)
    parser.add_argument("compiled", type=Path)
    parser.add_argument("dest", type=Path)
    a = parser.parse_args()
    with (
        httpx.Client(
            timeout=40,
            verify=ssl.create_default_context(),
            headers={"User-Agent": "EvidenceDesk/0.2 (open literature benchmark)"},
        ) as client,
        ThreadPoolExecutor(8) as pool,
    ):

        def retrieve(row):
            try:
                return collect(client, a.compiled, a.dest, row)
            except (ValueError, httpx.HTTPError, KeyError) as exc:
                return {"pmcid": row["pmcid"], "error": type(exc).__name__}

        for result in pool.map(retrieve, map(json.loads, a.rows.read_text().splitlines())):
            print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
