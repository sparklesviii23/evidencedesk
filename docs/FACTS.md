# Query new measurements from a paper collection

`evidencedesk facts` builds an immutable SQLite snapshot from [compiled JATS XML](COMPILER.md). A new question can reuse the same table cells even when no agent has answered a similar question before.

## Build once

```bash
evidencedesk facts build DIR --out facts.sqlite
```

Use the directory from `evidencedesk compile`. To include a previous review's scientific caveats, add `--store papers.sqlite` with the path to its separate [evidence store](COMPILER.md#reuse-evidence-across-sessions). Inspect prior warnings with `evidencedesk facts notes facts.sqlite Q02`. Historical observations are linked to a question and its source checksums. They can discuss several papers. A title-only annotation requires a matching inventory. The tool keeps these observations separate from article text.

Keep the database and output files private. They contain source excerpts. Choose new output names. When the papers change, rebuild into another file. A snapshot stays usable without the XML files, but you need the original archives to check context. Review the build counts. The index skips non-XML sources and flags unusable tables. An omitted table or search miss cannot establish a zero result.

## Check a paper before reading it

```bash
evidencedesk facts audit article.pdf --question "Do any figure panels repeat?"
evidencedesk facts audit article.xml --question "Are there any corrections or retractions?"
evidencedesk facts audit facts.sqlite --paper PMC8521584
evidencedesk facts audit facts.sqlite --question "Do the percentages add up?" --limit 10
evidencedesk facts ask facts.sqlite "What was the memory usage of Co-BioNet in the low-quality sensor data paper?" --brief --expect '> 25'
```

For a single file, the tool uses temporary local storage. For a collection, run `facts build` once. It now includes these checks by default and stores findings in the private SQLite snapshot. Rebuild older snapshots once. PDF-only snapshots support audits. They have no XML tables for measurement questions. Match filenames such as `study.xml.edc` and `study.pdf.edc` or use the review manifest to associate PDFs with a single XML source. Ambiguous PDF associations stay separate. Use `--skip-images` to skip pixel analysis.

An audit question selects a group of fixed tests. Use `papers_with_checks` to see how many papers had evidence for each group, and `coverage` for the total material analyzed or skipped. Zero matches on an untested group carries no information. Request more findings with `--offset` and `--limit`. The paper text and question never execute as code.

* **Publication history.** The offline checks look for explicit retraction labels, forward links to notices and linked research misconduct findings in the attachments. They cannot see later publisher updates. Use the existing [citation checks](PAPERS.md) for a current registry lookup. A correction alone does not establish fraud.
* **Numbers.** The XML checks test selected printed p-values, correlation coefficients, SDs, standard errors, interval order and counts paired with percentages. The percentage comparison allows half a unit in the last displayed digit. Verify weighting, rounding, notation and denominators against the source. These rules cannot verify raw observations.
* **Figures.** Embedded PDF rasters are reduced to at most 1,600 pixels on the longest side. The checker matches local texture features and verifies translated or horizontally reflected patches using grayscale and detail correlations. Findings include the PDF hash, one-based page, PDF image object number, size and bounding boxes in original raster pixels from the top left. The correlation is a similarity measure. It is not a probability of fabrication.
* **Coverage limits.** The tool skips vector drawings, small objects below 80 pixels on either side, common page backgrounds, images over 24 megapixels and objects beyond 50 eligible attempts per PDF. Exact raster comparisons omit masked content, small or very wide artwork, repeated placements on one page and images shared by eight or more papers. Repeated content can be a reused control, legitimate illustration or a graphical pattern. Different magnifications, rotations, synthetic images and incorrect sample labels can evade detection.

An ordinary measurement answer carries `context.integrity`. Use `--brief` to keep just the result, formula, references and review fields for triage. Run the same question without that flag for source context. For one question, `--expect` takes one of `=`, `<`, `>`, `<=` or `>=` and a decimal number. It tests the printed scale without converting units. In the example above, a lookup of 27.62 GB satisfies the comparison. A matching number alone cannot verify the study. An ambiguous question returns `unresolved`.

