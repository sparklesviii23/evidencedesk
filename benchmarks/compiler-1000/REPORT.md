# What survived a 1,000-paper test

Evidence Desk recovered **all 1,400 downloaded files byte for byte** on a Codex Cloud VM. For one defined search across 1,000 articles, sending the matching paragraphs and tables used **506,913 tokens**, saving **15,371,577 tokens (96.81%)** against a full read. That answer alone leaves out most of the paper. Keep the archives available for follow-up questions.

[Per-paper results](per-paper.csv) · [Source IDs, versions and hashes](manifest.jsonl) · [Run metadata and totals](summary.json) · [Pages requiring visual checks](ocr-pages.json) · [Compiler guide](../../docs/COMPILER.md)

## What the agent would receive

The task was to count five kinds of article structures and find mentions of 95% confidence intervals and non-significance. The table-aware version also searches individual table cells and includes the surrounding rows, labels, captions and notes for every matching table. All queries ran locally on the VM. Token counts describe inputs an agent would receive if it read each response once.

| Response over the 1,000 XML articles | Input tokens | Tokens saved | Reduction | Evidence returned |
|---|---:|---:|---:|---|
| Full readable article text | 15,878,490 | 0 | 0% | All normalized text, including references |
| Five counts only | 16,000 | 15,862,490 | 99.90% | 5,000 correct counts, no excerpts |
| First three literal hits per paper | 194,259 | 15,684,231 | 98.78% | 674 of 929 matching paragraphs |
| All literal hits | 250,564 | 15,627,926 | 98.42% | 929 of 929 literal hits |
| All expanded paragraph hits | 275,317 | 15,603,173 | 98.27% | 1,032 of 1,032 expanded hits |
| Expanded hits with matching tables | 506,913 | 15,371,577 | 96.81% | 1,032 paragraphs and 104 tables with 165 matching cells |

