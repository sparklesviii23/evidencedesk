"""Offline and reproducible. Source files never enter the results directory."""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import csv
import hashlib
from importlib.metadata import version
import json
import multiprocessing
from pathlib import Path
import platform
import re
import subprocess
import tempfile
import time
from xml.etree import ElementTree as ET

from evidencedesk import compiled, compiler as c

PHRASES = ("95% ci", "95% confidence interval", "not significant", "not statistically significant",
           "no significant difference")
# A second independently specified lexical test, with spelling and spacing variants.
VARIANTS = re.compile(r"95\s*%\s*(?:ci|confidence interval)|not (?:statistically )?significant|"
                      r"no significant difference|non[- ]?significant|did not differ significantly", re.I)
FIELDS = ("table-wrap", "fig", "ref", "disp-formula", "table-wrap-foot")
ENC = None


def init_worker():
    import tiktoken
    global ENC
    ENC = tiktoken.get_encoding("o200k_base")


def tokens(s):
    return len(ENC.encode_ordinary(s))


def plain(el):
    return " ".join("".join(el.itertext()).split())


def tag(el):
    return el.tag.split("}")[-1]


def flatten(el):
    # Plain text with line breaks between logical blocks, preserving inline boundaries.
    if tag(el) in ("title", "p", "article-title", "td", "th", "ref", "sec", "disp-formula", "label"):
        yield "\n"
    yield el.text or ""
    for child in el:
        yield from flatten(child)
        yield child.tail or ""
    if tag(el) in ("title", "p", "article-title", "td", "th", "ref", "sec", "disp-formula", "label"):
        yield "\n"


def raw_hash(data):
    return hashlib.sha256(data).hexdigest()


def roundtrip(src, out, item, ext):
    original = (src / ("article." + ext)).read_bytes()
    if raw_hash(original) != item[ext + "_sha256"] or len(original) != item[ext + "_bytes"]:
        raise ValueError(f"{item['pmcid']} {ext} source differs from manifest")
    path = out / (item["pmcid"] + "." + ext + ".edc")
    c.compile_bytes(original, "article." + ext, path)
    doc = c.load(path)
    if doc.sha256 != raw_hash(original):
        raise ValueError("stale archive")
    # Decode using only the archive. Compare actual file contents as well as an external digest.
    with tempfile.TemporaryDirectory(dir=out) as d:
        restored = Path(d) / ("restored." + ext)
        doc.restore(restored)
        rebuilt = restored.read_bytes()
    return original, doc, {ext + "_exact": int(rebuilt == original and raw_hash(rebuilt) == item[ext + "_sha256"]),
                           ext + "_bytes": len(original), ext + "_archive_bytes": path.stat().st_size,
                           ext + "_parsed": int(doc.format == ext)}


def pdf_metrics(src, doc):
    pages = list(doc.nodes("page"))
    # Independent second extractor, used only for a diagnostic comparison.
    r = subprocess.run(["pdftotext", "-enc", "UTF-8", str(src / "article.pdf"), "-"],
                       capture_output=True, timeout=90)
    ocr = [p for p in pages if p.attrs.get("text_source") == "ocr"]
    result = dict(pdf_pages=len(pages), pdf_pages_empty=sum(not p.plain for p in pages),
                  pdf_ocr_pages=len(ocr), ocr_chars=sum(len(p.text) for p in ocr),
                  pdf_images=sum(p.attrs["image_objects"] for p in pages), poppler_ok=int(r.returncode == 0))
    if r.returncode == 0:
        ref = Counter(re.findall(r"\w+", r.stdout.decode("utf-8", "replace").casefold()))
        got = Counter(re.findall(r"\w+", "\n".join(p.text for p in pages).casefold()))
        result.update(poppler_words=ref.total(), view_words=got.total(), common_words=(ref & got).total(),
                      pdf_word_bags_equal=int(ref == got))
    return result