The [case report](../benchmarks/integrity/REPORT.md) gives examples of useful signals and missed issues.

## Check supplementary files

Put a paper and its supplements in one flat local directory. Run this once per study before relying on its measurements. The separate `facts build` step does not pair supplemental workbooks with articles.

```bash
evidencedesk facts study ./study --out checks.json
jq '.files | map_values(.state)' checks.json
jq '.data[] | select(.rule == "rounded-simulation")' checks.json
jq '.images[] | select(.rule == "channel-repeat")' checks.json
```

The tool reads local files without calling a model or network service. With `--out`, only counts go to standard output. Use a new private filename outside the study folder. The JSON includes hashes, labels, cell references, image coordinates, coverage and skipped inputs. The counts measure checks and matches. An agent still spends tokens reading any output it requests.

1. Check coverage first. Supported inputs include CSV, TSV, XLSX, PDF, JPEG, PNG, static RGB WebP, JATS XML, plain text and compatible compiled paper archives. Duplicate file bytes are scanned once. Skipped, unreadable and unavailable files leave gaps. Files in subdirectories and symbolic links are skipped. The limits are 512 entries, 256 MiB per file, 64 MiB per table file or unpacked workbook, 250,000 cells per table file and 500,000 numeric cells per study.
2. Review exact and scaled measurements. Equality requires three distinct high-precision numbers in the same order across sheets or files. Scaling uses positive, high-precision starting triples, at least six observations and at most one gap. Monotone scale matches are counted separately as possible axes. Candidate buckets, run length and reported matches are bounded. Use `--factor 1.39388133 --decimals 6` to separately test a proposed multiplier on the discovered alignments in file order using decimal half-up rounding. Formula cells and cached formula results are excluded. Excel display formats are ignored.
3. Check simulation matches against the methods. By default 22 scientific simulation seeds are tried. Repeat `--seed` to substitute a list. A prefix match uses ten values from NumPy uniform or Gaussian draws or Python uniform draws, adjusted for location and scale. The separate [rounded test](../benchmarks/integrity/STUDY.md) checks later observations too. Text mentions of simulation are recorded independently. They do not establish which data a method applies to.
4. Inspect the marked image regions, labels and source records. Color checks seek local correspondences in dark fields within one image. They do not cover every pixel, unnamed specimen, PDF vector plot or possible transformation. Text checks on XML and TXT include selected arithmetic checks. PDF text is used for simulation mentions and a first-page retraction label. No OCR or general claim verification is performed.

Use the report to decide which measurements need corroboration. Ask whether data were supposed to be independent, whether normalization, simulations or shared controls were disclosed, and whether raw data support the labels. Keep official notices separate from unreviewed patterns. An empty result gives no assurance of authenticity.

## Check for reuse across papers

Build a separate private SQLite index from compiled articles, then open just the findings relevant to the question.

```bash
evidencedesk facts forensics compiled --out reuse.sqlite
evidencedesk facts reuse reuse.sqlite --limit 0
evidencedesk facts reuse reuse.sqlite --focus
evidencedesk facts reuse reuse.sqlite --paper PMC11106922 --rule accession
evidencedesk facts reuse reuse.sqlite --rule exact-image --limit 2 --offset 0
evidencedesk facts forensics updated --previous reuse.sqlite --out next.sqlite
```

Name paired archives `ID.xml.edc` and `ID.pdf.edc`, or supply a compiled review with its manifest. Different papers need different IDs. Files with identical source bytes count once. To include locally available JPEG, PNG or static RGB WebP assets, pass `--figures figures` and place the XML-linked files in `figures/ID/` under their original basenames. The indexer never follows URLs. A source folder with no assets provides no image coverage unless its paper has a usable PDF.

The index contains source excerpts, fingerprints, grayscale thumbnails and measurement values. Keep it private. When adding papers, supply the whole updated collection and a trusted previous snapshot. Each source is verified again. Matching PDF and linked-image fingerprints can be reused. Tables, dataset identifiers and comparisons are rebuilt so removed sources cannot persist as peers. Use a new output name. Queries work without the originals. A paper with zero matches can still have limited coverage.

