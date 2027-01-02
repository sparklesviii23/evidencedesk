"""Prepare the local, masked side of the blind test. Keep the key off the scorer."""

import hashlib
import json
import re
from pathlib import Path

from lxml import etree

STATUS = re.compile(
    r"retract\w*|expression of concern|fabricat\w*|misconduct|falsifi\w*|\b(?:PMC|PMID)\s*\d+|10\.\d{4,9}/\S+",
    re.IGNORECASE,
)
LINK = "{http://www.w3.org/1999/xlink}href"


def masked(raw, names):
    root = etree.fromstring(raw, etree.XMLParser(load_dtd=False, no_network=True, resolve_entities=False))
    body = root.find("body")
    if body is None:
        raise ValueError("no main text")
    if not set(names).issubset({g.get(LINK) for g in root.findall(".//fig//graphic")}):
        raise ValueError("unlinked image")
    out = etree.Element("article", nsmap={"xlink": LINK[1:].split("}")[0]})
    dest = etree.SubElement(out, "body")
    for p in body.iter("p"):
        if any(a.tag in {"table-wrap", "ref-list", "sub-article", "fig"} for a in p.iterancestors()):
            continue
        text = " ".join("".join(p.itertext()).split())
        if re.search(r"\d", text) and not STATUS.search(text):
            etree.SubElement(dest, "p").text = text
    for table in root.iter("table-wrap"):
        if any(t.tag in {"ref-list", "sub-article", "table-wrap"} for t in table.iterancestors()):
            continue
        wrap = etree.SubElement(dest, "table-wrap")
        for t in table.iter("table"):
            grid = etree.SubElement(wrap, "table")
            for typ in ("thead", "tbody", "tfoot"):
                part = etree.SubElement(grid, typ)
                for tr in t.findall(typ + "/tr") + (t.findall("tr") if typ == "tbody" else []):
                    row = etree.SubElement(part, "tr")
                    for td in tr:
                        if td.tag in {"td", "th"}:
                            cell = etree.SubElement(
                                row,
                                td.tag,
                                {k: v for k, v in td.attrib.items() if k in {"rowspan", "colspan"}},
                            )
                            cell.text = STATUS.sub("", " ".join("".join(td.itertext()).split()))
    for i in range(len(names)):
        etree.SubElement(etree.SubElement(dest, "fig"), "graphic", {LINK: f"{i:03}.img"})
    return etree.tostring(out)


def prepare(row, files, sources, dest):
    key = row["key"]
    if not re.fullmatch("B[0-9a-f]{16}", key) or not re.fullmatch("PMC[0-9]+", row["pmcid"]):
        raise ValueError("invalid study ID")
    orig = Path(sources) / row["pmcid"]
    target = Path(dest) / key
    target.mkdir(mode=0o700, parents=True, exist_ok=True)
    raw = (orig / "paper.xml").read_bytes()
    if hashlib.sha256(raw).hexdigest() != row["sha"]:
        raise ValueError("changed original")
    cleaned = masked(raw, files)
    (target / "body.xml").write_bytes(cleaned)
    checks = {"body.xml": hashlib.sha256(cleaned).hexdigest()}
    for i, f in enumerate(files):
        if not re.fullmatch(r"[\w.-]+\.(?:jpg|jpeg|png|webp)", f, re.IGNORECASE):
            raise ValueError("invalid image name")
        src = orig / f
        if not src.is_file() or src.is_symlink():
            raise ValueError("expected local raster")
        name = f"{i:03}.img"
        (target / name).hardlink_to(src)
        checks[name] = hashlib.sha256(src.read_bytes()).hexdigest()
    (target / "hashes.json").write_text(json.dumps(checks))
    return key