The three-hit cap omitted 255 passages across 80 articles. Removing the cap still left out 103 passages across 48 articles until the rule covered additional wording. The wider rule found matching paragraphs in 359 papers. Of 165 matching cells, 121 in 50 papers were entirely outside paragraph elements. Eight papers had a matching table and no matching paragraph. One example is [PMC11637597](https://pmc.ncbi.nlm.nih.gov/articles/PMC11637597/). Counting each paper once, 367 contained a matching paragraph or table.

The extra tables cost 231,596 tokens across the corpus. Two articles cost more with table context than with flat text. For PMC11241900 the counts were 18,534 versus 13,771. For PMC11631859 they were 16,243 versus 15,707. Structured rows preserve information that a flat rendering can obscure, at a cost in markup.

## What zero loss means here

| Check | Result | Scope |
|---|---|---|
| Recover each original into a new file | 1,000/1,000 XML and 400/400 PDF exact | Compared bytes and SHA-256 with independently stored sources |
| Compare XML article text | 1,000/1,000 exact | 59,926,637 parsed characters |
| Compare parsed XML trees | 1,000/1,000 exact | 2,835,625 elements, expanded tag names, attributes, child order, text and tails. Excludes comments and processing instructions |
| Verify article identifiers | 1,000 PMCID and DOI pairs matched | Identity within this dataset |
| Count structures | 5,000/5,000 correct | 3,259 table wrappers, 7,091 figures, 51,296 references, 6,517 display formulas and 1,032 table footers |
| Compare expanded paragraphs | 0 missing and 0 extra | Same wording rule applied by a separate XML parser. All 1,032 references resolved to the returned text |
| Compare selected table views | 1,000/1,000 paper comparisons exact | Checked order, text, row boundaries, labels, captions, notes and spans in the 104 matching tables. The collection contained 216,684 header and data cells |
| Preserve every scientific interpretation in the small response | Unestablished | No expert gold standard, reasoning test or evaluation of unrestricted questions |

The retrieval comparison uses ElementTree on the source and lxml in the compiler. Both sides use the same search definition. Agreement establishes that the view reproduced those matches. Other phrasing, alternate endpoints, exclusion criteria or qualifications can fall outside the rule. In a separate synthetic test, changing “did not” to “did” outside the search leaves the selected passage text unchanged. The source reference changes and the modified file is still recoverable. This demonstrates why a short answer is insufficient to reconstruct meaning on its own.

The 1,356,785,780 source bytes took 1,122,764,830 bytes in compressed archives with typed views, a 17.25% disk reduction. Each archive retains the full original. Three PDF archives grew in size. The XML contains 1,012 supplementary-material elements. Linked files, external images and other remote payloads outside the acquired XML and PDF files were outside this test.

## PDF checks

Each PDF was a second format of an already counted article. The PDF subset covered the first 400 papers in manifest order, with 200 from medicine, 150 from biology and 50 from physics. None were added to the XML token baseline.

All 5,496 pages had some searchable text after OCR. A first pass without OCR left six pages empty. Visual inspection found reporting forms in PMC11310077 on pages 26–28 and PMC11310083 on pages 23–25. The final run added 16,866 OCR characters. Always check form layout and checkbox states against the original.

For another diagnostic, Poppler extracted 3,654,349 word occurrences. The compiler's PDF view including OCR had 3,524,486. Their per-document multiset intersections totaled 3,460,957, or 94.71% of Poppler's words. None of the 400 word multisets were exactly equal. Extraction order, ligatures, hyphenation and OCR can all affect this comparison. It cannot determine which extractor was correct or how many facts were lost.

## Results by search group

These groups are defined by search terms. Articles can span several subjects.

| Group | Papers | Full text | Paragraphs only | With tables | Matched paragraphs | Matched cells | Matched tables |
|---|---:|---:|---:|---:|---:|---:|---:|
| Medicine | 200 | 2,535,403 | 98,808 | 204,723 | 414 | 87 | 52 |
| Biology | 150 | 2,638,600 | 62,080 | 66,805 | 215 | 1 | 1 |
| Physics | 125 | 1,967,026 | 10,331 | 10,478 | 39 | 0 | 0 |
| Mathematics | 125 | 2,778,993 | 12,795 | 12,943 | 36 | 0 | 0 |
| Computing | 150 | 2,291,726 | 31,124 | 74,635 | 123 | 27 | 14 |
| Chemistry | 100 | 1,541,499 | 13,599 | 14,869 | 46 | 3 | 2 |
| Engineering | 100 | 1,450,235 | 11,314 | 11,437 | 34 | 0 | 0 |
| Social | 50 | 675,008 | 35,266 | 111,023 | 125 | 47 | 35 |

### Sampling and interpretation

The [collection script](../../tools/compiler_corpus.py) used [Europe PMC](https://europepmc.org/RestfulWebService) queries for 2024 open-access papers and [PMC Open Data](https://pmc.ncbi.nlm.nih.gov/tools/pmcaws/) version 1 objects. Search terms, quotas and filters are in the script. It took candidates from up to 800 hits per group, ordered IDs by hash, required article bodies, a DOI, CC BY metadata, a research-article type and English or unspecified XML language. It excluded records marked retracted at acquisition and bounded file sizes at 24 MiB. All 1,000 PMCIDs, DOIs and XML digests were distinct. The frozen manifest fixes the sample as search results change.

The VM fetched the initial 377 paired records. HTTP 503 responses interrupted acquisition. The remaining public files were collected on the Mac and copied to the VM over SSH. The VM replayed the frozen manifest from the cached files with identical hashes. Compilation, decoding, independent parsing, OCR and tokenization ran on the VM. The local copies subsequently passed all 1,400 VM archive checksums. The Mac CLI independently reproduced the table-inclusive token totals for every paper.

This is a convenience sample and a targeted search. The 100 pilot and 900 evaluation labels designate every tenth paper and the remainder. They were processed together. The table test and OCR fallback were added after seeing earlier omissions. The evaluation subset is exploratory and has no claim to independent validation. No training was involved.

### Token accounting

The [benchmark](../../tools/compiler_bench.py) tokenized each compact UTF-8 JSON response separately using tiktoken 0.14.0, `o200k_base`, `encode_ordinary`. The denominator is the sum of `[PMCID, readable_text]` responses, with block breaks and normalized whitespace, including front matter, tables and references. Raw XML would have cost 45,410,826 tokens. Using readable text avoids inflating the savings with XML syntax. The numerator includes IDs, counts, match totals, references, excerpts and any requested table entries. Line delimiters between responses, tools, instructions, follow-up reads, model reasoning and output are excluded. There were no model calls in this benchmark.

The savings come from doing selection in code. An ordinary program applying the same rule directly to the XML could also avoid sending the entire collection. The comparison measures how much context the specific query needs relative to reading every article, without measuring any agent's bill or superiority over other retrieval tools.

## Repeat the test

The final run took 121.18 seconds after acquisition on a Linux x86-64 Codex Cloud VM with three workers, Python 3.13.5, lxml 6.2.1, PyMuPDF 2.3, Poppler 25.03.0 and English Tesseract 5.5.0. Install Poppler's `pdftotext` and Tesseract with English data. From the project root, use a Python 3.13 environment and a fresh private workspace. Acquiring the files requires network access. The first tokenizer call also needs access to its vocabulary unless cached.

```bash
umask 077
python -m pip install -e '.[dev,benchmark]'
python -m pytest -q tests
python -c 'import tiktoken; tiktoken.get_encoding("o200k_base")'
work=$(mktemp -d)
python tools/compiler_corpus.py "$work/corpus" --replay benchmarks/compiler-1000/manifest.jsonl
python tools/compiler_bench.py "$work/corpus" "$work/compiled" "$work/results" --workers 3
evidencedesk compiled "$work/compiled" --packets --all --tables > "$work/answers.jsonl"
```

Use a new archive directory on each run. If a source changes, replay stops instead of quietly substituting another paper. The benchmark records source and code digests, per-paper results and version information. The public audit files contain identifiers, checksums and measurements. Keep the compiled files and responses private.