| Rule | What the index matched |
| --- | --- |
| `accession`, `repository-doi` | A shared record identifier in article text. Verify the cohort, release and subset before pooling. |
| `dataset-name` | A term from a limited benchmark vocabulary. A mention may refer to a metric, pretraining or someone else's work. |
| `equal-values`, `scaled-values` | A non-monotone window of six adjacent main values with at least five distinct numbers across separate cells. Normalized candidates must agree within relative tolerance 0.000002. Inspect units and cell references. |
| `reordered-values` | Two entire numeric runs contain the same multiset in different orders, with at least eight distinct values and four non-integers. |
| `exact-image` | Identical decoded pixel samples, width, height and component count. A group can include many papers. |
| `similar-image` | Resized or mirrored grayscale views agree in brightness pattern and fine detail. Compare the originals, including labels. |
| `overlapping-image` | At least ten spatially distributed patches agree after alignment. Normalized boxes bound the matching patch centers. |

`--focus` leaves out dataset names alone and likely page artwork. The latter includes images in at least eight papers, small elements covering less than 1.5% of each sampled page and graphics confined to the first 14% of page one. These heuristics can hide a research panel. Omit the flag for a full review. The group count combines different evidence types. It cannot be used as a count of fraudulent papers.

These are bounded searches. Small, masked, flat and oversized images, vector drawings, missing files, common fingerprint buckets, short sequences and irregular tables can escape comparison. A PDF may contain several representations of the same panel. A numeric hit compares printed values at floating-point precision and does not establish shared raw observations. For supplementary spreadsheets use the separate study command above. See the [benchmark and controls](../benchmarks/forensics-1000/REPORT.md).

## Screen a batch for review

Put each paper in its own directory, for example `batch/PMC123/paper.xml` and `batch/PMC123/fig1.jpg`. Use JATS XML with local filenames in the figure links. Keep the private index and reports outside the input directory.

```bash
evidencedesk facts triage batch --index library.sqlite --out first.json --jobs 4
evidencedesk facts triage additions --index library.sqlite --out combined.json --jobs 4
jq '.records | to_entries[] | select(.value.review) | [.key, .value.score]' combined.json
jq '.records.PMC123 | {coverage, signals}' combined.json
```

The second command checks the new papers against prior entries. It refreshes the report for the entire library, including earlier papers with new peers. Each directory name is a stable ID. A repeated ID with the same inputs is scanned but adds no duplicate entry. Use a fresh index for removals, changed inputs or different detector versions. The SQLite file contains reduced images, fingerprints and numerical measurements. A failed batch may leave earlier batches of 16 papers in the index. Rerunning the same inputs with a new report filename is safe.

1. **Check coverage.** Inspect `linked`, `scanned_images`, `missing_images`, `small_or_flat`, `raster_errors`, `usable_tables` and `skipped_tables`. Counters with zero occurrences may be absent. English Tesseract data are optional. Set `TESSDATA_PREFIX` to the directory containing `eng.traineddata`. Only candidate images go to local OCR. Check `ocr_images`, `ocr_unavailable` and `ocr_errors`.
2. **Inspect image matches.** Coordinates are left, top, right and bottom. Within-figure boxes use pixels. Linked figures can have normalized coordinates from 0 to 1. Captions, nearby recognized labels and RGB correlations help identify possible composites and shared controls. A different label can change the weight. Confirm the experimental groups visually.
3. **Inspect numerical matches.** Check table references, units and rounding. The tool looks for repeated or scaled runs, simulated sequences, concentrated terminal digits and shared summary statistics. A simulation mention anywhere in the retained paragraphs can suppress a simulation alert. A mention alone cannot establish that the specific table is simulated. Compare the methods and raw data. Use `facts study` separately to inspect supplementary workbooks.
4. **Read the reasons.** Scores are ordinal. Weights of 0 or 1 stay in the report for context. A 3 triggers review. Two 2s from separate files or scoring groups also trigger review. Multiple hits within one file contribute only its highest weight. Linked figures form one group and numerical evidence forms another. These groups can still reflect the same underlying observation.

