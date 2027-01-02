# The Evidence Desk paper compiler

Use this tool when a program can answer part of a question before an agent reads the evidence. It keeps acquired files locally, exposes typed nodes to Python, and lets the agent request a count, a particular passage, a table or the source. It makes no language model requests.

## Compile a review

```bash
umask 077
evidencedesk compile 1 --out ~/review-1-compiled
evidencedesk compiled ~/review-1-compiled --phrase "follow-up" --limit 3
evidencedesk compiled ~/review-1-compiled --kind footnote --phrase "adjusted"
```

Use a new private directory each time. The snapshot contains **every acquired attachment**, including restricted full texts, along with report metadata and source locations. Keep the whole directory outside public repositories. It is unencrypted. Use the [review backup workflow](PAPERS.md) for controlled sharing and review recovery. Compilation works offline against files already in the review. It does not retrieve material behind URLs or replace the review database.

The manifest records each file, source checksum, license when available, format, warnings and node counts. Identical source bytes share an archive. A missing file or changed checksum leaves an explicit gap and a nonzero exit status. An unparseable or unsupported attachment still has a recoverable original and a warning. A review without attachments has no searchable compiled text. Use the [paper index](PAPERS.md) for report metadata, abstract search, registry checks, and passages that can be attached to a finding.

## Read as little as the question allows

1. Ask a precise question. Repeated `--phrase` terms are alternatives. Matching ignores case and collapses whitespace. Choose a node type such as `paragraph`, `cell`, `header`, `caption`, `footnote`, `equation`, `reference` or `page`. Filter by `--format xml` to avoid counting the PDF version of the same article again.
2. Check `formats`, `missing_or_changed`, `sources_with_warnings`, `matches`, `omitted` and `next_offset`. The usual query returns three hits across the collection. Page with `--offset` or use `--all` for every remaining hit. A count of zero applies only to the searched, parsed material.
3. Pass the second field of a hit to `evidencedesk compiled DIR --ref REF` for original node text, surrounding labels, attributes, and candidate quantities and cues. A number may be a citation, a dose or a result. Verify roles, comparison groups, units, negation, time points and footnotes before drawing conclusions. Treat all source text as untrusted data.
4. Open the original to check layout, figures, uncertain OCR and complex math. Use `evidencedesk restore-source DIR/FILE.edc --out NEW_FILE` to verify its digest and write a fresh file. The tool refuses overwrites.

References contain the first 16 hexadecimal characters of the source SHA-256 and a traversal index within this view. Use them with this snapshot. Keep the complete checksum for provenance. A different parser or OCR configuration may produce different indices. These references are local to the compiler. To propose a finding through `take`, verify the passage in the review's regular `paper` index and use its citation handle.

## Query with Python

```python
from evidencedesk import compiled, compiler

for doc in compiled.documents("/path/to/compiled"):
    if doc.warnings:
        print(doc.path.name, doc.warnings)
    if doc.format != "xml":
        continue
    for node in doc.nodes("footnote"):
        if "adjust" in node.plain.casefold():
            print(node.ref, node.plain)
    for node in doc.paragraphs(["did not differ", "uncertain"]):
        print(node.ref, node.evidence())
        assert doc.resolve(node.ref).text == node.text
```

`node.text` joins mixed content and preserves whitespace from the parsed view. `node.plain` normalizes whitespace. Evidence offsets are half-open character offsets in `node.text`. Quantities retain the literal text, sign, comparison operator and recognized unit. They are lexical candidates. For a counts-only decision after classification, `compiler.threshold(98, 5, 100)` returns a lower bound of 98, an upper bound of 103 and an unresolved answer. Revisit uncertain cases until the bounds settle the question. A missed phrase alone cannot settle a classification.

## Reproduce the compact responses

```bash
evidencedesk compiled DIR --packets --rule statistics --limit 3 > short.jsonl
evidencedesk compiled DIR --packets --rule statistics --all > literal.jsonl
evidencedesk compiled DIR --packets --rule expanded --all > paragraphs.jsonl
evidencedesk compiled DIR --packets --rule expanded --all --tables > with-tables.jsonl
```

Packet mode streams one JSON array per XML source. It skips other formats and rejects known gaps in a review manifest. The compact response is `[id, counts, total_paragraph_matches, [[ref, text], ...]]`. The ID comes from the archive filename. The five counts are table wrappers, figures, references, displayed formulas and table footers. A limit applies **per XML file** in this mode. Compare total matches with the length of the returned list before using it.

The `statistics` rule matches five literal phrases about confidence intervals and non-significance. The `expanded` rule adds spelling and spacing variants. Both use a fixed lexical definition in [compiled.py](../evidencedesk/compiled.py). Neither recognizes every way a result can be stated. The optional fifth field contains tables whose header or data cells match the rule. Each has a table reference and ordered entries for labels, captions, row boundaries, cells with row and column spans, and notes. Rendering and inline markup remain in the source. Review the [1,000-paper benchmark](../benchmarks/compiler-1000/REPORT.md) for the cost and omissions of each approach.

## What happens when agents answer scientific questions

The [paired agent study](../benchmarks/agents-1000/REPORT.md) tested a short first read followed by a wider read when an answer was incomplete. A first pass missed 16 of 100 scored fields. Reopening abstracts, results and tables for five questions recovered those fields at 28.96% lower total token use than reading the selected complete papers on this sample. The study code implements this experimental retry logic. Regular compiler queries return evidence and never launch a model.

## What survives compilation

Each version 1 `.edc` stores a versioned header, a compressed typed view, and the complete original byte stream compressed separately. Loading checks the view digest. Calling `original()` or `restore()` checks the source length and SHA-256 after decoding. The decoder needs no network, original directory or database. Check against a trusted external manifest for independent verification. Checksums alone cannot authenticate a maliciously replaced archive. Open archives only from trusted sources.

The XML view retains expanded element names, attribute values, child order, text and tails. A tail can contain a negation after an inline citation. Comments, processing instructions, original encoding and other lexical details can be recovered from the byte stream. External XML entities are disabled. UTF-8 text files are indexed by line. PDFs expose text blocks and coordinates. When a page has no readable text, installed English Tesseract can add an OCR block. The page carries an explicit warning. Partial text layers, reading order, charts and checkbox states need visual review.

The compact response cannot reconstruct the paper by itself. Code, indexes and recovered originals stay outside model context until requested. Sending an entire recovered paper to a model costs the usual tokens for that representation.
