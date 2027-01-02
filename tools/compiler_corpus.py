"""Build the Evidence Desk test corpus from public PMC Open Data. No local reviews or credentials."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import re
import time
from urllib.parse import parse_qs, urlparse

import httpx
from lxml import etree

PMC = "https://pmc-oa-opendata.s3.amazonaws.com/"
SEARCH = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"
# Search strata, not adjudicated disciplines. The number per group is fixed before scoring.
GROUPS = {
    "medicine": (200, ["rehabilitation", "physical therapy", "knee pain"]),
    "biology": (150, ["biodiversity", "forest ecology", "plant diversity"]),
    "physics": (125, ["optical", "photonics", "spectroscopy"]),
    "mathematics": (125, ["mathematical model", "differential equations", "numerical simulation"]),
    "computing": (150, ["computer vision", "machine learning", "image segmentation"]),
    "chemistry": (100, ["polymer", "adsorption", "electrochemistry"]),
    "engineering": (100, ["civil engineering", "concrete", "solar cells", "electric vehicles"]),
    "social": (50, ["educational attainment", "social support", "social inequality"]),
}
MAX_BYTES = 24 * 1024**2


def sha(b):
    return hashlib.sha256(b).hexdigest()


def get(client, url, *, max_bytes=MAX_BYTES, **params):
    for delay in [1, 2, 4]:
        try:
            with client.stream("GET", url, params=params) as r:
                if r.status_code not in (429, 500, 502, 503, 504):
                    r.raise_for_status()
                    data = bytearray()
                    for chunk in r.iter_bytes(65536):
                        data.extend(chunk)
                        if len(data) > max_bytes:
                            raise ValueError("size-limit")
                    return bytes(data)
        except (httpx.TransportError, httpx.StreamError):
            pass
        time.sleep(delay)
    raise ValueError("transport")


def candidates(client, root, group, words):
    p = root / (group + ".json")
    if not p.exists():
        clause = " OR ".join(f'TITLE_ABS:"{w}"' for w in words)
        q = ('OPEN_ACCESS:Y AND IN_EPMC:Y AND HAS_FT:Y AND LICENSE:"cc by" AND '
             'PUB_YEAR:2024 AND (' + clause + ')')
        result = json.loads(get(client, SEARCH, query=q, format="json", pageSize=800))
        items = result["resultList"]["result"]
        ids = {x["pmcid"] for x in items if x.get("doi") and x.get("pmcid") and
               "research-article" in (x.get("pubType") or "").lower()}
        p.write_text(json.dumps({"query": q, "ids": sorted(ids, key=lambda x: sha(x.encode()))}))
    return json.loads(p.read_text())["ids"]


def fetch(client, root, pmc, with_pdf=True):
    if not re.fullmatch("PMC[0-9]+", pmc):
        raise ValueError("invalid PMCID")
    path = root / pmc
    path.mkdir(exist_ok=True)
    name = f"{pmc}.1/{pmc}.1"
    def source(ext, expected=None):
        file = path / ("article." + ext)
        data = file.read_bytes() if file.exists() else get(client, PMC + name + "." + ext)
        if expected:
            target = urlparse(expected)
            if target.path != "/" + name + "." + ext:
                raise ValueError("different-version")
            md5 = parse_qs(target.query).get("md5")
            if md5 and hashlib.md5(data, usedforsecurity=False).hexdigest() != md5[0]:
                raise ValueError("source-checksum")
        if not file.exists():
            file.write_bytes(data)
        return data
    try:
        meta = json.loads(source("json"))
        if (meta["pmcid"] != pmc or not meta["is_pmc_openaccess"] or
                meta.get("license_code") != "CC BY" or meta.get("is_retracted") or
                not meta.get("doi") or not meta.get("pdf_url") or not meta.get("xml_url")):
            return "metadata"
        xml = source("xml", meta["xml_url"])
        tree = etree.fromstring(xml, etree.XMLParser(no_network=True, resolve_entities=False))
        if tree.get("article-type") != "research-article" or tree.get("{http://www.w3.org/XML/1998/namespace}lang", "en") != "en":
            return "type-language"
        if len("".join(tree.itertext()).strip()) < 4000 or tree.find("body") is None:
            return "short-body"
        if not with_pdf:
            return dict(pmcid=pmc, version=1, doi=meta["doi"].strip().lower(), license="CC BY",
                        xml_sha256=sha(xml), xml_bytes=len(xml))
        pdf = source("pdf", meta["pdf_url"])
        if not pdf.startswith(b"%PDF"):
            return "format"
        return dict(pmcid=pmc, version=1, doi=meta["doi"].strip().lower(), license="CC BY",
                    xml_sha256=sha(xml), pdf_sha256=sha(pdf), xml_bytes=len(xml), pdf_bytes=len(pdf))
    except httpx.HTTPStatusError as exc:
        return "http-" + str(exc.response.status_code)
    except etree.XMLSyntaxError:
        return "xml"
    except (ValueError, KeyError) as exc:
        return str(exc)[:32]


def build(root, replay=None, pdf_count=400):
    root.mkdir(exist_ok=True, parents=True)
    counts, excluded, used, dois, hashes = Counter(), Counter(), set(), set(), set()
    rows = []
    with httpx.Client(timeout=40, headers={"User-Agent": "EvidenceDesk/0.2 (open literature benchmark)"}) as client, \
            ThreadPoolExecutor(max_workers=8) as pool:
        if replay:
            saved = [json.loads(line) for line in replay.read_text().splitlines()]
        with (root / "manifest.jsonl").open("w") as out:
            for group, (n, words) in GROUPS.items():
                sample = [x for x in saved if x["group"] == group] if replay else None
                ids = [r["pmcid"] for r in sample] if replay else candidates(client, root, group, words)
                print(group, "eligible search records", len(ids), flush=True)
                queue = [i for i in ids if i not in used]
                while queue and counts[group] < n:
                    want_pdf = ("pdf_sha256" in sample[counts[group]]) if replay else len(rows) < pdf_count
                    size = min(24, n - counts[group])
                    if replay:
                        for k, item in enumerate(sample[counts[group]:counts[group]+size]):
                            if ("pdf_sha256" in item) != want_pdf:
                                size = k
                                break
                    elif want_pdf:
                        size = min(size, pdf_count - len(rows))
                    batch = queue[:size]
                    del queue[:len(batch)]
                    for pmc, row in zip(batch, pool.map(lambda x: fetch(client, root, x, want_pdf), batch)):
                        if isinstance(row, str):
                            if replay:
                                raise ValueError(f"{pmc} could not be replayed ({row})")
                            excluded[row] += 1
                            continue
                        if row["doi"] in dois or row.get("pdf_sha256") in hashes or row["xml_sha256"] in hashes:
                            excluded["duplicate"] += 1
                            continue
                        if replay and row != {k: v for k, v in sample[counts[group]].items() if k != "group"}:
                            raise ValueError(f"{pmc} differs from frozen manifest")
                        row["group"] = group
                        rows.append(row)
                        out.write(json.dumps(row) + "\n")
                        used.add(pmc)
                        dois.add(row["doi"])
                        hashes.add(row["xml_sha256"])
                        if want_pdf:
                            hashes.add(row["pdf_sha256"])
                        counts[group] += 1
                    out.flush()
                    print(len(rows), dict(counts), "omitted", dict(excluded), flush=True)
                    if len(rows) == 0 and sum(excluded.values()) >= 24:
                        raise ValueError("no valid records")
    (root / "selection.json").write_text(json.dumps(dict(counts=counts, excluded=excluded), indent=2))
    if len(rows) != sum(x[0] for x in GROUPS.values()):
        raise SystemExit("insufficient unique eligible papers")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", type=Path)
    ap.add_argument("--replay", type=Path, help="frozen manifest from a prior run")
    ap.add_argument("--pdf-count", type=int, default=400, help="add PDFs for first N papers (ignored for replay)")
    args = ap.parse_args()
    if args.replay and args.replay.resolve() == (args.folder / "manifest.jsonl").resolve():
        ap.error("provide a separate output directory")
    build(args.folder, args.replay, args.pdf_count)