All scoring runs locally. No language model or network access is needed. The [paired evaluation](../benchmarks/paired-1000/REPORT.md) describes missed cases and the observed review workload. Unflagged material still needs independent verification.

## Ask in English offline

Ask for one measurement or a calculation within a table. Include a few distinctive words from the study topic and name the groups and measure.

```bash
evidencedesk facts ask facts.sqlite \
  "How much heavier was the Tesla Model S than the Toyota Prius in the electric vehicle emissions comparison?"
evidencedesk facts ask facts.sqlite \
  "How wide was the 95% CI for the total indirect effect in the myasthenia gravis study?"
evidencedesk facts ask facts.sqlite --batch benchmarks/semantic-1000/questions.json --out results.json
```

In the [benchmark corpus](../benchmarks/semantic-1000/REPORT.md) the first question returns **846 kg** from two printed vehicle weights. The second returns **0.05** from the endpoints of one printed interval. The study's cross-sectional design limits causal interpretation.

The batch input is a JSON array of 1–10,000 question strings, each up to 1,000 characters. With `--out`, only counts go to standard output. The new private file contains the full answers in input order. Without it, the full JSON goes to standard output. Keep the results file private. An agent can check the counts, examine unresolved cases and open just the individual results it needs.

* Ask for differences using “A minus B” for a signed result or “how far apart” for an absolute gap. Specify the numerator first for a ratio. Sums, observed ranges, printed CI bounds, widths and values after ± are also supported. A difference of percentages is in percentage points.
* For exact matching, start with `In "Full article title",` and optionally quote both the first-column row names and the measurement header exactly as printed. For example, `In "Full article title", what was "Rate (%)" for "East" minus that for "West"?` Quoted labels select leading values. Leave labels unquoted when asking for interval bounds and spreads.
* Inspect `answers[i].evidence` and `context`. They preserve the source checksum, literal cells, references, headers, rows, caption, footnotes, all sentences tagged as possible limitations and any prior notes associated with that article. The tagged sentences may include descriptions of other studies. Verify the source before applying a qualification. A blank unit signals that the parser could not determine it.
* A null value and `unresolved` indicate an abstention. Check `facts tables` and `facts layout`, then use named lookups or a verified formula when labels overlap. An answer can still be wrong. Check group definitions, signs, units, comparison direction and population before using a result.

The parser uses a local title and caption index, word frequency, a small vocabulary of equivalent terms, and rules for measurement labels and arithmetic. It searches up to 24 candidates for a topic. An exact title restricts the search to that article's tables. Input text never runs as SQL or program code. There is no model fallback. A second model reading the JSON incurs its own usage.

For repeated queries in Python, reuse the read-only connection and the in-memory vocabulary.

```python
from evidencedesk import facts, semantic

with facts.connect("facts.sqlite") as db:
    parser = semantic.Parser(db)
    answer = parser.answer("What was the median age in the concrete strength GUI study?")
    if answer["value"] is None:
        print(answer["unresolved"])
    else:
        print(answer["value"], answer["unit"], answer["context"]["source"])
```

### When several readings fit

The resolver checks the row, column, time point, group, caption and supporting notes. If a topic search fails, it can search by distinctive table labels. It checks statistical terms such as mean, median and spread against the table. The optional `resolution` field explains which clues it used. Inspect `context.column_conditions` and `context.condition_labels` for differences between groups and data splits.

For example, “What F1 did the temporal features network achieve in the fish feeding intensity study?” matches two tables in the [benchmark](../benchmarks/resolve-1000/REPORT.md). The response gives 94.1% for training and 89.6% for evaluation in separate `alternatives[].answer` objects. Each has its own citations. The top-level `value` stays null. Ask for the split you need. The tool lists up to four candidates and only calculates alternatives when at most four tables tie within a single paper.

