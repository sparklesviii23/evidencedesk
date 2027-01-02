# The Evidence Desk paper compiler

Use this tool when a program can answer part of a question before an agent reads the evidence. It keeps acquired files locally, exposes typed nodes to Python, and lets the agent request a count, a particular passage, a table or the source. The `compile`, `compiled` and `restore-source` commands run offline. The optional [batch reader](#read-a-batch-in-one-codex-thread) can send selected excerpts to Codex.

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

## Read a batch in one Codex thread

Use `read-batch` for several related questions over compiled JATS XML articles. The thread retains context across turns within one command. A new invocation starts a fresh thread. Save a list like this as `questions.json`, adapting the title filters to your review.

```json
[
  {
    "id": "Q1",
    "select": ["mirror therapy"],
    "prompt": "Compare the pain reductions from baseline to week eight in the randomized trial.",
    "fields": ["mirror arm reduction in points", "control arm reduction in points", "difference in reductions, mirror minus control"]
  },
  {
    "id": "Q2",
    "title_terms": ["randomized", "randomised", "protocol"],
    "prompt": "Count titles containing either spelling of randomized, then exclude protocols.",
    "fields": ["randomized or randomised", "randomized or randomised without protocol"]
  }
]
```

```bash
evidencedesk read-batch ~/review-1-compiled questions.json --preview --out preview.json
evidencedesk read-batch ~/review-1-compiled questions.json --out answers.json
```

The preview writes the exact first request, matched source IDs and coverage locally. Inspect it before using the second command. A live run requires the signed-in Codex CLI on your path. It sends questions, identifiers, selected article text and counts to the configured model. Follow-ups can include additional passages from the matched articles. Use only material you can share with that service. Keep both files private. Each output must have a new name. The reader runs in a temporary working directory and makes no changes to review decisions.

- Use a unique `id`, a `prompt`, ordered `fields` and one of the two title filters. `select` matches any case-insensitive substring. `title_terms` sends only disjoint counts of matching term combinations, including the group with no match. A title count has no further passages to retrieve. Untitled articles and non-XML sources are skipped. Inspect `coverage` before relying on counts.
- The reader ranks paragraphs, table rows and notes against the questions and fields. It includes whole abstracts when they fit. A source shared by questions gets one allowance. The defaults are `--initial 3800` and `--followup 6800` Unicode characters of evidence per source, plus titles and request formatting. Subsequent follow-ups can use twice the follow-up allowance. Narrow the filters if a request exceeds 260,000 characters.
- Only a `null` field triggers more reading. The model can suggest a matched source and search terms. The reader filters out blocks already supplied and broadens to other matched sources if a further turn is needed. It stops on completion, exhaustion of relevant blocks or `--turns` (default 3, range 1–6). Set `--turns 1` for a single pass or `--model` to choose a model.
- Check `unresolved` for missing field numbers starting at one. Inspect `answers` for values, source IDs, the latest `reason` and any `earlier_reasons`. A filled answer is locked even if wrong. Compare interpretations across turns. The reader can overlook contradictions or qualifications. In `history`, each source reference points to a block or the first row of a group. Use `evidencedesk compiled DIR --ref REF` and inspect neighboring rows or the original table to check the claim.
- `usage` records the actual token counts per turn. Sum `usage[i].usage.totalTokens` or use the last cumulative total. Cached input is already included. If a live request fails, a file marked `incomplete` can contain partial history and usage. Never treat it as a complete review.

The [frozen batch](../benchmarks/persistent-1000/batch.json) and [measured comparison](../benchmarks/persistent-1000/REPORT.md) show how the reader handled ten questions over a 1,000-article snapshot.

## Reuse evidence across sessions

For an entirely new calculation over previously compiled articles, the [fact index](FACTS.md) can read table cells directly and retain notes from an existing evidence store.

Add `--store` to the same batch command. The first run creates a private SQLite file. Use the same store and a new output path on later runs. Keep the store outside the repository in a private folder. It holds source excerpts, questions, model responses, source references and token records. Use trusted stores only.

```bash
evidencedesk read-batch DIR questions.json --store papers.sqlite --preview --out preview.json
evidencedesk read-batch DIR questions.json --store papers.sqlite --out first.json
evidencedesk read-batch DIR questions.json --store papers.sqlite --out next.json
```

The preview stays offline and leaves the store unchanged. In a live run, only unresolved work can trigger a model call. The reader checks the local archives even for a complete cache hit. The summary shows `cached_questions`, `turns`, `total_tokens` and any `unresolved` fields. Zero model calls still require local file reads.

**What is reused?** Each question has a separate history. Its key covers the question, requested model, reader version, selected source IDs, checksums and text views. Title counts depend on the complete XML inventory. An unrelated new paper leaves detailed answers reusable. Changing a question, including its fields, creates a new entry. To pin model identity, supply the same `--model` on each run. Omitting it uses one shared default preference even if the configured model later changes. For an independent check, start a new store.

**What goes into a call?** Each request uses a fresh read-only Codex thread. It gets the original question, missing fields, known field values and newly selected evidence. Previously supplied blocks stay in SQLite. Several tasks can share a passage in the same request. The store uses a base allowance of 3,800 characters per source per question, up to 1,100 more for matching tables and one additional measurement or definition paragraph up to 2,300 characters. The first follow-up allowance defaults to 5,200 characters and later ones double it. Title and request formatting cost additional tokens. These allowances guide retrieval and do not cap total model usage.

**How do I resume?** The reader commits each valid response separately. If a call fails, run again with the same store and a fresh output name. Earlier fields stay locked and earlier explanations stay available. A confident wrong answer can persist. Inspect the sources and use a separate store for a fresh read when needed. A task may remain incomplete if there is no more relevant evidence.

**What should an agent read?** Use the question ID to select `answers[id]`. Keep the latest `reason`, `earlier_reasons` and all `caveats` together. Use `sources_by_turn[id]` to reopen the blocks behind the answer. A caveat is a model observation, so verify it against the original text. A cached result can have an empty `history` because that field covers only new model calls.

```python
import json
from pathlib import Path

result = json.loads(Path("next.json").read_text())
answer = result["answers"]["Q1"]
print(answer["answers"], answer["reason"])
print(answer["earlier_reasons"], answer["caveats"])
print(result["sources_by_turn"]["Q1"])
```

See the [Codex Cloud evidence store study](../benchmarks/store-1000/REPORT.md) for measured savings, caveat checks and offline replay.

## What happens when agents answer scientific questions

The [paired agent study](../benchmarks/agents-1000/REPORT.md) tested a short first read followed by a wider read when an answer was incomplete. A first pass missed 16 of 100 scored fields. Reopening abstracts, results and tables for five questions recovered those fields at 28.96% lower total token use than reading the selected complete papers on this sample. The study code implements this experimental retry logic. Regular compiler queries return evidence and never launch a model.

## What survives compilation

Each version 1 `.edc` stores a versioned header, a compressed typed view, and the complete original byte stream compressed separately. Loading checks the view digest. Calling `original()` or `restore()` checks the source length and SHA-256 after decoding. The decoder needs no network, original directory or database. Check against a trusted external manifest for independent verification. Checksums alone cannot authenticate a maliciously replaced archive. Open archives only from trusted sources.

The XML view retains expanded element names, attribute values, child order, text and tails. A tail can contain a negation after an inline citation. Comments, processing instructions, original encoding and other lexical details can be recovered from the byte stream. External XML entities are disabled. UTF-8 text files are indexed by line. PDFs expose text blocks and coordinates. When a page has no readable text, installed English Tesseract can add an OCR block. The page carries an explicit warning. Partial text layers, reading order, charts and checkbox states need visual review.

The compact response cannot reconstruct the paper by itself. Code, indexes and recovered originals stay outside model context until requested. Sending an entire recovered paper to a model costs the usual tokens for that representation.