def table_metrics(root, doc, pmc, expanded):
    """Probe a blind spot of paragraph retrieval against a separate XML implementation."""
    full = compiled.packet(doc, pmc, "expanded", tables=True)
    if full[:4] != expanded:
        raise ValueError("inconsistent table query")
    parents = {child: el for el in root.iter() for child in el}
    def inside_paragraph(el):
        while el in parents:
            el = parents[el]
            if tag(el) == "p":
                return True
        return False
    cells = [x for x in root.iter() if tag(x) in ("th", "td") and VARIANTS.search(plain(x))]
    outside = sum(not inside_paragraph(x) and not any(tag(t) == "p" for t in x.iter()) for x in cells)
    gold = []
    for table in root.iter():
        if tag(table) != "table-wrap":
            continue
        if not any(tag(x) in ("td", "th") and VARIANTS.search(plain(x)) for x in table.iter()):
            continue
        rows = []
        for x in table.iter():
            if tag(x) == "tr":
                rows.append(["tr"])
            if tag(x) in ("td", "th", "caption", "table-wrap-foot", "label"):
                row = [tag(x), plain(x)]
                spans = {k: x.get(k) for k in ("colspan", "rowspan") if k in x.attrib}
                if spans and tag(x) in ("td", "th"):
                    row.append(spans)
                rows.append(row)
        gold.append(rows)
    got = [rows for _, rows in full[4]]
    returned = sum(e[0] in ("td", "th") and bool(VARIANTS.search(e[1])) for t in got for e in t)
    return dict(matching_cells=len(cells), outside_paragraph_cells=outside, cells_returned=returned,
                matching_tables=len(gold), tables_returned=len(got), table_views_exact=int(gold == got),
                table_packet_tokens=tokens(c.compact(full)))


def xml_metrics(raw, doc, item):
    root = ET.fromstring(raw)
    pmc = item["pmcid"]
    baseline = "\n".join(" ".join(line.split()) for line in "".join(flatten(root)).splitlines() if line.strip())
    reference_text = "".join(root.itertext())
    view_text = next(doc.nodes()).text
    orig = Counter(tag(x) for x in root.iter())
    # Exclude non-article processing instructions and comments in the independent tree comparison.
    def signature(el):
        return [el.tag, el.attrib, el.text or "", el.tail or "", [signature(x) for x in el]]
    def stripped(tree):
        result = [*tree[:4], []]
        for x in tree[4]:
            if x[0] == "#annotation":
                if result[4]:
                    result[4][-1][3] += x[3]
                else:
                    result[2] += x[3]
            else:
                result[4].append(stripped(x))
        return result
    tree_ok = signature(root) == stripped(doc.tree)
    pmc_ids = [plain(x).removeprefix("PMC") for x in root.iter() if tag(x) == "article-id"
               and x.get("pub-id-type") in {"pmcid", "pmc"}]
    doi_ids = [plain(x).lower() for x in root.iter() if tag(x) == "article-id" and x.get("pub-id-type") == "doi"]
    truth = [plain(x) for x in root.iter() if tag(x) == "p"]
    expected = [s for s in truth if any(q in s.lower() for q in PHRASES)]
    broad = [s for s in truth if VARIANTS.search(s)]
    literal = compiled.packet(doc, pmc, "statistics")
    capped = compiled.packet(doc, pmc, "statistics", 3)
    expanded = compiled.packet(doc, pmc, "expanded")
    got, widened = literal[3], expanded[3]
    stats = literal[1]
    if capped[:3] != literal[:3] or expanded[1] != stats or capped[3] != got[:3]:
        raise ValueError("inconsistent packets")
    if literal[2] != len(got) or expanded[2] != len(widened):
        raise ValueError("truncated packets")
    cited = {r for r, _ in widened}
    if [[n.ref, n.plain] for n in doc.nodes("paragraph") if n.ref in cited] != widened:
        raise ValueError("incorrect citation")
    metrics = dict(
        doi_match=int(item["doi"] in doi_ids), pmc_match=int(pmc[3:] in pmc_ids),
        xml_tree_equal=int(tree_ok), xml_text_equal=int(reference_text == view_text),
        xml_nodes=sum(orig.values()), xml_chars=len(reference_text), paragraphs=len(truth),
        counts_correct=sum(v == orig[k] for v, k in zip(stats, FIELDS, strict=True)),
        counts_tested=len(FIELDS), tables=orig["table-wrap"], cells=orig["td"]+orig["th"],
        figures=orig["fig"], refs=orig["ref"], display_formulas=orig["disp-formula"],
        table_notes=orig["table-wrap-foot"], supplement_links=orig["supplementary-material"],
        source_tokens=tokens(c.compact([pmc, baseline])), xml_tokens=tokens(raw.decode("utf-8")),
        stats_tokens=tokens(c.compact([pmc, stats])), capped_tokens=tokens(c.compact(capped)), all_tokens=tokens(c.compact(literal)),
        expanded_tokens=tokens(c.compact(expanded)), matches=len(expected), expanded_matches=len(broad),
        expanded_refs=len(cited),
        citation_refs=len(set(k for k, _ in got)),
    )
    for key, rows, gold in (("cap", capped[3], expected), ("all", got, expected),
                             ("literal_vs_broad", got, broad), ("expanded", widened, broad)):
        replies = [x[1] for x in rows]
        metrics[key + "_missing"] = (Counter(gold) - Counter(replies)).total()
        metrics[key + "_extra"] = (Counter(replies) - Counter(gold)).total()
        metrics[key + "_exact"] = int(gold == replies)
    metrics.update(table_metrics(root, doc, pmc, expanded))
    return metrics