* If you name a dedicated table, check `related_tables` for competing measurements in a broader comparison.
* If `needs_review` is true, inspect the literal and warning on the cited cell. For an unclosed signed parenthesis the parser can use an intact leading decimal when two other cells in the column confirm the notation. It leaves the damaged secondary value unread.
* Rebuild older snapshots once to include `context.author_comment_qualifications`. These passages come from published author replies and may quote reviewers. Keep them separate from the main article's `source_qualifications`. Both lists use text patterns, so read the cited passage before drawing conclusions.
* A blank unit leaves the measurement scale open. For instance, a specificity printed as 82.94 without a percent sign or unit label stays 82.94. Confirm the scale in the source.

## Look up evidence offline

```bash
evidencedesk facts find facts.sqlite "cross-sectional" --kind limitation --limit 3
evidencedesk facts find facts.sqlite "associated" --kind relationship --limit 3
evidencedesk facts tables facts.sqlite "urban noise"
evidencedesk facts layout facts.sqlite PMC11666067:3
evidencedesk facts compare facts.sqlite PMC11666067:3 \
  --row GB --row RF --column "F1 Score / Test"
```

These examples use IDs from the [1,000-article study](../benchmarks/facts-1000/REPORT.md). In a regular review the paper ID may be a checksum. The number after the colon identifies the table in XML order. Check the printed label and caption. `compare` resolves exact labels first, then unique substrings. For two rows it returns the second value minus the first for each column. The example returns 0.818182 and 0.863636, a difference of 0.045454.

`find` retrieves sentences by literal text. The optional kinds `relationship`, `quantity` and `limitation` come from word and number patterns. A match can express negation or a hypothesis. Read the sentence and use `evidencedesk compiled DIR --ref REF` to inspect the source. These tags carry no assessment of causality or truth.

## Run a batch from code

Use a JSON list like the [study questions](../benchmarks/facts-1000/questions.json). Add an `expressions` list to each item or pass a separate [plan](../benchmarks/facts-1000/expressions.json) with `--plan`.

```json
[
  {
    "id": "test_f1",
    "sources": ["PMC11666067:3"],
    "question": "Compare test F1 for RF and GB.",
    "fields": ["RF", "GB", "RF minus GB"],
    "expressions": ["A2C6", "A6C6", "A2C6-A6C6"]
  }
]
```

```bash
evidencedesk facts run facts.sqlite questions.json --out answers.json
```

The letters A through Z refer to `sources` in order. `A2C6` addresses data row 2, column 6 of the first table. Use the numbering from `layout`, including label columns. Recheck addresses against each new snapshot. The tool expands merged cells and retains the original reference. Formulas support flat sums and differences, or one ratio of two cells. Model-generated plans cannot execute code, SQL or constants.

| Component | Meaning |
|---|---|
| `.main` or omitted | Leading value |
| `.spread` | Value following ±. Check the footnote for its meaning. |
| `.second` | Single parenthesized value. It may be a count, average or another statistic. |
| `.lo`, `.hi` | Endpoints printed together in parentheses or brackets. Verify the interval type. |

Results contain decimal strings, expressions, literal source cells, units when recognized, references, row context, table notes and warnings. Unreadable or invalid requests yield `null` with a reason or an explicit error. The tool refuses mismatched recognized units. Unrecognized units can be blank on both sides. Compatible labels alone cannot establish that two measurements are comparable.

Read `context` before relying on the calculation. It includes up to four candidate limitations per paper, citations, selected rows, historical warnings when available, and rule-based checks such as a coefficient outside its printed interval. Use `find` to look for further qualifications and verify the source. Rules can miss contradictory or differently worded results.

## Optionally translate English fields with Codex

```bash
evidencedesk facts run facts.sqlite questions.json --preview --out request.json
evidencedesk facts run facts.sqlite questions.json --model MODEL_ID --out planned.json
```

The preview writes the exact request locally. Only an explicit `--model` starts a signed-in Codex session. It receives the question, requested fields and numbered row and column labels for the tables you selected. Labels can themselves contain study data. Use this only when authorized to share those details. Check the generated `plan` against the labels. Reuse its JSON object with `--plan` to run it offline. Reading a result in another model consumes additional tokens.