def process(args):
    source, output, item, split = args
    src = source / item["pmcid"]
    row = dict(pmcid=item["pmcid"], doi=item["doi"], group=item["group"], split=split)
    raw, doc, result = roundtrip(src, output, item, "xml")
    row.update(result)
    row.update(xml_metrics(raw, doc, item))
    row["paired_pdf"] = int("pdf_sha256" in item)
    if row["paired_pdf"]:
        _, pdf, result = roundtrip(src, output, item, "pdf")
        row.update(result)
        row.update(pdf_metrics(src, pdf))
    return row


def totals(rows):
    out = Counter()
    for row in rows:
        out.update({k: v for k, v in row.items() if isinstance(v, int)})
    return {"papers": len(rows), **out}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("corpus", type=Path)
    parser.add_argument("archive", type=Path)
    parser.add_argument("results", type=Path)
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    args.archive.mkdir(mode=0o700, exist_ok=True, parents=True)
    args.results.mkdir(mode=0o700, parents=True, exist_ok=True)
    manifest = (args.corpus / "manifest.jsonl").read_bytes()
    items = [json.loads(line) for line in manifest.splitlines()][:args.limit]
    if args.limit is None and len(items) != 1000:
        raise ValueError("expected 1000 papers")
    if not items or args.workers < 1 or (args.limit is not None and args.limit < 1):
        raise ValueError("use a positive limit and worker count")
    pdf_hashes = [i["pdf_sha256"] for i in items if "pdf_sha256" in i]
    if len(pdf_hashes) != len(set(pdf_hashes)):
        raise ValueError("repeated PDF")
    for key in ["pmcid", "doi", "xml_sha256"]:
        if len(set(i[key] for i in items)) != len(items):
            raise ValueError("repeated " + key)
    if not all(re.fullmatch("PMC[0-9]+", i["pmcid"]) for i in items):
        raise ValueError("invalid PMCID")
    started = time.monotonic()
    work = [(args.corpus, args.archive, item, "pilot" if i % 10 == 0 else "evaluation")
            for i, item in enumerate(items)]
    rows = []
    with ProcessPoolExecutor(max_workers=args.workers, mp_context=multiprocessing.get_context("spawn"),
                             initializer=init_worker) as pool, (args.results/"progress.jsonl").open("w") as log:
        for i, row in enumerate(pool.map(process, work, chunksize=2), 1):
            rows.append(row)
            log.write(c.compact(row)+"\n")
            if i % 25 == 0:
                log.flush()
                print(i, "papers", round(time.monotonic()-started, 1), "s", flush=True)
    with (args.results / "per-paper.csv").open("w", newline="") as out:
        writer = csv.DictWriter(out, lineterminator="\n", fieldnames=list(dict.fromkeys(k for row in rows for k in row)))
        writer.writeheader()
        writer.writerows(rows)
    summary = dict(totals=totals(rows), manifest_sha256=raw_hash(manifest),
                   seconds=round(time.monotonic()-started, 2), workers=args.workers,
                   encoding="o200k_base", tokenizer=version("tiktoken"), python=platform.python_version(),
                   platform=platform.system()+" "+platform.machine(), pymupdf=version("pymupdf"),
                   query_sha256=raw_hash(Path(compiled.__file__).read_bytes()),
                   compiler_sha256=raw_hash(Path(c.__file__).read_bytes()), benchmark_sha256=raw_hash(Path(__file__).read_bytes()),
                   phrases=PHRASES, expanded_rule=VARIANTS.pattern, fields=FIELDS)
    for attr in ("group", "split"):
        summary[attr] = {k: totals([r for r in rows if r[attr] == k]) for k in sorted({r[attr] for r in rows})}
    (args.results / "summary.json").write_text(json.dumps(summary, indent=2)+"\n")
    print(summary["totals"])


if __name__ == "__main__":
    main()
